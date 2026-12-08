from __future__ import annotations

from bs4 import BeautifulSoup

from jobhunter.core.base import JobPosting


def parse_job_detail(html: str, job: JobPosting) -> JobPosting:
    soup = BeautifulSoup(html, "html.parser")
    intro = soup.select_one('[data-selector="job-intro-content"]')
    company = soup.select_one('[data-selector="company-intro-container"]')
    text_parts = []
    if intro:
        text_parts.extend(intro.stripped_strings)
    if company:
        company_text = "\n".join(company.stripped_strings)
        if company_text:
            text_parts.append("公司介绍\n" + company_text)
    job.jd_text = "\n".join(text_parts).strip()

    detail_box = soup.select_one(".job-detail-box")
    if detail_box:
        lines = [line.strip() for line in detail_box.stripped_strings if line.strip()]
        if lines and not job.title:
            job.title = lines[0]
    raw = dict(job.raw or {})
    raw["jd_verified"] = len(job.jd_text) >= 40
    raw["jd_error"] = "" if raw["jd_verified"] else "猎聘详情页 JD 不完整"
    job.raw = raw
    return job
