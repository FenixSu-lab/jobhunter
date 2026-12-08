from __future__ import annotations

import json
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.core.config import load_decision

from .database import BASE_DIR
from .models import (
    PlatformAccount,
    Resume,
    ResumeAccountBinding,
    ResumeVersion,
)
from .models import Strategy


def _jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def build_seed_strategy() -> tuple[str, str, dict, str]:
    decision = load_decision("")
    profile = decision.profile
    resume = decision.resume
    text_rel = (resume.get("files") or {}).get("text", "resume_example.txt")
    text_path = BASE_DIR / text_rel
    text = text_path.read_text(encoding="utf-8") if text_path.exists() else ""
    config = {
        "direction": profile.get("direction", ""),
        "strategy_name": resume.get(
            "strategy_name", "FDE / 数字化实施与 AI 应用交付 默认策略"
        ),
        "direction_detail": profile.get("direction_detail", ""),
        "expected_positions": resume.get("expected_positions", []),
        "search_keywords": resume.get("search_keywords", []),
        "skill_tags": resume.get("skill_tags", []),
        "experience_bank": resume.get("experience_bank", {}),
        "closing_lines": resume.get("closing_lines", {}),
        "greeting_max_chars": resume.get("greeting_max_chars", 100),
        "capability_exclusions": profile.get("capability_exclusions", []),
        "stack_exclusions": profile.get("stack_exclusions", []),
        "non_technical_titles": profile.get("non_technical_titles", []),
        "entry_level_markers": profile.get("entry_level_markers", []),
        "education_exclusions": profile.get("education_exclusions", []),
        "language_exclusions": profile.get("language_exclusions", []),
        "languages": profile.get("languages", {}),
        "ai_signals": profile.get("ai_signals", []),
        "delivery_signals": profile.get("delivery_signals", []),
        "jd_stack_exclusions": profile.get("jd_stack_exclusions", []),
        "jd_quality": profile.get("jd_quality", {}),
        "salary_floor_k": profile.get("salary_floor_k", 0),
        "scoring_dimensions": profile.get("scoring_dimensions", {}),
        "thresholds": profile.get("thresholds", {}),
        "cities": ["杭州", "苏州"],
        "auto_threshold": 80,
        "review_threshold": 70,
        "evidence_coverage_threshold": 0.7,
        "max_send": 10,
        "max_fetch": 30,
        "daily_limit": 90,
        "interval_seconds": 25,
    }
    return resume.get("display_name", "FDE 2026"), text, _jsonable(config), str(text_path)


def ensure_default_accounts(session: Session) -> int:
    version = session.scalar(select(ResumeVersion).order_by(ResumeVersion.id).limit(1))
    if version is None:
        return 0
    account_specs = (
        ("boss", "BOSS 主账号", BASE_DIR / "_userdata"),
        ("zhilian", "智联主账号", BASE_DIR / "_profile_zhilian"),
        ("liepin", "猎聘主账号", BASE_DIR / "_profile_liepin"),
    )
    created = 0
    for platform, display_name, profile_dir in account_specs:
        account = session.scalar(
            select(PlatformAccount)
            .where(PlatformAccount.platform == platform)
            .order_by(PlatformAccount.id)
            .limit(1)
        )
        if account is None:
            account = PlatformAccount(
                platform=platform,
                display_name=display_name,
                profile_dir=str(profile_dir),
                login_status="unknown",
            )
            session.add(account)
            session.flush()
            created += 1
        binding = session.scalar(
            select(ResumeAccountBinding)
            .where(
                ResumeAccountBinding.resume_version_id == version.id,
                ResumeAccountBinding.platform_account_id == account.id,
            )
            .limit(1)
        )
        if binding is None:
            session.add(
                ResumeAccountBinding(
                    resume_version_id=version.id,
                    platform_account_id=account.id,
                )
            )
    session.commit()
    return created


def seed_default_workspace(session: Session) -> bool:
    """Import the existing FDE configuration exactly once."""
    if session.scalar(select(Resume.id).limit(1)) is not None:
        ensure_default_accounts(session)
        return False

    name, text, strategy_config, source_path = build_seed_strategy()
    resume = Resume(
        name=name,
        direction=strategy_config.get("direction", ""),
        draft_text=text,
        draft_content={
            "summary": text[:800],
            "experience": text,
            "raw_text": text,
        },
    )
    session.add(resume)
    session.flush()
    version = ResumeVersion(
        resume_id=resume.id,
        version_no=1,
        text=text,
        content_json=resume.draft_content,
        source_file_name=Path(source_path).name,
        source_path=source_path,
        content_hash=__import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
    )
    session.add(version)
    session.flush()
    strategy = Strategy(
        name=strategy_config.get(
            "strategy_name", "FDE / 数字化实施与 AI 应用交付 默认策略"
        ),
        resume_id=resume.id,
        config=strategy_config,
    )
    session.add(strategy)

    session.flush()
    ensure_default_accounts(session)
    session.commit()
    return True

