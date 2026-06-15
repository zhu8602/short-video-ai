# 双人分支协同开发指南

## 当前基线

`main` 已开启保护，不能直接 push。所有后续改动必须通过功能分支提交 Pull Request 合并。

当前需要先把数据库分库基线分支合并到 `main`：

```text
chore/database-environment-isolation -> main
```

该分支合并后，两位开发人员都从最新 `main` 拉新分支开发。

从 `main` 拉取、分库开发、库表合并和完整系统集成的完整执行说明见 `docs/MAIN_BRANCH_DATABASE_INTEGRATION.md`。

## 人员分工

| 人员 | 分支 | 负责内容 | 独立数据库 |
| --- | --- | --- | --- |
| 人员 1 | `feature/qianchuan-api-ingestion` | 千川 API 数据获取、清洗、入库、与视频关联 | `short_video_ai_qianchuan` |
| 人员 2 | `feature/vector-structured-data` | 视频解析结构化结果向量化、缓存、相似度检索 | `short_video_ai_vector` |

禁止两人在同一功能分支上直接互相覆盖提交。需要协作时，通过 Pull Request review 或单独开 `integration/*` 分支。

## 通用开发步骤

每个人开始前先同步主线：

```bash
cd /Users/mactiantian/Documents/素材爆款脚本迭代
git switch main
git pull --ff-only
```

创建自己的功能分支：

```bash
git switch -c feature/qianchuan-api-ingestion
# 或
git switch -c feature/vector-structured-data
```

每次提交前至少执行：

```bash
docker compose config
PYTHONPYCACHEPREFIX=/tmp/short-video-ai-pycache python3 -m compileall -q api config models scripts services openwebui_tool_template.py
git status --short --branch
```

提交并推送：

```bash
git add <本次改动文件>
git commit -m "feat: 简短说明"
git push -u origin <当前分支名>
```

然后在 GitHub 创建 PR，不直接推 `main`。

## 分库配置

每个开发人员使用独立 `.env`。`.env` 不提交到 Git。

人员 1：

```bash
cp .env.example .env
```

编辑 `.env`：

```bash
COMPOSE_PROJECT_NAME=short-video-ai-qianchuan
DB_NAME=short_video_ai_qianchuan
POSTGRES_HOST_PORT=15434
API_PORT=19001
```

人员 2：

```bash
cp .env.example .env
```

编辑 `.env`：

```bash
COMPOSE_PROJECT_NAME=short-video-ai-vector
DB_NAME=short_video_ai_vector
POSTGRES_HOST_PORT=15435
API_PORT=19002
```

启动独立环境：

```bash
docker compose up -d db api
docker compose ps
```

清理临时环境时只清理自己的 Compose project：

```bash
docker compose down -v
```

`down -v` 会删除当前 `.env` 对应 project 的数据库 volume，不要在生产或共享环境执行。

## 人员 1：千川 API 数据入库

### 目标

把千川 API 数据稳定拉取、标准化并写入 PostgreSQL，供 `/hot-videos`、脚本生成和后续投放效果分析读取。

### 允许改动范围

- `scripts/import_qianchuan.py`
- 新增 `services/qianchuan_api_service.py`
- 必要时更新 `models/db.py` 中 `QianchuanData`
- 必要时更新 `api/local_api.py` 的只读查询字段
- 文档：`ARCHITECTURE.md`、`HANDOFF.md`、`docs/DATABASES.md`

### 不要改动

- 不改 `scripts/analyze_videos.py` 的视频解析主流程。
- 不改 `services/embedding_service.py` 和向量逻辑。
- 不把千川 token、cookie、账号、Excel 原始文件提交到 Git。

### 数据契约

`qianchuan_data` 必须能关联到 `videos.video_id`。如果 API 数据没有直接 video_id，需要实现明确的匹配策略，并在 PR 中说明：

- 优先：API 返回的素材/创意 ID 能映射到 `videos` 表。
- 其次：用创意名称、文件名或外部映射表关联。
- 不能匹配时，记录为未关联数据，不要写错误 video_id。

建议字段最少包含：

```text
video_id
spend
impressions
clicks
ctr
conversions
cvr
roas
report_date
```

