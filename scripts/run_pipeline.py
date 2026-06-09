#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键执行：扫描素材目录、导入新视频、分析未处理视频、输出摘要。"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from models.db import SessionLocal, Video, VideoContent, VideoMultimodalAnalysis, ensure_schema_updates
from scripts.analyze_videos import analyze_single_video, setup_logging
from scripts.import_video import import_video


VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".m4v"}


def find_video_files(input_dir):
    root = Path(os.path.expanduser(input_dir))
    if not root.exists():
        raise FileNotFoundError(f"素材目录不存在: {root}")

    return sorted(
        str(path)
        for path in root.iterdir()
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
    )


def import_missing_videos(db, video_files):
    existing_paths = {row.file_path for row in db.query(Video).all()}
    imported = []
    skipped = []

    for file_path in video_files:
        normalized = os.path.abspath(os.path.expanduser(file_path))
        if normalized in existing_paths:
            skipped.append(normalized)
            continue

        video_id = import_video(normalized)
        if video_id is not None:
            imported.append({"video_id": video_id, "file_path": normalized})
            existing_paths.add(normalized)

    return imported, skipped


def collect_summary(db):
    videos_total = db.query(Video).count()
    analyzed_total = db.query(Video).filter(Video.is_analyzed == True).count()
    contents_total = db.query(VideoContent).count()
    multimodal_total = db.query(VideoMultimodalAnalysis).count()
    latest = (
        db.query(VideoContent)
        .order_by(VideoContent.content_id.desc())
        .limit(5)
        .all()
    )
    return {
        "videos_total": videos_total,
        "analyzed_total": analyzed_total,
        "contents_total": contents_total,
        "multimodal_total": multimodal_total,
        "latest_contents": [
            {
                "content_id": item.content_id,
                "video_id": item.video_id,
                "transcript": (item.full_transcript or "")[:120],
                "selling_points": item.selling_points,
                "tone_style": item.tone_style,
                "hook_quality": item.hook_quality,
            }
            for item in latest
        ],
    }


def run_pipeline(input_dir, force=False, mode="combined"):
    setup_logging()
    import logging

    logging.info("启动 schema 兼容检查")
    ensure_schema_updates()
    logging.info("schema 兼容检查完成")

    db = SessionLocal()
    try:
        video_files = find_video_files(input_dir)
        imported, skipped = import_missing_videos(db, video_files)
        db.expire_all()

        query = db.query(Video)
        if not force:
            query = query.filter(Video.is_analyzed == False)
        targets = query.order_by(Video.video_id.asc()).all()

        results = [
            analyze_single_video(video.video_id, db, force=force, mode=mode)
            for video in targets
        ]

        return {
            "input_dir": os.path.abspath(os.path.expanduser(input_dir)),
            "found_files": len(video_files),
            "imported": imported,
            "skipped_existing_files": len(skipped),
            "analysis_results": results,
            "summary": collect_summary(db),
        }
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="短视频分析一键执行入口")
    parser.add_argument("--input-dir", default=settings.NAS_MOUNT_PATH, help="素材目录")
    parser.add_argument("--force", action="store_true", help="强制重分析已分析视频")
    parser.add_argument("--mode", choices=["combined"], default="combined")
    args = parser.parse_args()

    result = run_pipeline(args.input_dir, force=args.force, mode=args.mode)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
