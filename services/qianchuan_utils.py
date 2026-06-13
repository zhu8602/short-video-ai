"""Utilities for Qianchuan video-name matching and metric parsing."""
import datetime
import hashlib
import json
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".flv", ".webm"}


def normalize_video_name(name: str | None) -> str:
    """Normalize local/Qianchuan video names for conservative exact matching."""
    if not name:
        return ""
    stem = Path(name).stem
    stem = stem.lower()
    stem = re.sub(r"[\s\-_【】\[\]（）(){}#.,，。:：;；!！?？]+", "", stem)
    return stem


def extract_video_key_hint(name: str | None) -> str | None:
    """Extract a likely platform video/material id from a file name."""
    if not name:
        return None
    stem = Path(name).stem
    digit_match = re.search(r"(?<!\d)(\d{5,})(?!\d)", stem)
    if digit_match:
        return digit_match.group(1)
    alpha_match = re.search(r"(?<![A-Za-z0-9])([A-Za-z0-9]{8,})(?![A-Za-z0-9])", stem)
    return alpha_match.group(1) if alpha_match else None


def is_video_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def find_video_files(input_dir: str, recursive: bool = True) -> list[Path]:
    base = Path(os.path.expanduser(input_dir)).resolve()
    if not base.exists():
        raise FileNotFoundError(f"input dir not found: {base}")
    iterator = base.rglob("*") if recursive else base.glob("*")
    return sorted(path for path in iterator if path.is_file() and is_video_file(path))


def first_value(data: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return None


def stringify(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value)


def to_decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, str):
            value = value.strip().replace(",", "").replace("%", "")
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def to_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, str):
            value = value.strip().replace(",", "")
        return int(float(value))
    except (TypeError, ValueError):
        return None


def to_date(value: Any) -> datetime.date | None:
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if value in (None, ""):
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def to_jsonable(value: Any) -> Any:
    """Convert DB/native values into JSON-compatible primitives."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    return value


def csv_cell(value: Any) -> Any:
    """Keep CSV cells parseable by serializing nested JSON fields as JSON strings."""
    value = to_jsonable(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if value is None:
        return ""
    return value


def csv_safe_row(row: dict[str, Any]) -> dict[str, Any]:
    return {key: csv_cell(value) for key, value in row.items()}


def unwrap_items(payload: Any) -> list[dict[str, Any]]:
    """Return a list of dict rows from common API/fixture response shapes."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []

    data = payload.get("data", payload)
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if not isinstance(data, dict):
        return []

    for key in ("list", "items", "rows", "records", "materials", "metrics", "accounts"):
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return [data] if data else []


def qianchuan_video_key_from_row(row: dict[str, Any]) -> str | None:
    value = first_value(
        row,
        [
            "qianchuan_video_key",
            "material_id",
            "aweme_item_id",
            "item_id",
            "video_id",
            "creative_material_id",
            "creative_id",
            "id",
        ],
    )
    return stringify(value)


def qianchuan_video_key_from_name(advertiser_id: str | None, material_name: str | None) -> str | None:
    """Build a stable fallback key when the report API only returns a video name."""
    normalized_name = normalize_video_name(material_name)
    if not advertiser_id or not normalized_name:
        return None
    digest = hashlib.sha1(f"{advertiser_id}:{normalized_name}".encode("utf-8")).hexdigest()[:16]
    return f"name:{advertiser_id}:{digest}"
