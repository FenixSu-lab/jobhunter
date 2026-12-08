"""核心抽象：平台适配器、统一数据结构、注册表。"""

from .base import (
    ActionResult,
    JobPosting,
    PlatformAdapter,
    PlatformRegistry,
    ResumeProfile,
    load_builtin_platforms,
)

__all__ = [
    "ActionResult",
    "JobPosting",
    "PlatformAdapter",
    "PlatformRegistry",
    "ResumeProfile",
    "load_builtin_platforms",
]