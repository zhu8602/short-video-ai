"""Read-only Open WebUI Tool for the local short-video FastAPI service.

Paste this file into Open WebUI Tools.

Set API_BASE_URL according to where Open WebUI is running:
- Same Mac, non-Docker: http://127.0.0.1:9000
- Docker on same Mac: http://host.docker.internal:9000
- Other machine / NAS / Tailscale: http://YOUR_MAC_TAILSCALE_IP:9000

Important:
- This Tool only reads already analyzed PostgreSQL data.
- It does not trigger video parsing because one video can take several minutes.
- New video parsing should be started from the Mac terminal with scripts/run_pipeline.py.
"""
import json
import requests


API_BASE_URL = "http://host.docker.internal:9000"


class Tools:
    def api_health(self) -> str:
        """
        检查本地短视频 FastAPI 服务是否可用。
        """
        response = requests.get(f"{API_BASE_URL}/health", timeout=15)
        response.raise_for_status()
        return response.text

    def get_library_status(self) -> str:
        """
        查看本地视频库状态，只返回统计信息，不触发解析。
        """
        response = requests.get(f"{API_BASE_URL}/library-status", timeout=15)
        response.raise_for_status()
        return json.dumps(response.json(), ensure_ascii=False, indent=2)

    def get_hot_videos(self, category: str = "面包", limit: int = 5) -> str:
        """
        获取本地高潜视频解析数据，用于爆款脚本分析。
        """
        response = requests.get(
            f"{API_BASE_URL}/hot-videos",
            params={"category": category, "limit": limit, "format": "text"},
            timeout=30,
        )
        response.raise_for_status()
        return response.text

    def get_latest_videos(self, category: str = "", limit: int = 10) -> str:
        """
        获取最近已解析视频的关键字段，返回 JSON。
        """
        params = {"limit": limit}
        if category:
            params["category"] = category
        response = requests.get(f"{API_BASE_URL}/videos", params=params, timeout=30)
        response.raise_for_status()
        return json.dumps(response.json(), ensure_ascii=False, indent=2)

    def get_video_detail(self, video_id: int) -> str:
        """
        获取某条本地视频的完整解析数据。
        """
        response = requests.get(f"{API_BASE_URL}/video/{video_id}", timeout=30)
        response.raise_for_status()
        return json.dumps(response.json(), ensure_ascii=False, indent=2)

    def find_similar_videos(self, query: str, top_k: int = 5) -> str:
        """
        搜索与描述相似的短视频。适用于：找相似爆款、参考卖点打法、
        匹配口播风格、查找复刻策略。
        query: 自然语言描述，如"健康早餐面包"或"妈妈视角亲切风格"
        top_k: 返回条数，默认5
        """
        response = requests.get(
            f"{API_BASE_URL}/similar-videos",
            params={"q": query, "top_k": top_k},
            timeout=30,
        )
        response.raise_for_status()
        return response.text
