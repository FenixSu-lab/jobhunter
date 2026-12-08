"""
配置加载与合并。

设计目标（用户要求）：
    1. 决策规则集中在 config/profile.yaml —— 平台无关的唯一真相
    2. 简历相关（经历素材/附件/期望职位）在 config/resumes/<id>.yaml
    3. 平台特有（如智联左右分栏）在 config/platforms/<name>.yaml
    4. 代码只做执行，不做决策；换简历/换方向只改配置

加载优先级（后者覆盖前者）：
    profile.yaml  ->  resume.yaml  ->  platform.yaml
环境变量：
    JOBHUNTER_PROFILE   指定 profile 文件名（默认 profile）
    JOBHUNTER_RESUME    指定 resume_id（默认取 local/ 下的档案，否则用 example）
    JOBHUNTER_CONFIG_DIR 指定配置根目录
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

# jobhunter/core/config.py -> jobhunter/core -> jobhunter -> 工程根目录
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_DIR = os.environ.get(
    "JOBHUNTER_CONFIG_DIR", os.path.join(BASE_DIR, "config")
)


def _read_yaml(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _strs(values) -> list[str]:
    """把配置里的列表统一成字符串列表（YAML 会把 985/211 解析成 int）"""
    if not values:
        return []
    return [str(v) for v in values]


def _resume_dirs() -> list[str]:
    base = os.path.join(CONFIG_DIR, "resumes")
    return [d for d in (base, os.path.join(base, "local")) if os.path.isdir(d)]


def available_resumes() -> list[str]:
    names: list[str] = []
    for d in _resume_dirs():
        names += [
            os.path.splitext(f)[0]
            for f in os.listdir(d)
            if f.endswith((".yaml", ".yml"))
        ]
    return sorted(set(names))


def resume_path(resume_id: str) -> str:
    for d in _resume_dirs():
        for ext in (".yaml", ".yml"):
            path = os.path.join(d, f"{resume_id}{ext}")
            if os.path.exists(path):
                return path
    return ""


def available_platforms() -> list[str]:
    d = os.path.join(CONFIG_DIR, "platforms")
    if not os.path.isdir(d):
        return []
    return [os.path.splitext(f)[0] for f in os.listdir(d) if f.endswith((".yaml", ".yml"))]


@dataclass
class DecisionConfig:
    """合并后的决策配置（profile + resume + platform）"""

    profile: dict = field(default_factory=dict)
    resume: dict = field(default_factory=dict)
    platform: dict = field(default_factory=dict)
    resume_id: str = ""
    platform_name: str = ""

    # ---------- 便捷访问 ----------
    @property
    def direction(self) -> str:
        return self.profile.get("direction", "") or self.resume.get("direction", "")

    def get(self, key: str, default: Any = None) -> Any:
        """按 平台 -> 简历 -> 核心 的顺序取值"""
        for src in (self.platform, self.resume, self.profile):
            if isinstance(src, dict) and key in src:
                return src[key]
        return default

    # ---------- 决策字段（统一入口） ----------
    @property
    def capability_exclusions(self) -> list[str]:
        return _strs(self.profile.get("capability_exclusions"))

    @property
    def stack_exclusions(self) -> list[str]:
        return _strs(self.profile.get("stack_exclusions"))

    @property
    def non_technical_titles(self) -> list[str]:
        return _strs(self.profile.get("non_technical_titles"))

    @property
    def entry_level_markers(self) -> list[str]:
        return _strs(self.profile.get("entry_level_markers"))

    @property
    def education_exclusions(self) -> list[str]:
        # YAML 会把 985 / 211 解析成 int，这里统一转字符串
        return _strs(self.profile.get("education_exclusions"))

    @property
    def language_exclusions(self) -> list[str]:
        langs = self.profile.get("languages") or {}
        items = _strs(self.profile.get("language_exclusions"))
        if langs.get("english_oral"):
            # 会英语口语 -> 不再按口语要求排除
            return [x for x in items
                    if "口语" not in x and "spoken" not in x.lower() and "fluent" not in x.lower()]
        return items

    @property
    def positive_signals(self) -> list[str]:
        """准入闸门信号（AI 本体信号）；delivery_signals 只加分不作准入"""
        return _strs(self.profile.get("ai_signals"))

    @property
    def delivery_signals(self) -> list[str]:
        return _strs(self.profile.get("delivery_signals"))

    @property
    def jd_stack_exclusions(self) -> list[dict]:
        return list(self.profile.get("jd_stack_exclusions") or [])

    @property
    def salary_floor_k(self) -> int:
        """薪资下限（K/月），0 表示不过滤"""
        try:
            return int(self.profile.get("salary_floor_k") or 0)
        except (TypeError, ValueError):
            return 0

    @property
    def jd_quality(self) -> dict:
        q = dict(self.profile.get("jd_quality") or {})
        q.update(self.platform.get("jd_quality") or {})
        return q

    @property
    def thresholds(self) -> dict:
        return dict(self.profile.get("thresholds") or {})

    @property
    def scoring_dimensions(self) -> dict:
        return dict(self.profile.get("scoring_dimensions") or {})

    @property
    def experience_bank(self) -> dict:
        return dict(self.resume.get("experience_bank") or {})

    @property
    def closing_lines(self) -> dict:
        return dict(self.resume.get("closing_lines") or {})

    @property
    def greeting_max_chars(self) -> int:
        return int(self.resume.get("greeting_max_chars") or 100)

    @property
    def search_keywords(self) -> list[str]:
        return list(self.resume.get("search_keywords") or [])

    @property
    def attachment_pdf(self) -> str:
        return (self.resume.get("files") or {}).get("attachment_pdf", "")

    @property
    def city_codes(self) -> dict:
        return dict(self.platform.get("city_codes") or {})

    @property
    def limits(self) -> dict:
        return dict(self.platform.get("limits") or {})

    @property
    def selectors(self) -> dict:
        return dict(self.platform.get("selectors") or {})

    @property
    def action(self) -> dict:
        return dict(self.platform.get("action") or {})


def _pick_resume(resume_id: str | None) -> str:
    resume_id = resume_id or os.environ.get("JOBHUNTER_RESUME")
    if resume_id:
        return resume_id
    all_ids = available_resumes()
    if not all_ids:
        return ""
    # 优先使用 local/ 里的私人简历；仓库自带 example 只做演示。
    private_ids = [
        x for x in all_ids if x != "example" and not x.startswith("test_")
    ]
    return private_ids[0] if private_ids else "example"


@lru_cache(maxsize=32)
def load_decision(platform_name: str = "", resume_id: str | None = None) -> DecisionConfig:
    """加载并合并配置（带缓存）。

    Args:
        platform_name: boss / zhilian / ...，空则不加载平台配置
        resume_id: 简历档案 id，空则用默认
    """
    profile_file = os.environ.get("JOBHUNTER_PROFILE", "profile")
    profile = _read_yaml(os.path.join(CONFIG_DIR, f"{profile_file}.yaml"))

    rid = _pick_resume(resume_id)
    path = resume_path(rid) if rid else ""
    resume = _read_yaml(path) if path else {}

    platform = {}
    if platform_name:
        platform = _read_yaml(os.path.join(CONFIG_DIR, "platforms", f"{platform_name}.yaml"))

    return DecisionConfig(
        profile=profile, resume=resume, platform=platform,
        resume_id=rid, platform_name=platform_name,
    )


def reload_config() -> None:
    """清缓存，让修改后的配置立即生效（进程内）"""
    load_decision.cache_clear()
