#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Whisper transcript normalization for downstream business analysis."""
import re
from typing import Any


DOMAIN_REPLACEMENTS = [
    ("耶蓉麵包", "椰蓉面包"),
    ("耶蓉面包", "椰蓉面包"),
    ("椰榕面包", "椰蓉面包"),
    ("椰容面包", "椰蓉面包"),
    ("耶蓉", "椰蓉"),
    ("也蓉", "椰蓉"),
    ("椰榕", "椰蓉"),
    ("椰容", "椰蓉"),
    ("耶香", "椰香"),
    ("耶蓉味", "椰蓉味"),
    ("麵包", "面包"),
    ("價格", "价格"),
    ("現作現發", "现做现发"),
    ("現做現發", "现做现发"),
    ("现作现发", "现做现发"),
    ("鬆軟", "松软"),
    ("綿密", "绵密"),
    ("綿花糖", "棉花糖"),
    ("乾乾淨淨", "干干净净"),
    ("乾淨", "干净"),
    ("新鮮", "新鲜"),
    ("保媽", "宝妈"),
    ("保妈", "宝妈"),
    ("寶媽", "宝妈"),
    ("宝媽", "宝妈"),
    ("反世之防酸", "反式脂肪酸"),
    ("反世脂肪酸", "反式脂肪酸"),
    ("反式之防酸", "反式脂肪酸"),
    ("反式之脂肪酸", "反式脂肪酸"),
    ("反氏脂肪酸", "反式脂肪酸"),
    ("反是脂肪酸", "反式脂肪酸"),
    ("脱情以酸", "脱氢乙酸"),
    ("脫情以酸", "脱氢乙酸"),
    ("脱青乙酸", "脱氢乙酸"),
    ("脱氢以酸", "脱氢乙酸"),
]


TRADITIONAL_CHAR_MAP = str.maketrans(
    {
        "麵": "面",
        "價": "价",
        "現": "现",
        "發": "发",
        "鬆": "松",
        "綿": "绵",
        "乾": "干",
        "淨": "净",
        "鮮": "鲜",
        "媽": "妈",
        "寶": "宝",
        "脫": "脱",
        "氫": "氢",
        "開": "开",
        "關": "关",
        "這": "这",
        "個": "个",
        "裡": "里",
        "裏": "里",
        "為": "为",
        "來": "来",
        "說": "说",
        "對": "对",
        "會": "会",
        "還": "还",
        "讓": "让",
        "點": "点",
        "選": "选",
        "購": "购",
        "買": "买",
        "賣": "卖",
        "質": "质",
        "軟": "软",
        "餡": "馅",
        "圓": "圆",
        "氣": "气",
        "產": "产",
        "廠": "厂",
        "長": "长",
        "時": "时",
        "鐘": "钟",
        "無": "无",
        "與": "与",
        "後": "后",
        "頭": "头",
        "種": "种",
        "體": "体",
        "簡": "简",
        "單": "单",
        "壓": "压",
        "熱": "热",
        "態": "态",
        "輕": "轻",
        "級": "级",
        "適": "适",
        "飽": "饱",
        "營": "营",
        "養": "养",
        "兒": "儿",
        "濃": "浓",
        "濕": "湿",
        "潤": "润",
    }
)


PUNCTUATION_REPLACEMENTS = {
    ",": "，",
    ".": "。",
    "!": "！",
    "?": "？",
    ";": "；",
    ":": "：",
}

CHINESE_PUNCTUATION = "，。！？；：、"
TERMINAL_PUNCTUATION = "。！？"
BREAK_BEFORE_WORDS = [
    "而且",
    "然后",
    "但是",
    "所以",
    "因为",
    "如果",
    "尤其是",
    "重点是",
    "关键是",
    "另外",
    "还有",
    "再加上",
    "你看",
    "大家看",
    "也没有",
    "姐妹们",
    "宝妈",
    "宝妈们",
    "家人们",
]
BREAK_AFTER_WORDS = [
    "大家好",
    "姐妹们",
    "宝妈们",
    "家人们",
    "朋友们",
    "注意了",
    "看这里",
    "先说结论",
    "现做现发",
    "干干净净",
    "松软绵密",
    "椰香浓郁",
    "不甜腻",
    "很划算",
    "很方便",
    "放心吃",
    "放心买",
    "闭眼入",
    "直接拍",
    "赶紧冲",
]


