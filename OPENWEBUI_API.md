# Open WebUI Local API 接入说明

## 目标架构

```text
/Users/mactiantian/Desktop/sc 新视频
        ↓
scripts/run_pipeline.py 扫描、导入、解析
        ↓
PostgreSQL: videos / video_contents / generated_scripts
        ↓
FastAPI: api/local_api.py
        ↓
Open WebUI Tool 调用 http://127.0.0.1:9000
```

FastAPI 只负责本地数据服务层：

- 触发扫描与解析新视频
- 查询 PostgreSQL 中已经写入的关键解析数据
- 按品类、Hook 分、ROAS 等字段聚合高潜视频
- 给 Open WebUI 返回适合模型阅读的文本摘要

## 当前增强解析架构

第一版增强解析不写入向量数据库，暂不启用 pgvector。

当前解析链路：

```text
FFmpeg 基础媒体处理
        ↓
PySceneDetect 镜头/场景切分
        ↓
FFmpeg 抽取场景关键帧
        ↓
PaddleOCR 识别画面字幕/包装/贴纸文字
        ↓
Whisper 本地模型转录口播
        ↓
qwen3-vl:32b-instruct-q4_K_M 统一理解画面 + OCR + 口播
        ↓
PostgreSQL 写入结构化结果
```

注意：解析阶段已经不再调用 `qwen3.6:35b-mlx`。Whisper 只负责转录，qwen3-vl 是唯一的业务理解模型。

## 首次安装依赖

在项目根目录执行：

```bash
cd ~/Documents/Codex/2026-06-02/files-mentioned-by-the-user-pasted-2
.venv/bin/pip install -r requirements.txt
```

本轮 Codex 已把以下依赖写入 `requirements.txt`：

- `fastapi`
- `uvicorn`
- `scenedetect`
- `opencv-python`
- `paddlepaddle`
- `paddleocr`

说明：这里使用纯 Python 版 `uvicorn`，不使用 `uvicorn[standard]`，避免某些 macOS/Python 环境下 `httptools` 没有匹配安装包导致依赖解析失败。

## 启动本地 API

```bash
cd ~/Documents/Codex/2026-06-02/files-mentioned-by-the-user-pasted-2
.venv/bin/python3 scripts/start_api.py --host 0.0.0.0 --port 9000
```

本机访问：

```text
http://127.0.0.1:9000
```

局域网或 Tailscale 访问时，把 `127.0.0.1` 换成这台 Mac 的局域网 IP 或 Tailscale IP。

## API 接口

### 健康检查

```bash
curl http://127.0.0.1:9000/health
```

返回数据库视频数、解析数、脚本数等基础状态。

### 扫描并解析新视频

```bash
curl -X POST http://127.0.0.1:9000/sync-videos \
  -H "Content-Type: application/json" \
  -d '{"input_dir":"/Users/mactiantian/Desktop/sc","force":false,"mode":"combined"}'
```

说明：

- `force=false`：只解析新视频和未解析视频
- `force=true`：重跑所有视频
- `mode=combined`：视觉 + 语音
- `mode=audio`：只跑 Whisper + 文案分析
- `mode=vision`：只跑 qwen3-vl 视觉分析

### 查询已解析视频

```bash
curl "http://127.0.0.1:9000/videos?category=面包&limit=20"
```

返回结构化 JSON，包括：

- `video_id`
- `file_name`
- `full_transcript`
- `key_phrases`
- `selling_points`
- `tone_style`
- `hook_quality`
- `roas`

### 给 Open WebUI 获取高潜视频摘要

```bash
curl "http://127.0.0.1:9000/hot-videos?category=面包&limit=5"
```

默认返回纯文本，适合 Open WebUI Tool 直接 `return r.text`。

如果需要 JSON：

```bash
curl "http://127.0.0.1:9000/hot-videos?category=面包&limit=5&format=json"
```

### 查询单条视频详情

```bash
curl http://127.0.0.1:9000/video/1
```

### 查询已生成脚本

```bash
curl "http://127.0.0.1:9000/scripts?limit=10"
```

## Open WebUI Tool 模板

项目里已生成：

```text
openwebui_tool_template.py
```

本机版默认调用：

```text
http://127.0.0.1:9000
```

如果 Open WebUI 运行在另一台机器或容器里，把模板中的 `127.0.0.1` 改成：

```text
http://你的Mac-Tailscale-IP:9000
```

## 推荐使用流程

1. 把新视频放入 `/Users/mactiantian/Desktop/sc`
2. 调用 `/sync-videos` 解析新视频，结果会写入 `videos`、`video_contents`、`video_scenes`、`video_frames`、`video_ocr_results`、`video_transcripts`、`video_multimodal_analysis`
3. Open WebUI Tool 调用 `/hot-videos`
4. Ollama 模型基于返回的本地解析数据做爆款脚本分析

如果 Open WebUI Tool 的 timeout 是 30 秒，不建议让 Tool 直接调用 `/sync-videos`，因为视频解析通常超过 30 秒。推荐先手动或定时跑 `/sync-videos`，Open WebUI 只调用 `/hot-videos` 读取已解析结果。
