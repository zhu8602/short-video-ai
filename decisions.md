# 技术决策记录

## 2026-06-06：采用“文件即记忆”的项目恢复机制

**决策**：建立 `bootstrap_prompt.md`、`core_rules.md`、`ARCHITECTURE.md`、`HANDOFF.md`、`decisions.md` 作为长期项目记忆。

**原因**：聊天上下文会被压缩、丢失或污染；长期项目必须以文件作为可靠记忆。

**影响**：新会话先执行 `bootstrap_prompt.md`，AI 先读项目文件再继续工作。

## 2026-06-06：解析阶段唯一业务理解模型使用 qwen3-vl

**决策**：视频解析入库阶段只用 `qwen3-vl:32b-instruct-q4_K_M` 做业务理解。

**原因**：视频解析需要视觉理解能力；`qwen3.6:35b-mlx` 是文本/对话模型，不应替代视觉模型分析画面。

**影响**：`qwen3.6:35b-mlx` 可用于 Open WebUI 对话和脚本生成，但不参与 `scripts/analyze_videos.py` 的主解析入库流程。

## 2026-06-06：Whisper 只做转录，业务层读取清洗文本

**决策**：`video_transcripts.full_text` 保留 Whisper 原文，`video_transcripts.normalized_text` 保存清洗后文本，`video_contents.full_transcript` 使用清洗后文本。

**原因**：Whisper 原文可能有错别字、繁体、无标点；业务分析和 Open WebUI 需要可读、稳定、可复用的文本。

**影响**：所有给 Open WebUI 和脚本生成使用的转录内容应优先读取 `normalized_text` 或 `video_contents.full_transcript`。

## 2026-06-06：第一版不做 pgvector 向量写入

**决策**：当前阶段不实现 pgvector 或向量数据库写入。

**原因**：当前优先级是解析、入库、FastAPI 查询、Open WebUI 调用稳定；向量检索会增加依赖、迁移和调试复杂度。

**影响**：保留 `embedding_cache` 等兼容表结构，但不作为当前主线任务推进。

## 2026-06-06：默认只解析新视频

**决策**：`scripts/run_pipeline.py` 默认只处理数据库中未分析的视频。

**原因**：避免重复消耗 Whisper、OCR、qwen-vl 推理时间。

**影响**：已分析视频需要使用 `--force` 才会重跑。

## 2026-06-06：性能优化采取保守策略

**决策**：不换主模型，不删除核心字段，通过代表帧抽样、图片压缩、模型实例复用提升速度。

**原因**：用户更看重解析质量和稳定性，速度优化不能破坏关键分析字段。

**影响**：默认参数为 `MAX_FRAMES_FOR_OCR=10`、`VLM_IMAGE_LONG_SIDE=896`、`VLM_NUM_PREDICT=2048`；需要更快时可用环境变量临时下调。

## 2026-06-06：Open WebUI Tool 只读已解析数据

**决策**：Open WebUI Tool 不触发视频解析，只查询 PostgreSQL 中已经完成的解析结果。

**原因**：单条视频解析约数分钟，放在聊天工具调用链里会造成长等待、超时和模型上下文体验变差。

**影响**：`openwebui_tool_template.py` 只保留只读查询方法；新视频解析从终端或 worker 运行 `scripts/run_pipeline.py`。

## 2026-06-09：采用本地 Git + Docker Compose 协同开发基线

**决策**：正式仓库先整理为本地 Git 主线，不依赖 GitHub CLI；容器化使用 Docker Compose 提供 PostgreSQL、API、worker 和可选 UI 服务。

**原因**：当前目标是让其他人拉取源码后能复现环境，并建立主线/分支协同；远端 GitHub URL 后续再绑定。

**影响**：虚拟环境、日志、视频、模型和分析产物不进仓库；Ollama 默认作为宿主机外部服务，通过 `host.docker.internal` 访问。

## 2026-06-09：数据库按环境分库，Compose 项目名同步隔离

**决策**：本地开发默认使用 `short_video_ai_dev`，测试使用 `short_video_ai_test`，生产使用 `short_video_ai_prod`；Docker Compose 同时通过 `COMPOSE_PROJECT_NAME` 隔离容器、网络和 volume。

**原因**：多人协作和分支测试不能共用同一个数据库或 volume；仅改 `DB_NAME` 不足以隔离 Docker named volume。

**影响**：`.env` 必须同时配置 `COMPOSE_PROJECT_NAME` 与 `DB_NAME`。本机 PostgreSQL 已占用 `5432` 时，默认宿主机端口使用 `15432`。
