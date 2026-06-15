# HANDOFF

## 当前目标

项目已完成本地 Git、Docker 镜像化、GitHub 远端推送、`main` 主线保护和数据库分库策略，现在进入分支协同开发阶段。

当前重点：

- 人员 1：在 `feature/qianchuan-api-ingestion` 开发千川 API 数据拉取、清洗和入库。
- 人员 2：从最新 `main` 创建 `feature/vector-structured-data`，开发视频解析结构化数据向量化。
- 最终不合并个人开发库的数据卷，而是在集成库重建完整系统。

正式仓库目录：

```text
/Users/mactiantian/Documents/素材爆款脚本迭代
```

GitHub 仓库：

```text
https://github.com/zhu8602/short-video-ai.git
```

## 当前真实状态

- `main` 已作为稳定主线，并已开启保护，不能直接 push。
- 后续所有开发必须走功能分支、提交、push 分支、Pull Request 合入 `main`。
- 当前本机正在人员 1 千川方向分支：`feature/qianchuan-api-ingestion`。
- `.env` 是本机私有配置，不提交。
- 用户已说明当前文档/协同信息已备份并向小组说明，暂不需要我自动提交。

## 已完成能力

- 视频解析主链路已存在：FFmpeg、PySceneDetect、PaddleOCR、Whisper medium、转录清洗、qwen3-vl 多模态分析、PostgreSQL 入库。
- `scripts/run_pipeline.py` 支持扫描素材目录、导入新视频、默认只解析未处理视频，`--force` 可强制重跑。
- FastAPI 服务已存在，入口为 `scripts/start_api.py`，应用为 `api/local_api.py`。
- Open WebUI Tool 模板已存在，并按只读已解析 PostgreSQL 数据的原则设计。
- 第一阶段不引入 pgvector，向量先保留在 `embedding_cache.embedding_vector JSON`。
- Docker 镜像 `short-video-ai:local` 曾构建成功。
- `docker compose config` 已验证通过。
- 本地 Git 仓库、首个干净提交和 GitHub 推送已完成。
- 协同开发文档已建立：
  - `docs/DATABASES.md`
  - `docs/DEV_WORKFLOW.md`
  - `docs/TEAM_COLLABORATION.md`
  - `docs/MAIN_BRANCH_DATABASE_INTEGRATION.md`

## 关键技术决策

- 本地优先，不依赖云端 LLM API。
- 视频解析入库阶段唯一业务理解模型：`qwen3-vl:32b-instruct-q4_K_M`。
- Whisper 只做转录，业务层读取清洗后的 `normalized_text` 或 `video_contents.full_transcript`。
- Open WebUI Tool 只读已解析 PostgreSQL 数据，不触发长视频解析。
- 第一阶段不引入 pgvector，避免增加迁移和调试复杂度。
- Ollama 不打进 Docker 镜像，容器默认通过 `http://host.docker.internal:11434` 访问宿主机 Ollama。
- 视频、日志、分析产物、数据库 volume、模型权重、虚拟环境都不进入 Git。

## 分库策略

数据库按环境和分支隔离：

```text
short_video_ai_dev          # 通用开发库
short_video_ai_qianchuan    # 人员 1：千川 API 入库
short_video_ai_vector       # 人员 2：结构化向量化
short_video_ai_integration  # PR 合并后的集成验证库
```

Docker Compose 必须同时通过两个变量隔离：

```text
COMPOSE_PROJECT_NAME=不同项目名
DB_NAME=不同数据库名
```

仅修改 `DB_NAME` 不够，因为 Docker named volume、容器名、网络仍可能共用。

## 千川分支当前环境

当前千川分支独立环境已启动并初始化成功：

```text
分支：feature/qianchuan-api-ingestion
COMPOSE_PROJECT_NAME=short-video-ai-qianchuan
DB_NAME=short_video_ai_qianchuan
POSTGRES_HOST_PORT=15434
API_PORT=19001
```

已成功执行：

```bash
docker compose up -d db api
docker compose run --rm worker python scripts/init_db.py
```

已创建核心表：

```text
videos
video_contents
video_scenes
video_frames
video_ocr_results
video_transcripts
video_multimodal_analysis
qianchuan_data
product_info
generated_scripts
embedding_cache
```

pgAdmin 连接千川 Docker 库：

```text
Host: localhost
Port: 15434
Maintenance DB: short_video_ai_qianchuan
User: postgres
Password: change-me
```

