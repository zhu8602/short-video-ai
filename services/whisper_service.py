#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Whisper 语音转文字服务封装 - 支持离线模式和镜像站"""
import os
import logging
import re

logger = logging.getLogger(__name__)

WHISPER_INITIAL_PROMPT = "中文短视频口播"
PROMPT_LEAK_PHRASES = (
    "请使用简体中文",
    "使用简体中文",
    "简体中文输出",
    "标点符号",
    "逗号",
    "句号",
    "问号",
    "感叹号",
)


def _compact_text(text):
    return re.sub(r"[\s，,。.!！?？；;：:、\"'“”‘’（）()]+", "", text or "")


def detect_prompt_leak(text):
    value = (text or "").strip()
    compact_value = _compact_text(value)

    for phrase in PROMPT_LEAK_PHRASES:
        if phrase in value or _compact_text(phrase) in compact_value:
            return phrase

    return None


def sanitize_transcript_with_reason(text):
    value = (text or "").strip()
    leaked_phrase = detect_prompt_leak(value)
    if leaked_phrase:
        logger.warning(
            "Whisper 转录疑似包含提示词残留，已清空。phrase=%s text=%r",
            leaked_phrase,
            value[:160],
        )
        return "", {
            "invalid_reason": "prompt_leak_detected",
            "leaked_phrase": leaked_phrase,
        }

    return value, {}


def sanitize_transcript(text):
    sanitized, _meta = sanitize_transcript_with_reason(text)
    return sanitized


class WhisperService:
    """OpenAI Whisper 语音识别服务 - 支持离线模式和镜像站"""

    def __init__(self, model_name="base", hf_mirror=None):
        self.model_name = model_name
        self._model = None
        self.hf_mirror = hf_mirror or os.environ.get("HF_MIRROR", "hf-mirror.com")
        self.last_filter_meta = {}

        # 设置 HuggingFace 镜像环境变量 (适用于国内网络环境)
        if not os.environ.get("HF_HUB_URL"):
            os.environ["HF_HUB_URL"] = f"https://{self.hf_mirror}"
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = f"https://{self.hf_mirror}/api/hub"

    def _sanitize_result(self, text):
        sanitized, meta = sanitize_transcript_with_reason(text)
        self.last_filter_meta = meta
        return sanitized

    @property
    def model(self):
        if self._model is None:
            try:
                import whisper
                device = "cpu"   # CPU to avoid MPS timing issues
                logger.info(f"加载 Whisper 模型: {self.model_name} (device={device})")
                self._model = whisper.load_model(self.model_name, device=device)
                logger.info("Whisper 模型加载成功")
            except ImportError:
                raise RuntimeError(
                    "Whisper未安装，请运行:\n"
                    "pip3 install openai-whisper\n"
                    "# 或国内加速版（推荐M4 Pro）:\n"
                    "pip3 install -i https://pypi.tuna.tsinghua.edu.cn/simple openai-whisper"
                )
            except Exception as e:
                cache_dir = os.path.expanduser("~/.cache/whisper")
                local_model = os.path.join(cache_dir, f"{self.model_name}.pt")
                if os.path.exists(local_model):
                    logger.warning(
                        f"本地模型文件存在但加载失败: {local_model} "
                        "(可能是网络问题，尝试重试)"
                    )
                raise

        return self._model

    def _load_faster_whisper(self, audio_path):
        """使用 faster-whisper 进行转写（支持离线模式）"""
        # Note: faster_whisper uses GGUF format, not PyTorch .pt checkpoints
        logger.info("本地模型为PyTorch格式，跳过faster_whisper加速")
        return None    # Force fallback to standard whisper

    def transcribe(self, audio_path):
        """将音频文件转换为文字"""
        # Ensure ffmpeg is in PATH for whisper.audio.load_audio
        brew_bin = "/opt/homebrew/bin"
        if brew_bin not in os.environ.get("PATH", ""):
            os.environ["PATH"] = f"{brew_bin}:{os.environ['PATH']}"

        model = self.model

        # Try faster-whisper first (5-10x faster on Apple Silicon)
        try:
            from faster_whisper import WhisperModel

            wf_model = self._load_faster_whisper(audio_path)
            if wf_model is not None:
                logger.info("使用 faster-whisper 进行转写")
                segments, info = wf_model.transcribe(
                    audio_path,
                    beam_size=5,
                    language="zh",
                    initial_prompt=WHISPER_INITIAL_PROMPT,
                )
                text = "".join(seg.text for seg in segments)
                return self._sanitize_result(text)
        except ImportError:
            logger.info("未安装 faster_whisper，使用标准 whisper")
        except Exception as e:
            logger.warning(f"faster-whisper 转写失败: {e}，回退到标准模式")

        # Fallback to standard whisper (works fully offline)
        try:
            logger.info("使用标准 whisper 进行转写 (离线模式)")
            result = model.transcribe(
                audio_path,
                language="zh",
                task="transcribe",
                temperature=0,
                fp16=False,
                initial_prompt=WHISPER_INITIAL_PROMPT,
            )
            return self._sanitize_result(result["text"])
        except Exception as e:
            logger.error(f"Whisper 转写失败: {e}")
            raise


_transcriber = None


def transcribe_audio(audio_path):
    from config.settings import settings

    global _transcriber
    if _transcriber is None:
        _transcriber = WhisperService(model_name=settings.WHISPER_MODEL)
    return _transcriber.transcribe(audio_path)
