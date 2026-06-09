"""Embedding 服务封装 - 用于爆款特征相似匹配"""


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


_service = None


def embed_text(text):
    global _service
    if _service is None:
        _service = EmbeddingService()
    return _service.get_embedding(text)