## 后续开发流程

人员 1 千川 API 分支：

```bash
git switch feature/qianchuan-api-ingestion
git pull --ff-only origin feature/qianchuan-api-ingestion
```

开发完成后：

```bash
git add .
git commit -m "feat: add qianchuan api ingestion"
git push -u origin feature/qianchuan-api-ingestion
```

人员 2 向量化分支：

```bash
git clone https://github.com/zhu8602/short-video-ai.git
cd short-video-ai
cp .env.example .env
git switch -c feature/vector-structured-data
```

建议人员 2 使用独立库：

```text
COMPOSE_PROJECT_NAME=short-video-ai-vector
DB_NAME=short_video_ai_vector
POSTGRES_HOST_PORT=15435
API_PORT=19002
```

## 最终合并方式

不要把人员 1、人员 2 的本地数据库或 Docker volume 直接合并。

正确合并顺序：

1. 两个分支分别提交代码、表结构、初始化脚本、同步脚本和文档。
2. 两个分支分别发 PR 到 `main`。
3. PR 审核后合入 `main`。
4. 从最新 `main` 启动 `short_video_ai_integration` 集成库。
5. 在集成库执行统一建表/迁移。
6. 重跑千川同步任务、视频解析任务、向量化任务。
7. 验证 FastAPI、Open WebUI Tool、脚本生成链路都能读取完整数据。

## 当前待办

- 人员 1 千川 ROI/NAS 优先解析链路已进入可验证状态：
  - 已新增 `services/qianchuan_api_service.py` 和 `services/qianchuan_utils.py`。
  - 已新增 `scripts/sync_qianchuan_api.py`，支持 `accounts`、`shop-advertisers`、`report-config`、`metrics`、`all`。
  - 已新增 `scripts/scan_local_video_names.py`，只扫描本地/NAS 视频文件名，不跑 OCR、Whisper、qwen-vl。
  - 已新增 `scripts/match_qianchuan_videos.py`，支持 `--dry-run`、`--apply`、`--list-pending` 和人工确认。
  - 已新增 `scripts/build_qianchuan_ranking.py`，按 ROI、GMV、可信度、订单和流量规模计算 `operation_score`。
  - 已新增 `scripts/export_qianchuan_ranking.py`，输出 `operation_score`、`priority_band`、`total_pay_amount`、`total_orders`。
  - `api/local_api.py` 已新增 `/qianchuan/status`、`/qianchuan/ranking`、`/qianchuan/pending-links`、`/qianchuan/unmatched`。
  - `docs/QIANCHUAN_ROI_NAS_PRIORITY.md` 已记录千川 ROI 驱动 NAS 优先解析方案。
- 千川 API 当前技术路线：
  - 默认走 `uni_promotion` 全域推广报表接口。
  - 默认主题为 `SITE_PROMOTION_POST_DATA_VIDEO`。
  - 旧 `qianchuan_data` 保留兼容，新流程主要使用 `qianchuan_*` 新表。
  - 如果报表无稳定视频 ID，则用 `advertiser_id + normalized_material_name` 生成稳定 fallback key。
- 已确认 `shop_id=35723387` 可返回 14 个店铺关联投放账户：
  - `1744002440663055`
  - `1774847329091584`
  - `1774847347181580`
  - `1776365305370764`
  - `1797025501265948`
  - `1797025547354316`
  - `1797025568857100`
  - `1797027490979907`
  - `1797027510195355`
  - `1803257927352345`
  - `1805518038800521`
  - `1830277415201034`
  - `1830607431907467`
  - `1852296296908051`
- 已验证 `report-config` 对样本 adv_id 可看到必需字段，包含：
  - `stat_time_day`
  - `roi2_material_video_name`
  - `material_id`
  - `stat_cost_for_roi2`
  - `live_show_count_for_roi2_v2`
  - `live_watch_count_for_roi2_v2`
  - `total_pay_order_count_for_roi2`
  - `total_pay_order_gmv_include_coupon_for_roi2`
  - `total_prepay_and_pay_order_roi2`
- 当前未解决：
  - 2026-05-01 到 2026-06-01、2026-06-01 到 2026-06-11 两个窗口内，14 个 adv_id 接口均成功但指标行数为 0，需要继续找有投放数据的日期窗口，或确认是否需要配置 `QIANCHUAN_ANCHOR_IDS` / 其它必填筛选条件。
  - Docker 镜像可能不是最新源码时，可用旧镜像挂载当前源码验证；正式交付前仍应重新 build。
  - `docs/MAIN_BRANCH_DATABASE_INTEGRATION_副本.md` 是副本，提交前不要加入。
