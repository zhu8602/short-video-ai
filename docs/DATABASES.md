# 数据库分库策略

## 目标

数据库按环境隔离，避免多人协作、测试和生产数据互相污染。

本项目分两层隔离：

- `DB_NAME`：PostgreSQL 内部数据库名。
- `COMPOSE_PROJECT_NAME`：Docker Compose 项目名，决定容器、网络和 named volume 的命名空间。

两者必须一起区分，否则可能出现“库名不同但 volume 仍共用”或“volume 不同但应用连错库”的情况。

## 默认本地开发库

`.env.example` 默认用于本地开发：

```bash
COMPOSE_PROJECT_NAME=short-video-ai-dev
DB_NAME=short_video_ai_dev
POSTGRES_HOST_PORT=15432
API_PORT=9000
```

`POSTGRES_HOST_PORT` 默认使用 `15432`，避免和宿主机已有 PostgreSQL 的 `5432` 冲突。Compose 内部服务仍然通过 `db:5432` 访问数据库，不受宿主机端口影响。

## 推荐环境命名

```text
local/dev:
  COMPOSE_PROJECT_NAME=short-video-ai-dev
  DB_NAME=short_video_ai_dev

test:
  COMPOSE_PROJECT_NAME=short-video-ai-test
  DB_NAME=short_video_ai_test
  POSTGRES_HOST_PORT=15433
  API_PORT=19000

prod:
  DB_NAME=short_video_ai_prod
```

生产环境不要直接复用本地 Docker volume；用独立 PostgreSQL 实例、独立密码和备份策略。

## 功能分支临时库

需要对数据库结构或解析流程做高风险改动时，可以为分支创建临时库：

```bash
cp .env.example .env
```

然后编辑 `.env`：

```bash
COMPOSE_PROJECT_NAME=short-video-ai-feature-json
DB_NAME=short_video_ai_feature_json
POSTGRES_HOST_PORT=15434
API_PORT=19001
```

启动：

```bash
docker compose up -d db api
```

清理该分支环境：

```bash
docker compose down -v
```

`down -v` 会删除该 Compose project 的数据库 volume，只能用于临时环境。

## 迁移与建表

当前第一版不引入 Alembic。表结构由 SQLAlchemy `create_all()` 和 `ensure_schema_updates()` 做轻量兼容更新：

```bash
docker compose run --rm worker python scripts/init_db.py
```

涉及数据库字段的长期改动，需要同步更新：

- `models/db.py`
- `ARCHITECTURE.md`
- `HANDOFF.md`
- 必要时更新 `decisions.md`
