#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FastAPI service for exposing local short-video analysis data to Open WebUI."""
import os
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from models.db import (
    GeneratedScript,
    ProductInfo,
    QianchuanData,
    SessionLocal,
    Video,
    VideoContent,
    VideoMultimodalAnalysis,
)
from scripts.run_pipeline import run_pipeline
from services.embedding_service import find_similar_videos as svc_find_similar_videos


app = FastAPI(
    title="Short Video Local API",
    description="Local API layer for PostgreSQL video analysis data and Open WebUI tools.",
    version="0.1.0",
)


class SyncRequest(BaseModel):
    input_dir: str | None = Field(default=None, description="素材目录，默认使用 settings.NAS_MOUNT_PATH")
    force: bool = Field(default=False, description="是否重跑已分析视频")
    mode: str = Field(default="combined", pattern="^combined$")


class ScriptRequest(BaseModel):
    product_name: str
    duration: int = 45
    target_audience: str | None = None


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: to_jsonable(item) for key, item in value.items()}
    return value


def open_db():
    return SessionLocal()


def video_to_dict(
    video: Video,
    content: VideoContent | None = None,
    qianchuan: QianchuanData | None = None,
    multimodal: VideoMultimodalAnalysis | None = None,
) -> dict:
    score = None
    if qianchuan and qianchuan.roas is not None:
        score = float(qianchuan.roas)
    elif content and content.hook_quality is not None:
        score = float(content.hook_quality)

    return {
        "video_id": video.video_id,
        "file_name": video.file_name,
        "file_path": video.file_path,
        "duration": video.duration,
        "resolution": video.resolution,
        "is_analyzed": video.is_analyzed,
        "analyzed_at": to_jsonable(video.analyzed_at),
        "content_id": content.content_id if content else None,
        "full_transcript": content.full_transcript if content else None,
        "transcript_preview": (content.full_transcript or "")[:160] if content else "",
        "script_structure": to_jsonable(content.script_structure) if content else None,
        "key_phrases": content.key_phrases or [] if content else [],
        "pain_points": content.pain_points if content else None,
        "selling_points": content.selling_points if content else None,
        "tone_style": content.tone_style if content else None,
        "hook_quality": content.hook_quality if content else None,
        "roas": float(qianchuan.roas) if qianchuan and qianchuan.roas is not None else None,
        "spend": float(qianchuan.spend) if qianchuan and qianchuan.spend is not None else None,
        "impressions": qianchuan.impressions if qianchuan else None,
        "clicks": qianchuan.clicks if qianchuan else None,
        "conversions": qianchuan.conversions if qianchuan else None,
        "score": score,
        "multimodal_analysis_id": multimodal.analysis_id if multimodal else None,
        "model_name": multimodal.model_name if multimodal else None,
        "scene_summary": multimodal.scene_summary if multimodal else None,
        "product_name": multimodal.product_name if multimodal else None,
        "product_category": multimodal.product_category if multimodal else None,
        "target_audience": multimodal.target_audience if multimodal else None,
        "visual_selling_points": multimodal.visual_selling_points or [] if multimodal else [],
        "spoken_selling_points": multimodal.spoken_selling_points or [] if multimodal else [],
        "ocr_selling_points": multimodal.ocr_selling_points or [] if multimodal else [],
        "combined_selling_points": multimodal.combined_selling_points or [] if multimodal else [],
        "replication_strategy": to_jsonable(multimodal.replication_strategy_json) if multimodal else None,
        "frame_paths": multimodal.frame_paths or [] if multimodal else [],
    }


def category_filter(category: str | None):
    if not category:
        return None

    keyword = f"%{category}%"
    return or_(
        Video.file_name.ilike(keyword),
        VideoContent.full_transcript.ilike(keyword),
        VideoContent.selling_points.ilike(keyword),
        VideoContent.pain_points.ilike(keyword),
        VideoContent.tone_style.ilike(keyword),
        VideoMultimodalAnalysis.scene_summary.ilike(keyword),
        VideoMultimodalAnalysis.product_name.ilike(keyword),
        VideoMultimodalAnalysis.product_category.ilike(keyword),
        VideoMultimodalAnalysis.target_audience.ilike(keyword),
    )


