# 千川 ROI 驱动 NAS 视频优先解析方案

## 目标

第一阶段只做一件事：

```text
千川运营数据
  -> 视频素材名/素材 ID
  -> 本地或 NAS 视频文件名
  -> 自动匹配
  -> 运营质量排序
  -> 决定哪些视频优先进入后续解析
```

本阶段不做向量、不做 qwen 样本理解、不做视频内容解析。NAS 层只读取文件名，避免把 OCR、Whisper、qwen-vl 资源浪费在没有运营验证的视频上。

## 当前 API 链路

默认使用千川全域推广报表接口：

```text
QIANCHUAN_REPORT_CONFIG_ENDPOINT=/open_api/v1.0/qianchuan/report/uni_promotion/config/get/
QIANCHUAN_METRICS_ENDPOINT=/open_api/v1.0/qianchuan/report/uni_promotion/data/get/
QIANCHUAN_REPORT_DATA_TOPIC=SITE_PROMOTION_POST_DATA_VIDEO
```

旧素材报表接口在当前账号角色下可能返回账号或角色不匹配错误，所以不作为第一优先。

数据拉取顺序：

```mermaid
flowchart TD
    A["shop_id"] --> B["shop-advertisers"]
    B --> C["adv_id 列表"]
    C --> D["report-config 校验字段"]
    D --> E["uni_promotion data 拉取每日指标"]
    E --> F["qianchuan_materials / qianchuan_video_metrics_daily"]
```

当前数据接口请求会同时传 `fields`、`dimensions` 和 `metrics`。其中 `fields` 是实测必需参数，内容为维度字段和指标字段的合集；`dimensions`、`metrics` 保留用于兼容接口文档和后续排查。

补充实测：千川后台“数据 -> 素材数据 -> 视频素材 -> 推商品”页面更贴近素材分析报表接口：

```text
/open_api/v1.0/qianchuan/report/material/get/
```

该接口使用 `filtering.marketing_goal=VIDEO_PROM_GOODS`、`filtering.material_type=video`，指标字段为 `stat_cost`、`show_cnt`、`click_cnt`、`pay_order_count`、`pay_order_amount`、`prepay_and_pay_order_roi`。当前脚本用 `--mode material-metrics` 同步这类数据。

## 入库字段

千川报表字段映射：

| 千川字段 | 本地字段 | 用途 |
| --- | --- | --- |
| `stat_time_day` | `stat_date` | 日期窗口 |
| `roi2_material_video_name` | `material_name` | 与本地/NAS 文件名匹配 |
| `roi2_material_video_type` | `material_type` | 保留素材类型 |
| `material_id` | `material_id` / `qianchuan_video_key` | 优先作为稳定素材标识 |
| `stat_cost_for_roi2` | `spend` | 消耗规模 |
| `live_show_count_for_roi2_v2` | `impressions` | 展现规模 |
| `live_watch_count_for_roi2_v2` | `clicks` | 点击/观看规模 |
| `total_pay_order_count_for_roi2` | `orders` / `conversions` | 成交规模 |
| `total_pay_order_gmv_include_coupon_for_roi2` | `pay_amount` | 成交金额 |
| `total_prepay_and_pay_order_roi2` | `roas` | ROI/ROAS 参考 |

如果报表没有返回稳定素材 ID，系统用：

```text
name:{advertiser_id}:{normalized_material_name_hash}
```

生成稳定的 `qianchuan_video_key`，保证重复同步不会插入脏数据。

## 数据表关系

```mermaid
flowchart TD
    A["/data/input<br/>只扫视频文件名"] --> B["videos"]
    C["千川报表<br/>视频名/素材ID/指标"] --> D["qianchuan_materials"]
    C --> E["qianchuan_video_metrics_daily"]
    B --> F["qianchuan_video_links"]
    D --> F
    F --> G["qianchuan_video_performance"]
    E --> G
    G --> H["A/B/C 优先级"]
```

## 匹配规则

素材运营指标接口已能拿到 `material_id`、消耗、点击、成交和 ROI，但历史窗口可能拿不到视频素材名。素材名补齐采用两段式：