- 2026-06-11 实测补充：
  - 本机 `.env` 已补 `QIANCHUAN_SHOP_ID=35723387`。
  - 本机 `.env` 的 `QIANCHUAN_METRICS_ENDPOINT` 已从旧 `/report/material/get/` 改为 `/report/uni_promotion/data/get/`。
  - `uni_promotion/data/get` 当前要求 `fields` 参数，代码已同时传 `fields`、`dimensions`、`metrics` 做兼容。
  - `--mode all` 已改成优先通过 `QIANCHUAN_SHOP_ID` 拉 14 个 adv_id，避免误把店铺 ID 当投放账户 ID。
  - `scan_local_video_names.py --input-dir /data/input` 实测找到 447 个本地视频，`inserted=0`、`updated=447`。
  - 因千川 materials/metrics 当前为 0，`match_qianchuan_videos.py --dry-run` 结果为 `matched=0`、`pending=0`、`unmatched=447`。
  - `build_qianchuan_ranking.py` 和 `export_qianchuan_ranking.py` 在暂无匹配/指标时可正常结束。
  - 已确认千川后台“素材数据 -> 视频素材 -> 推商品”更贴近 `/open_api/v1.0/qianchuan/report/material/get/`。
  - 该接口参数关键点：`filtering.marketing_goal=VIDEO_PROM_GOODS`、`filtering.material_type=video`，注意 `material_type` 是小写 `video`。
  - 新增 `--mode material-metrics`，用于同步素材分析页的消耗、展现、点击、成交订单、成交金额、支付 ROI。
  - 2026-06-11 实测账户 `1744002440663055`，窗口 `2025-08-01` 到 `2025-09-30` 成功同步 `fetched=129`、`written=129`。
  - 同步后 `qianchuan_video_metrics_daily` 有 129 条，`qianchuan_materials` 有 129 条；素材名暂时为空，素材 ID 已入库。
  - 已新增 `--mode material-names`，优先尝试通过素材详情接口补 `material_info.video_material.title`。
  - 实测同一历史窗口执行 `material-names` 返回 API warning：素材详情接口提示“请检查时间参数是否正确，注意最大查询范围为180天”。脚本已改成不阻塞流程，返回 `fetched=0/written=0/named=0` 并记录 warning。
  - 已新增 `scripts/import_qianchuan_material_names.py`，支持 CSV/Excel 导入 `advertiser_id/material_id/material_name`，并兼容中文表头 `广告主ID/账户ID`、`素材ID/视频ID`、`视频名称/素材名称/文件名`。
  - 已新增候选确认闭环：`match_qianchuan_videos.py --export-candidates` 导出候选 CSV，人工填写 `confirm_status=matched/rejected` 后，用 `--import-confirmed` 写入 `qianchuan_video_links`。
  - 当前数据库状态：`videos=447`、`qianchuan_materials=129`、`materials_named=0`、`qianchuan_video_metrics_daily=129`、`qianchuan_video_links=0`、`latest_stat_date=2025-09-30`。
  - 因 `materials_named=0`，实测候选导出为 447 条，基本都是 `unmatched`；下一步必须先从千川后台导出“素材 ID -> 视频名称”表并导入。
  - 已新增素材评估与学习对照层：
    - 新表 `qianchuan_material_assessments` 保存官方素材评估标签。
    - 新表 `qianchuan_video_learning_samples` 保存模型学习角色和好坏对照分。
    - 新命令 `sync_qianchuan_api.py --mode material-assessments` 尝试调用 `/open_api/2/file/material_attributes/list/`。
    - 新命令 `scripts/build_qianchuan_learning_samples.py` 从已匹配视频、排序结果和评估标签生成 `positive`、`improvement_reference`、`auxiliary_selected` 样本。
    - 新接口 `/qianchuan/learning-samples` 和 `/qianchuan/learning-contrast`。
  - 2026-06-11 实测 `material-assessments` 当前返回 warning：`The advertiser ID is required. Please provide it and retry.`；代码已兼容 GET/POST、`advertiser_id/advertiser_ids` 参数，并将失败记录为 warning，不阻塞主链路。后续还需继续校正官方接口参数或权限。
  - 示例入库结果：
    - `7344911831066624037`: spend `3941.73`、impressions `165062`、clicks `5051`、orders `589`、pay_amount `12042.45`、roas `3.15`
    - `7536015724125700139`: spend `610.87`、impressions `28081`、clicks `884`、orders `82`、pay_amount `1652.95`、roas `2.77`