def query_analyzed_videos(
    category: str | None = None,
    limit: int = 10,
    min_hook_quality: int | None = None,
) -> list[dict]:
    db = open_db()
    try:
        query = (
            db.query(Video, VideoContent, QianchuanData, VideoMultimodalAnalysis)
            .join(VideoContent, Video.video_id == VideoContent.video_id)
            .outerjoin(QianchuanData, Video.video_id == QianchuanData.video_id)
            .outerjoin(VideoMultimodalAnalysis, Video.video_id == VideoMultimodalAnalysis.video_id)
            .filter(Video.is_analyzed == True)
        )

        filter_expr = category_filter(category)
        if filter_expr is not None:
            query = query.filter(filter_expr)
        if min_hook_quality is not None:
            query = query.filter(VideoContent.hook_quality >= min_hook_quality)

        rows = (
            query.order_by(
                QianchuanData.roas.desc().nullslast(),
                VideoContent.hook_quality.desc().nullslast(),
                VideoMultimodalAnalysis.analysis_id.desc().nullslast(),
                VideoContent.content_id.desc(),
            )
            .limit(limit)
            .all()
        )

        return [
            video_to_dict(video, content, qianchuan, multimodal)
            for video, content, qianchuan, multimodal in rows
        ]
    finally:
        db.close()


def query_library_status() -> dict:
    db = open_db()
    try:
        videos_total = db.query(Video).count()
        analyzed_total = db.query(Video).filter(Video.is_analyzed == True).count()
        pending_total = db.query(Video).filter(Video.is_analyzed == False).count()
        contents_total = db.query(VideoContent).count()
        multimodal_total = db.query(VideoMultimodalAnalysis).count()
        scripts_total = db.query(GeneratedScript).count()
        latest_rows = (
            db.query(Video)
            .order_by(desc(Video.video_id))
            .limit(5)
            .all()
        )

        return {
            "status": "ok",
            "mode": "read_only_for_openwebui",
            "input_dir": os.path.abspath(os.path.expanduser(settings.NAS_MOUNT_PATH)),
            "database": settings.DB_NAME,
            "videos_total": videos_total,
            "analyzed_total": analyzed_total,
            "pending_total": pending_total,
            "contents_total": contents_total,
            "multimodal_total": multimodal_total,
            "scripts_total": scripts_total,
            "latest_videos": [
                {
                    "video_id": video.video_id,
                    "file_name": video.file_name,
                    "is_analyzed": video.is_analyzed,
                    "analyzed_at": to_jsonable(video.analyzed_at),
                }
                for video in latest_rows
            ],
            "next_action": (
                "Open WebUI 只读取已解析数据；如 pending_total > 0，"
                "请在 Mac 终端运行 scripts/run_pipeline.py 解析，不要在聊天工具里触发长任务。"
            ),
        }
    finally:
        db.close()


def build_hot_videos_text(videos: list[dict], category: str | None) -> str:
    title = f"本地高潜视频数据 category={category or '全部'}"
    if not videos:
        return (
            f"{title}\n\n暂无匹配的已解析视频。\n"
            "Open WebUI 当前只读取已解析入库数据，不会触发视频解析。\n"
            "如果刚加入新素材，请在 Mac 终端运行 scripts/run_pipeline.py 完成后台解析后再查询。"
        )

    lines = [title, ""]
    for index, item in enumerate(videos, start=1):
        lines.extend(
            [
                f"{index}. video_id={item['video_id']} | {item['file_name']}",
                f"   score={item['score']} | hook={item['hook_quality']} | roas={item['roas']}",
                f"   关键词：{'、'.join(item['key_phrases']) if item['key_phrases'] else '无'}",
                f"   产品：{item['product_name'] or '未知'} | 类目：{item['product_category'] or '未知'}",
                f"   场景：{item['scene_summary'] or '无'}",
                f"   卖点：{item['selling_points'] or '无'}",
                f"   多模态卖点：{'；'.join(item['combined_selling_points']) if item['combined_selling_points'] else '无'}",
                f"   风格：{item['tone_style'] or '未知'}",
                f"   转录摘录：{item['transcript_preview'] or '无'}",
                "",
            ]
        )
    return "\n".join(lines).strip()


def build_similar_videos_text(results: list[dict], query: str) -> str:
    """将检索结果格式化为 LLM 友好的文本。"""
    if not results:
        return f"相似视频检索 query=\"{query}\" 共 0 条\n\n未找到匹配的视频。"

    lines = [f"相似视频检索 query=\"{query}\" 共 {len(results)} 条", ""]
    for i, row in enumerate(results, 1):
        sim = row.get("similarity")
        sim_str = f"{sim:.4f}" if sim is not None else "N/A"
        lines.extend([
            f"{i}. video_id={row['video_id']} | {row.get('product_name', 'N/A')} | similarity={sim_str} | hook={row.get('hook_quality', 'N/A')}",
            f"   类目：{row.get('product_category', 'N/A')}",
            f"   风格：{(row.get('tone_style') or 'N/A')[:100]}",
            f"   文本预览：{(row.get('chunk_text') or '')[:150]}...",
            "",
        ])
    return "\n".join(lines).strip()


