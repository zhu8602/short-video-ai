# 协同开发流程

## 分支模型

本项目采用 GitHub Flow：

- `main` 是稳定主线。
- 功能开发使用 `feature/<name>`。
- Bug 修复使用 `fix/<name>`。
- 工程维护使用 `chore/<name>`。
- Codex 自动开发使用 `codex/<name>`。

当前阶段先维护本地 Git 仓库，不依赖 GitHub CLI。后续创建 GitHub 空仓库后，再绑定远端并推送 `main`。

## 本地开发步骤

```bash
git switch main
git pull --ff-only
git switch -c feature/example
```

完成修改后：

```bash
docker compose config
docker compose build api worker
git status
git add .
git commit -m "feat: describe change"
```

## 首次本地仓库落盘

当前正式仓库从空 Git 仓库整理而来。如果自动化环境不能写 `.git` 元数据，可在本机终端执行：

```bash
cd /Users/mactiantian/Documents/素材爆款脚本迭代
git switch -c codex/bootstrap-collaboration
git add .
git commit -m "chore: bootstrap collaborative dockerized project"
git branch main
git switch main
```

如果 `git branch main` 提示 main 已存在，可以跳过该命令。

绑定 GitHub 远端后，推送分支并创建 Pull Request：

```bash
git remote add origin <repo-url>
git push -u origin main
git push -u origin feature/example
```

## 合并规则

- 禁止直接在 `main` 上开发业务改动。
- Pull Request 至少 1 人 review 后合并。
- 推荐 Squash merge，保持主线提交清晰。
- 合并前至少通过 `docker compose config`。
- 镜像构建或依赖变更时，需要通过 `docker compose build api worker`。
- 涉及数据库结构、测试数据或环境隔离时，遵守 `docs/DATABASES.md` 的分库规则。

## 不进入仓库的内容

- Python 虚拟环境和本地运行时目录。
- 视频素材、音频、关键帧、分析结果和日志。
- PostgreSQL、Open WebUI、Metabase 本地数据卷。
- Ollama 模型、Whisper 模型缓存和其他大模型权重。
- `.env` 和任何包含真实密码、Token 的配置文件。
