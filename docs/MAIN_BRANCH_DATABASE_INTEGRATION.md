# 主线拉取、分库开发与库表合并说明

本文说明两位开发人员如何基于 `main` 协同开发，如何各自分库，最后如何把代码、表结构和数据流程合成一个完整系统。

## 1. 总原则

- `main` 是唯一稳定主线，所有人从 `main` 拉分支开发。
- 每个人使用独立功能分支，不能直接改 `main`。
- 每个人使用独立数据库和独立 Docker Compose project，避免数据、容器、volume 互相污染。
- 开发库里的数据不直接合并到主库；最终合并的是代码、表结构和可重复执行的数据导入/回填脚本。
- 完整系统由最新 `main` 的代码、统一 `.env`、统一数据库、初始化脚本和必要回填任务组成。

## 2. 从 main 开始开发

所有人开始开发前先同步主线：

```bash
cd /Users/mactiantian/Documents/素材爆款脚本迭代
git switch main
git pull --ff-only
```

人员 1 创建千川 API 分支：

```bash
git switch -c feature/qianchuan-api-ingestion
```

人员 2 创建向量化分支：

```bash
git switch -c feature/vector-structured-data
```

每天开始工作前都建议先同步主线。如果自己的分支已经存在：

```bash
git switch main
git pull --ff-only
git switch feature/qianchuan-api-ingestion
git merge main
```

或人员 2：

```bash
git switch main
git pull --ff-only
git switch feature/vector-structured-data
git merge main
```

如果出现冲突，优先保留主线已合并的公共结构，再把自己的功能补上。

## 3. 分库开发

每个人都维护自己的 `.env`，`.env` 不提交到 Git。

### 人员 1：千川 API 入库环境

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

启动：

```bash
docker compose up -d db api
docker compose run --rm worker python scripts/init_db.py
```

验证：

```bash
curl http://localhost:19001/health
```

### 人员 2：结构化数据向量环境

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

启动：

```bash
docker compose up -d db api
docker compose run --rm worker python scripts/init_db.py
```

验证：

```bash
curl http://localhost:19002/health
```

### 为什么要同时改 COMPOSE_PROJECT_NAME 和 DB_NAME

- `DB_NAME` 隔离 PostgreSQL 内部数据库。
- `COMPOSE_PROJECT_NAME` 隔离 Docker 容器、网络和 named volume。
- 只改 `DB_NAME` 仍可能共用 volume。
- 只改 `COMPOSE_PROJECT_NAME` 仍可能让应用连到同名数据库。

因此两者必须一起改。

## 4. 两条功能线的边界

### 人员 1：千川 API 入库

目标：

- 从千川 API 拉取数据。
- 清洗字段。
- 写入 `qianchuan_data` 或新增的千川相关表。
- 与 `videos.video_id` 建立稳定关联。

推荐改动范围：

- `scripts/import_qianchuan.py`
- `services/qianchuan_api_service.py`
- `models/db.py`
- `api/local_api.py`
- 相关文档

不要改：

- 视频解析主流程 `scripts/analyze_videos.py`
- 向量服务 `services/embedding_service.py`

### 人员 2：结构化数据向量化

目标：

- 读取已解析视频结构化结果。
- 生成稳定 embedding 文本。
- 调用 Ollama embedding。
- 写入 `embedding_cache`。
- 提供相似视频检索能力。

推荐改动范围：

- `services/embedding_service.py`
- `scripts/build_embeddings.py`
- `models/db.py`
- `api/local_api.py`
- 相关文档

不要改：

- 千川 API 入库逻辑
- `qwen3-vl` 作为解析阶段唯一业务理解模型的决策
- 第一阶段不要引入 pgvector

## 5. 表结构怎么合并

表结构合并不是把两个人的开发数据库直接拷到一起，而是按以下顺序合并代码和建表逻辑。

### 第一步：各自分支内完成表结构

如果人员 1 需要新增字段或表：

- 在 `models/db.py` 增加 SQLAlchemy 模型或字段。
- 在 `ensure_schema_updates()` 增加幂等兼容 DDL。
- 更新导入脚本和查询接口。

如果人员 2 需要新增字段或表：

- 优先复用 `embedding_cache`。
- 如果必须扩展，也在 `models/db.py` 和 `ensure_schema_updates()` 中做幂等更新。
- 不引入 pgvector，除非项目重新决策。

幂等原则：

- 新表：使用 SQLAlchemy `create_all()` 可重复创建。
- 新列：PostgreSQL 使用 `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`。
- 新索引：使用 `CREATE INDEX IF NOT EXISTS`。
- 不写一次性、只能执行一次的 SQL。

### 第二步：通过 PR 合并代码

推荐顺序：

