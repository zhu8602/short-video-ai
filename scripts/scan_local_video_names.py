#!/usr/bin/env python3
"""Scan local video names into videos without running content analysis."""
import argparse
import csv
import datetime
import sys
from pathlib import Path, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from models.db import SessionLocal, Video
from services.qianchuan_utils import extract_video_key_hint, find_video_files, normalize_video_name

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".flv", ".webm"}


def scan_local_video_names(input_dir: str, recursive: bool = True, dry_run: bool = False) -> dict:
    files = find_video_files(input_dir, recursive=recursive)
    now = datetime.datetime.utcnow()
    source_dir = str(Path(input_dir).expanduser().resolve())
    inserted = 0
    updated = 0

    db = SessionLocal()
    try:
        for path in files:
            file_path = str(path.resolve())
            file_name = path.name
            normalized_name = normalize_video_name(file_name)
            key_hint = extract_video_key_hint(file_name)
            video = db.query(Video).filter(Video.file_path == file_path).first()
            if video:
                updated += 1
                if not dry_run:
                    video.file_name = file_name
                    video.normalized_name = normalized_name
                    video.external_video_key_hint = key_hint
                    video.source_dir = source_dir
                    video.last_seen_at = now
            else:
                inserted += 1
                if not dry_run:
                    db.add(
                        Video(
                            file_path=file_path,
                            file_name=file_name,
                            normalized_name=normalized_name,
                            external_video_key_hint=key_hint,
                            source_dir=source_dir,
                            last_seen_at=now,
                            is_analyzed=False,
                        )
                    )
        if not dry_run:
            db.commit()
        return {
            "input_dir": source_dir,
            "scan_started_at": now.isoformat(),
            "found": len(files),
            "inserted": inserted,
            "updated": updated,
            "dry_run": dry_run,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def iter_video_rows_from_csv(csv_path: str):
    """Read WizTree-style CSV rows and yield full path + final video file name."""
    source = Path(csv_path).expanduser().resolve()
    with source.open("r", encoding="utf-8-sig", newline="", errors="replace") as file:
        reader = csv.reader(file)
        name_index = None
        for row in reader:
            if not row:
                continue
            if name_index is None:
                if "文件名称" in row:
                    name_index = row.index("文件名称")
                continue
            if name_index >= len(row):
                continue
            full_path = (row[name_index] or "").strip()
            if not full_path:
                continue
            file_name = PureWindowsPath(full_path).name
            if Path(file_name).suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            yield full_path, file_name


def scan_local_video_csv(csv_path: str, dry_run: bool = False) -> dict:
    rows = list(iter_video_rows_from_csv(csv_path))
    now = datetime.datetime.utcnow()
    source_csv = str(Path(csv_path).expanduser().resolve())
    inserted = 0
    updated = 0

    db = SessionLocal()
    try:
        for file_path, file_name in rows:
            normalized_name = normalize_video_name(file_name)
            key_hint = extract_video_key_hint(file_name)
            video = db.query(Video).filter(Video.file_path == file_path).first()
            if video:
                updated += 1
                if not dry_run:
                    video.file_name = file_name
                    video.normalized_name = normalized_name
                    video.external_video_key_hint = key_hint
                    video.source_dir = source_csv
                    video.last_seen_at = now
            else:
                inserted += 1
                if not dry_run:
                    db.add(
                        Video(
                            file_path=file_path,
                            file_name=file_name,
                            normalized_name=normalized_name,
                            external_video_key_hint=key_hint,
                            source_dir=source_csv,
                            last_seen_at=now,
                            is_analyzed=False,
                        )
                    )
        if not dry_run:
            db.commit()
        return {
            "input_dir": source_csv,
            "source_type": "csv",
            "scan_started_at": now.isoformat(),
            "found": len(rows),
            "inserted": inserted,
            "updated": updated,
            "dry_run": dry_run,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Scan local video file names into videos table")
    parser.add_argument("--input-dir", default=settings.NAS_MOUNT_PATH, help="Video directory to scan")
    parser.add_argument("--csv", dest="csv_path", help="WizTree-style CSV containing a 文件名称 column")
    parser.add_argument("--no-recursive", action="store_true", help="Only scan files directly under input-dir")
    parser.add_argument("--dry-run", action="store_true", help="Print counts without writing database")
    args = parser.parse_args()

    if args.csv_path:
        result = scan_local_video_csv(args.csv_path, dry_run=args.dry_run)
    else:
        result = scan_local_video_names(
            input_dir=args.input_dir,
            recursive=not args.no_recursive,
            dry_run=args.dry_run,
        )
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
