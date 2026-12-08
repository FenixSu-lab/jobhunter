from jobhunter.control.matching import evaluate_rules, title_relevance
from jobhunter.control.seed import build_seed_strategy
from jobhunter.core.base import JobPosting


def _config():
    return build_seed_strategy()[2]


def test_digital_implementation_is_now_a_core_fde_direction():
    job = JobPosting(
        platform="boss",
        job_id="digital-1",
        title="数字化系统实施工程师",
        company="示例制造",
        salary="18-28K",
        city="杭州",
        jd_text=(
            "负责企业数字化转型项目，开展业务调研、ERP/MES 系统实施、"
            "数据打通、客户现场上线验收和持续优化。"
        ),
        raw={"jd_verified": True},
    )

    result = evaluate_rules(job, _config())

    assert result.passed
    assert result.score > 0
    assert title_relevance(job) > 0


def test_generic_it_support_is_still_not_an_fde_direction():
    job = JobPosting(
        platform="boss",
        job_id="support-1",
        title="OA系统运维支持",
        company="示例公司",
        salary="15-18K",
        city="杭州",
        jd_text=(
            "负责 OA 系统账号开通、员工工单处理、电脑和打印机维护、"
            "网络巡检、软件安装与内部用户日常支持，处理常见故障。"
        ),
        raw={"jd_verified": True},
    )

    result = evaluate_rules(job, _config())

    assert not result.passed
    assert "非AI方向" in (result.skip_reason or "")
