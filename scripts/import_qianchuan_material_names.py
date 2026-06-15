#!/usr/bin/env python3
"""Import Qianchuan material_id -> material_name mappings from CSV/Excel."""
import argparse
import csv
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.db import QianchuanMaterial, SessionLocal
from services.qianchuan_utils import normalize_video_name


HEADER_ALIASES = {
    "advertiser_id": {"advertiser_id", "广告主id", "账户id", "账户ID", "广告主ID", "adv_id"},
    "material_id": {"material_id", "素材id", "素材ID", "视频id", "视频ID", "video_id"},
    "material_name": {
        "material_name",
        "视频名称",
        "素材名称",
        "文件名",
        "视频名",
        "素材名",
        "name",
        "title",
    },
}


def normalize_header(value: str | None) -> str:
    return (value or "").strip().replace(" ", "").replace("_", "").lower()


def canonical_header_map(headers: list[str]) -> dict[str, str]:
    normalized_headers = {normalize_header(header): header for header in headers}
    result = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            matched = normalized_headers.get(normalize_header(alias))
            if matched:
                result[canonical] = matched
                break
    return result


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return [dict(row) for row in reader]


def read_excel(path: Path) -> list[dict]:
    import pandas as pd

    frame = pd.read_excel(path, dtype=str)
    frame = frame.where(frame.notna(), "")
    return frame.to_dict(orient="records")


def read_rows(path: str) -> list[dict]:
    source = Path(path).expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(f"input file not found: {source}")
    if source.suffix.lower() in {".xlsx", ".xls"}:
        return read_excel(source)
    return read_csv(source)


def upsert_material_name(db, advertiser_id: str, material_id: str, material_name: str, raw_row: dict, dry_run: bool):
    now = datetime.datetime.utcnow()
    material = (
        db.query(QianchuanMaterial)
        .filter_by(advertiser_id=advertiser_id, material_id=material_id)
        .first()
    )
    created = False
    if not material:
        material = (
            db.query(QianchuanMaterial)
            .filter_by(advertiser_id=advertiser_id, qianchuan_video_key=material_id)
            .first()
        )
    if not material:
        material = QianchuanMaterial(
            advertiser_id=advertiser_id,
            qianchuan_video_key=material_id,
            material_id=material_id,
            created_at=now,
        )
        created = True
        if not dry_run:
            db.add(material)

    if not dry_run:
        material.material_id = material_id
        material.material_name = material_name
        material.normalized_material_name = normalize_video_name(material_name)
        material.raw_json = {"source": "manual_material_name_import", "row": raw_row}
        material.updated_at = now
    return "created" if created else "updated"


def import_material_names(path: str, advertiser_id: str | None = None, dry_run: bool = False) -> dict:
    rows = read_rows(path)
    if not rows:
        return {"rows": 0, "created": 0, "updated": 0, "skipped": 0, "dry_run": dry_run}

    header_map = canonical_header_map(list(rows[0].keys()))
    missing = [key for key in ("material_id", "material_name") if key not in header_map]
    if "advertiser_id" not in header_map and not advertiser_id:
        missing.append("advertiser_id")
    if missing:
        raise SystemExit(f"missing required columns: {', '.join(sorted(set(missing)))}")

    summary = {"rows": len(rows), "created": 0, "updated": 0, "skipped": 0, "dry_run": dry_run}
    db = SessionLocal()
    try:
        for row in rows:
            adv_id = (row.get(header_map.get("advertiser_id", "")) or advertiser_id or "").strip()
            material_id = (row.get(header_map["material_id"]) or "").strip()
            material_name = (row.get(header_map["material_name"]) or "").strip()
            if not adv_id or not material_id or not material_name:
                summary["skipped"] += 1
                continue
            action = upsert_material_name(db, adv_id, material_id, material_name, row, dry_run=dry_run)
            summary[action] += 1
        if not dry_run:
            db.commit()
        return summary
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Import Qianchuan material names from CSV/Excel")
    parser.add_argument("--input", required=True, help="CSV/XLSX file exported from Qianchuan backend")
    parser.add_argument("--advertiser-id", help="Fallback advertiser id when the file has no account column")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    result = import_material_names(args.input, advertiser_id=args.advertiser_id, dry_run=args.dry_run)
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
