# 本地短视频分析系统架构

## 系统目标

本项目用于搭建一个本地短视频分析与爆款脚本复刻系统：自动读取素材目录中的新视频，完成音频转录、画面/OCR/多模态理解、结构化入库，并通过 FastAPI 暴露给 Open WebUI Tool 调用。

当前第一版目标是稳定跑通：

```text
新增视频
  -> 自动导入
  -> 自动解析
  -> PostgreSQL 入库
  -> FastAPI 查询
  -> Open WebUI 只读调用
  -> 本地模型辅助生成爆款复刻脚本
```

第一版暂不做 pgvector 向量写入。

正式仓库目录：

```text
/Users/mactiantian/Documents/素材爆款脚本迭代
```

协作基线使用 Docker Compose 打包 PostgreSQL、FastAPI API 与 worker；Ollama 作为宿主机外部服务接入，不打入项目镜像。

## 当前主链路

```text
素材目录：本地默认 ~/Desktop/sc，容器默认 /data/input
  ↓
scripts/run_pipeline.py
  ↓
scripts/import_video.py
  ↓
scripts/analyze_videos.py
  ↓
FFmpeg
  ↓
PySceneDetect
  ↓
PaddleOCR
  ↓
Whisper medium
  ↓
services/transcript_cleaner.py
  ↓
qwen3-vl:32b-instruct-q4_K_M
  ↓
PostgreSQL short_video_analysis
  ↓
api/local_api.py
  ↓
Open WebUI Tool
```

## 核心组件

| 模块 | 当前实现 | 说明 |
| --- | --- | --- |
| 素材输入 | `NAS_MOUNT_PATH` | 本地默认 `~/Desktop/sc`，容器默认 `/data/input` |
| 视频导入 | `scripts/import_video.py` | 用 FFprobe 获取时长、分辨率并写入 `videos` |
| 一键流水线 | `scripts/run_pipeline.py` | 扫描目录、导入新视频、分析未处理视频 |
| 视频处理 | FFmpeg / FFprobe | 抽音频、抽关键帧、读取视频信息 |
| 场景切分 | PySceneDetect | 识别镜头段落，失败时降级为单场景 |
| OCR | PaddleOCR | 识别画面字幕、包装文字、卖点文字 |
| 音频转录 | Whisper medium | 本地转录，原文保留 |
| 转录清洗 | `services/transcript_cleaner.py` | 简繁转换、领域纠错、中文标点恢复 |
| 视觉业务理解 | `qwen3-vl:32b-instruct-q4_K_M` | 解析阶段唯一业务理解模型 |
| 千川运营数据 | `scripts/sync_qianchuan_api.py` | 通过千川全域推广报表同步视频素材名、素材 ID、消耗、成交、ROI |
| NAS 优先级排序 | `scripts/build_qianchuan_ranking.py` | 按 ROI、GMV、订单规模和可信度生成 `operation_score` |
| 数据库 | PostgreSQL | Docker Compose 服务名 `db`，本地开发库名 `short_video_ai_dev` |
| 本地 API | FastAPI | 默认端口 `9000` |
| Open WebUI | Tool 只读调用 FastAPI | Open WebUI 只查已解析数据，不触发视频解析 |
| 容器编排 | Docker Compose | `db`、`api`、`worker`，可选 `open-webui`、`metabase` profile |

## 数据库设计

当前核心表：

- `videos`：视频基础信息，包含路径、文件名、时长、分辨率、是否已分析。
- `video_contents`：兼容旧链路的摘要内容；只在 qwen-vl JSON 解析和 schema 校验通过后写入，供 Open WebUI 和脚本生成优先读取。
- `video_scenes`：PySceneDetect 输出的场景/镜头段落。
- `video_frames`：按场景抽取的关键帧路径和时间点。
- `video_ocr_results`：PaddleOCR 识别结果和结构化块。
- `video_transcripts`：Whisper 原文、清洗文本、清洗元信息。
- `video_multimodal_analysis`：qwen-vl 输出的产品、类目、卖点、人群、脚本结构等；失败时保留 `raw_response_json` 作为诊断记录。
- `qianchuan_data`：旧千川投放数据兼容表。
- `qianchuan_accounts`：千川账户和店铺关联投放账户。
- `qianchuan_materials`：千川视频素材 ID、视频名、归一化视频名。
- `qianchuan_video_metrics_daily`：按天保存视频素材维度消耗、展现、点击、成交、GMV 和 ROI。
- `qianchuan_video_links`：本地/NAS 视频文件名与千川素材的匹配关系。
- `qianchuan_video_performance`：统计窗口内的运营聚合、`operation_score` 和 A/B/C 优先级。
- `qianchuan_sync_runs`：千川同步任务状态、参数、结果和错误原因。
- `product_info`：产品信息。
- `generated_scripts`：生成脚本记录。
- `embedding_cache`：保留表结构，第一版暂不写 pgvector。

## 关键数据流

### 1. 新视频入库

`scripts/run_pipeline.py` 扫描 `NAS_MOUNT_PATH` 或命令行 `--input-dir` 指定目录，发现数据库不存在的文件后调用 `scripts/import_video.py` 写入 `videos`。

默认只处理新视频或 `is_analyzed = false` 的视频；重跑已分析视频需要使用 `--force`。

### 2. 增强解析

`scripts/analyze_videos.py` 执行增强解析：

1. FFmpeg 抽取音频。
2. PySceneDetect 切分场景。
3. FFmpeg 按场景抽关键帧。
4. PaddleOCR 对代表帧做 OCR。
5. Whisper medium 转录音频。
6. `transcript_cleaner` 清洗转录文本。
7. qwen-vl 使用 Ollama JSON 模式，综合关键帧、OCR、转录做多模态分析。
8. Python 内存中解析 JSON 并校验关键字段。
9. 校验通过后写入增强表，并同步更新 `video_contents` 与 `videos.is_analyzed`。
10. 校验失败时只保存 qwen-vl raw response，不写空摘要、不标记解析完成。

