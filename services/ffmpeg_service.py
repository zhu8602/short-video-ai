#!/usr/bin/env python3
"""FFmpeg service for video metadata extraction and audio."""
import subprocess
import json
import os
from pathlib import Path

from config.settings import settings


class FFmpegService:
    """Tool class for getting video metadata and extracting audio."""
    FFMPEG_BIN = settings.FFMPEG_BIN
    FFPROBE_BIN = settings.FFPROBE_BIN

    def get_video_info(self, video_path):
        """Get video info: duration, resolution, filename."""
        cmd = [self.FFPROBE_BIN, "-v", "quiet",
               "-print_format", "json", "-show_format",
               "-show_streams", video_path]
        try:
            result = subprocess.run(cmd, capture_output=True,
                                    text=True, timeout=30)
            data = json.loads(result.stdout)
            duration = float(data["format"]["duration"])
            resolution = None
            for s in data.get("streams", []):
                if s.get("codec_type") == "video":
                    w, h = s.get("width"), s.get("height")
                    if w and h:
                        resolution = f"{w}x{h}"
                    break
            return {"duration": int(duration),
                    "resolution": resolution,
                    "filename": os.path.basename(video_path)}
        except Exception as e:
            raise RuntimeError(f"FFmpeg failed: {video_path} -> {e}")

    def extract_audio(self, video_path, output_dir):
        """Extract audio as 16kHz mono WAV."""
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        audio_path = os.path.join(
            output_dir, f"{Path(video_path).stem}_audio.wav")
        cmd = [self.FFMPEG_BIN, "-y", "-i", video_path,
               "-vn", "-acodec", "pcm_s16le",
               "-ar", "16000", "-ac", "1", audio_path]
        try:
            subprocess.run(cmd, check=True, capture_output=True,
                           timeout=300)
            return audio_path
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"Audio extraction failed: {e.stderr.decode()}")
        except FileNotFoundError:
            raise RuntimeError("ffmpeg not found, check paths")


def get_video_info(video_path):
    return FFmpegService().get_video_info(video_path)


def extract_audio(video_path, output_dir=None):
    if output_dir is None:
        output_dir = os.path.dirname(video_path)
    return FFmpegService().extract_audio(video_path, output_dir)
