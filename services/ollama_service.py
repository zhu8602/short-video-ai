#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ollama API 服务封装 - 文本分析、视觉识别、Embedding"""
import json
import base64
import re
import requests
from config.settings import settings

OLLAMA_BASE = settings.OLLAMA_HOST


class OllamaService:
    """Ollama 本地 AI 推理服务"""

    def __init__(self, model_name=None):
        self.model_name = model_name or settings.MODEL_VISION

    def generate_text(self, prompt, model=None):
        """文本生成（非流式，适合结构化输出）"""
        target_model = model or self.model_name
        resp = requests.post(
            f"{OLLAMA_BASE}/api/generate",
            json={
                "model": target_model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.1,
                    "num_predict": 4096,
                },
            },
            timeout=300,
        )
        resp.raise_for_status()
        return resp.json().get("response", "")

    def chat_completion(self, messages, model=None):
        """Chat API（多轮对话模式）"""
        target_model = model or self.model_name
        resp = requests.post(
            f"{OLLAMA_BASE}/api/chat",
            json={
                "model": target_model,
                "messages": messages,
                "stream": False,
            },
            timeout=300,
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"]

    def analyze_image(self, image_path, prompt=None):
        """对图片进行视觉分析"""
        target_model = self.model_name or settings.MODEL_VISION
        with open(image_path, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode()

        resp = requests.post(
            f"{OLLAMA_BASE}/api/generate",
            json={
                "model": target_model,
                "prompt": prompt or "请描述这张图片的内容和画面结构。",
                "images": [img_b64],
                "stream": False,
            },
            timeout=300,
        )
        resp.raise_for_status()
        return resp.json().get("response", "")

    def analyze_images(self, image_paths, prompt=None, model=None, num_predict=2048, json_mode=False):
        """对多张图片进行视觉分析"""
        target_model = model or self.model_name or settings.MODEL_VISION
        images = []
        for image_path in image_paths:
            with open(image_path, "rb") as f:
                images.append(base64.b64encode(f.read()).decode())

        payload = {
            "model": target_model,
            "prompt": prompt or "请综合分析这些图片的内容和画面结构。",
            "images": images,
            "stream": False,
            "options": {
                "temperature": 0.0,
                "num_predict": num_predict,
            },
        }
        if json_mode:
            payload["format"] = "json"

        resp = requests.post(
            f"{OLLAMA_BASE}/api/generate",
            json=payload,
            timeout=900,
        )
        resp.raise_for_status()
        return resp.json().get("response", "")

    def embed_text(self, text):
        """获取文本的嵌入向量"""
        target_model = settings.MODEL_EMBEDDING
        resp = requests.post(
            f"{OLLAMA_BASE}/api/embed",
            json={"model": target_model, "input": text},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        # Ollama /api/embed 返回 embeddings: [[...]] 二维数组
        embeddings = data.get("embeddings", [])
        if embeddings and len(embeddings) > 0:
            return embeddings[0]
        return data.get("embedding", [])

    def embed_batch(self, texts):
        """批量文本嵌入"""
        results = []
        for text in texts:
            try:
                results.append(self.embed_text(text))
            except Exception as e:
                print(f"Embedding 失败: {e}")
                results.append([])
        return results

    def analyze_video_content(self, transcript):
        """对转写的视频文案进行结构化分析"""
        prompt = self._build_analysis_prompt(transcript)
        try:
            response = self.generate_text(prompt)
            return json.loads(response)
        except (json.JSONDecodeError, ValueError):
            match = re.search(r'\{.*\}', response, re.DOTALL)
            if match:
                return json.loads(match.group())
            raise ValueError(f"LLM返回非JSON格式: {response[:200]}")

    def _build_analysis_prompt(self, transcript):
        """构建视频分析prompt模板"""
        return (
            "你是一位专业的短视频爆款分析师。请分析以下短视频文案，并输出结构化 JSON。\n\n"
            f"**待分析的文案：**\n{transcript}\n\n"
            "**请严格按以下格式返回 JSON：**\n"
            "{\n"
            '   "script_structure": "开头吸引->痛点展示->产品引入->效果证明->行动号召",\n'
            '   "key_phrases": ["关键词1", "关键词2"],\n'
            '   "pain_points": "识别到的用户痛点",\n'
            '   "selling_points": "识别到的产品卖点",\n'
            '   "tone_style": "风格类型",\n'
            '   "hook_quality": 8\n'
            "}\n\n"
            "注意事项：script_structure用箭头标注时间线，key_phrases提取3-5个关键词，"
            "hook_quality是前3秒吸引力评分(1-10)。只返回JSON。"
        )


# ====== 便捷函数 ======
_analyzer = None


def analyze_text(prompt, model=None):
    global _analyzer
    if _analyzer is None:
        _analyzer = OllamaService(model_name=model or settings.MODEL_SCRIPT_GEN)
    return _analyzer.generate_text(prompt, model=model)


def check_ollama_available():
    """检查Ollama是否可用"""
    try:
        resp = requests.get(f"{OLLAMA_BASE}/api/tags", timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


def get_available_models():
    """获取已安装的模型列表"""
    try:
        resp = requests.get(f"{OLLAMA_BASE}/api/tags", timeout=5)
        models_list = resp.json().get("models", [])
        return [m["name"] for m in models_list]
    except Exception:
        return []
