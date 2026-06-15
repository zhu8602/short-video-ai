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

## 2026-06-09：GitHub main 开启保护，后续采用功能分支 + PR

**决策**：GitHub 远端已建立，`main` 作为稳定主线并开启保护；后续不直接推送 `main`，所有开发从最新 `main` 切出功能分支，完成后推送分支并通过 Pull Request 合入。

**原因**：多人协同时需要保护稳定主线，避免个人本地改动直接覆盖可运行基线。

**影响**：分支命名约定为 `feature/*`、`fix/*`、`chore/*`、`codex/*`。常用流程为 `git switch main`、`git pull --ff-only origin main`、`git switch -c feature/xxx`、开发提交、`git push -u origin feature/xxx`，然后在 GitHub 创建 PR。

## 2026-06-09：千川 API 入库与结构化向量化并行开发

**决策**：当前进入双分支协同阶段：人员 1 负责 `feature/qianchuan-api-ingestion`，实现千川 API 数据拉取、清洗和入库；人员 2 从最新 `main` 创建 `feature/vector-structured-data`，实现视频解析结构化数据的向量化与检索准备。

**原因**：千川投放数据和视频内容向量化是两条相对独立链路，拆分开发能降低冲突、提高效率。

**影响**：两条分支都必须保持可重复初始化数据库结构，不依赖个人本机已有数据；合并前需要在集成库验证完整链路。

## 2026-06-09：开发库不做物理合并，最终以代码、表结构和可重复任务集成

**决策**：不同开发分支的数据库不直接物理合并，不复制个人 Docker volume；最终合并的是代码、模型定义、SQL/迁移脚本、初始化脚本和可重复执行的数据任务。

**原因**：开发库中可能包含临时数据、重复数据、本机路径和调试脏数据，直接合库风险高且不可复现。

**影响**：最终完整系统在 `short_video_ai_integration` 集成库重建：先从 `main` 合入各功能 PR，再执行统一建表/迁移、千川同步任务、视频解析任务和向量化任务，验证 API 与工具查询正常。

## 2026-06-09：千川分支独立 Docker 数据库已启动并初始化

**决策**：千川 API 分支使用独立 Compose project 和独立数据库，避免与主开发库、向量化分支互相污染。

**原因**：千川 API 开发会频繁调试入库字段、同步状态和数据清洗逻辑，必须隔离容器、网络、volume 和数据库名。

**影响**：当前千川环境为 `COMPOSE_PROJECT_NAME=short-video-ai-qianchuan`、`DB_NAME=short_video_ai_qianchuan`、`POSTGRES_HOST_PORT=15434`、`API_PORT=19001`；`docker compose up -d db api` 与 `docker compose run --rm worker python scripts/init_db.py` 已成功，核心业务表已创建。

## 2026-06-11：千川 ROI 数据先筛 NAS 视频，再进入重解析

**决策**：千川分支第一阶段不盲目解析全部 NAS 视频，而是先通过千川全域推广报表获取视频素材维度运营指标，再用本地/NAS 文件名与千川视频素材名或素材 ID 做保守匹配，生成 `operation_score` 和 A/B/C 优先级。

**原因**：视频解析链路包含 OCR、Whisper 和 qwen-vl，成本高且耗时。只看 ROAS 容易被低消耗小样本误导，因此排序必须综合 ROI、GMV/成交金额、消耗、订单/转化规模、点击/展现规模和数据可信度。

**影响**：千川指标同步默认使用 `SITE_PROMOTION_POST_DATA_VIDEO` 数据主题和 `uni_promotion` 报表接口。数据接口需要传 `fields`，代码同时保留 `dimensions`、`metrics` 做兼容。核心表为 `qianchuan_materials`、`qianchuan_video_metrics_daily`、`qianchuan_video_links`、`qianchuan_video_performance`、`qianchuan_sync_runs`。后续 qwen/向量阶段优先消费 A/B 档视频，C 档和 unmatched 默认暂缓。

## 2026-06-11：素材分析页运营指标改走 report/material/get

**决策**：千川后台“素材数据 -> 视频素材 -> 推商品”页面对应的数据，优先用 `/open_api/v1.0/qianchuan/report/material/get/` 同步，而不是只依赖 `uni_promotion/data/get`。

**原因**：`uni_promotion` 主题字段齐全但在当前账号和日期窗口返回 0 行；`report/material/get` 使用 `marketing_goal=VIDEO_PROM_GOODS` 和 `material_type=video` 后，已实测能返回截图中素材 ID 维度的消耗、展现、点击、成交订单、成交金额和支付 ROI。

**影响**：新增 `material-metrics` 同步模式。该接口返回聚合窗口指标，当前写入 `qianchuan_video_metrics_daily.stat_date=end_date`，`raw_json` 保留 `report_start_date` 和 `report_end_date` 追溯统计窗口。

## 2026-06-11：素材 ID 到本地视频名采用 API 优先、CSV 人工确认兜底