- 2026-06-12 最新实测补充：
  - 当前本地/NAS 视频源以 WizTree CSV 为准：
    `/Users/mactiantian/Desktop/nas盘扫描文件名test/WizTree_20260612112601.csv`
  - CSV 清理前已备份：
    `/Users/mactiantian/Desktop/nas盘扫描文件名test/WizTree_20260612112601.before_delete_dirs_20260612_130448.csv.bak`
  - 已从 CSV 中删除这些非目标目录层级及子目录记录：`8月10日娱乐`、`春节`、`官旗`、`视频号`、`图文`、`武汉快手椰蓉素材`、`椰蓉包素材片段`。
  - 删除结果：原数据行 `14003`，删除 `1626` 行，剩余 `12377` 行；复查以上 7 个目录层级均为 `0` 条残留。
  - `scripts/scan_local_video_names.py` 已支持 `--csv`，按 WizTree `文件名称` 列读取 Windows UNC 路径，并用最后一级完整视频文件名入库。
  - `scripts/run_qianchuan_video_scoring.py` 已支持 `--local-video-csv`、`--skip-material-metrics-sync`、`--skip-material-names-sync`，可用缓存指标跑完整评分链路。
  - `scripts/match_qianchuan_videos.py` 默认只做严格完整名称匹配和 ID hint；全量相似候选默认关闭，只能用 `--include-similar-candidates` 手动开启。
  - 2026-05-04 到 2026-06-04 窗口已用缓存主链路跑通：
    - CSV 扫描视频文件名：`11128`
    - CSV 不同本地文件名：`10822`
    - 千川素材名库：`1459`
    - 千川不同素材名：`1443`
    - 严格同名候选：`672`
    - 自动唯一 matched：`653`
    - pending：`11`
    - unmatched：`10464`
    - 缓存指标行：`2235`
    - 素材数：`594`
    - 消耗：`11214.56`
    - 成交金额：`25381.39`
    - 订单：`1219`
    - 点击：`12079`
    - 展现：`443022`
    - 最终 ranking：`18` 条
  - 重要解释：`ranking` 只有 18 条不是完全拿不到素材运营数据；库里 5.4-6.4 有 594 个素材的指标，但本轮 CSV 自动匹配出的 653 个本地视频里，只有 18 个素材在该窗口有指标。
  - 当前最佳样例：
    - 文件名：`5月2日小高椰蓉面包剪映 (1).mp4`
    - `material_id=7635227344048078894`
    - 消耗：`107.15`
    - 成交：`91.96`
    - 订单：`5`
    - ROAS：`0.8582`
    - `operation_score=52.6809`
    - `priority_band=C`
    - `data_confidence=high`
  - 当前分支权重设计已按 PDF《权重设计-3秒完播率问题》锁定为 `v4_three_second_signal`：内容吸引力 `45%`、成交结果 `32%`、数据可信度 `15%`、素材诊断 `8%`，其中 3 秒播放率为内容吸引力内 `25%`，不再继续上调。
  - `GET /qianchuan/ranking` 已新增可选过滤参数：`start_date`、`end_date`、`source_dir`、`seen_after`。默认不传参数仍返回全库排序；验证当前 WizTree CSV 批次时应带日期窗口和 `source_dir=/csv/WizTree_20260612112601.csv`，避免混入 `/data/input` 旧扫描结果。
  - PDF 中“前 25% 正样本、后 10% 可提升对照样本”只作为后续学习样本策略记录，本轮不改 `scripts/build_qianchuan_learning_samples.py`。
  - 后续一键脚本仍需继续增强可观测性：千川 API 同步要有分页进度、单接口超时、失败记录、以及 API 慢/空时自动使用数据库缓存继续生成健康报告。
  - 2026-06-12 追加实测 2026-04-01 到 2026-05-01：
    - 使用 WizTree CSV：`/Users/mactiantian/Desktop/nas盘扫描文件名test/WizTree_20260612112601.csv`
    - 一键脚本输出目录：`/Users/mactiantian/Documents/素材爆款脚本迭代/data/qianchuan/nas-csv-20260612-0401-0501-api-score`
    - 千川 `material-metrics` API 同步成功：`fetched=2924`、`written=2924`、`deleted_existing=2924`
    - 数据库窗口指标：`2924` 行，消耗 `8467.34`，成交金额 `19347.35`，订单 `924`
    - CSV 扫描视频文件名：`11128`
    - 严格完整同名自动匹配仍为：`matched=653`、`pending=11`、`unmatched=10464`
    - 但 4.1-5.1 有指标的 `555` 个千川素材名，与当前 CSV 严格完整文件名交集为 `0`
    - 本轮 CSV 批次 ranking 结果：`0` 条；原因是 `matched_links=653` 里没有任何素材在 4.1-5.1 窗口有指标
    - 未过滤旧 `/data/input` 源时，同窗口存在 `3` 条历史 ranking，仅可作临时参考，不能代表当前 CSV 批次
    - 已生成诊断文件：
      - `metric_materials_2026-04-01_2026-05-01.csv`：555 个有指标千川素材名
      - `metric_name_similarity_candidates_2026-04-01_2026-05-01.csv`：每个素材名前 3 个 CSV 相似候选
    - 相似候选不安全，示例：`3月12日F椰蓉卷1.mp4` 最像 `4月12日F椰蓉包1.mp4`、`8月12日F椰蓉包1.mp4` 等，日期/品类均可能错绑；因此未自动导入 `matched`
    - 结论：4.1-5.1 API 指标链路已通，但当前指定 WizTree CSV 缺少这批素材的完整文件名；要生成 CSV 批次排名，需要补充包含这些素材名的 NAS/WizTree CSV，或人工确认诊断 CSV 中的候选后再导入
  - 2026-06-12 追加实测近半年实时 API 全链路：
    - 窗口采用最近 180 天：`2025-12-15` 到 `2026-06-12`
    - 本轮未使用数据库缓存，重新调用千川 `material-metrics` API
    - 执行方式：固定 `--local-video-csv /csv/WizTree_20260612112601.csv`，不传 `--skip-material-metrics-sync`，并设置 `--material-history-months 0` 避免额外重复回填
    - 输出目录：`/Users/mactiantian/Documents/素材爆款脚本迭代/data/qianchuan/nas-csv-20260612-halfyear-api-live`
    - API 同步结果：`fetched=7896`、`written=7896`、`deleted_existing=7293`
    - 指标覆盖：`metric_coverage=enhanced`
    - CSV 扫描视频文件名：`11128`
    - 千川有名素材：`1549`
    - 严格同名候选：`758`
    - 自动唯一 matched：`739`
    - pending：`11`
    - unmatched：`10378`
    - 有指标严格同名候选：`758`
    - 打分构建：`matched_links=739`、`built=739`、`skipped_no_metrics=0`
    - 一键脚本默认导出：`ranking.csv`，`300` 条
    - 追加完整导出：`ranking_full.csv`，`739` 条
    - 当前排名第 1：`8月7日F椰蓉包4.mp4`，`operation_score=57.4094`，`priority_band=C`，消耗 `49868.34`，成交 `129293.84`，订单 `6070`，ROAS `2.5927`，3 秒播放率 `40.9669`
    - 全部 `739` 条当前均为 `C` 档；原因是 v4 权重下最高分未达到 B 档阈值 `60`，不是链路失败
    - 运行期间未出现数据库锁死；DB 侧无明显锁等待
  - 2026-06-12 追加优化：
    - 未改变 PDF/v4 权重比例，只加固导出、API 防误用和回归测试。
    - `ranking.csv`、`ranking_full.csv` 的 `scoring_detail_json`、`auxiliary_labels_json` 等嵌套字段现在会以标准 JSON 字符串写入 CSV，可直接用 `json.loads` 复验。
    - `GET /qianchuan/ranking` 返回新增 `scope_complete` 和 `warnings`；未同时传 `advertiser_id/start_date/end_date/source_dir` 时会提示可能混入不同日期窗口或扫描源。
    - 新增 `GET /qianchuan/ranking-scopes`，用于列出当前库里已有的排名作用域：`advertiser_id`、日期窗口、`source_dir`、行数、最高分、更新时间。
    - 新增 `tests/test_qianchuan_regressions.py`，覆盖 v4 权重常量、Risk 只来自低质/搬运/违规、严格完整文件名唯一匹配、同名多路径 pending、相似名默认不自动绑定、CSV JSON 可解析。
    - 已用当前近半年批次重新导出临时校验文件 `ranking_full_jsonfix_check.csv`，确认 `739` 条 `scoring_detail_json` 均可解析，前 5 名和 `v4_three_second_signal` 版本不变。
  - 2026-06-12 追加评分 v5 与近三个月验证：
    - 按用户最新决策，素材诊断 `8%` 从总分中移除；总分只保留内容吸引力、成交结果、数据可信度，并把原始 `45/32/15` 归一到 `100%`。
    - `Risk` 不再扣分、不封顶、不影响 `priority_band`，只保留 `risk_excluded` 诊断信息。
    - 版本号更新为 `v5_no_quality_calibrated_80`。
    - 新增字段：`raw_operation_score`、`score_calibration_multiplier`。`raw_operation_score` 保留底层权重算法得分，排序基础不变；`operation_score` 改为运营校准分。
    - 当前校准策略为 `raw_ratio_floor_to_target`：同批次最高原始分低于 `80` 时，对有效非零素材按 `operation_score = 45 + (80 - 45) * raw_operation_score / top_raw_operation_score` 把第一名校准到 `80`，其他素材按原始分相对第一名落在 `45-80` 区间；原始分为 `0` 仍为 `0`。
    - 匹配规则按用户更正保持原样：本地完整文件名与千川素材名完全一致，且本地唯一、千川唯一时自动 `matched`；不增加“规范名”限制。
    - 本轮未补/未跑单元测试；只执行编译检查和近三个月链路验证。
    - 验证窗口：`2026-03-12` 到 `2026-06-12`
    - 输出目录：`/Users/mactiantian/Documents/素材爆款脚本迭代/data/qianchuan/nas-csv-20260612-0312-0612-calibrated`
    - 千川 API 同步遇到系统级限流 `40100`，脚本使用数据库缓存指标继续评分；缓存指标 `5159` 行，消耗 `19681.9`，成交 `44728.74`，订单 `2143`
    - CSV 扫描：`11128`
    - 自动完整同名匹配：`matched=739`、`pending=11`、`unmatched=10378`
    - 本窗口有指标并打分：`18` 条；`ranking.csv` 和 `ranking_full.csv` 均为 `18` 条
    - 当前第 1：`5月2日小高椰蓉面包剪映 (1).mp4`，`raw_operation_score=52.914`，`score_calibration_multiplier=1.5119`，`operation_score=80.0`，`priority_band=A`
    - 当前前 5 运营分：`80.0`、`64.2653`、`62.5857`、`61.8796`、`61.6903`；不是只校准第一名，整批都按相同运营认知区间重算。
    - API `GET /qianchuan/ranking?...start_date=2026-03-12&end_date=2026-06-12&source_dir=/csv/WizTree_20260612112601.csv` 已返回新字段与 v5 版本号。
  - 2026-06-13 近半年 v5 打分表已生成：
    - 验证窗口：`2025-12-15` 到 `2026-06-12`，共 `180` 天。
    - 输出目录：`/Users/mactiantian/Documents/素材爆款脚本迭代/data/qianchuan/nas-csv-20260613-halfyear-v5`
    - 千川实时同步返回 `access_token已过期`，本轮使用数据库缓存指标继续评分；缓存指标 `7896` 行，消耗 `173814.06`，成交 `472032.7`，订单 `22554`。
    - CSV 扫描：`11128`；自动完整同名匹配：`matched=739`、`pending=11`、`unmatched=10378`。
    - 打分构建：`matched_links=739`、`built=739`、`skipped_no_metrics=0`。
    - `ranking.csv` 和 `ranking_full.csv` 均输出 `739` 条，版本为 `v5_no_quality_calibrated_80`，校准策略为 `raw_ratio_floor_to_target`。
    - 档位分布：`A=1`、`B=70`、`C=668`，无 `Risk` 档位。
    - 当前第 1：`8月7日F椰蓉包4.mp4`，`raw_operation_score=58.0537`，`operation_score=80.0`，消耗 `49868.34`，成交 `129293.84`，订单 `6070`，ROAS `2.5927`，3 秒播放率 `40.9669`。
