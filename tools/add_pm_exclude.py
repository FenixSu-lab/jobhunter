import io

p = "jobhunter/core/scoring.py"
s = io.open(p, encoding="utf-8").read()

# 在"岗位类型不符"里补产品经理（用户明确不投 AI产品经理）
anchor = '"岗位类型不符": ['
i = s.find(anchor)
if i < 0:
    raise SystemExit("anchor not found")
insert_at = i + len(anchor)
s = s[:insert_at] + '\n        "产品经理",' + s[insert_at:]
io.open(p, "w", encoding="utf-8").write(s)
print("added 产品经理")
