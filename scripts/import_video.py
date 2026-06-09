#!/usr/bin/env python3
"""视频导入脚本 - 将本地视频文件录入数据库并触发分析"""
import sys, argparse, os, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from services.ffmpeg_service import FFmpegService
from models.db import SessionLocal, Video

def import_video(file_path):
    """导入单个视频文件"""
    path = os.path.expanduser(file_path)
    
    if not os.path.exists(path):
        print(f"❌ 文件不存在: {path}")
        return None
    
    # 扩展所有视频格式
    ext_map = {".mp4": True, ".mov": True, ".avi": True, ".mkv": True}
    ext = Path(path).suffix.lower()
    if ext not in ext_map:
        print(f"⚠️ 不支持的格式: {ext}")
    
    try:
        ffmpeg = FFmpegService()
        info = ffmpeg.get_video_info(path)
        print(f"✅ 视频信息获取成功:")
        print(f"   文件名: {info['filename']}")
        print(f"   时长: {info['duration']}秒")
        print(f"   分辨率: {info['resolution']}")
        
        # 入库
        db = SessionLocal()
        video = Video(
            file_path=path,
            file_name=os.path.basename(path),
            duration=info['duration'],
            resolution=info['resolution'],
            is_analyzed=False
        )
        db.add(video)
        db.commit()
        
        vid_id = video.video_id
        print(f"✅ 入库成功! video_id={vid_id}")
        db.close()
        
        return vid_id
        
    except Exception as e:
        print(f"❌ 导入失败: {e}")
        import traceback
        traceback.print_exc()
        return None

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="视频导入")
    parser.add_argument("--path", help="视频文件路径")
    args = parser.parse_args()
    
    if args.path:
        vid_id = import_video(args.path)
        if vid_id is not None:
            print(f"\n💡 下一步: .venv/bin/python3 scripts/analyze_videos.py --video-id {vid_id}")