- 人员 2：从最新 `main` 创建向量化分支，使用独立 `short_video_ai_vector` 数据库。
- 集成阶段：建立 `short_video_ai_integration`，验证千川数据 + 视频结构化数据 + 向量化结果能组合查询。

## 千川链路推荐验证命令

如当前镜像已是最新源码，优先用 Compose：

```bash
docker compose run --rm worker python scripts/init_db.py
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode shop-advertisers
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode report-config --advertiser-id 1744002440663055
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode metrics --advertiser-id 1744002440663055 --start-date 2026-05-01 --end-date 2026-06-01
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode material-metrics --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode material-names --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30
docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode material-assessments --advertiser-id 1744002440663055
docker compose run --rm worker python scripts/import_qianchuan_material_names.py --input /app/data/qianchuan/material_names.csv
docker compose run --rm worker python scripts/scan_local_video_names.py --input-dir /data/input
docker compose run --rm worker python scripts/match_qianchuan_videos.py --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30 --export-candidates /app/data/qianchuan/candidates.csv
docker compose run --rm worker python scripts/match_qianchuan_videos.py --import-confirmed /app/data/qianchuan/candidates.csv
docker compose run --rm worker python scripts/build_qianchuan_ranking.py --start-date 2025-08-01 --end-date 2025-09-30
docker compose run --rm worker python scripts/build_qianchuan_learning_samples.py --advertiser-id 1744002440663055 --start-date 2025-08-01 --end-date 2025-09-30
docker compose run --rm worker python scripts/export_qianchuan_ranking.py --top 100
```

