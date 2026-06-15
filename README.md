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

同步千川投放账户和视频运营指标：

```bash
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode shop-advertisers
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode all --start-date 2026-05-01 --end-date 2026-06-01
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode material-metrics --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30
```

一键扫描本地视频、同步指定日期千川指标、按素材名映射并导出评分：

```bash
docker compose run --rm worker python scripts/run_qianchuan_video_scoring.py \
  --advertiser-id 1744002440663055 \
  --start-date 2026-05-01 \
  --end-date 2026-06-01 \
  --input-dir /data/input \
  --export-dir /app/data/qianchuan \
  --top 100
```

也可以自动探测最近有效窗口：

```bash
docker compose run --rm worker python scripts/run_qianchuan_video_scoring.py \
  --advertiser-id 1744002440663055 \
  --auto-latest-window \
  --input-dir /data/input \
  --export-dir /app/data/qianchuan \
  --top 100
```

映射规则：本地视频文件名必须和千川后台“素材名”完整一致才会自动 `matched`，例如 `3月5日F椰蓉面包03.mp4` 对 `3月5日F椰蓉面包03.mp4`。不一致、相似、多版本、括号编号不同的候选都会进入 `candidates.csv` 人工确认。

补齐千川素材名，并导出候选给人工批量确认：

```bash
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode material-names --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30
docker compose run --rm worker python scripts/import_qianchuan_material_names.py --input /app/data/qianchuan/material_names.csv
docker compose run --rm worker python scripts/match_qianchuan_videos.py --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30 --export-candidates /app/data/qianchuan/candidates.csv
docker compose run --rm worker python scripts/match_qianchuan_videos.py --import-confirmed /app/data/qianchuan/candidates.csv
```

同步千川素材评估标签，并生成模型学习对照样本：

```bash
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode material-assessments --advertiser-id 1744002440663055
docker compose run --rm worker python scripts/build_qianchuan_learning_samples.py --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30
docker compose run --rm worker python scripts/export_qianchuan_ranking.py --top 100
```

只扫描本地/NAS 视频文件名，并按千川运营质量排序：

```bash
docker compose run --rm worker python scripts/scan_local_video_names.py --input-dir /data/input
docker compose run --rm worker python scripts/match_qianchuan_videos.py --dry-run
docker compose run --rm worker python scripts/match_qianchuan_videos.py --apply
docker compose run --rm worker python scripts/build_qianchuan_ranking.py --start-date 2026-05-01 --end-date 2026-06-01
docker compose run --rm worker python scripts/export_qianchuan_ranking.py --top 100
```

千川 ROI 驱动 NAS 优先解析方案见 `docs/QIANCHUAN_ROI_NAS_PRIORITY.md`。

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
