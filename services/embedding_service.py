"""Embedding 服务封装 - 用于爆款特征相似匹配"""

from typing import Optional

from sqlalchemy import text


def build_video_profile_text(row: dict) -> str:
    """
    构建 video_profile 类型的 chunk_text。

    row 包含 video_multimodal_analysis + video_contents 的 JOIN 结果。
    只有字段有值才输出该行，保证稳定性（同一条记录多次调用结果一致）。

    拼接规则：
    - 结构化字段：product_name, product_category, target_audience, selling_points, pain_points, scene, tone_style
    - 口播相关：vc_selling_points（口播卖点）, vc_key_phrases（关键词）, full_transcript（全文不截断）
    - 口播不截断：实测 8 条数据最长 531 字（~320 tokens），远低于 bge-m3 的 8192 token 上限
    """
    def _join(arr, sep="；") -> str:
        """将数组/字符串拼接成字符串，跳过空值"""
        if isinstance(arr, (list, tuple)):
            return sep.join(str(x) for x in arr if x)
        return str(arr) if arr else ""

    def _f(label: str, value) -> str:
        """格式化单行，空值跳过"""
        v = (value or "").strip()
        return f"{label}：{v}\n" if v else ""

    return (
        _f("产品",     row.get("product_name"))
        + _f("类目",   row.get("product_category"))
        + _f("受众",   row.get("target_audience"))
        + _f("卖点",   _join(row.get("combined_selling_points")))
        + _f("痛点",   _join(row.get("pain_points")))
        + _f("场景",   row.get("scene_summary"))
        + _f("风格",   row.get("tone_style"))
        + _f("口播卖点", row.get("vc_selling_points"))           # video_contents.selling_points (Text)
        + _f("关键词",   _join(row.get("vc_key_phrases")))       # video_contents.key_phrases (ARRAY)
        + _f("口播",   row.get("full_transcript"))               # 全文不截断
    ).strip()


class EmbeddingService:
    """基于Ollama的向量嵌入服务"""

    def __init__(self):
        from services.ollama_service import OllamaService
        self._ollama = OllamaService()

    def get_embedding(self, text):
        """获取单条文本的向量表示"""
        try:
            return self._ollama.embed_text(text)
        except Exception as e:
            print(f"Embedding 失败: {e}")
            return []

    def cosine_similarity(self, vec_a, vec_b):
        """计算两个向量的余弦相似度 (0~1)"""
        if not vec_a or not vec_b:
            return 0.0
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        mag_a = sum(a * a for a in vec_a) ** 0.5
        mag_b = sum(b * b for b in vec_b) ** 0.5
        if mag_a == 0 or mag_b == 0:
            return 0.0
        return dot / (mag_a * mag_b)

    def find_similar_texts(self, target_text, candidate_texts, top_k=5):
        """查找与目标文本最相似的候选文本"""
        target_vec = self.get_embedding(target_text)
        if not target_vec:
            return []

        similarities = []
        for i, text in enumerate(candidate_texts):
            vec = self.get_embedding(text)
            sim = self.cosine_similarity(target_vec, vec)
            similarities.append((i, text, sim))

        similarities.sort(key=lambda x: x[2], reverse=True)
        return similarities[:top_k]

    def find_similar_videos(self, query_text: str, top_k: int = 5,
                             category: str | None = None,
                             min_hook_quality: int | None = None) -> list[dict]:
        """
        语义检索相似视频。

        1. query_text → bge-m3 → 查询向量（1024 维）
        2. pgvector <=> 余弦距离检索 rag_chunks WHERE chunk_type='video_profile'
        3. 可选预过滤（category ILIKE、hook_quality >= N）
        4. 返回 Top-K 结构化结果
        """
        # 1. 获取查询向量
        query_vector = self.get_embedding(query_text)
        if not query_vector:
            return []

        # 2. 构建 pgvector 检索 SQL（使用 CAST 避免 :vector::vector 与 SQLAlchemy 参数冲突）
        from models.db import SessionLocal
        vector_str = "[" + ",".join(str(v) for v in query_vector) + "]"

        conditions = ["chunk_type = 'video_profile'"]
        params: dict = {"vector": vector_str, "top_k": top_k}

        if category:
            conditions.append("product_category ILIKE :category")
            params["category"] = f"%{category}%"
        if min_hook_quality is not None:
            conditions.append("hook_quality >= :min_hook")
            params["min_hook"] = min_hook_quality

        where_clause = " AND ".join(conditions)

        sql = text(f"""
            SELECT
                chunk_id, video_id, chunk_type, product_name, product_category,
                tone_style, hook_quality, chunk_text,
                1 - (embedding_vector <=> CAST(:vector AS vector)) AS similarity
            FROM rag_chunks
            WHERE {where_clause}
            ORDER BY embedding_vector <=> CAST(:vector AS vector)
            LIMIT :top_k
        """)

        db = SessionLocal()
        try:
            rows = db.execute(sql, params).fetchall()
            return [dict(row._mapping) for row in rows]
        finally:
            db.close()


_service = None


def embed_text(text):
    global _service
    if _service is None:
        _service = EmbeddingService()
    return _service.get_embedding(text)


def find_similar_videos(query_text: str, top_k: int = 5,
                         category: str | None = None,
                         min_hook_quality: int | None = None) -> list[dict]:
    global _service
    if _service is None:
        _service = EmbeddingService()
    return _service.find_similar_videos(query_text, top_k, category, min_hook_quality)
