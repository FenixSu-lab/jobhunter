import io

p = "jobhunter/platforms/zhilian.py"
s = io.open(p, encoding="utf-8").read()

start_marker = "        # 动作：投递优先，其次开启对话"
end_marker = "    async def _try_send_chat(self, message: str) -> bool:"

i = s.find(start_marker)
j = s.find(end_marker)
if i < 0 or j < 0 or j <= i:
    raise SystemExit("markers not found")

body = s[i:j].rstrip() + "\n"
# 去掉原来的 return 缩进不变（同级方法体，缩进一致）

new = (
    "        return await self._apply_on_open_panel(job, message, panel)\n"
    "\n"
    "    async def _apply_on_open_panel(self, job: JobPosting, message: str, panel: dict) -> ActionResult:\n"
    "        \"\"\"在已打开并核对过的详情面板上执行投递/开聊（不重新搜索定位）。\"\"\"\n"
    + body
    + "\n"
)

s = s[:i] + new + s[j:]
io.open(p, "w", encoding="utf-8").write(s)
print("extracted _apply_on_open_panel")