@app.get("/health")
def health() -> dict:
    return query_library_status()


@app.get("/library-status")
def library_status() -> dict:
    return query_library_status()


@app.post("/sync-videos")
def sync_videos(request: SyncRequest) -> dict:
    input_dir = request.input_dir or settings.NAS_MOUNT_PATH
    try:
        return to_jsonable(run_pipeline(input_dir=input_dir, force=request.force, mode=request.mode))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/videos")
def list_videos(
    category: str | None = Query(default=None, description="按文件名/转录/卖点等字段模糊过滤"),
    limit: int = Query(default=20, ge=1, le=100),
    min_hook_quality: int | None = Query(default=None, ge=1, le=10),
) -> dict:
    videos = query_analyzed_videos(category=category, limit=limit, min_hook_quality=min_hook_quality)
    return {"count": len(videos), "items": videos}


@app.get("/hot-videos")
def hot_videos(
    category: str = Query(default="面包"),
    limit: int = Query(default=5, ge=1, le=20),
    min_hook_quality: int | None = Query(default=None, ge=1, le=10),
    format: str = Query(default="text", pattern="^(text|json)$"),
) -> Any:
    videos = query_analyzed_videos(category=category, limit=limit, min_hook_quality=min_hook_quality)
    if format == "json":
        return {"category": category, "count": len(videos), "items": videos}
    return PlainTextResponse(build_hot_videos_text(videos, category))


@app.get("/video/{video_id}")
def get_video(video_id: int) -> dict:
    db = open_db()
    try:
        row = (
            db.query(Video, VideoContent, QianchuanData, VideoMultimodalAnalysis)
            .outerjoin(VideoContent, Video.video_id == VideoContent.video_id)
            .outerjoin(QianchuanData, Video.video_id == QianchuanData.video_id)
            .outerjoin(VideoMultimodalAnalysis, Video.video_id == VideoMultimodalAnalysis.video_id)
            .filter(Video.video_id == video_id)
            .first()
        )
        if not row:
            raise HTTPException(status_code=404, detail="video not found")
        video, content, qianchuan, multimodal = row
        return video_to_dict(video, content, qianchuan, multimodal)
    finally:
        db.close()


@app.get("/scripts")
def list_scripts(limit: int = Query(default=10, ge=1, le=50)) -> dict:
    db = open_db()
    try:
        rows = (
            db.query(GeneratedScript, ProductInfo)
            .join(ProductInfo, GeneratedScript.product_id == ProductInfo.product_id)
            .order_by(desc(GeneratedScript.script_id))
            .limit(limit)
            .all()
        )
        items = [
            {
                "script_id": script.script_id,
                "product_id": script.product_id,
                "product_name": product.product_name,
                "reference_video_ids": script.reference_video_ids or [],
                "generated_content": script.generated_content,
                "script_preview": (script.generated_content or "")[:300],
                "created_at": to_jsonable(script.created_at),
            }
            for script, product in rows
        ]
        return {"count": len(items), "items": items}
    finally:
        db.close()


@app.get("/similar-videos")
def similar_videos(
    q: str = Query(..., description="自然语言查询，直接送 bge-m3 embed"),
    top_k: int = Query(default=5, ge=1, le=50, description="返回条数"),
    category: str | None = Query(default=None, description="按产品类目过滤"),
    min_hook_quality: int | None = Query(default=None, ge=1, le=10, description="最低 hook 分"),
    format: str = Query(default="text", pattern="^(text|json)$", description="返回格式"),
) -> Any:
    """语义检索相似视频 — 后端承载 embed + pgvector 检索，OpenWebUI 只做转发。"""
    try:
        results = svc_find_similar_videos(
            query_text=q,
            top_k=top_k,
            category=category,
            min_hook_quality=min_hook_quality,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if format == "json":
        # chunk_text 在 JSON 模式下截取前 200 字，减少传输量
        for r in results:
            if r.get("chunk_text"):
                r["chunk_text"] = r["chunk_text"][:200]
            # Decimal → float
            if r.get("similarity") is not None:
                r["similarity"] = float(r["similarity"])
        return {"query": q, "count": len(results), "items": results}

    return PlainTextResponse(build_similar_videos_text(results, q))