```bash
docker compose run --rm worker python scripts/sync_qianchuan_api.py \
  --mode material-names \
  --advertiser-id 1744002440663055 \
  --start-date 2025-08-01 \
  --end-date 2025-09-30

docker compose run --rm worker python scripts/import_qianchuan_material_names.py \
  --input /app/data/qianchuan/material_names.csv
```

`material-names` 会优先调用素材详情接口，尝试读取 `material_info.video_material.title`。如果 API 受时间窗口或权限限制拿不到历史素材名，流程不中断，改用后台导出的 CSV/Excel。导入表最少包含：

```text
advertiser_id,material_id,material_name
```

也兼容中文表头：

```text
广告主ID / 账户ID
素材ID / 视频ID
视频名称 / 素材名称 / 文件名
```

匹配脚本：

```bash
docker compose run --rm worker python scripts/match_qianchuan_videos.py --dry-run
docker compose run --rm worker python scripts/match_qianchuan_videos.py --apply
docker compose run --rm worker python scripts/match_qianchuan_videos.py --export-candidates /app/data/qianchuan/candidates.csv
docker compose run --rm worker python scripts/match_qianchuan_videos.py --import-confirmed /app/data/qianchuan/candidates.csv
```

规则：

| 规则 | 状态 | 置信度 |
| --- | --- | --- |
| 本地完整文件名等于千川完整素材名，且唯一 | `matched` | 100 |
| 本地完整文件名等于多个千川素材名 | `pending` | 90 |
| 本地文件名包含素材 ID / 视频 ID，但素材名不完全一致 | `pending` | 80-90 |
| 名称相似但不完全一致 | `pending` | 70-99，仅在手动开启相似候选时生成 |
| 无候选 | `unmatched` | 0 |

原则：只有“本地文件名”和千川后台“素材名”完整一致才自动绑定；多一个空格、日期不同、括号编号不同、剪映版本不同，都进入 `pending` 人工确认。宁可进入 `pending`，不要错绑。

默认链路关闭全量相似度扫描，避免 1 万多个本地文件名乘 1000+ 千川素材名导致运行过慢；确需人工相似候选时，才使用 `match_qianchuan_videos.py --include-similar-candidates`。

`candidates.csv` 中只需要人工填写 `confirm_status`：

```text
matched
rejected
```

导入确认后，`matched` 会写入 `qianchuan_video_links`；同一素材或同一本地视频的其它 pending 候选会自动标记为 `rejected`。

## 素材评估与学习对照

千川后台的“素材评估”标签不替代运营分，而是作为后续模型学习的监督标签。第一版 API 优先同步：

```bash
docker compose run --rm worker python scripts/sync_qianchuan_api.py \
  --mode material-assessments \
  --advertiser-id 1744002440663055
```

系统会把官方标签归一化为：

```text
high_quality
improvable
low_quality
copied
first_publish
unknown
```

模型学习主任务聚焦：

| 官方标签 | 学习角色 | 用途 |
| --- | --- | --- |
| `high_quality` | `positive` | 学习好素材的脚本、开头、节奏和卖点设计 |
| `improvable` | `improvement_reference` | 学习可提升素材离好素材差在哪里 |
| `low_quality` / `copied` / `first_publish` | `auxiliary_selected` | 少量保留为辅助认知维度 |

生成学习样本：

```bash
docker compose run --rm worker python scripts/build_qianchuan_learning_samples.py \
  --advertiser-id 1744002440663055 \
  --start-date 2025-08-01 \
  --end-date 2025-09-30
```

对照分：

```text
positive_baseline_score = 同广告主、同时间窗 positive 样本 operation_score 中位数
improvement_gap_score = max(positive_baseline_score - operation_score, 0)
learning_priority_score = operation_score + improvement_gap_score * 0.3
```

后续按 PDF《权重设计-3秒完播率问题》补学习样本策略时，100 条有效排名里建议前 25% 作为正样本，后 10% 作为可提升对照样本。后 10% 不应选择违规、搬运、低质素材，而应选择有展现、有消耗、有点击，但 3 秒低、完播低、转化差或 ROAS 差的正常素材。本轮只记录该规则，不改 `scripts/build_qianchuan_learning_samples.py`。

## 运营质量分

不要直接按每日 ROAS 平均值排序。当前排序使用综合运营质量分：

