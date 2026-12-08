"""记录一次误操作：诊断脚本点「先聊聊」时，实际向一个不合格岗位发出了打招呼语。"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.base import JobPosting
from jobhunter.core.db import ensure_schema, record_application

ensure_schema()

job = JobPosting(
    platform="zhilian",
    job_id="direct:钠存科技(杭州)有限公司:终端AI处理器芯片市场及应用开发AE工程师",
    title="终端AI处理器芯片市场及应用开发AE工程师",
    company="钠存科技(杭州)有限公司",
    salary="8000-16000元",
    city="杭州",
    raw={"direct": True, "note": "probe 诊断脚本误触"},
)

res = record_application(
    job, 0, "WRONG",
    "（诊断脚本误触，非计划投递）",
    status="wrong_jd",
    detail="诊断聊天界面 DOM 时点击『先聊聊』，向非目标岗位发出了平台默认招呼语；已记录为误投",
)
print("recorded:", res)