### 验收命令

```bash
docker compose run --rm worker python scripts/init_db.py
docker compose run --rm worker python scripts/import_qianchuan.py --help
curl http://localhost:19001/library-status
curl "http://localhost:19001/hot-videos?category=面包&limit=5&format=json"
```

如果新增 API 调用，PR 中必须说明：

- 需要哪些 `.env` 变量。
- API 分页、重试、限流策略。
- 同一日期/同一创意重复导入时如何去重或更新。

## 人员 2：结构化数据向量化

### 目标

将已解析视频的结构化结果转成 embedding，写入缓存表，并提供相似视频检索能力。第一阶段先用现有 `embedding_cache.embedding_vector JSON`，不引入 pgvector。

### 允许改动范围

- `services/embedding_service.py`
- 新增 `scripts/build_embeddings.py`
- 必要时更新 `models/db.py` 中 `EmbeddingCache`
- 必要时更新 `api/local_api.py` 增加只读相似检索接口
- 文档：`ARCHITECTURE.md`、`HANDOFF.md`、`decisions.md`

### 不要改动

- 不引入 pgvector，除非用户重新明确要求。
- 不改千川 API 导入逻辑。
- 不改变 `qwen3-vl` 是解析阶段唯一业务理解模型的决策。
- 不把 embedding 大批量导出文件提交到 Git。

### 向量文本来源

向量化对象优先来自已解析结构化数据：

```text
video_multimodal_analysis.product_name
video_multimodal_analysis.product_category
video_multimodal_analysis.target_audience
video_multimodal_analysis.combined_selling_points
video_multimodal_analysis.pain_points
video_multimodal_analysis.tone_style
video_contents.full_transcript
```

生成 embedding 文本时要稳定、可重复，建议格式：

```text
产品：...
类目：...
人群：...
卖点：...
痛点：...
风格：...
转录摘录：...
```

### 缓存契约

使用 `embedding_cache`：

```text
source_table = "video_multimodal_analysis"
source_id = video_multimodal_analysis.analysis_id
embedding_text = 用于生成向量的文本
embedding_vector = Ollama embedding 返回的数组
```

重复执行时必须可重入：

- 同一个 `source_table + source_id` 已存在时更新，不重复插入。
- embedding 文本为空时跳过并记录日志。
- Ollama embedding 失败时不影响已成功的其他视频。

### 验收命令

```bash
docker compose run --rm worker python scripts/init_db.py
docker compose run --rm worker python scripts/build_embeddings.py --help
docker compose run --rm worker python scripts/build_embeddings.py --limit 5
curl http://localhost:19002/library-status
```

如果新增相似检索接口，建议命名为只读接口：

```text
GET /similar-videos
```

PR 中必须说明：

- 使用哪个模型生成 embedding。
- 相似度计算方式。
- 缓存如何更新。
- 没有 embedding 或 Ollama 不可用时接口如何降级。

## PR 顺序与冲突处理

推荐合并顺序：

1. `chore/database-environment-isolation`
2. `feature/qianchuan-api-ingestion`
3. `feature/vector-structured-data`
4. 如两条功能都完成后需要联调，再开 `integration/qianchuan-vector-ranking`

常见冲突文件：

- `models/db.py`
- `api/local_api.py`
- `ARCHITECTURE.md`
- `HANDOFF.md`

冲突处理原则：

- 数据表字段不能互相删除。
- API 新增接口必须保持向后兼容。
- Open WebUI Tool 继续只读已解析数据，不触发长任务。
- 长期技术决策写入 `decisions.md`。

## PR 检查清单

每个 PR 必须说明：

- 分支名和对应数据库名。
- 改动了哪些脚本、服务、表或 API。
- 本地执行过哪些验证命令。
- 是否需要新 `.env` 变量。
- 是否影响 Docker Compose 启动。

合并前至少通过：

```bash
docker compose config
PYTHONPYCACHEPREFIX=/tmp/short-video-ai-pycache python3 -m compileall -q api config models scripts services openwebui_tool_template.py
```

涉及镜像、依赖或系统包变化时，还要通过：

```bash
docker compose build api worker
```
