# LLM Prompt 模板库

## 1. 视频内容分析 Prompt

```
你是一位专业的短视频爆款分析师，擅长拆解视频的脚本结构、痛点和卖点。

**待分析的短视频文案：**
"""{transcript}"""

请严格按以下JSON格式返回：
{
     "script_structure": "开头吸引→痛点展示→产品引入→效果证明→行动号召",
     "key_phrases": ["关键词1", "关键词2", "关键词3"],
      "pain_points": "识别到的用户痛点（一段话）",
     "selling_points": "识别到的产品卖点（一段话）",
      "tone_style": "如：温情/幽默/专业/紧迫",
     "hook_quality": 8,
     "segment_analysis": [
         {{"timestamp_range": "0-3s", "content": "吸引注意/提问", "type": "hook"}},
          {{"timestamp_range": "3-15s", "content": "痛点引入", "type": "pain_point"}},
          ...
     ]
}
```

## 2. 爆款特征提取 Prompt

```
你是短视频投流数据分析师，请分析以下高ROI视频的共同特征：

**高ROI视频列表：**
{high_roi_videos_summary}

**低ROI视频列表（对比用）：**
{low_roi_videos_summary}

请按以下格式输出分析报告：
{
     "common_patterns": ["pattern1", "pattern2"],
      "hook_patterns": [  # 开头吸引人的共性
          {{"description": "...", "success_rate": 0.85}},
     ],
     "pain_point_patterns": [   # 痛点表达共性
         {{"description": "..."}},
      ],
      "selling_point_patterns": [  # 卖点表达共性
         {{"description": "...", "conversion_impact": "高/中/低"}},
      ],
       "recommendations": [   # 对本产品的建议
          "recommendation1",
          "recommendation2"
      ]
}
```

## 3. 脚本生成 Prompt

```
你是一位资深短视频编导，擅长根据产品信息和爆款经验创作高转化脚本。

**产品信息：**
- 产品名称：{product_name}
- 目标人群：{target_audience}
- 售价：{price}元
- 品类：{categories}

**爆款特征参考：**
{common_patterns_summary}

**生成的视频时长要求：** {duration}s

请输出完整的分镜脚本，格式如下：
"""
【0-3s】(画面描述) + (口播/字幕)
【3-15s】...
【15-30s】...
...

完整口播文案：[汇总所有口播]
拍摄建议：[具体建议]
"""
```

