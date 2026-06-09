#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OCR service backed by PaddleOCR with explicit unavailable reporting."""


class PaddleOCRService:
    def __init__(self, lang="ch"):
        self.lang = lang
        self._engine = None
        self._unavailable_reason = None

    @property
    def engine(self):
        if self._engine is None and self._unavailable_reason is None:
            try:
                from paddleocr import PaddleOCR

                self._engine = PaddleOCR(use_angle_cls=True, lang=self.lang)
            except Exception as exc:
                self._unavailable_reason = str(exc)
        return self._engine

    def extract_text(self, image_path):
        if self.engine is None:
            return {
                "ok": False,
                "engine": "paddleocr",
                "text": "",
                "blocks": [],
                "error": self._unavailable_reason or "PaddleOCR unavailable",
            }

        try:
            try:
                raw_result = self.engine.ocr(image_path)
            except TypeError:
                raw_result = self.engine.predict(image_path)
            blocks = self._parse_result(raw_result)
            return {
                "ok": True,
                "engine": "paddleocr",
                "text": "\n".join(block["text"] for block in blocks if block.get("text")),
                "blocks": blocks,
            }
        except Exception as exc:
            return {
                "ok": False,
                "engine": "paddleocr",
                "text": "",
                "blocks": [],
                "error": str(exc),
            }

    def _parse_result(self, raw_result):
        blocks = []

        if isinstance(raw_result, list):
            for item in raw_result:
                if isinstance(item, dict):
                    texts = self._get_sequence(item, "rec_texts")
                    scores = self._get_sequence(item, "rec_scores")
                    boxes = self._get_sequence(item, "rec_boxes", "dt_polys")
                    for index, text in enumerate(texts):
                        blocks.append(
                            {
                                "text": str(text),
                                "score": self._to_float(scores[index] if index < len(scores) else None),
                                "box": self._to_jsonable(boxes[index] if index < len(boxes) else None),
                            }
                        )
                elif isinstance(item, list):
                    for line in item:
                        parsed = self._parse_legacy_line(line)
                        if parsed:
                            blocks.append(parsed)

        return blocks

    def _get_sequence(self, mapping, *keys):
        for key in keys:
            value = mapping.get(key)
            if value is None:
                continue
            if hasattr(value, "tolist"):
                return value.tolist()
            if isinstance(value, (list, tuple)):
                return value
            return [value]
        return []

    def _parse_legacy_line(self, line):
        try:
            box = line[0]
            text = line[1][0]
            score = line[1][1]
            return {
                "text": str(text),
                "score": self._to_float(score),
                "box": self._to_jsonable(box),
            }
        except Exception:
            return None

    def _to_float(self, value):
        try:
            return float(value)
        except Exception:
            return None

    def _to_jsonable(self, value):
        if value is None:
            return None
        if hasattr(value, "tolist"):
            return value.tolist()
        if isinstance(value, (list, tuple)):
            return [self._to_jsonable(item) for item in value]
        if isinstance(value, dict):
            return {key: self._to_jsonable(item) for key, item in value.items()}
        try:
            if isinstance(value, (str, int, float, bool)):
                return value
        except Exception:
            pass
        return str(value)