当前推荐的近三个月 v5 校准验证命令，以 WizTree CSV 为本地视频源；会优先请求千川 API，遇到系统限流时使用数据库缓存指标继续评分：

```bash
docker run --rm --network short-video-ai-qianchuan_default --env-file .env \
  -v "/Users/mactiantian/Documents/素材爆款脚本迭代:/app" -w /app \
  -v "/Users/mactiantian/Desktop/nas盘扫描文件名test:/csv:ro" \
  -e DB_HOST=db -e DB_PORT=5432 \
  -e DB_NAME=short_video_ai_qianchuan \
  -e DB_USER=postgres -e DB_PASSWORD=change-me \
  short-video-ai:local python scripts/run_qianchuan_video_scoring.py \
  --advertiser-id 1744002440663055 \
  --start-date 2026-03-12 \
  --end-date 2026-06-12 \
  --local-video-csv /csv/WizTree_20260612112601.csv \
  --export-dir /app/data/qianchuan/nas-csv-20260612-0312-0612-calibrated \
  --material-history-months 0 \
  --top 300
```

历史 v4 缓存主链路验证命令，不实时请求千川 API：

```bash
docker compose run --rm \
  -v "/Users/mactiantian/Desktop/nas盘扫描文件名test:/csv:ro" \
  worker python scripts/run_qianchuan_video_scoring.py \
  --advertiser-id 1744002440663055 \
  --start-date 2026-05-04 \
  --end-date 2026-06-04 \
  --local-video-csv /csv/WizTree_20260612112601.csv \
  --export-dir /app/data/qianchuan/nas-csv-20260612-0504-0604-v4-cache-verify \
  --skip-material-metrics-sync \
  --skip-material-names-sync \
  --material-history-months 0 \
  --top 100
```

