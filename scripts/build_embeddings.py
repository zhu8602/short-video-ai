#!/usr/bin/env python3
"""
批量构建脚本 — 将视频分析数据向量化写入 rag_chunks。

从源库（宿主机 PG 5432，只读）读取 video_multimodal_analysis JOIN video_contents，
构建 video_profile 文本，调用 bge-m3 获取向量，写入分支 Docker PG（15435）的 rag_chunks 表。

使用：
    python3 scripts/build_embeddings.py [--limit N] [--dry-run]
"""
import argparse
import sys
from pathlib import Path

# 确保项目根目录在 sys.path 中
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from services.source_db import query_source_rows
from services.embedding_service import build_video_profile_text
from services.ollama_service import OllamaService
from models.db import RagChunk, SessionLocal


def build_embeddings(limit: int | None = None, dry_run: bool = False) -> None:
    """
    批量构建流程：
    1. 从源库（宿主机 5432，只读）查询数据
    2. 幂等跳过：rag_chunks 中已有 (video_id, chunk_type='video_profile', model_name) 的记录
    3. 调用 build_video_profile_text() 构建文本
    4. 调用 Ollama bge-m3 获取向量（1024 维）
    5. 写入分支 Docker PG（15435）的 rag_chunks 表
    """
    print(f"=== 批量构建 {settings.MODEL_EMBEDDING} embeddings ===")
    print(f"源库：{settings.SOURCE_DB_HOST}:{settings.SOURCE_DB_PORT}/{settings.SOURCE_DB_NAME}（只读）")
    print(f"向量库：{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")
    print(f"模型：{settings.MODEL_EMBEDDING}（输出 1024 维）")
    print()

    # 1. 从源库查询
    rows = query_source_rows(limit=limit)
    total = len(rows)
    print(f"[1/4] 从源库查询到 {total} 条数据")

    if total == 0:
        print("无数据，退出")
        return

    # 2. 幂等检查
    db = SessionLocal()
    try:
        existing = {
            r.video_id
            for r in db.query(RagChunk.video_id).filter(
                RagChunk.chunk_type == "video_profile",
                RagChunk.model_name == settings.MODEL_EMBEDDING,
            ).all()
        }
    finally:
        db.close()

    to_process = [r for r in rows if r["video_id"] not in existing]
    skipped = total - len(to_process)
    print(f"[2/4] 幂等跳过：{skipped} 条已存在，待处理 {len(to_process)} 条")

    if len(to_process) == 0:
        print("所有记录已存在，无需处理")
        return

    if dry_run:
        print("\n[dry-run 模式，不写入]")
        for i, row in enumerate(to_process, 1):
            text = build_video_profile_text(row)
            print(f"  [{i}/{len(to_process)}] video_id={row['video_id']}  product={row.get('product_name') or 'N/A'}  text_len={len(text)}")
        return

    # 3. 构建文本 + 获取向量
    ollama = OllamaService()
    results = []
    for i, row in enumerate(to_process, 1):
        text = build_video_profile_text(row)
        if not text:
            print(f"  [{i}/{len(to_process)}] video_id={row['video_id']}  ⚠ chunk_text 为空，跳过")
            results.append(("skip", row))
            continue

        try:
            vector = ollama.embed_text(text)
            if not vector:
                print(f"  [{i}/{len(to_process)}] video_id={row['video_id']}  ✗ embedding 失败")
                results.append(("fail", row))
                continue
            results.append(("ok", row, text, vector))
            print(f"  [{i}/{len(to_process)}] video_id={row['video_id']}  chunk_type=video_profile  {row.get('product_name') or 'N/A'}  ✓  (dim={len(vector)})")
        except Exception as e:
            print(f"  [{i}/{len(to_process)}] video_id={row['video_id']}  ✗ 异常: {e}")
            results.append(("fail", row))

    # 4. 写入 rag_chunks
    ok_count, fail_count, skip_count = 0, 0, skipped
    db = SessionLocal()
    try:
        for res in results:
            if res[0] == "ok":
                _, row, text, vector = res
                chunk = RagChunk(
                    video_id=row["video_id"],
                    chunk_type="video_profile",
                    source_table="video_multimodal_analysis",
                    source_id=row["analysis_id"],
                    source_db=settings.SOURCE_DB_NAME,
                    model_name=settings.MODEL_EMBEDDING,
                    embedding_dim=len(vector),
                    chunk_text=text,
                    embedding_vector=vector,
                    product_name=row.get("product_name"),
                    product_category=row.get("product_category"),
                    tone_style=row.get("tone_style"),
                    hook_quality=row.get("hook_quality"),
                )
                db.add(chunk)
                ok_count += 1
            elif res[0] == "skip":
                skip_count += 1
            elif res[0] == "fail":
                fail_count += 1

        db.commit()
    except Exception as e:
        db.rollback()
        print(f"写入失败: {e}")
        raise
    finally:
        db.close()

    print(f"\n完成：{ok_count} 条写入，{fail_count} 条失败，{skip_count} 条跳过")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="批量构建视频 embeddings")
    parser.add_argument("--limit", type=int, default=None, help="限制处理条数（用于测试）")
    parser.add_argument("--dry-run", action="store_true", help="只查询不写入")
    args = parser.parse_args()

    build_embeddings(limit=args.limit, dry_run=args.dry_run)
