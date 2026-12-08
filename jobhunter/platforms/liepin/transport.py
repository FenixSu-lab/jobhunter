from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote, urljoin

import httpx

from jobhunter.core.base import JobPosting

SEARCH_API = "https://api-c.liepin.com/api/com.liepin.searchfront4c.pc-search-job"
HOME_URL = "https://www.liepin.com/"


def search_page_url(keyword: str, city_slug: str = "") -> str:
    prefix = f"https://www.liepin.com/city-{city_slug}" if city_slug else "https://www.liepin.com"
    return f"{prefix}/zhaopin/?scene=search&key={quote(keyword)}"


def job_url(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        return "https:" + value
    return urljoin(HOME_URL, value)


def request_payload(
    keyword: str,
    city_code: str,
    page: int,
    ck_id: str = "00000000000000000000000000000001",
) -> dict[str, Any]:
    return {
        "data": {
            "mainSearchPcConditionForm": {
                "city": city_code,
                "dq": city_code,
                "pubTime": "",
                "currentPage": max(0, page),
                "pageSize": 40,
                "key": keyword,
                "suggestTag": "",
                "workYearCode": "",
                "compId": "",
                "compName": "",
                "compTag": "",
                "industry": "",
                "salaryCode": "",
                "jobKind": "",
                "compScale": "",
                "compKind": "",
                "compStage": "",
                "eduLevel": "",
                "salaryLow": "",
                "salaryHigh": "",
            },
            "passThroughForm": {
                "scene": "init",
                "skId": "",
                "fkId": "",
                "ckId": ck_id,
                "suggest": None,
            },
        }
    }


def extract_jobs(payload: dict[str, Any], keyword: str, city: str) -> list[JobPosting]:
    if payload.get("flag") != 1:
        return []
    outer = payload.get("data") or {}
    inner = outer.get("data") or {}
    rows = inner.get("jobCardList") or []
    jobs: list[JobPosting] = []
    for row in rows:
        job = row.get("job") or {}
        company = row.get("comp") or {}
        recruiter = row.get("recruiter") or {}
        job_id = str(job.get("jobId") or "")
        if not job_id:
            continue
        labels = job.get("labels") or []
        tags = []
        for item in labels:
            if isinstance(item, str):
                tags.append(item)
            elif isinstance(item, dict):
                text = item.get("label") or item.get("name") or item.get("text")
                if text:
                    tags.append(str(text))
        jobs.append(
            JobPosting(
                platform="liepin",
                job_id=job_id,
                title=str(job.get("title") or ""),
                company=str(company.get("compName") or ""),
                salary=str(job.get("salary") or ""),
                city=str(job.get("dq") or city or ""),
                experience=str(job.get("requireWorkYears") or ""),
                degree=str(job.get("requireEduLevel") or ""),
                tags=tags,
                url=job_url(str(job.get("link") or "")),
                raw={
                    "job": job,
                    "comp": company,
                    "recruiter": recruiter,
                    "dataParams": row.get("dataParams") or {},
                    "keyword": keyword,
                    "search_city": city,
                    "pagination": outer.get("pagination") or {},
                },
            )
        )
    return jobs


def response_summary(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except Exception:
        return {
            "status": response.status_code,
            "body": response.content.decode("utf-8", "replace")[:500],
        }
    outer = payload.get("data") or {}
    inner = outer.get("data") if isinstance(outer, dict) else {}
    jobs = (inner or {}).get("jobCardList") or []
    return {
        "status": response.status_code,
        "flag": payload.get("flag"),
        "code": payload.get("code"),
        "message": payload.get("msg") or payload.get("message"),
        "jobs": len(jobs),
        "pagination": outer.get("pagination") if isinstance(outer, dict) else None,
    }


def debug_payload(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