**决策**：第一阶段不强制历史视频重命名。先用 `material-metrics` 拿到 `material_id + ROI/消耗/成交`，再用 `material-names` 尝试补 `material_info.video_material.title`；API 补不到时，用后台导出的 `advertiser_id/material_id/material_name` CSV 或 Excel 补名。最终通过候选 CSV 的 `confirm_status=matched/rejected` 写入 `qianchuan_video_links`。

**原因**：当前 `1744002440663055` 已拿到 129 条历史素材指标，但素材详情接口对历史窗口返回“最大查询范围为180天”相关错误，不能依赖 API 自动补齐旧素材名。本地视频存在大量同批变体，模糊匹配容易错绑，所以必须人工确认兜底。

**影响**：新增 `--mode material-names`、`scripts/import_qianchuan_material_names.py`、`match_qianchuan_videos.py --export-candidates/--import-confirmed`。自动 `matched` 只允许“文件名包含素材 ID”和“本地归一化文件名与千川素材名唯一完全一致”；其它相似命中进入 `pending`。

## 2026-06-11：新增优质/可提升素材对照学习层

**决策**：在 ROI 排序之外新增千川官方素材评估标签层和模型学习样本层。主学习目标是 `high_quality -> positive` 与 `improvable -> improvement_reference` 的好坏对照；`low_quality`、`copied`、`first_publish` 等其它标签作为辅助学习维度保留。

**原因**：只按运营分筛视频只能知道“谁表现好”，不能告诉模型“可提升素材差在哪里”。优质与可提升的对照样本能让后续 qwen/向量阶段同时学习好脚本设计和待优化脚本设计。

**影响**：新增 `qianchuan_material_assessments`、`qianchuan_video_learning_samples`、`sync_qianchuan_api.py --mode material-assessments`、`scripts/build_qianchuan_learning_samples.py`、`/qianchuan/learning-samples`、`/qianchuan/learning-contrast`。实测新版评估标签接口当前仍返回 advertiser ID 参数相关 warning，脚本已容错，不阻塞现有 ROI 排序链路。

## 2026-06-12：千川素材映射改为严格完整文件名匹配

**决策**：千川素材与本地/NAS 视频第一阶段不再要求本地文件名带 `material_id`，主规则改为“本地视频完整文件名 == 千川后台素材名 `material_name`”才自动 `matched`。

**原因**：用户确认本地历史素材大多不是按千川 ID 命名，但大量文件名与千川素材名完全一致。用完整名称匹配能直接利用现有 NAS 文件名资产，同时避免相似名称、多版本、括号编号等场景错绑。

**影响**：本地文件名与千川素材名完整一致，且本地唯一、千川唯一时自动 `matched`；本地同名或千川同名多条时进入 `pending`；名称相似但不完全一致默认不自动绑定。全量相似度扫描默认关闭，只能用 `--include-similar-candidates` 作为可选慢任务开启。

## 2026-06-12：NAS/WizTree CSV 作为本地视频源

**决策**：系统支持直接读取 WizTree 导出的 NAS 扫描 CSV，不必先把 4T NAS 视频真实挂载进 Docker 或全量扫描内容。

**CSV 来源**：

```text
/Users/mactiantian/Desktop/nas盘扫描文件名test/WizTree_20260612112601.csv
```

**CSV 解析规则**：CSV 是 UTF-8 BOM，第一行是 WizTree 说明，第二行才是表头；使用 `文件名称` 列；`文件名称` 是 Windows UNC 完整路径；用 `PureWindowsPath(full_path).name` 提取最后一级文件名；只保留 `.mp4`、`.mov`、`.m4v`、`.avi`、`.mkv`、`.flv`、`.webm`。

**影响**：本地视频身份以完整文件名 `file_name_key` 参与千川素材名匹配；`file_instance_key` 后续可用完整路径 + 文件大小 + 修改时间生成轻量 hash；`content_hash` 不做默认全量计算，避免 4T NAS 扫描过慢。

## 2026-06-12：权重设计采用 v4 三秒信号强化版

**决策**：`operation_score` 固化为 `v4_three_second_signal`：内容吸引力 45%、成交结果 32%、数据可信度 15%、素材诊断 8%。其中 3 秒播放率权重锁定为内容吸引力内的 25%，不再上调。

**原因**：3 秒播放率最接近短视频开头钩子能力，对后续脚本学习价值最高；但超过 25% 会让系统过度偏向强开头、标题党或强刺激素材，压低 ROAS、GMV、订单稳定性的判断。

**影响**：最终排序不能只看 3 秒播放率，而要同时满足 3 秒高、完播好、点击好、ROAS/GMV 不差。低质、搬运、违规素材继续排除。PDF 中“前 25% 正样本、后 10% 可提升对照样本”作为后续学习样本策略记录，本轮不改 `scripts/build_qianchuan_learning_samples.py`。

## 2026-06-12：5.4-6.4 缓存主链路验证已跑通

**决策**：当前分支的千川/NAS 验证优先使用缓存主链路：用已有千川缓存指标和素材名，配合 WizTree CSV 重新扫描、匹配、评分和导出，不在验证中强依赖实时千川 API。

**验证窗口**：

```text
2026-05-04 ~ 2026-06-04
advertiser_id=1744002440663055
```

