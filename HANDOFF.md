# HANDOFF

## 当前目标

把本地短视频分析系统整理成可协同开发、可容器化启动、可后续绑定 GitHub 远端的正式项目仓库。

当前正式仓库目录：

```text
/Users/mactiantian/Documents/素材爆款脚本迭代
```

## 已完成能力

- 视频解析主链路已存在：FFmpeg、PySceneDetect、PaddleOCR、Whisper medium、转录清洗、qwen3-vl 多模态分析、PostgreSQL 入库。
- `scripts/run_pipeline.py` 支持扫描素材目录、导入新视频、默认只解析未处理视频，`--force` 可强制重跑。
- FastAPI 服务已存在，入口为 `scripts/start_api.py`，应用为 `api/local_api.py`。
- Open WebUI Tool 模板已存在，并按只读已解析 PostgreSQL 数据的原则设计。
- 第一版不做 pgvector，保留 `embedding_cache` 兼容表结构。
- 已迁入干净源码、核心文档、Dockerfile、Docker Compose、`.env.example`、`.gitignore` 和协同开发文档。
- 已执行 `bootstrap_prompt.md`，并把 `bootstrap_prompt.md`、`core_rules.md`、`decisions.md` 纳入正式仓库。
- 已通过 `docker compose config` 和 `docker compose --profile tools --profile ui config` 配置校验。
- 已通过 Python 语法编译检查。
- `docker compose build api worker` 因当前 Codex 沙盒不能写 `~/.docker/buildx/activity` 被阻止；非沙盒审批层返回 403，需在本机终端执行。
- `git add` 因当前 Codex 沙盒不能写 `.git/index.lock` 被阻止；非沙盒审批层返回 403，需在本机终端执行。

## 当前协作基线

- Python 版本：3.11。
- PostgreSQL 在 Docker Compose 中提供，服务名为 `db`。
- 本地开发数据库名为 `short_video_ai_dev`，测试/生产按 `docs/DATABASES.md` 分库。
- Docker Compose 用 `COMPOSE_PROJECT_NAME` 同步隔离容器、网络和 volume。
- API 服务通过 Compose 暴露 `9000` 端口。
- worker 通过 Compose 运行解析、导入和脚本生成命令。
- Ollama 不打入镜像，默认使用宿主机 `http://host.docker.internal:11434`。
- 视频、音频、分析帧图、日志、数据库数据卷、模型权重和虚拟环境不进入 Git。

## 未完成任务

- 完成本地 Git 首次提交与主线整理；当前沙盒阻止写入 `.git` 元数据，需要用户在本机终端执行对应 Git 命令。
- 等用户提供 GitHub 空仓库 URL 后，再绑定远端并推送 `main`。
- 在 Docker Desktop 可用且网络允许的情况下，执行 `docker compose build api worker` 验证镜像构建。
- 后续实测 `docker compose up -d db api`、`/health` 和 worker 解析命令。
- 已推送 GitHub 后，数据库分库改动需要新增提交并推送到 `origin/main` 或走 PR。
- 如 Open WebUI 继续异常，先验证 FastAPI 独立返回，再排查 Tool 地址和模型参数。

## 下一步计划

1. 校验 `docker compose config`。
2. 尝试构建 `api` 和 `worker` 镜像。
3. 检查 Git 待提交文件清单，确保没有产物入库。
4. 尝试创建 `codex/bootstrap-collaboration` 分支、提交并合并回 `main`。
5. 若 Git 元数据写入仍被沙盒阻止，输出用户可直接复制执行的最小 Git 命令。

## 需要在本机终端执行的命令

```bash
cd /Users/mactiantian/Documents/素材爆款脚本迭代
docker compose build api worker
git switch -c codex/bootstrap-collaboration
git add .
git commit -m "chore: bootstrap collaborative dockerized project"
git branch main
git switch main
git status --short --branch
git log --oneline --decorate --all -5
```

如果 `git branch main` 提示 main 已存在，可以跳过该命令。
