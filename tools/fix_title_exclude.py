import io
import re

p = "jobhunter/core/scoring.py"
s = io.open(p, encoding="utf-8").read()

start = s.find('"标题排除": [')
end = s.find("],", start)
if start < 0 or end < 0:
    raise SystemExit("block not found")

new_block = '''"标题排除": [
        # 能力边界外：算法/模型训练/推理/微调/预训练/芯片/嵌入式
        "算法", "模型训练", "训练推理", "推理", "微调", "预训练",
        "芯片", "AE工程师", "嵌入式",
        # 非用户技术栈（Python/后端为主，不做 Java、前端）
        "Java",
        "前端", "Android", "iOS", "客户端",
        # 非技术岗
        "训练师", "数据标注", "标注员", "标注",
        "UI", "设计师", "交互设计", "视觉设计", "产品设计",
        # 校招
        "届", "校招", "校园招聘",
    ],'''

s = s[:start] + new_block + s[end + 2:]
io.open(p, "w", encoding="utf-8").write(s)
print("replaced")

# 校验
import importlib
import sys
sys.path.insert(0, ".")
import jobhunter.core.scoring as sc
importlib.reload(sc)
print("excluded:", sc.PROFILE["标题排除"])
