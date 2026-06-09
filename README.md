# 短视频爆款分析系统

本项目用于本地批量解析短视频素材，提取视频信息、关键帧、OCR、Whisper 转录，并调用 Ollama 多模态模型生成结构化内容分析，后续可用于短视频脚本生成和数据看板。

## 快速启动

准备 `.env`：

```bash
cp .env.example .env
```

启动数据库和 API：

```bash
docker compose up -d db api
```

默认本地开发库是 `short_video_ai_dev`，宿主机映射端口是 `15432`，避免和本机 PostgreSQL 的 `5432` 冲突。数据库分库策略见 `docs/DATABASES.md`。

把素材视频放到 `data/input/`，然后运行解析：

```bash
docker compose run --rm worker python scripts/run_pipeline.py --input-dir /data/input --force --mode combined
```

本地 API 默认地址：

```bash
http://localhost:9000/health
```

## Ollama 依赖

Ollama 不打包进本项目镜像，默认从宿主机访问：

```bash
http://host.docker.internal:11434
```

首次运行前请在宿主机安装并启动 Ollama，然后准备模型：

```bash
ollama pull qwen3.6:latest
ollama pull qwen3-vl:32b-instruct-q4_K_M
ollama pull qwen3-embedding:8b
```

可在 `.env` 中调整 `MODEL_SCRIPT_GEN`、`MODEL_VISION`、`MODEL_EMBEDDING` 和 `WHISPER_MODEL`。

## 常用命令

初始化或更新数据库表：

```bash
docker compose run --rm worker python scripts/init_db.py
```

解析视频：

```bash
docker compose run --rm worker python scripts/run_pipeline.py --input-dir /data/input --force --mode combined
```

生成脚本：

```bash
docker compose run --rm worker python scripts/generate_scripts.py --product-name "椰蓉面包" --duration 45
```

可选启动 Open WebUI 和 Metabase：

```bash
docker compose --profile ui up -d open-webui metabase
```

## 本地 Python 开发

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/init_db.py
python scripts/start_api.py --reload
```

本地直跑时可以在 `.env` 或 shell 中把 `DB_HOST` 改为本机 PostgreSQL 地址，把 `FFMPEG_BIN`、`FFPROBE_BIN` 改为本机路径。

## 仓库规则

不要提交视频素材、日志、数据库数据、模型权重、Whisper 缓存、分析帧图或虚拟环境。协同开发流程见 `docs/DEV_WORKFLOW.md`。
