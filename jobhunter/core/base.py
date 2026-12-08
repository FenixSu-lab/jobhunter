"""
求职自动化平台适配器基类与注册表。

设计目标：
- 每个招聘平台实现一个 PlatformAdapter 子类
- 上层 JobAgent 只依赖抽象接口，新增平台不需要改上层逻辑
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


@dataclass
class JobPosting:
    """一条标准化职位信息（跨平台统一结构）"""

    platform: str
    job_id: str
    title: str
    company: str
    salary: str = ""
    city: str = ""
    experience: str = ""
    degree: str = ""
    tags: list[str] = field(default_factory=list)
    jd_text: str = ""
    url: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResumeProfile:
    """投递用的简历档案"""

    platform: str
    profile_name: str
    resume_text: str
    expect_position: str = ""
    expect_city: str = ""
    tags: list[str] = field(default_factory=list)
    attachment_pdf: str = ""


@dataclass
class ActionResult:
    """一次平台动作的执行结果"""

    ok: bool
    action: str
    detail: str = ""
    data: Any = None
    needs_human: bool = False  # True 表示遇到验证码/验证，需要人工介入


class PlatformAdapter(abc.ABC):
    """平台适配器抽象基类。

    新增一个平台 = 实现这个接口 + 在 registry 中注册。
    """

    # 平台标识
    name: str = "base"
    # 展示名
    display_name: str = "基础平台"
    # 该平台的持久化 profile 目录名
    profile_dirname: str = "_profile_base"
    # 平台主页
    home_url: str = ""
    # 登录页（通常需要人工扫码）
    login_url: str = ""

    @abc.abstractmethod
    async def launch(self) -> None:
        """启动浏览器（使用持久化 profile）"""

    @abc.abstractmethod
    async def ensure_login(self) -> ActionResult:
        """检查登录态，未登录则引导人工扫码"""

    @abc.abstractmethod
    async def search_jobs(self, keyword: str, city: str = "", page: int = 1) -> list[JobPosting]:
        """搜索职位"""

    @abc.abstractmethod
    async def get_job_detail(self, job: JobPosting) -> JobPosting:
        """获取职位详情（含 JD 全文）"""

    @abc.abstractmethod
    async def greet(self, job: JobPosting, message: str) -> ActionResult:
        """打招呼 / 投递"""

    async def get_resumes(self) -> list[ResumeProfile]:
        """获取账号下可用简历（默认实现：读取本地档案）"""
        return []

    async def close(self) -> None:
        """关闭浏览器"""


class PlatformRegistry:
    """平台注册表"""

    def __init__(self) -> None:
        self._platforms: dict[str, PlatformAdapter] = {}

    def register(self, adapter: PlatformAdapter) -> None:
        self._platforms[adapter.name] = adapter
        # 自动导入平台模块（避免忘记注册）
        if adapter.name not in _BUILTIN_LOADED:
            pass

    def get(self, name: str) -> PlatformAdapter | None:
        return self._platforms.get(name)

    def all(self) -> list[PlatformAdapter]:
        return list(self._platforms.values())

    def __contains__(self, name: object) -> bool:
        return name in self._platforms


_BUILTIN_LOADED: set[str] = set()


def load_builtin_platforms() -> PlatformRegistry:
    """加载内置招聘平台。"""
    registry = PlatformRegistry()
    try:
        from ..platforms.boss import BossZhipinAdapter

        registry.register(BossZhipinAdapter())
        _BUILTIN_LOADED.add("boss")
    except Exception as exc:  # pragma: no cover
        print(f"[warn] 加载 BOSS 适配器失败: {exc}")

    try:
        from ..platforms.zhilian import ZhilianAdapter

        registry.register(ZhilianAdapter())
        _BUILTIN_LOADED.add("zhilian")
    except Exception as exc:  # pragma: no cover
        print(f"[warn] 加载智联适配器失败: {exc}")

    try:
        from ..platforms.liepin import LiepinAdapter

        registry.register(LiepinAdapter())
        _BUILTIN_LOADED.add("liepin")
    except Exception as exc:  # pragma: no cover
        print(f"[warn] 加载猎聘适配器失败: {exc}")

    return registry
