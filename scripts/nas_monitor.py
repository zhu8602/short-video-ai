#!/usr/bin/env python3
"""NAS文件监控脚本 - 检测新视频并入库"""
import os, sys, time, logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from models.db import SessionLocal, Video
from config.settings import settings
from services.ffmpeg_service import FFmpegService

logger = logging.getLogger("nas_monitor")


class VideoImportHandler(FileSystemEventHandler):
    VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".m4v"}

    def __init__(self, db, ffmpeg_service):
        self.db = db
        self.ffmpeg = ffmpeg_service
        self.processed_files = set()

    def on_created(self, event):
        if event.is_directory:
            return
        ext = Path(event.src_path).suffix.lower()
        if ext not in self.VIDEO_EXTENSIONS:
            return
        time.sleep(2)
        if event.src_path in self.processed_files:
            return
        logger.info(f"Detected new video: {event.src_path}")
        self._process_video(event.src_path)

    def _process_video(self, video_path):
        try:
            info = self.ffmpeg.get_video_info(video_path)
            video = Video(
                file_path=video_path,
                file_name=os.path.basename(video_path),
                duration=info.get("duration"),
                resolution=info.get("resolution"),
                is_analyzed=False,
            )
            self.db.add(video)
            self.db.commit()
            logger.info(f"Inserted: {video.file_name}")
            self.processed_files.add(video_path)
        except Exception as e:
            self.db.rollback()
            logger.error(f"Failed: {video_path} -> {e}")


def main(watch_dir=None):
    os.makedirs(settings.LOG_DIR, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(f"{settings.LOG_DIR}/nas_monitor.log"),
        ],
    )
    watch_dir = watch_dir or settings.NAS_MOUNT_PATH
    Path(watch_dir).mkdir(parents=True, exist_ok=True)
    logger.info(f"Start watching: {watch_dir}")
    db = SessionLocal()
    handler = VideoImportHandler(db, FFmpegService())
    observer = Observer()
    observer.schedule(handler, watch_dir, recursive=False)
    observer.start()
    print(f"Monitor started: {watch_dir}")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Stopping...")
        observer.stop()
    observer.join()
    db.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="NAS video monitor")
    parser.add_argument("--watch-dir", help="Watch directory path")
    args = parser.parse_args()
    main(args.watch_dir)
