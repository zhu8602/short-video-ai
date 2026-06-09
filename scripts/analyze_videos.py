#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Enhanced video analysis pipeline.

Pipeline:
FFmpeg -> PySceneDetect -> key frames -> PaddleOCR -> Whisper -> qwen3-vl -> PostgreSQL.

qwen3-vl is the only business-understanding model in this pipeline. Whisper only
transcribes audio, FFmpeg/PySceneDetect/PaddleOCR only prepare evidence.
"""
import argparse
import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from models.db import (
    SessionLocal,
    Video,
    VideoContent,
    VideoFrame,
    VideoMultimodalAnalysis,
    VideoOCRResult,
    VideoScene,
    VideoTranscript,
    ensure_schema_updates,
)
from services.ffmpeg_service import FFmpegService
from services.ocr_service import PaddleOCRService
from services.ollama_service import OllamaService
from services.scene_detect_service import SceneDetectService
from services.transcript_cleaner import clean_transcript
from services.whisper_service import WhisperService, detect_prompt_leak, sanitize_transcript


VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".m4v"}
MAX_FRAMES_FOR_VLM = 4
MAX_FRAMES_FOR_OCR = int(os.environ.get("MAX_FRAMES_FOR_OCR", "10"))
VLM_IMAGE_LONG_SIDE = int(os.environ.get("VLM_IMAGE_LONG_SIDE", "896"))
VLM_NUM_PREDICT = int(os.environ.get("VLM_NUM_PREDICT", "2048"))
QWEN_VL_SCHEMA_VERSION = "qwen_vl_short_json_v2"
REQUIRED_MULTIMODAL_FIELDS = (
    "product_name",
    "product_category",
    "combined_selling_points",
    "tone_style",
    "hook_quality",
)
PLACEHOLDER_VALUES = {"", "无", "未知", "不明", "无法识别", "未识别", "unknown", "n/a", "none"}

_OCR_SERVICES = {}
_WHISPER_SERVICES = {}
_OLLAMA_SERVICES = {}


def setup_logging():
    os.makedirs(settings.LOG_DIR, exist_ok=True)
    log_path = os.path.join(settings.LOG_DIR, "analyze_videos.log")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(log_path)],
        force=True,
    )


def parse_json_response(raw_text):
    if not raw_text:
        return None

    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()

    candidates = [cleaned]
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        candidates.append(match.group())

    for candidate in candidates:
        for payload in build_json_parse_candidates(candidate):
            try:
                return json.loads(payload)
            except json.JSONDecodeError:
                continue
    return None


def build_json_parse_candidates(text):
    escaped = escape_control_chars_in_json_strings(text)
    repaired = repair_common_json_issues(text)
    escaped_repaired = escape_control_chars_in_json_strings(repaired)
    return list(dict.fromkeys([text, escaped, repaired, escaped_repaired]))


def repair_common_json_issues(text):
    lines = repair_unclosed_string_value_lines(text.splitlines())
    repaired_lines = []
    for line in lines:
        repaired_lines.append(repair_unquoted_string_value_line(line))
    return "\n".join(repaired_lines)


def repair_unclosed_string_value_lines(lines):
    repaired_lines = []
    for index, line in enumerate(lines):
        repaired_lines.append(repair_unclosed_string_value_line(line, next_non_empty_line(lines, index + 1)))
    return repaired_lines


def next_non_empty_line(lines, start_index):
    for line in lines[start_index:]:
        if line.strip():
            return line.strip()
    return ""


def repair_unclosed_string_value_line(line, next_line):
    if not re.search(r'"[^"]+"\s*:\s*"', line):
        return line
    if count_unescaped_quotes(line) % 2 == 0:
        return line

    stripped = line.rstrip()
    trailing_space = line[len(stripped):]
    base = stripped.rstrip(",").rstrip()
    needs_comma = bool(re.match(r'^\s*"[^"]+"\s*:', next_line))
    return f'{base}"{"," if needs_comma else ""}{trailing_space}'


def count_unescaped_quotes(text):
    count = 0
    escaped = False
    for char in text:
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            count += 1
    return count


def repair_unquoted_string_value_line(line):
    match = re.match(r'^(\s*"[^"]+"\s*:\s*)(.+?)(\s*,?\s*)$', line)
    if not match:
        return line

    prefix, raw_value, suffix = match.groups()
    value = raw_value.strip()
    if not value or is_probably_valid_json_value(value):
        return line

    comma = "," if suffix.strip().endswith(",") else ""
    normalized_value = normalize_unquoted_json_string_value(value)
    return f"{prefix}{json.dumps(normalized_value, ensure_ascii=False)}{comma}"


def is_probably_valid_json_value(value):
    if value.startswith(('"', "{", "[")):
        return True
    if value in {"true", "false", "null"}:
        return True
    return bool(re.match(r"^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$", value))


def normalize_unquoted_json_string_value(value):
    normalized = value.strip().rstrip('"').strip()
    if (
        normalized.startswith("“")
        and normalized.endswith("”")
        and normalized.count("“") == 1
        and normalized.count("”") == 1
    ):
        normalized = normalized[1:-1].strip()
    return normalized


def escape_control_chars_in_json_strings(text):
    result = []
    in_string = False
    escaped = False

    for char in text:
        if escaped:
            result.append(char)
            escaped = False
            continue

        if char == "\\":
            result.append(char)
            escaped = True
            continue

        if char == '"':
            result.append(char)
            in_string = not in_string
            continue

        if in_string:
            if char == "\n":
                result.append("\\n")
            elif char == "\r":
                result.append("\\r")
            elif char == "\t":
                result.append("\\t")
            elif ord(char) < 32:
                continue
            else:
                result.append(char)
        else:
            result.append(char)

    return "".join(result)


def normalize_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        parts = re.split(r"[，,;；、\n]+", value)
        return [part.strip() for part in parts if part.strip()]
    return [str(value)]


def clean_text_value(value, max_chars=None):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    text = re.sub(r"\s+", " ", text).strip()
    if max_chars and len(text) > max_chars:
        return text[:max_chars]
    return text


def is_blank_or_placeholder(value):
    text = clean_text_value(value).lower()
    return text in PLACEHOLDER_VALUES


def safe_int(value):
    try:
        if isinstance(value, bool):
            return None
        if isinstance(value, float):
            return int(round(value))
        if isinstance(value, str) and re.match(r"^-?\d+(?:\.\d+)?$", value.strip()):
            return int(round(float(value.strip())))
        return int(value)
    except Exception:
        return None


def normalize_multimodal_analysis(analysis):
    normalized = dict(analysis or {})
    normalized["scene_summary"] = clean_text_value(normalized.get("scene_summary"), 2000)
    normalized["product_name"] = clean_text_value(normalized.get("product_name"), 200)
    normalized["product_category"] = clean_text_value(normalized.get("product_category"), 200)
    normalized["target_audience"] = clean_text_value(normalized.get("target_audience"), 1000)
    normalized["tone_style"] = clean_text_value(normalized.get("tone_style"), 100)
    normalized["visual_selling_points"] = normalize_list(normalized.get("visual_selling_points"))[:8]
    normalized["spoken_selling_points"] = normalize_list(normalized.get("spoken_selling_points"))[:8]
    normalized["ocr_selling_points"] = normalize_list(normalized.get("ocr_selling_points"))[:8]
    normalized["combined_selling_points"] = normalize_list(normalized.get("combined_selling_points"))[:8]
    normalized["pain_points"] = normalize_list(normalized.get("pain_points"))[:8]
    normalized["frame_observations"] = normalize_list(normalized.get("frame_observations"))[:8]
    normalized["hook_quality"] = safe_int(normalized.get("hook_quality"))
    if normalized.get("hook_quality") is not None:
        normalized["hook_quality"] = max(1, min(10, normalized["hook_quality"]))
    if not isinstance(normalized.get("script_structure"), list):
        normalized["script_structure"] = []
    if not isinstance(normalized.get("replication_strategy"), dict):
        normalized["replication_strategy"] = {}
    return normalized


def validate_multimodal_analysis(analysis):
    if not isinstance(analysis, dict):
        return None, ["response_not_json_object"]

    normalized = normalize_multimodal_analysis(analysis)
    errors = []
    for field in REQUIRED_MULTIMODAL_FIELDS:
        value = normalized.get(field)
        if field == "combined_selling_points":
            if not normalize_list(value):
                errors.append(f"{field}_empty")
        elif field == "hook_quality":
            if value is None:
                errors.append(f"{field}_missing")
        elif is_blank_or_placeholder(value):
            errors.append(f"{field}_empty")

    return normalized, errors


def parse_and_validate_qwen_vl_response(raw_response):
    parsed = parse_json_response(raw_response)
    if parsed is None:
        return None, {
            "code": "qwen_vl_json_parse_failed",
            "message": "qwen-vl 返回不是可解析的 JSON",
        }

    normalized, errors = validate_multimodal_analysis(parsed)
    if errors:
        return normalized, {
            "code": "qwen_vl_schema_invalid",
            "message": "qwen-vl JSON 缺少关键业务字段",
            "errors": errors,
        }

    return normalized, None


def select_representative_items(items, max_count):
    item_list = list(items or [])
    if max_count <= 0 or len(item_list) <= max_count:
        return item_list
    if max_count == 1:
        return [item_list[len(item_list) // 2]]

    indexes = []
    last_index = len(item_list) - 1
    for position in range(max_count):
        index = round(position * last_index / (max_count - 1))
        if index not in indexes:
            indexes.append(index)
    return [item_list[index] for index in indexes]


def get_ocr_service(lang="ch"):
    if lang not in _OCR_SERVICES:
        _OCR_SERVICES[lang] = PaddleOCRService(lang=lang)
    return _OCR_SERVICES[lang]


def get_whisper_service(model_name):
    if model_name not in _WHISPER_SERVICES:
        _WHISPER_SERVICES[model_name] = WhisperService(model_name=model_name)
    return _WHISPER_SERVICES[model_name]


def get_ollama_service(model_name):
    if model_name not in _OLLAMA_SERVICES:
        _OLLAMA_SERVICES[model_name] = OllamaService(model_name)
    return _OLLAMA_SERVICES[model_name]


def clear_previous_analysis(db, video_id):
    for model in [VideoMultimodalAnalysis, VideoContent, VideoOCRResult, VideoFrame, VideoScene, VideoTranscript]:
        db.query(model).filter(model.video_id == video_id).delete(synchronize_session=False)
    video = db.query(Video).filter(Video.video_id == video_id).first()
    if video:
        video.is_analyzed = False
        video.analyzed_at = None
    db.commit()


def extract_frame(video_path, frame_path, frame_time):
    ffmpeg = FFmpegService()
    os.makedirs(os.path.dirname(frame_path), exist_ok=True)
    command = [
        ffmpeg.FFMPEG_BIN,
        "-y",
        "-ss",
        f"{max(0.0, frame_time):.3f}",
        "-i",
        video_path,
        "-frames:v",
        "1",
        "-q:v",
        "2",
        frame_path,
    ]
    subprocess.run(command, capture_output=True, text=True, timeout=60)
    return os.path.exists(frame_path) and os.path.getsize(frame_path) > 0


def prepare_vlm_image(image_path, output_dir):
    logger = logging.getLogger("analyze_pipeline")
    vlm_dir = os.path.join(output_dir, "vlm_frames")
    os.makedirs(vlm_dir, exist_ok=True)
    source = Path(image_path)
    target_path = os.path.join(vlm_dir, f"{source.stem}_vlm.jpg")

    if os.path.exists(target_path) and os.path.getsize(target_path) > 0:
        return target_path

    try:
        import cv2

        image = cv2.imread(image_path)
        if image is None:
            return image_path

        height, width = image.shape[:2]
        long_side = max(height, width)
        if long_side > VLM_IMAGE_LONG_SIDE:
            scale = VLM_IMAGE_LONG_SIDE / long_side
            new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
            image = cv2.resize(image, new_size, interpolation=cv2.INTER_AREA)

        ok = cv2.imwrite(target_path, image, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
        return target_path if ok else image_path
    except Exception as exc:
        logger.info("VLM图片压缩失败，回退原图 %s: %s", image_path, exc)
        return image_path


def prepare_vlm_images(frame_records, output_dir):
    return [prepare_vlm_image(frame.frame_path, output_dir) for frame in frame_records]


def store_scenes_and_frames(db, video, scenes, output_dir):
    frame_dir = os.path.join(output_dir, "frames")
    scene_records = []
    frame_records = []

    for scene in scenes:
        scene_record = VideoScene(
            video_id=video.video_id,
            scene_index=scene.scene_index,
            start_time=scene.start_time,
            end_time=scene.end_time,
            duration=scene.duration,
            detector=scene.detector,
        )
        db.add(scene_record)
        db.flush()
        scene_records.append(scene_record)

        midpoint = scene.start_time + max(scene.duration, 0.0) / 2
        frame_path = os.path.join(frame_dir, f"scene_{scene.scene_index:03d}_mid.jpg")
        if not extract_frame(video.file_path, frame_path, midpoint):
            continue

        frame_record = VideoFrame(
            video_id=video.video_id,
            scene_id=scene_record.scene_id,
            frame_index=len(frame_records) + 1,
            frame_time=midpoint,
            frame_path=frame_path,
            frame_type="scene_mid",
        )
        db.add(frame_record)
        db.flush()
        scene_record.key_frame_path = frame_path
        frame_records.append(frame_record)

    db.commit()
    return scene_records, frame_records


def run_ocr(db, video_id, frame_records):
    logger = logging.getLogger("analyze_pipeline")
    selected_frames = select_representative_items(frame_records, MAX_FRAMES_FOR_OCR)
    logger.info(
        "OCR代表帧抽样 frames=%s/%s",
        len(selected_frames),
        len(frame_records),
    )
    ocr_service = get_ocr_service(lang="ch")
    ocr_records = []

    for frame in selected_frames:
        result = ocr_service.extract_text(frame.frame_path)
        if not result.get("ok"):
            logger.info("OCR unavailable/failed for frame_id=%s: %s", frame.frame_id, result.get("error"))

        ocr_record = VideoOCRResult(
            video_id=video_id,
            scene_id=frame.scene_id,
            frame_id=frame.frame_id,
            ocr_text=result.get("text", ""),
            ocr_blocks_json=result,
            engine=result.get("engine", "paddleocr"),
        )
        db.add(ocr_record)
        db.flush()
        ocr_records.append(ocr_record)

    db.commit()
    return ocr_records


def run_whisper(db, video, output_dir):
    logger = logging.getLogger("analyze_pipeline")
    audio_path = FFmpegService().extract_audio(video.file_path, output_dir)
    logger.info("音频提取完成: %s", audio_path)

    whisper_service = get_whisper_service(settings.WHISPER_MODEL)
    transcript = whisper_service.transcribe(audio_path)
    transcript = sanitize_transcript(transcript)
    filter_meta = dict(getattr(whisper_service, "last_filter_meta", {}) or {})
    leaked_phrase = detect_prompt_leak(transcript)
    if leaked_phrase:
        logger.warning("Whisper 转录过滤后仍检测到提示词残留，已清空。phrase=%s", leaked_phrase)
        transcript = ""
        filter_meta = {
            "invalid_reason": "prompt_leak_detected",
            "leaked_phrase": leaked_phrase,
        }

    cleaned = clean_transcript(transcript)
    normalized_transcript = cleaned.get("normalized_text") or transcript
    normalization_json = {
        "replacements": cleaned.get("replacements", []),
        "normalizers": cleaned.get("normalizers", []),
        "punctuation": cleaned.get("punctuation", {}),
    }
    if filter_meta.get("invalid_reason"):
        normalization_json.update(filter_meta)

    record = VideoTranscript(
        video_id=video.video_id,
        full_text=transcript,
        normalized_text=normalized_transcript,
        segments_json=None,
        normalization_json=normalization_json,
        language="zh",
        model_name=f"whisper-{settings.WHISPER_MODEL}",
        audio_path=audio_path,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def build_multimodal_prompt(video, scenes, frame_records, ocr_records, transcript):
    scene_timeline = [
        {
            "scene_index": scene.scene_index,
            "start_time": scene.start_time,
            "end_time": scene.end_time,
            "duration": scene.duration,
        }
        for scene in scenes
    ]
    ocr_texts = [record.ocr_text for record in ocr_records if record.ocr_text]
    frame_notes = [
        {
            "frame_index": frame.frame_index,
            "scene_id": frame.scene_id,
            "frame_time": frame.frame_time,
        }
        for frame in frame_records
    ]

    return (
        "你是短视频多模态分析师。综合图片、镜头时间轴、OCR、口播转录，只输出一个严格 JSON 对象。\n"
        "规则：简体中文；禁止 Markdown；禁止解释；JSON 语法只用英文双引号；字符串内容不要使用英文双引号，"
        "需要引用时用中文书名号或单引号；每个字符串尽量不超过80个汉字；数组最多6项；不要复述完整口播。\n"
        "证据不足时可写空数组，但 product_name、product_category、combined_selling_points、tone_style、hook_quality 必须尽力判断。\n\n"
        f"视频文件：{video.file_name}\n"
        f"时长：{video.duration}秒\n"
        f"分辨率：{video.resolution}\n\n"
        f"镜头时间轴 JSON：\n{json.dumps(scene_timeline, ensure_ascii=False)}\n\n"
        f"关键帧说明 JSON：\n{json.dumps(frame_notes, ensure_ascii=False)}\n\n"
        f"OCR 文本：\n{chr(10).join(ocr_texts) if ocr_texts else '未识别到OCR文字或OCR不可用'}\n\n"
        f"清洗后的 Whisper 口播转录：\n{transcript or '无口播转录'}\n\n"
        f"请按此 schema 返回，schema_version 固定为 {QWEN_VL_SCHEMA_VERSION}：\n"
        "{\n"
        f'  "schema_version": "{QWEN_VL_SCHEMA_VERSION}",\n'
        '  "scene_summary": "整体内容概述",\n'
        '  "product_name": "产品名称",\n'
        '  "product_category": "产品类目",\n'
        '  "target_audience": "目标人群",\n'
        '  "visual_selling_points": ["画面卖点"],\n'
        '  "spoken_selling_points": ["口播卖点"],\n'
        '  "ocr_selling_points": ["OCR卖点"],\n'
        '  "combined_selling_points": ["核心卖点"],\n'
        '  "pain_points": ["用户痛点"],\n'
        '  "script_structure": [{"stage": "开头钩子", "summary": "内容作用", "evidence_tags": ["画面", "口播"]}],\n'
        '  "tone_style": "表达风格",\n'
        '  "hook_quality": 8,\n'
        '  "replication_strategy": {\n'
        '    "can_replicate": true,\n'
        '    "keep": ["保留元素"],\n'
        '    "change": ["替换元素"],\n'
        '    "new_script_angle": "复刻角度"\n'
        "  },\n"
        '  "frame_observations": ["关键帧观察"]\n'
        "}"
    )


def analyze_with_qwen_vl(video, scenes, frame_records, ocr_records, transcript, output_dir):
    logger = logging.getLogger("analyze_pipeline")
    selected_frames = select_representative_items(frame_records, MAX_FRAMES_FOR_VLM)
    if not selected_frames:
        raise RuntimeError("没有可用于 qwen-vl 分析的关键帧")

    frame_paths = prepare_vlm_images(selected_frames, output_dir)
    prompt = build_multimodal_prompt(video, scenes, selected_frames, ocr_records, transcript)
    logger.info(
        "开始 qwen-vl 多模态理解，frames=%s/%s long_side<=%s num_predict=%s",
        len(frame_paths),
        len(frame_records),
        VLM_IMAGE_LONG_SIDE,
        VLM_NUM_PREDICT,
    )
    raw_response = get_ollama_service(settings.MODEL_VISION).analyze_images(
        frame_paths,
        prompt=prompt,
        model=settings.MODEL_VISION,
        num_predict=VLM_NUM_PREDICT,
        json_mode=True,
    )
    analysis, analysis_error = parse_and_validate_qwen_vl_response(raw_response)
    return analysis, raw_response, frame_paths, analysis_error


def upsert_multimodal_analysis(db, video, analysis, raw_response, frame_paths, analysis_error=None):
    analysis = analysis or {}
    raw_response_json = {
        "schema_version": QWEN_VL_SCHEMA_VERSION,
        "parsed": analysis,
        "raw_text": raw_response,
    }
    if analysis_error:
        raw_response_json["parse_error"] = analysis_error.get("code")
        raw_response_json["error"] = analysis_error
        if not analysis:
            raw_response_json["parsed"] = {
                "parse_error": analysis_error.get("code"),
                "raw_text": raw_response,
            }

    record = VideoMultimodalAnalysis(
        video_id=video.video_id,
        model_name=settings.MODEL_VISION,
        scene_summary=analysis.get("scene_summary"),
        product_name=analysis.get("product_name"),
        product_category=analysis.get("product_category"),
        target_audience=analysis.get("target_audience"),
        visual_selling_points=normalize_list(analysis.get("visual_selling_points")),
        spoken_selling_points=normalize_list(analysis.get("spoken_selling_points")),
        ocr_selling_points=normalize_list(analysis.get("ocr_selling_points")),
        combined_selling_points=normalize_list(analysis.get("combined_selling_points")),
        pain_points=normalize_list(analysis.get("pain_points")),
        script_structure_json=analysis.get("script_structure"),
        tone_style=analysis.get("tone_style"),
        hook_quality=safe_int(analysis.get("hook_quality")),
        replication_strategy_json=analysis.get("replication_strategy"),
        frame_paths=frame_paths,
        raw_response_json=raw_response_json,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def upsert_summary_content(db, video, analysis, transcript):
    combined_selling_points = normalize_list(analysis.get("combined_selling_points"))
    key_phrases = normalize_list(analysis.get("product_name"))
    key_phrases += normalize_list(analysis.get("product_category"))
    key_phrases += combined_selling_points[:5]

    existing = (
        db.query(VideoContent)
        .filter(VideoContent.video_id == video.video_id)
        .order_by(VideoContent.content_id.asc())
        .all()
    )
    content = existing[0] if existing else VideoContent(video_id=video.video_id)
    content.full_transcript = transcript[:5000] if transcript else ""
    content.script_structure = {
        "source": "qwen_vl_multimodal",
        "script_structure": analysis.get("script_structure"),
        "scene_summary": analysis.get("scene_summary"),
        "product_name": analysis.get("product_name"),
        "product_category": analysis.get("product_category"),
        "target_audience": analysis.get("target_audience"),
        "visual_selling_points": analysis.get("visual_selling_points"),
        "spoken_selling_points": analysis.get("spoken_selling_points"),
        "ocr_selling_points": analysis.get("ocr_selling_points"),
        "replication_strategy": analysis.get("replication_strategy"),
        "frame_observations": analysis.get("frame_observations"),
    }
    content.key_phrases = list(dict.fromkeys(key_phrases))[:8]
    content.pain_points = "；".join(normalize_list(analysis.get("pain_points")))[:1000]
    content.selling_points = "；".join(combined_selling_points)[:1000]
    content.tone_style = str(analysis.get("tone_style") or "unknown")[:100]
    content.hook_quality = safe_int(analysis.get("hook_quality"))

    if not existing:
        db.add(content)
    for duplicate in existing[1:]:
        db.delete(duplicate)

    video.is_analyzed = True
    video.analyzed_at = datetime.utcnow()
    db.commit()
    db.refresh(content)
    return content


def run_analysis(video, db, mode="combined"):
    logger = logging.getLogger("analyze_pipeline")
    started_at = time.time()
    output_dir = os.path.join(settings.ANALYZED_VIDEO_DIR, str(video.video_id))
    os.makedirs(output_dir, exist_ok=True)

    logger.info("清理旧解析数据 video_id=%s", video.video_id)
    clear_previous_analysis(db, video.video_id)
    logger.info("旧解析数据清理完成 video_id=%s", video.video_id)

    logger.info("开始场景切分 video_id=%s", video.video_id)
    scenes = SceneDetectService().detect_scenes(video.file_path)
    scene_records, frame_records = store_scenes_and_frames(db, video, scenes, output_dir)
    logger.info("场景切分完成 scenes=%s frames=%s", len(scene_records), len(frame_records))

    ocr_records = run_ocr(db, video.video_id, frame_records)
    transcript_record = run_whisper(db, video, output_dir)

    analysis, raw_response, frame_paths, analysis_error = analyze_with_qwen_vl(
        video,
        scene_records,
        frame_records,
        ocr_records,
        transcript_record.normalized_text or transcript_record.full_text or "",
        output_dir,
    )
    multimodal_record = upsert_multimodal_analysis(db, video, analysis, raw_response, frame_paths, analysis_error)
    if analysis_error:
        video.is_analyzed = False
        video.analyzed_at = None
        db.commit()
        error_code = analysis_error.get("code", "qwen_vl_analysis_invalid")
        error_detail = analysis_error.get("errors") or analysis_error.get("message") or "未知错误"
        raise RuntimeError(f"{error_code}: {error_detail}; raw_response saved analysis_id={multimodal_record.analysis_id}")

    content = upsert_summary_content(db, video, analysis, transcript_record.normalized_text or transcript_record.full_text or "")

    return {
        "ok": True,
        "elapsed_seconds": round(time.time() - started_at, 2),
        "scene_count": len(scene_records),
        "frame_count": len(frame_records),
        "ocr_count": len(ocr_records),
        "transcript_id": transcript_record.transcript_id,
        "analysis_id": multimodal_record.analysis_id,
        "content_id": content.content_id,
    }


def analyze_single_video(video_id, db, force=False, mode="combined"):
    logger = logging.getLogger("analyze_pipeline")
    video = db.query(Video).filter(Video.video_id == video_id).first()
    if not video:
        return {"status": "error", "video_id": video_id, "message": "视频不存在"}

    if video.is_analyzed and not force:
        return {"status": "skipped", "video_id": video_id, "reason": "已分析，使用 --force 可重跑"}

    if not os.path.exists(video.file_path):
        return {"status": "error", "video_id": video_id, "message": f"文件不存在: {video.file_path}"}

    logger.info("开始增强解析 video_id=%s file=%s", video.video_id, video.file_name)
    try:
        result = run_analysis(video, db, mode=mode)
        return {
            "status": "success",
            "video_id": video.video_id,
            "mode": mode,
            **result,
        }
    except Exception as exc:
        db.rollback()
        logger.error("增强解析失败 video_id=%s: %s", video.video_id, exc)
        return {"status": "error", "video_id": video.video_id, "message": str(exc)}


def analyze_all_pending(db, force=False, mode="combined"):
    query = db.query(Video)
    if not force:
        query = query.filter(Video.is_analyzed == False)
        query = query.filter(Video.upload_time >= datetime.utcnow() - timedelta(days=7))
    videos = query.order_by(Video.video_id.asc()).all()
    return [analyze_single_video(video.video_id, db, force=force, mode=mode) for video in videos]


def main():
    setup_logging()
    parser = argparse.ArgumentParser(description="增强视频内容分析流水线")
    parser.add_argument("--video-id", type=int, help="分析指定视频ID")
    parser.add_argument("--force", action="store_true", help="强制重分析")
    parser.add_argument("--mode", choices=["combined"], default="combined", help="增强版固定为 combined")
    args = parser.parse_args()

    logging.info("启动 schema 兼容检查")
    ensure_schema_updates()
    logging.info("schema 兼容检查完成")

    db = SessionLocal()
    try:
        if args.video_id:
            result = analyze_single_video(args.video_id, db, force=args.force, mode=args.mode)
        else:
            result = analyze_all_pending(db, force=args.force, mode=args.mode)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
