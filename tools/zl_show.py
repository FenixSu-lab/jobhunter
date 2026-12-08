import io
import json

d = json.load(io.open("output/zl_rescore.json", encoding="utf-8"))
order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "SKIP": 3}
d.sort(key=lambda x: (order.get(x["priority"], 9), -x["score"]))

lines = []
for p in ("HIGH", "MEDIUM", "LOW"):
    items = [x for x in d if x["priority"] == p]
    if not items:
        continue
    lines.append(f"=== {p} ({len(items)}) ===")
    for x in items:
        lines.append(f"  {x['score']:>3} | {x['title'][:34]} | {x['company'][:18]} | JD {x['jd_len']}字 | {x['reasons'][0]}")
    lines.append("")

skips = [x for x in d if x["priority"] == "SKIP"]
lines.append(f"=== SKIP ({len(skips)}) 前 20 ===")
for x in skips[:20]:
    lines.append(f"  {x['title'][:34]} | {x['reasons'][0]}")

io.open("output/zl_final_list.txt", "w", encoding="utf-8").write("\n".join(lines))
print("written")
