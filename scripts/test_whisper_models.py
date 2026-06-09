#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare Whisper transcription quality across model sizes."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from services.ffmpeg_service import FFmpegService
from services.whisper_service import WhisperService


def ensure_audio(input_path, output_dir):
    input_path = os.path.abspath(os.path.expanduser(input_path))
    suffix = Path(input_path).suffix.lower()
    if suffix in {".wav", ".mp3", ".m4a", ".aac", ".flac"}:
        return input_path

    os.makedirs(output_dir, exist_ok=True)
    return FFmpegService().extract_audio(input_path, output_dir)


def transcribe_once(audio_path, model_name):
    started_at = time.time()
    text = WhisperService(model_name=model_name).transcribe(audio_path)
    return {
        "model": model_name,
        "elapsed_seconds": round(time.time() - started_at, 2),
        "text_length": len(text),
        "text": text,
    }


def main():
    parser = argparse.ArgumentParser(description="Whisper 模型转录质量对比")
    parser.add_argument("--input", required=True, help="视频或音频路径")
    parser.add_argument(
        "--models",
        nargs="+",
        default=["base", "small", "medium"],
        help="要测试的 Whisper 模型，例如 base small medium",
    )
    parser.add_argument("--output-json", help="保存 JSON 结果")
    args = parser.parse_args()

    output_dir = os.path.join(settings.ANALYZED_VIDEO_DIR, "whisper_tests")
    audio_path = ensure_audio(args.input, output_dir)
    print(f"Audio: {audio_path}")

    results = []
    for model_name in args.models:
        print("=" * 80)
        print(f"Testing Whisper model: {model_name}")
        try:
            result = transcribe_once(audio_path, model_name)
            results.append(result)
            print(f"Elapsed: {result['elapsed_seconds']}s")
            print(f"Length: {result['text_length']}")
            print(result["text"])
        except Exception as exc:
            result = {
                "model": model_name,
                "status": "error",
                "message": str(exc),
            }
            results.append(result)
            print(f"ERROR: {exc}")

    if args.output_json:
        output_path = os.path.abspath(os.path.expanduser(args.output_json))
        with open(output_path, "w", encoding="utf-8") as file:
            json.dump(results, file, ensure_ascii=False, indent=2)
        print(f"Saved: {output_path}")


if __name__ == "__main__":
    main()