当前批次 API 查询建议：

```bash
curl "http://localhost:19001/qianchuan/ranking?advertiser_id=1744002440663055&start_date=2026-03-12&end_date=2026-06-12&source_dir=/csv/WizTree_20260612112601.csv&limit=20"
```

如镜像未重建但容器网络和数据库已在跑，可临时用旧镜像挂载源码：

```bash
docker run --rm --network short-video-ai-qianchuan_default --env-file .env \
  -v "/Users/mactiantian/Documents/素材爆款脚本迭代:/app" -w /app \
  -e DB_HOST=db -e DB_PORT=5432 \
  -e DB_NAME=short_video_ai_qianchuan \
  -e DB_USER=postgres -e DB_PASSWORD=change-me \
  short-video-ai:local python scripts/sync_qianchuan_api.py --mode shop-advertisers
```

## 注意事项

- 当前工作区有未跟踪文档和一个重复副本文件，提交前要检查 `git status --short`。
- 如看到 `docs/.DS_Store` 或 `docs/MAIN_BRANCH_DATABASE_INTEGRATION_副本.md`，它们不应进入提交。
- `main` 受保护时，直接执行 `git push origin main` 会失败，这是正常的。
- 如果本机 PostgreSQL 已占用 `5432`，Docker PostgreSQL 继续使用分支专属宿主机端口，例如千川分支的 `15434`。
