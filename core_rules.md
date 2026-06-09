# 项目核心规则

## 记忆规则

- 文件即记忆，聊天记录只作辅助参考。
- 新会话先执行 `bootstrap_prompt.md`，再开始工作。
- `HANDOFF.md` 记录当前状态、当前问题和下一步。
- `decisions.md` 记录长期技术决策，避免后续反复推翻。
- 重要架构变化必须同步更新 `ARCHITECTURE.md`。

## 技术边界

- 本项目优先本地化，不默认依赖云端 LLM API。
- 视频解析入库阶段只使用 `qwen3-vl:32b-instruct-q4_K_M` 做业务理解。
- `qwen3.6:35b-mlx` 可用于 Open WebUI 对话或脚本生成，但不参与视频解析入库主流程。
- Whisper 只负责音频转文字，不负责业务卖点判断。
- PaddleOCR 只负责画面文字识别，不负责业务总结。
- PySceneDetect 只负责镜头/场景切分。
- 第一版不做 pgvector 向量写入，除非用户重新明确要求。

## 数据规则

- `video_transcripts.full_text` 保留 Whisper 原始转录，方便追溯。
- `video_transcripts.normalized_text` 保存清洗后的转录文本。
- `video_transcripts.normalization_json` 保存简繁转换、领域纠错、标点恢复等元信息。
- `video_contents.full_transcript` 使用清洗后的文本，供 Open WebUI 和脚本生成读取。
- 新视频默认只解析一次；已分析视频需要 `--force` 才重跑。

## 实施规则

- 优先修根因，不做只掩盖表象的补丁。
- 不改无关功能，不顺手重构大范围代码。
- 涉及数据库字段时，同步说明查询 SQL 和兼容方式。
- 涉及 Open WebUI 时，先区分本地 API 是否可用，再排查 Tool 和模型参数。
- Open WebUI Tool 只读已解析 PostgreSQL 数据，不在聊天工具里触发视频解析。
- 性能优化采取保守策略：优先减少无效计算，不轻易降低解析质量。

## 收工规则

每次完成阶段性工作后，至少更新或确认：

1. `HANDOFF.md` 的当前状态
2. `HANDOFF.md` 的未完成任务
3. `HANDOFF.md` 的下一步计划
4. 如有长期决策，更新 `decisions.md`
