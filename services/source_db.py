"""
只读源数据库连接 — 用于从宿主机 PostgreSQL 读取视频分析数据。

源库（short_video_analysis）与本项目 Docker PG（short_video_ai_vector）
是不同的 PG 实例，此模块提供独立的只读 engine 和 session。
合并分支后可简化为同库查询。
"""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from config.settings import settings

source_engine = create_engine(
    settings.SOURCE_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    # 只读连接池：少量查询，保持 2 个连接即可
    pool_size=2,
    max_overflow=3,
)

SourceSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=source_engine,
)


def query_source_rows(limit: int | None = None) -> list[dict]:
    """
    从源库查询 video_multimodal_analysis JOIN video_contents，返回 dict 列表。

    video_contents 的 selling_points / key_phrases 加别名 vc_selling_points / vc_key_phrases，
    避免与 video_multimodal_analysis 中同名字段冲突。
    """
    sql = text("""
        SELECT
            m.analysis_id,
            m.video_id,
            m.product_name,
            m.product_category,
            m.target_audience,
            m.combined_selling_points,
            m.pain_points,
            m.scene_summary,
            m.tone_style,
            m.hook_quality,
            c.full_transcript,
            c.selling_points  AS vc_selling_points,
            c.key_phrases     AS vc_key_phrases
        FROM video_multimodal_analysis m
        JOIN video_contents c ON c.video_id = m.video_id
        ORDER BY m.analysis_id
    """)

    db = SourceSessionLocal()
    try:
        rows = db.execute(sql).fetchall()
        if limit:
            rows = rows[:limit]
        # Row -> dict（SQLAlchemy Row 支持 _mapping）
        return [dict(row._mapping) for row in rows]
    finally:
        db.close()