```text
operation_score =
  45 / 92 内容吸引力
+ 32 / 92 成交结果
+ 15 / 92 数据可信度
```

当前版本为 `v5_no_quality_calibrated_80`。素材诊断不再参与总分占比；`operation_score` 是校准后的运营认知分，`raw_operation_score` 保留未校准原始分。底层权重算法和排序基础不变，校准只改变展示分值的运营可读性。

校准策略为 `raw_ratio_floor_to_target`。每个同广告主、同日期窗口、同本地来源批次内，如果最高原始分低于 80，则对有效非零素材按下面公式把第一名校准到 80，其他素材按原始分相对第一名落在 45 到 80 之间：

```text
operation_score = 45 + (80 - 45) * raw_operation_score / top_raw_operation_score
```

原始分为 0 的记录仍为 0；如果最高原始分已经高于 80，则不下调，直接使用原始运营分。`score_calibration_multiplier` 是每条记录的有效校准倍数，用于解释 `operation_score / raw_operation_score`，不是固定全局倍率。

内容吸引力用于贴近抖音短视频分发的前置信号：

```text
3秒播放率：25%
视频完播率：8%
平均观看时长：4%
整体点击率：5%
播放/点击规模：3%
```

3 秒播放率用于表达第一画面、第一句话、利益点、冲突/好奇心是否成立，是内容吸引力第一指标；权重锁定为 25%，不继续上调，避免系统只学习强开头而忽略成交与稳定性。

成交结果继续保留 ROAS/ROI 为核心，但不让它压过内容信号：

```text
ROAS / ROI：14%
GMV / 成交金额：9%
订单数 / 转化数：5%
整体转化率：4%
```

数据可信度用于防止低消耗高 ROAS 虚高：

```text
整体消耗：6%
展现量：3%
点击量：3%
样本量可信度：3%
```

素材诊断只作为解释字段保留，不参与扣分、不封顶、不影响 A/B/C 档位：

```text
优质素材：100
首发素材：85
可提升素材：75
未知：50
低效素材：40
低质 / 搬运 / 违规：仅保留 risk_excluded 诊断标记
```

ROI 使用统计窗口内的加权值：

```text
weighted_roas = total_pay_amount / total_spend
```

如果成交金额或消耗缺失，才回退到按消耗加权的报表 ROAS。

## 低样本惩罚

可信度分三档：

| 档位 | 条件 | 得分系数 |
| --- | --- | --- |
| `high` | `spend >= 100` 且 `orders/conversions >= 3` | `x 1.00` |
| `medium` | `spend >= 50` 或 `clicks >= 20` | `x 0.85` |
| `low` | 其余 | `x 0.55` |

这样可以避免“花 2 元出 1 单导致 ROI 极高”的视频排到最前。

## NAS 解析优先级

| 档位 | 条件 | 处理策略 |
| --- | --- | --- |
| A | `operation_score >= 80` | 优先解析入库，作为高质量样本 |
| B | `60 <= operation_score < 80` | 有价值，排队解析或人工复核 |
| C | `operation_score < 60` | 暂缓解析 |
| unmatched | 未匹配 | 暂缓解析，除非人工指定 |

后续进入 qwen/向量阶段时，只把 A/B 档作为优先样本池。

## 推荐执行顺序

```bash
docker compose run --rm worker python scripts/init_db.py

docker compose run --rm worker python scripts/sync_qianchuan_api.py --mode shop-advertisers

docker compose run --rm worker python scripts/sync_qianchuan_api.py \
  --mode report-config \
  --advertiser-id 1744002440663055

docker compose run --rm worker python scripts/sync_qianchuan_api.py \
  --mode metrics \
  --advertiser-id 1744002440663055 \
  --start-date 2026-05-01 \
  --end-date 2026-06-01

docker compose run --rm worker python scripts/sync_qianchuan_api.py \
  --mode material-metrics \
  --advertiser-id 1744002440663055 \
  --start-date 2025-08-01 \
  --end-date 2025-09-30

docker compose run --rm worker python scripts/scan_local_video_names.py --input-dir /data/input

docker compose run --rm worker python scripts/match_qianchuan_videos.py --dry-run
docker compose run --rm worker python scripts/match_qianchuan_videos.py --apply

docker compose run --rm worker python scripts/build_qianchuan_ranking.py \
  --start-date 2026-05-01 \
  --end-date 2026-06-01

docker compose run --rm worker python scripts/export_qianchuan_ranking.py --top 100
```

