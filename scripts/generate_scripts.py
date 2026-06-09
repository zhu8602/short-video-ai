#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基于已解析视频和千川数据生成短视频脚本。"""
import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import requests
from sqlalchemy import desc

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from models.db import GeneratedScript, ProductInfo, QianchuanData, SessionLocal, VideoContent


def setup_logging():
    os.makedirs(settings.LOG_DIR, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(os.path.join(settings.LOG_DIR, "generate_scripts.log")),
        ],
        force=True,
    )


def get_or_create_product(db, product_name, target_audience=None):
    product = db.query(ProductInfo).filter(ProductInfo.product_name == product_name).first()
    if product:
        if target_audience and not product.target_audience:
            product.target_audience = target_audience
            db.commit()
        return product

    product = ProductInfo(
        product_name=product_name,
        target_audience=target_audience or "未指定",
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def get_reference_videos(db, limit=5):
    ranked = (
        db.query(VideoContent, QianchuanData)
        .join(QianchuanData, VideoContent.video_id == QianchuanData.video_id)
        .filter(QianchuanData.roas.isnot(None))
        .order_by(desc(QianchuanData.roas))
        .limit(limit)
        .all()
    )
    if ranked:
        return [
            {
                "video_id": content.video_id,
                "score_label": f"ROAS={qianchuan.roas}",
                "transcript": content.full_transcript or "",
                "selling_points": content.selling_points or "",
                "tone_style": content.tone_style or "",
                "hook_quality": content.hook_quality,
            }
            for content, qianchuan in ranked
        ]

    recent = (
        db.query(VideoContent)
        .filter((VideoContent.full_transcript.isnot(None)) | (VideoContent.selling_points.isnot(None)))
        .order_by(desc(VideoContent.content_id))
        .limit(limit)
        .all()
    )
    return [
        {
            "video_id": content.video_id,
            "score_label": f"Hook={content.hook_quality or '未知'}",
            "transcript": content.full_transcript or "",
            "selling_points": content.selling_points or "",
            "tone_style": content.tone_style or "",
            "hook_quality": content.hook_quality,
        }
        for content in recent
    ]


def build_generation_prompt(product, references, duration):
    reference_lines = []
    for item in references:
        reference_lines.append(
            "\n".join(
                [
                    f"参考视频ID: {item['video_id']} ({item['score_label']})",
                    f"口播摘录: {item['transcript'][:220] or '无'}",
                    f"卖点: {item['selling_points'] or '无'}",
                    f"风格: {item['tone_style'] or '未知'}",
                ]
            )
        )

    reference_text = "\n\n".join(reference_lines) if reference_lines else "暂无参考视频，请按通用高转化短视频结构生成。"
    return (
        "你是一位电商短视频编导，请基于商品信息和参考视频，生成可直接拍摄的短视频脚本。\n\n"
        f"商品名称：{product.product_name}\n"
        f"目标人群：{product.target_audience or '未指定'}\n"
        f"视频时长：{duration}秒\n\n"
        f"参考视频：\n{reference_text}\n\n"
        "请输出中文脚本，包含：\n"
        "1. 0-3秒钩子\n"
        "2. 分镜时间轴\n"
        "3. 口播台词\n"
        "4. 画面建议\n"
        "5. 结尾转化话术\n"
    )


def call_ollama(prompt):
    response = requests.post(
        f"{settings.OLLAMA_HOST}/api/generate",
        json={
            "model": settings.MODEL_SCRIPT_GEN,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.4, "num_predict": 4096},
        },
        timeout=600,
    )
    response.raise_for_status()
    return response.json().get("response", "")


def generate_script(product_name, duration=45, target_audience=None):
    setup_logging()
    logger = logging.getLogger("generate_scripts")
    db = SessionLocal()

    try:
        product = get_or_create_product(db, product_name, target_audience)
        references = get_reference_videos(db, limit=5)
        logger.info("找到 %s 条参考视频", len(references))

        prompt = build_generation_prompt(product, references, duration)
        generated_content = call_ollama(prompt)
        reference_ids = [item["video_id"] for item in references]

        script_record = GeneratedScript(
            product_id=product.product_id,
            reference_video_ids=reference_ids,
            generated_content=generated_content,
            prompt_used=prompt,
            created_at=datetime.utcnow(),
        )
        db.add(script_record)
        db.commit()
        db.refresh(script_record)
        logger.info("脚本已保存 script_id=%s", script_record.script_id)
        return script_record
    except Exception as exc:
        db.rollback()
        logger.error("脚本生成失败: %s", exc)
        return None
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="AI 短视频脚本生成器")
    parser.add_argument("--product-name", required=True, help="商品名称")
    parser.add_argument("--duration", type=int, default=45, help="视频时长，单位秒")
    parser.add_argument("--target-audience", help="目标人群描述")
    args = parser.parse_args()

    result = generate_script(
        args.product_name,
        duration=args.duration,
        target_audience=args.target_audience,
    )
    if result:
        print(f"Script generated successfully. ID={result.script_id}")
    else:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
