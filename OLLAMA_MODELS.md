# Ollama 模型清单（本机环境）

**环境信息：** Mac M4 Pro, 48GB RAM, macOS 13.x  
**Ollama 地址：** http://localhost:11434  
**更新时间：** 2026-06-03

## 已安装模型总览

| 模型名称 | 大小 | 用途 | 推荐场景 | 调用命令 / API model 值 |
|---------|------|------|---------|------------------------|
| `qwen3.6:latest` | 23 GB | 通用中文问答、文本生成 | 短视频内容分析、文案撰写、爆款特征提取 | `ollama run qwen3.6:latest` / API: `qwen3.6:latest` |
| `qwen3.6:35b-mlx` | 21 GB | MLX 优化的中文大模型 | 同上，速度更快（Apple Silicon 专用） | `ollama run qwen3.6:35b-mlx` / API: `qwen3.6:35b-mlx` |
| `qwen3-vl:32b-thinking-q4_K_M` | 20 GB | 视觉语言模型（深度思考） | 视频帧分析、画面结构判断 | `ollama run qwen3-vl:32b-thinking-q4_K_M` / API: `qwen3-vl:32b-thinking-q4_K_M` |
| `qwen3-vl:32b-instruct-q4_K_M` | 20 GB | 视觉语言模型（指令式） | 图片/截图识别、分镜分析 | `ollama run qwen3-vl:32b-instruct-q4_K_M` / API: `qwen3-vl:32b-instruct-q4_K_M` |
| `qwen3-embedding:8b` | 4.7 GB | 文本嵌入模型 | 视频内容相似度匹配、爆款特征聚类 | API: `qwen3-embedding:8b` |
| `qwen3-coder-next:q4_K_M` | 51 GB | 编程辅助模型 | 代码生成（本项目不需要） | 预留 |
| `qwen2.5:32b-instruct-q5_K_M` | 23 GB | 通用中文问答 v2.5 | 备选文本分析模型 | `ollama run qwen2.5:32b-instruct-q5_K_M` / API: `qwen2.5:32b-instruct-q5_K_M` |
| `gemma4:31b` | 19 GB | 通用中英双语模型 | 轻中文场景备选 | `ollama run gemma4:31b` / API: `gemma4:31b` |

## 本项目推荐模型使用方案

### 核心模型选择

| 任务 | 推荐模型 | 理由 |
|------|---------|------|
| **短视频内容分析** | `qwen3.6:35b-mlx` (21GB) | 体积适中、速度最快（MLX 优化）、中文能力优秀 |
| **爆款特征提取** | `qwen3.6:latest` (23GB) | 通用文本能力强，适合结构化分析输出 |
| **脚本生成** | `qwen3.6:latest` (23GB) 或 `qwen3.6:35b-mlx` | 创意文案需要一定上下文窗口 |
| **视频帧/画面分析** | `qwen3-vl:32b-thinking-q4_K_M` | 视觉理解 + 深度思考，适合分析画面结构 |
| **内容相似度匹配** | `qwen3-embedding:8b` | 专门做向量嵌入，用于找爆款特征聚类 |

### 模型调用示例（Ollama API）

```bash
# 文本分析调用
curl -s http://localhost:11434/api/generate -d '{
    "model": "qwen3.6:35b-mlx",
    "prompt": "分析以下短视频文案的脚本结构、关键词、痛点和卖点...",
    "stream": false
}'

# 视频帧分析调用（Base64 图片）
curl -s http://localhost:11434/api/generate -d '{
    "model": "qwen3-vl:32b-instruct-q4_K_M",
    "prompt": "请描述这张图片中的内容、画面结构、文字信息...",
    "images": ["base64_encoded_image_data"],
    "stream": false
}'

# Embedding 调用
curl -s http://localhost:11434/api/embed -d '{
    "model": "qwen3-embedding:8b",
    "input": "短视频文案文本"
}'
```

## 硬件资源评估

- **总模型占用：** ~197 GB（全部下载），实际运行同时加载一个模型
- **内存需求：** 最大模型 qwen3-coder 51GB + 系统 ~60GB > 48GB RAM（不推荐）
- **推荐并发模型：** 最多同时加载 2 个小模型（如 embedding 8GB + VL 20GB = 28GB），剩余 20GB 给系统和进程
- **磁盘需求：** 预留至少 250GB 可用空间

## 后续模型管理建议

1. **不需要的模型可以删除**：`qwen3-coder-next:q4_K_M`（51GB）、`gemma4:31b`（19GB）
   ```bash
   ollama rm qwen3-coder-next:q4_K_M
   ollama rm gemma4:31b
   ```
2. **Qwen3 Embedding 必须保留**：用于爆款特征向量匹配，是系统的核心组件

