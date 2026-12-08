from __future__ import annotations

import re
from typing import Any

from jobhunter.core.base import JobPosting


def _salary_to_k(value: str) -> str:
    value = (value or "").replace("×", "·")
    match = re.search(r"([\d.]+)\s*-\s*([\d.]+)\s*万", value)
    if not match:
        return value
    try:
        low = int(float(match.group(1)) * 10)
        high = int(float(match.group(2)) * 10)
        suffix = "·".join(value.split("·")[1:])
        return f"{low}-{high}K" + (f"·{suffix}" if suffix else "")
    except ValueError:
        return value


def _tags(item: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for raw in item.get("showSkillTags") or []:
        value = raw.get("tag") if isinstance(raw, dict) else raw
        if value:
            result.append(str(value))
    for raw in item.get("skillLabel") or []:
        value = raw.get("value") if isinstance(raw, dict) else raw
        if value:
            result.append(str(value))
    return list(dict.fromkeys(result))[:12]


def _detail_state(item: dict[str, Any]) -> dict[str, Any]:
    job_detail = item.get("jobDetailData") or {}
    position = job_detail.get("position") or {}
    return {
        "description": ((position.get("desc") or {}).get("description") or ""),
        "position": position,
        "company": job_detail.get("company") or {},
    }


def state_to_jobs(
    position_list: list[dict[str, Any]],
    keyword: str,
    city_code: str,
) -> list[JobPosting]:
    jobs: list[JobPosting] = []
    for index, item in enumerate(position_list):
        job_number = str(item.get("number") or item.get("jobId") or "")
        title = str(item.get("name") or "").strip()
        if not job_number or not title:
            continue
        detail = _detail_state(item)
        url = str(item.get("positionURL") or item.get("positionUrl") or "")
        jobs.append(
            JobPosting(
                platform="zhilian",
                job_id=job_number,
                title=title,
                company=str(item.get("companyName") or "").strip(),
                salary=_salary_to_k(str(item.get("salary60") or item.get("salaryReal") or "")),
                city=str(item.get("workCity") or ""),
                experience=str(item.get("workingExp") or ""),
                degree=str(item.get("education") or ""),
                tags=_tags(item),
                jd_text=detail["description"],
                url=url,
                raw={
                    "idx": index,
                    "keyword": keyword,
                    "city_code": city_code,
                    "salary_raw": item.get("salary60") or "",
                    "area": item.get("cityDistrict") or item.get("workCity") or "",
                    "job_number": job_number,
                    "job_id": item.get("jobId"),
                    "city_id": item.get("cityId") or "",
                    "company_id": item.get("companyId") or "",
                    "company_root_id": item.get("companyRootId") or "",
                    "apply_type": item.get("applyType"),
                    "chat_window": item.get("chatWindow"),
                    "has_applied": bool(item.get("hasAppliedPosition")),
                    "position_url": url,
                    "zhilian_state": item,
                    "jd_verified": len(detail["description"]) >= 40,
                },
            )
        )
    return jobs
