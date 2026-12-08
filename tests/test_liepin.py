import asyncio
import json

from jobhunter.core.base import JobPosting
from jobhunter.control.task_runner import default_adapter_factory
from jobhunter.platforms.liepin.adapter import LiepinAdapter
from jobhunter.platforms.liepin.detail import parse_job_detail
from jobhunter.platforms.liepin.transport import extract_jobs


def _search_payload():
    return {
        "flag": 1,
        "data": {
            "data": {
                "jobCardList": [
                    {
                        "job": {
                            "jobId": "123456",
                            "title": "AI应用交付工程师",
                            "salary": "25-35k",
                            "dq": "杭州",
                            "requireWorkYears": "5-10年",
                            "requireEduLevel": "统招本科",
                            "labels": ["Python", {"label": "RAG"}],
                            "link": "/job/1123456.shtml",
                        },
                        "comp": {
                            "compName": "示例科技",
                            "compScale": "1000-2000人",
                            "compIndustry": "企业服务",
                        },
                        "recruiter": {"recruiterName": "招聘经理"},
                    }
                ]
            },
            "pagination": {"currentPage": 0, "totalPage": 10},
        },
    }


def test_liepin_search_payload_maps_to_job_posting():
    jobs = extract_jobs(_search_payload(), "AI应用", "杭州")

    assert len(jobs) == 1
    job = jobs[0]
    assert job.platform == "liepin"
    assert job.job_id == "123456"
    assert job.company == "示例科技"
    assert job.salary == "25-35k"
    assert job.url == "https://www.liepin.com/job/1123456.shtml"
    assert job.tags == ["Python", "RAG"]


def test_liepin_detail_parser_extracts_jd():
    job = JobPosting(
        platform="liepin",
        job_id="123456",
        title="AI应用交付工程师",
        company="示例科技",
        url="https://www.liepin.com/job/1123456.shtml",
    )
    html = """
    <section class="job-detail-box"></section>
    <section class="job-intro-container">
      <dd data-selector="job-intro-content">
        负责企业内部 RAG 知识库、Agent 编排和私有化部署。
        要求熟悉 Python、FastAPI、SQL 和客户现场交付。
      </dd>
    </section>
    <section data-selector="company-intro-container">
      企业数字化服务公司。
    </section>
    """

    parsed = parse_job_detail(html, job)

    assert "RAG 知识库" in parsed.jd_text
    assert "客户现场交付" in parsed.jd_text
    assert "公司介绍" in parsed.jd_text
    assert parsed.raw["jd_verified"] is True


class FakeLoginTab:
    def __init__(self, payload):
        self.payload = payload

    async def evaluate(self, expression):
        return json.dumps(self.payload)


def test_liepin_login_requires_valid_cookie_and_user_key():
    adapter = LiepinAdapter(profile_dir="_profile_liepin")
    adapter._tab = FakeLoginTab(
        {
            "loginCookie": True,
            "uniqueKey": True,
            "hasLoginEntry": False,
            "url": "https://www.liepin.com/",
        }
    )
    assert asyncio.run(adapter.is_logged_in()) is True

    adapter._tab = FakeLoginTab(
        {
            "loginCookie": True,
            "uniqueKey": False,
            "hasLoginEntry": True,
            "url": "https://www.liepin.com/",
        }
    )
    assert asyncio.run(adapter.is_logged_in()) is False


def test_liepin_is_registered_in_task_runner():
    adapter = default_adapter_factory("liepin", "_profile_liepin")

    assert isinstance(adapter, LiepinAdapter)