```text
1. chore/database-environment-isolation
2. feature/qianchuan-api-ingestion
3. feature/vector-structured-data
```

如果两人都改了 `models/db.py` 或 `api/local_api.py`：

- 先合并已通过 review 的 PR。
- 后合并的人从最新 `main` merge/rebase，解决冲突。
- 保留双方新增的表、字段和接口。
- 不删除对方新增字段。

常见冲突文件：

```text
models/db.py
api/local_api.py
ARCHITECTURE.md
HANDOFF.md
decisions.md
```

### 第三步：在集成库验证完整表结构

代码合并后，创建一个集成库，不复用任何个人开发库。

编辑 `.env`：

```bash
COMPOSE_PROJECT_NAME=short-video-ai-integration
DB_NAME=short_video_ai_integration
POSTGRES_HOST_PORT=15436
API_PORT=19003
```

启动并建表：

```bash
docker compose down
docker compose up -d db api
docker compose run --rm worker python scripts/init_db.py
```

验证 API：

```bash
curl http://localhost:19003/health
```

如果 `init_db.py` 能在空库上跑通，说明库表可以从代码重建。这个结果比手工迁移个人数据库更可靠。

## 6. 数据怎么合并

开发库里的测试数据不作为最终数据源，不直接合并。

最终数据进入完整系统的方式：

1. 视频素材重新通过 `scripts/run_pipeline.py` 解析入库。
2. 千川数据通过人员 1 的 API 导入脚本重新拉取或同步。
3. 结构化结果向量通过人员 2 的 embedding 构建脚本重新生成。

推荐集成顺序：

```bash
# 1. 初始化库表
docker compose run --rm worker python scripts/init_db.py

# 2. 导入/解析视频
docker compose run --rm worker python scripts/run_pipeline.py --input-dir /data/input --mode combined

# 3. 同步千川数据
docker compose run --rm worker python scripts/import_qianchuan.py --help
# 实际 API 同步命令以人员 1 最终实现为准

# 4. 生成结构化数据向量
docker compose run --rm worker python scripts/build_embeddings.py --limit 20
```

如果需要保留某个开发库中的样例数据，必须导出成脱敏、可复现的小样例文件，并放入专门的测试夹；不要直接把数据库 volume 或真实投放数据提交到 Git。

## 7. 最后如何合成完整系统

完整系统不是把两个开发库拼起来，而是由最新 `main` 统一生成：

```text
最新 main 代码
  ↓
统一 .env
  ↓
docker compose up -d db api
  ↓
scripts/init_db.py 建表/补字段
  ↓
run_pipeline.py 解析视频
  ↓
千川 API 同步数据
  ↓
build_embeddings.py 生成向量缓存
  ↓
FastAPI / Open WebUI 读取完整数据
```

生产或正式演示环境建议使用：

```bash
COMPOSE_PROJECT_NAME=short-video-ai-prod
DB_NAME=short_video_ai_prod
POSTGRES_HOST_PORT=15437
API_PORT=19004
```

启动：

```bash
docker compose up -d db api
docker compose run --rm worker python scripts/init_db.py
curl http://localhost:19004/health
```

## 8. 合并验收清单

合并到完整系统前，至少确认：

- `docker compose config` 通过。
- Python 编译检查通过。
- 空集成库执行 `scripts/init_db.py` 通过。
- API `/health` 可返回。
- 千川同步脚本可重复执行，不重复插入脏数据。
- embedding 构建脚本可重复执行，不重复插入缓存。
- `models/db.py` 中双方新增模型/字段都存在。
- `api/local_api.py` 中旧接口保持兼容。
- `.env`、真实视频、真实千川数据、数据库 volume 不进入 Git。

基础检查命令：

```bash
docker compose config
PYTHONPYCACHEPREFIX=/tmp/short-video-ai-pycache python3 -m compileall -q api config models scripts services openwebui_tool_template.py
git status --short --branch
```

## 9. 出现问题时的处理

端口冲突：

- 改 `.env` 中 `POSTGRES_HOST_PORT` 或 `API_PORT`。
- 不改 Compose 内部 `DB_PORT=5432`，容器内服务仍通过 `db:5432` 通信。

库表缺失：

- 先跑 `docker compose run --rm worker python scripts/init_db.py`。
- 如果仍缺字段，检查 `models/db.py` 和 `ensure_schema_updates()` 是否包含幂等 DDL。

两个分支都改了同一张表：

- 保留双方字段。
- 必要时开 `integration/qianchuan-vector-ranking` 分支集中联调。
- 联调通过后再合并到 `main`。

误删开发库：

- 个人开发库可以重建。
- 重新执行 `init_db.py`、视频解析、千川同步和 embedding 构建。
- 真实生产库不能使用 `docker compose down -v`。