class TranscriptCleaner:
    """Clean Whisper text while preserving raw transcript separately."""

    def __init__(self):
        self.opencc = self._load_opencc()

    def clean(self, raw_text: str | None) -> dict[str, Any]:
        raw = (raw_text or "").strip()
        normalized = self._normalize_spacing(raw)
        replacements: list[dict[str, Any]] = []
        normalizers = ["spacing"]

        if self.opencc is not None and normalized:
            converted = self.opencc.convert(normalized)
            if converted != normalized:
                normalizers.append("opencc:t2s")
                normalized = converted
        elif normalized:
            converted = normalized.translate(TRADITIONAL_CHAR_MAP)
            if converted != normalized:
                normalizers.append("fallback_traditional_char_map")
                normalized = converted

        normalized, phrase_replacements = self._apply_domain_replacements(normalized)
        replacements.extend(phrase_replacements)
        normalized = self._normalize_punctuation(normalized)
        normalized = self._normalize_spacing(normalized)
        normalized, punctuation_meta = self._restore_missing_punctuation(normalized)

        if replacements:
            normalizers.append("domain_dictionary")
        if punctuation_meta.get("changed"):
            normalizers.append("heuristic_punctuation")

        return {
            "raw_text": raw,
            "normalized_text": normalized,
            "replacements": replacements,
            "normalizers": normalizers,
            "punctuation": punctuation_meta,
        }

    def _load_opencc(self):
        try:
            from opencc import OpenCC

            return OpenCC("t2s")
        except Exception:
            return None

    def _apply_domain_replacements(self, text_value: str) -> tuple[str, list[dict[str, Any]]]:
        text = text_value
        replacements = []

        for source, target in sorted(DOMAIN_REPLACEMENTS, key=lambda item: len(item[0]), reverse=True):
            count = text.count(source)
            if count <= 0:
                continue

            text = text.replace(source, target)
            replacements.append({"from": source, "to": target, "count": count})

        return text, replacements

    def _normalize_spacing(self, text_value: str) -> str:
        text = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text_value)
        text = re.sub(r"\s+", " ", text).strip()
        text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
        return text

    def _normalize_punctuation(self, text_value: str) -> str:
        text = text_value
        for source, target in PUNCTUATION_REPLACEMENTS.items():
            text = text.replace(source, target)

        text = re.sub(r"，{2,}", "，", text)
        text = re.sub(r"。{2,}", "。", text)
        text = re.sub(r"！{2,}", "！", text)
        text = re.sub(r"？{2,}", "？", text)
        text = re.sub(r"；{2,}", "；", text)
        return text.strip()

    def _restore_missing_punctuation(self, text_value: str) -> tuple[str, dict[str, Any]]:
        text = text_value.strip()
        if not text:
            return text, {"changed": False, "reason": "empty"}

        if self._has_sufficient_punctuation(text):
            punctuated = self._ensure_terminal_punctuation(text)
            return punctuated, {
                "changed": punctuated != text,
                "reason": "existing_punctuation",
                "strategy": "ensure_terminal",
            }

        punctuated = self._insert_phrase_boundaries(text)
        punctuated = self._split_long_clauses(punctuated)
        punctuated = self._cleanup_restored_punctuation(punctuated)
        punctuated = self._ensure_terminal_punctuation(punctuated)

        return punctuated, {
            "changed": punctuated != text,
            "reason": "missing_or_sparse_punctuation",
            "strategy": "phrase_boundaries_and_clause_length",
        }

    def _has_sufficient_punctuation(self, text_value: str) -> bool:
        chinese_chars = re.findall(r"[\u4e00-\u9fff]", text_value)
        if len(chinese_chars) < 12:
            return any(char in CHINESE_PUNCTUATION for char in text_value)

        punctuation_count = sum(1 for char in text_value if char in CHINESE_PUNCTUATION)
        return punctuation_count >= max(1, len(chinese_chars) // 45)

    def _insert_phrase_boundaries(self, text_value: str) -> str:
        text = text_value
        for word in BREAK_AFTER_WORDS:
            text = re.sub(f"({re.escape(word)})(?![，。！？；：、])", r"\1，", text)

        for word in BREAK_BEFORE_WORDS:
            text = re.sub(f"(?<![，。！？；：、])({re.escape(word)})", r"，\1", text)

        return text.strip("，")

    def _split_long_clauses(self, text_value: str) -> str:
        result = []
        clause_length = 0

        for char in text_value:
            result.append(char)
            if char in CHINESE_PUNCTUATION:
                clause_length = 0
                continue

            if re.match(r"[\u4e00-\u9fffA-Za-z0-9]", char):
                clause_length += 1

            if clause_length >= 28:
                result.append("，")
                clause_length = 0
            elif clause_length >= 18 and char in "了的呢啊呀哦吧吗嘛":
                result.append("，")
                clause_length = 0

        return "".join(result)

    def _cleanup_restored_punctuation(self, text_value: str) -> str:
        text = text_value
        text = re.sub(r"^[，。！？；：、]+", "", text)
        text = re.sub(r"[，、]{2,}", "，", text)
        text = re.sub(r"，([。！？；：])", r"\1", text)
        text = re.sub(r"([。！？；：])，", r"\1", text)
        text = re.sub(r"，$", "", text)
        return text.strip()

    def _ensure_terminal_punctuation(self, text_value: str) -> str:
        text = text_value.strip()
        if not text:
            return text
        if text[-1] in TERMINAL_PUNCTUATION:
            return text
        if text[-1] in "，；：、":
            return f"{text[:-1]}。"
        return f"{text}。"


def clean_transcript(raw_text: str | None) -> dict[str, Any]:
    return TranscriptCleaner().clean(raw_text)
