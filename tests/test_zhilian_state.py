from jobhunter.platforms.zhilian.state import state_to_jobs


def test_zhilian_initial_state_maps_jobs_and_details():
    positions = [
        {
            "number": "CC100J200",
            "jobId": 200,
            "name": "AI应用交付工程师",
            "companyName": "示例科技",
            "salary60": "2-3万·14薪",
            "workCity": "杭州",
            "workingExp": "5-10年",
            "education": "本科",
            "showSkillTags": [{"tag": "Python"}, {"tag": "RAG"}],
            "skillLabel": [{"value": "Agent"}],
            "positionURL": "https://www.zhaopin.com/jobdetail/CC100J200.htm",
            "cityId": "653",
            "companyId": "100",
            "applyType": "1",
            "chatWindow": 1,
            "hasAppliedPosition": False,
            "jobDetailData": {
                "position": {
                    "desc": {
                        "description": (
                            "负责企业 RAG 知识库、Agent 编排与私有化部署，"
                            "要求熟悉 Python、FastAPI 和客户现场交付。"
                        )
                    }
                }
            },
        }
    ]

    jobs = state_to_jobs(positions, "AI应用", "653")

    assert len(jobs) == 1
    job = jobs[0]
    assert job.platform == "zhilian"
    assert job.job_id == "CC100J200"
    assert job.title == "AI应用交付工程师"
    assert job.company == "示例科技"
    assert job.salary == "20-30K·14薪"
    assert job.tags == ["Python", "RAG", "Agent"]
    assert "私有化部署" in job.jd_text
    assert job.raw["jd_verified"] is True
    assert job.raw["city_id"] == "653"
