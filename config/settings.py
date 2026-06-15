import os


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_dotenv(path):
    if not os.path.exists(path):
        return

    with open(path, "r", encoding="utf-8") as file:
        for raw_line in file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


_load_dotenv(os.path.join(PROJECT_ROOT, ".env"))


def _env(name, default):
    return os.environ.get(name, default)


def _path_env(name, default):
    return os.path.abspath(os.path.expanduser(_env(name, default)))


class Settings:
    """Global config with environment-variable overrides."""

    PROJECT_ROOT = PROJECT_ROOT

    DB_HOST = _env("DB_HOST", "localhost")
    DB_PORT = int(_env("DB_PORT", "5432"))
    DB_NAME = _env("DB_NAME", "short_video_ai_dev")
    DB_USER = _env("DB_USER", "postgres")
    DB_PASSWORD = _env("DB_PASSWORD", "123456")

    # 源数据库（宿主机 PostgreSQL，用于跨库读取视频分析数据）
    SOURCE_DB_HOST     = _env("SOURCE_DB_HOST", "127.0.0.1")
    SOURCE_DB_PORT     = int(_env("SOURCE_DB_PORT", "5432"))
    SOURCE_DB_NAME     = _env("SOURCE_DB_NAME", "short_video_analysis")
    SOURCE_DB_USER     = _env("SOURCE_DB_USER", "postgres")
    SOURCE_DB_PASSWORD = _env("SOURCE_DB_PASSWORD", "123456")

    @property
    def SOURCE_DATABASE_URL(self):
        pwd = f":{self.SOURCE_DB_PASSWORD}" if self.SOURCE_DB_PASSWORD else ""
        return f"postgresql://{self.SOURCE_DB_USER}{pwd}@{self.SOURCE_DB_HOST}:{self.SOURCE_DB_PORT}/{self.SOURCE_DB_NAME}"

    @property
    def DATABASE_URL(self):
        explicit_url = os.environ.get("DATABASE_URL")
        if explicit_url:
            return explicit_url
        pwd = f":{self.DB_PASSWORD}" if self.DB_PASSWORD else ""
        return f"postgresql://{self.DB_USER}{pwd}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    OLLAMA_HOST = _env("OLLAMA_HOST", "http://localhost:11434")
    MODEL_SCRIPT_GEN = _env("MODEL_SCRIPT_GEN", "qwen3.6:latest")
    MODEL_VISION = _env("MODEL_VISION", "qwen3-vl:32b-instruct-q4_K_M")
    MODEL_EMBEDDING = _env("MODEL_EMBEDDING", "bge-m3")
    WHISPER_MODEL = _env("WHISPER_MODEL", "medium")

    LOCAL_VIDEO_INPUT_DIR = _path_env(
        "LOCAL_VIDEO_INPUT_DIR",
        os.path.join(PROJECT_ROOT, "data", "input"),
    )
    NAS_MOUNT_PATH = _path_env("NAS_MOUNT_PATH", "~/Desktop/sc/")
    QIANCHUAN_INPUT_DIR = _path_env(
        "QIANCHUAN_INPUT_DIR",
        os.path.join(PROJECT_ROOT, "data", "qianchuan"),
    )
    ANALYZED_VIDEO_DIR = _path_env(
        "ANALYZED_VIDEO_DIR",
        os.path.join(PROJECT_ROOT, "data", "analyzed"),
    )
    LOG_DIR = _path_env("LOG_DIR", os.path.join(PROJECT_ROOT, "logs"))

    FFMPEG_BIN = _env("FFMPEG_BIN", "/opt/homebrew/bin/ffmpeg")
    FFPROBE_BIN = _env("FFPROBE_BIN", "/opt/homebrew/bin/ffprobe")
    WHISPER_CLI_BIN = _env("WHISPER_CLI_BIN", "/opt/homebrew/bin/whisper-cli")

    OPEN_WEBUI_URL = _env("OPEN_WEBUI_URL", "http://localhost:3000")
    METABASE_URL = _env("METABASE_URL", "http://localhost:3001")

    QIANCHUAN_API_BASE = _env("QIANCHUAN_API_BASE", "https://api.oceanengine.com")
    QIANCHUAN_ACCESS_TOKEN = _env("QIANCHUAN_ACCESS_TOKEN", "")
    QIANCHUAN_SHOP_ID = _env("QIANCHUAN_SHOP_ID", "")
    QIANCHUAN_ADVERTISER_IDS = _env("QIANCHUAN_ADVERTISER_IDS", "")
    QIANCHUAN_ACCOUNTS_ENDPOINT = _env("QIANCHUAN_ACCOUNTS_ENDPOINT", "/open_api/oauth2/advertiser/get/")
    QIANCHUAN_SHOP_ADVERTISERS_ENDPOINT = _env(
        "QIANCHUAN_SHOP_ADVERTISERS_ENDPOINT",
        "/open_api/v1.0/qianchuan/shop/advertiser/list/",
    )
    QIANCHUAN_REPORT_CONFIG_ENDPOINT = _env(
        "QIANCHUAN_REPORT_CONFIG_ENDPOINT",
        "/open_api/v1.0/qianchuan/report/uni_promotion/config/get/",
    )
    QIANCHUAN_MATERIALS_ENDPOINT = _env(
        "QIANCHUAN_MATERIALS_ENDPOINT",
        "/open_api/v1.0/qianchuan/material/get/",
    )
    QIANCHUAN_MATERIAL_ASSESSMENTS_ENDPOINT = _env(
        "QIANCHUAN_MATERIAL_ASSESSMENTS_ENDPOINT",
        "/open_api/2/file/material_attributes/list/",
    )
    QIANCHUAN_REPORT_MATERIAL_ENDPOINT = _env(
        "QIANCHUAN_REPORT_MATERIAL_ENDPOINT",
        "/open_api/v1.0/qianchuan/report/material/get/",
    )
    QIANCHUAN_METRICS_ENDPOINT = _env(
        "QIANCHUAN_METRICS_ENDPOINT",
        "/open_api/v1.0/qianchuan/report/uni_promotion/data/get/",
    )
    QIANCHUAN_REPORT_DATA_TOPIC = _env("QIANCHUAN_REPORT_DATA_TOPIC", "SITE_PROMOTION_POST_DATA_VIDEO")
    QIANCHUAN_ANCHOR_IDS = _env("QIANCHUAN_ANCHOR_IDS", "")


settings = Settings()