批量同步时：

```bash
docker compose run --rm worker python scripts/sync_qianchuan_api.py \
  --mode all \
  --start-date 2026-05-01 \
  --end-date 2026-06-01
```

`all` 模式中单个 adv_id 失败不会中断整批，会写入 `qianchuan_sync_runs` 记录成功和失败原因。

当前近三个月 v5 校准验证命令：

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

## 验证 SQL

查看账户：

```sql
select advertiser_id, account_name, auth_status, last_sync_at
from qianchuan_accounts
order by advertiser_id;
```

查看同步结果：

```sql
select sync_type, advertiser_id, status, start_date, end_date, result_summary_json, error_message, finished_at
from qianchuan_sync_runs
order by sync_id desc
limit 30;
```

查看指标：

```sql
select advertiser_id, qianchuan_video_key, material_id, stat_date,
       spend, impressions, clicks, orders, pay_amount, roas
from qianchuan_video_metrics_daily
order by stat_date desc
limit 30;
```

查看排序：

```sql
select file_name, advertiser_id, qianchuan_video_key,
       operation_score, priority_band, avg_roas,
       total_spend, total_pay_amount, total_orders, data_confidence
from qianchuan_video_performance
order by operation_score desc nulls last
limit 100;
```

API 查询当前 WizTree CSV 批次时要带过滤参数，避免混入 `/data/input` 旧扫描结果或其它历史窗口：

```bash
curl "http://localhost:19001/qianchuan/ranking?advertiser_id=1744002440663055&start_date=2026-05-04&end_date=2026-06-04&source_dir=/csv/WizTree_20260612112601.csv&limit=20"
```

如不确定当前库里有哪些排名批次，先查询作用域列表：

```bash
curl "http://localhost:19001/qianchuan/ranking-scopes?limit=20"
```

`/qianchuan/ranking` 会返回 `scope_complete` 和 `warnings`。当没有同时传 `advertiser_id`、`start_date`、`end_date`、`source_dir` 时，调用仍兼容旧行为，但结果可能混入不同日期窗口或本地扫描源。

CSV 导出约定：

- `ranking.csv` 和 `ranking_full.csv` 中的 `scoring_detail_json`、`auxiliary_labels_json` 等嵌套字段必须是标准 JSON 字符串，外部脚本应能直接 `json.loads`。
- 金额/分数列继续保留扁平数值列，常用验收列包括 `operation_score`、`raw_operation_score`、`score_calibration_multiplier`、`avg_3s_play_rate`、`content_signal_score`、`business_score`、`confidence_score`、`quality_label_score`、`total_spend`、`total_pay_amount`、`total_orders`。

查看学习样本：

```sql
select file_name, advertiser_id, material_id,
       learning_role, primary_assessment_label,
       operation_score, positive_baseline_score,
       improvement_gap_score, learning_priority_score
from qianchuan_video_learning_samples
order by learning_priority_score desc nulls last
limit 100;
```

## 回归测试

当前千川分支已有轻量回归测试，断言已按 `v5_no_quality_calibrated_80` 口径保留；2026-06-12 本轮按要求未跑单元测试：

```bash
docker run --rm --network short-video-ai-qianchuan_default --env-file .env \
  -v "/Users/mactiantian/Documents/素材爆款脚本迭代:/app" -w /app \
  -e DB_HOST=db -e DB_PORT=5432 \
  -e DB_NAME=short_video_ai_qianchuan \
  -e DB_USER=postgres -e DB_PASSWORD=change-me \
  short-video-ai:local python -m unittest tests.test_qianchuan_regressions -v
```

覆盖范围：

- `v5_no_quality_calibrated_80` 权重常量与当前决策一致。
- 普通低分素材仍为 `C`，`Risk` 只保留诊断信息，不影响分数和档位。
- 严格完整文件名唯一时自动 `matched`，本地同名或千川同名多条时进入 `pending`。
- 相似名称默认不自动绑定，只能作为人工确认候选。
- CSV 导出的 `scoring_detail_json` 可按标准 JSON 解析。