**关键结果**：CSV 扫描视频文件名 11128 个；千川素材名库 1459 条；严格同名候选 672 个；自动唯一 `matched` 653 个；`pending` 11 个；`unmatched` 10464 个；缓存指标 2235 行；最终 ranking 18 条。

**影响**：`ranking` 只有 18 条不代表拿不到运营数据，而是 653 个 matched 素材里只有 18 个在该日期窗口有指标。当前 `v4_three_second_signal` 最佳样例为 `5月2日小高椰蓉面包剪映 (1).mp4`，`operation_score=52.6809`、`priority_band=C`、`data_confidence=high`。

## 2026-06-12：千川 ranking API 增加窗口和来源过滤

**决策**：`GET /qianchuan/ranking` 保留旧的默认全库排序行为，同时新增可选过滤参数：`advertiser_id`、`start_date`、`end_date`、`source_dir`、`seen_after`。

**原因**：同一素材可能因为 `/data/input` 扫描和 WizTree CSV 扫描生成不同 `video_id`，历史窗口和旧算法 performance 也会共存。没有过滤时，Open WebUI 或 API 冒烟容易读到旧目录/旧窗口的排序结果。

**影响**：验证当前 WizTree CSV 批次时，应带上日期窗口与 `source_dir=/csv/WizTree_20260612112601.csv`；旧调用不传过滤参数仍兼容。

## 2026-06-12：排名导出与 API 查询增加可复验保护

**决策**：不改变 `v4_three_second_signal` 权重本身，先加固排名结果的可复验性和防误用能力：CSV 导出中的嵌套字段统一写成标准 JSON 字符串；`GET /qianchuan/ranking` 返回 `scope_complete` 与 `warnings`；新增 `GET /qianchuan/ranking-scopes` 列出已有排名作用域。

**原因**：近半年验证说明主链路已能跑通，但导出的 `scoring_detail_json` 原先是 Python dict 文本，外部脚本/BI 工具无法直接按 JSON 解析；同时默认 ranking 查询仍可能混入其它日期窗口或扫描源。当前阶段应先提升验收稳定性，而不是在未完成人工 Top 30 复核前继续调权重。

**影响**：`ranking.csv`、`ranking_full.csv` 可直接用 `json.loads` 解析 `scoring_detail_json`；API 调用者可以先查 `/qianchuan/ranking-scopes`，再带完整 `advertiser_id/start_date/end_date/source_dir` 查询目标批次。新增回归测试守住 v4 权重、严格同名匹配、Risk 规则和 CSV JSON 契约。

## 2026-06-12：评分升级为 v5 去素材诊断占比并校准到 80

**决策**：`operation_score` 更新为 `v5_no_quality_calibrated_80`。素材诊断不再参与总分占比；总分只由内容吸引力、成交结果、数据可信度构成，按原始 `45/32/15` 比例归一化到 100%。`Risk` 不再扣分、不封顶、不影响 A/B/C 档位，只保留 `risk_excluded` 诊断字段。

**原因**：当前系统的素材诊断标签几乎都是 `unknown`，8% 占比对排序没有实际区分价值；同时原始绝对分会让第一名只有 50 多分，和运营认知不一致。校准到 80 能保留排序相对关系，同时让“当前批次第一名”进入合理的运营优先级区间。

**影响**：新增 `raw_operation_score` 和 `score_calibration_multiplier` 字段。`raw_operation_score` 仍是底层权重算法得分，排序基础不变；`operation_score` 是展示给运营使用的校准分。每个广告主、日期窗口、本地来源批次内，如果最高原始分低于 80，则对有效非零素材采用 `operation_score = 45 + (80 - 45) * raw_operation_score / top_raw_score`，把第一名校准到 80，其他素材按原始分相对第一名落在 45 到 80 之间；原始分为 0 时仍为 0；如果最高原始分已高于 80，则不下调。严格完整文件名唯一匹配规则保持不变，未加入规范名限制。

## 2026-06-12：近三个月校准版验证完成

**决策**：使用 WizTree CSV 对 `2026-03-12 ~ 2026-06-12` 近三个月窗口做匹配映射与排名验证。本轮不重建镜像、不拉 Whisper/torch/NVIDIA 依赖，不补/不跑单元测试。

**结果**：千川 API 因系统级限流返回 `40100`，一键脚本自动使用数据库缓存指标继续评分。CSV 扫描 `11128` 个视频；严格完整文件名自动 `matched=739`，`pending=11`，`unmatched=10378`；当前窗口有指标候选 `18` 条，`ranking.csv` 和 `ranking_full.csv` 均输出 `18` 条。

**影响**：当前第一名为 `5月2日小高椰蓉面包剪映 (1).mp4`，`raw_operation_score=52.914`，`score_calibration_multiplier=1.5119`，`operation_score=80.0`，`priority_band=A`，版本号为 `v5_no_quality_calibrated_80`。校准策略为 `raw_ratio_floor_to_target`，前五名运营分为 `80.0`、`64.2653`、`62.5857`、`61.8796`、`61.6903`；这说明不是只把第一名拉到 80，而是整批按同一运营认知区间校准，同时保留原始分用于解释和复验。
