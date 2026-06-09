#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scene detection service backed by PySceneDetect with a safe fallback."""
from dataclasses import dataclass

from services.ffmpeg_service import FFmpegService


@dataclass
class SceneSegment:
    scene_index: int
    start_time: float
    end_time: float
    duration: float
    detector: str


class SceneDetectService:
    def __init__(self, threshold=27.0, min_scene_len=15):
        self.threshold = threshold
        self.min_scene_len = min_scene_len

    def detect_scenes(self, video_path):
        try:
            return self._detect_with_pyscenedetect(video_path)
        except Exception as exc:
            return self._fallback_single_scene(video_path, str(exc))

    def _detect_with_pyscenedetect(self, video_path):
        from scenedetect import SceneManager, open_video
        from scenedetect.detectors import ContentDetector

        video = open_video(video_path)
        scene_manager = SceneManager()
        scene_manager.add_detector(
            ContentDetector(
                threshold=self.threshold,
                min_scene_len=self.min_scene_len,
            )
        )
        scene_manager.detect_scenes(video)
        scene_list = scene_manager.get_scene_list()

        if not scene_list:
            return self._fallback_single_scene(video_path, "no scene detected")

        segments = []
        for index, (start, end) in enumerate(scene_list, start=1):
            start_time = float(start.get_seconds())
            end_time = float(end.get_seconds())
            segments.append(
                SceneSegment(
                    scene_index=index,
                    start_time=start_time,
                    end_time=end_time,
                    duration=max(0.0, end_time - start_time),
                    detector="pyscenedetect.content",
                )
            )
        return segments

    def _fallback_single_scene(self, video_path, reason):
        info = FFmpegService().get_video_info(video_path)
        duration = float(info.get("duration") or 0)
        return [
            SceneSegment(
                scene_index=1,
                start_time=0.0,
                end_time=duration,
                duration=duration,
                detector=f"fallback.single_scene:{reason}",
            )
        ]