### 3. Open WebUI 只读查询

Open WebUI Tool 不直接处理 PostgreSQL 或本地文件，也不触发视频解析，而是只读调用 FastAPI：

```text
Open WebUI Tool
  -> http://host.docker.internal:9000/hot-videos
  -> api/local_api.py
  -> PostgreSQL
  -> 返回可读文本或 JSON
```

新视频解析属于后台重任务，当前约数分钟一条，应从终端或 worker 运行：

```bash
docker compose run --rm worker python scripts/run_pipeline.py --input-dir /data/input --mode combined
```

当前 Open WebUI 运行在 Docker 中，不能使用 `127.0.0.1:9000` 调用 Mac 主机 API；Docker 内应使用：

```text
http://host.docker.internal:9000
```

如果 Open WebUI 不在同一台 Mac 的 Docker 中，可使用局域网地址：

```text
http://192.168.1.140:9000
```

### 4. 千川 ROI 驱动 NAS 优先解析

千川链路先不解析视频内容，只用本地/NAS 文件名和千川视频素材名做保守匹配：

```text
shop_id
  -> 店铺关联 adv_id 列表
  -> 千川全域推广报表字段校验
  -> 视频素材维度运营指标入库
  -> 扫描 /data/input 文件名
  -> qianchuan_video_links 自动匹配
  -> qianchuan_video_performance 生成运营质量分
  -> A/B 档优先进入后续视频解析
```

排序不再只看单日 ROAS，而是使用 `operation_score`：

```text
35% ROI 得分
+ 25% GMV/成交金额得分
+ 20% 数据可信度得分
+ 15% 订单/转化规模得分
+ 5% 点击/展现规模得分
```

低样本会被惩罚：`high` 可信度乘 `1.00`，`medium` 乘 `0.75`，`low` 乘 `0.45`。完整说明见 `docs/QIANCHUAN_ROI_NAS_PRIORITY.md`。

## FastAPI 接口

主要接口：

- `GET /health`：检查本地 API 与数据库基础状态。
- `GET /library-status`：查询视频库统计和待解析数量，给 Open WebUI Tool 使用。
- `POST /sync-videos`：触发扫描素材目录并解析新视频，仅作本地/管理用途，不放入 Open WebUI Tool。
- `GET /videos`：查询已解析视频列表。
- `GET /hot-videos`：按品类返回高潜视频摘要，主要给 Open WebUI Tool 使用。
- `GET /video/{video_id}`：查询单条视频详情。
- `GET /scripts`：查询生成脚本记录。
- `GET /qianchuan/status`：查询本地视频、千川素材、匹配、指标和排序统计。
- `GET /qianchuan/ranking`：按 `operation_score` 查询 NAS/本地视频运营排名；支持 `advertiser_id`、`start_date`、`end_date`、`source_dir`、`seen_after` 过滤。
- `GET /qianchuan/pending-links`：查询需要人工确认的候选匹配。
- `GET /qianchuan/unmatched`：查询未匹配的本地视频和千川素材。
- `GET /video/{video_id}/qianchuan-performance`：查询单条本地视频的千川表现。

## 性能策略

当前采用保守性能优化，不牺牲核心质量：

- OCR 默认最多处理 `MAX_FRAMES_FOR_OCR=10` 张代表帧。
- qwen-vl 默认处理跨全片抽样的 4 张代表帧。
- qwen-vl 输入图默认压缩到长边 `896`。
- qwen-vl 默认输出长度 `VLM_NUM_PREDICT=2048`。
- qwen-vl 输出采用短 JSON schema，减少长证据文本导致的格式漂移。
- Whisper、PaddleOCR、OllamaService 在同一批任务中复用实例。

需要更快时可临时执行：

```bash
MAX_FRAMES_FOR_OCR=6 VLM_IMAGE_LONG_SIDE=768 VLM_NUM_PREDICT=1536 \
.venv/bin/python3 scripts/run_pipeline.py --input-dir ~/Desktop/sc --mode combined
```

需要最高质量时使用默认参数：

```bash
.venv/bin/python3 scripts/run_pipeline.py --input-dir ~/Desktop/sc --mode combined
```

## 当前边界

- 第一版不做 pgvector 向量写入。
- NAS 目录尚未恢复，本地默认仍可使用 Mac 桌面 `sc` 文件夹测试；容器协作默认使用仓库内 `data/input` 挂载目录。
- 千川数据闭环尚未完全验证。
- Open WebUI 中 `qwen3.6:35b-mlx` 出现 `ollama ps UNTIL: Stopping...` 仍需排查，当前不把它归因为本项目解析链路。

## 协作与部署

协作采用 GitHub Flow：

```text
main
  ↑
feature/* / fix/* / chore/* / codex/*
  ↑
Pull Request / review / squash merge
```

本地启动：

```bash
cp .env.example .env
docker compose up -d db api
docker compose run --rm worker python scripts/run_pipeline.py --input-dir /data/input --force --mode combined
```

镜像不包含视频素材、分析产物、数据库数据、Ollama 模型或 Whisper 缓存；这些内容通过 volume、宿主机服务或首次运行时缓存提供。

数据库分库规则：

```text
dev  -> short_video_ai_dev
test -> short_video_ai_test
prod -> short_video_ai_prod
```

本地 Compose 同时用 `COMPOSE_PROJECT_NAME` 隔离容器、网络和 volume，详见 `docs/DATABASES.md`。
