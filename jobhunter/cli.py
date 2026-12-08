#!/usr/bin/env python
"""
求职自动化主入口。

用法：
    python -u -m jobhunter.cli platforms
    python -u -m jobhunter.cli search boss "AI应用开发" --city 杭州
    python -u -m jobhunter.cli rank boss "AI应用开发" --city 杭州 --detail
    python -u -m jobhunter.cli apply boss "AI应用开发" --city 杭州 --limit 5 --dry-run
    python -u -m jobhunter.cli apply boss "FDE,AI应用交付" --city 杭州 --limit 20 --yes
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_DIR, "output")
os.makedirs(OUT_DIR, exist_ok=True)

from jobhunter.core import load_builtin_platforms
from jobhunter.core.base import JobPosting
from jobhunter.core.config import load_decision
from jobhunter.core.scoring import rank_jobs, summarize, title_priority, title_reject_reason


# ----------------------------------------------------------------------
# 通用
# ----------------------------------------------------------------------
def _get_adapter(platform_name: str):
    reg = load_builtin_platforms()
    adapter = reg.get(platform_name)
    if adapter is None:
        print(f"[error] 未找到平台: {platform_name}")
        sys.exit(1)
    return adapter


def _keywords(raw: str) -> list[str]:
    return [k.strip() for k in raw.split(",") if k.strip()]


def _only_list(args) -> list[str] | None:
    """--only "标题A|标题B" → 只处理这些标题（用户确认清单后精确执行）"""
    raw = getattr(args, "only", "") or ""
    items = [x.strip() for x in raw.replace("|", ",").split(",") if x.strip()]
    return items or None


async def _prepare(adapter, keywords: list[str], city: str,
                   detail: bool, detail_max: int,
                   only: list[str] | None = None) -> list:
    """在【同一个浏览器会话】内：搜索所有关键词 → 合并去重 → 抓 JD

    only: 只保留标题包含其中任一子串的岗位（用于「确认清单后精确执行」）
    """
    await adapter.launch()
    try:
        login = await adapter.ensure_login()
        if not login.ok:
            print(f"[error] {login.detail}")
            return []

        merged: dict[str, object] = {}
        for kw in keywords:
            print(f"\n[{adapter.display_name}] 搜索: {kw} {city}")
            try:
                jobs = await adapter.search_jobs(kw, city=city)
            except Exception as exc:
                print(f"  [!] 搜索失败: {exc}")
                continue
            print(f"  抓到 {len(jobs)} 条")
            new = 0
            for j in jobs:
                if j.job_id not in merged:
                    merged[j.job_id] = j
                    new += 1
            print(f"  新增 {new} 条（累计去重 {len(merged)}）")

        jobs = list(merged.values())
        print(f"\n[{adapter.display_name}] 去重后共 {len(jobs)} 条")

        # ---- 1) 指定标题（用户确认过的清单） ----
        # 智联卡片标题与面板标题经常不同（卡片简称、面板全称），
        # 若此时按卡片标题预过滤，会把目标岗位提前丢掉。
        # 因此指定标题时不做预过滤，统一在抓完详情后按【面板标题】精确过滤。
        if only:
            print(f"[{adapter.display_name}] 指定了标题，抓取后按面板标题精确过滤")

        # ---- 2) 卡片级去重（智联同一岗位可能在不同关键词下重复出现） ----
        seen_card: set[tuple[str, str]] = set()
        uniq_cards = []
        for j in jobs:
            key = ((j.title or "").strip(), (j.company or "").strip())
            if key in seen_card:
                continue
            seen_card.add(key)
            uniq_cards.append(j)
        if len(uniq_cards) != len(jobs):
            print(f"[{adapter.display_name}] 卡片去重: {len(jobs)} -> {len(uniq_cards)}")
        jobs = uniq_cards

        # ---- 3) 标题级预筛：不抓 JD 就能排除的，别浪费抓取额度 ----
        pre = []
        dropped: dict[str, int] = {}
        for j in jobs:
            reason = title_reject_reason(j)
            if reason:
                key = reason.split("(")[0]
                dropped[key] = dropped.get(key, 0) + 1
                continue
            pre.append(j)
        if dropped:
            detail_txt = "、".join(f"{k}{v}" for k, v in dropped.items())
            print(f"[{adapter.display_name}] 标题预筛: {len(jobs)} -> {len(pre)}（{detail_txt}）")
        jobs = pre

        # ---- 4) 按标题相关度排序：把抓取额度花在最像 AI 应用岗的岗位上 ----
        jobs.sort(key=title_priority, reverse=True)

        if detail and jobs and hasattr(adapter, "enrich_details"):
            jobs = await adapter.enrich_details(jobs, max_items=detail_max)

            # 指定了目标但没抓全 -> 继续抓后面的卡片，直到目标都出现或抓完
            if only:
                lowered = [o.lower() for o in only]
                found = [j for j in jobs[:detail_max]
                         if any(o in (j.title or "").lower() for o in lowered)]
                tail = jobs[detail_max:]
                if len(found) < len(only) and tail:
                    print(f"[{adapter.display_name}] 只找到 {len(found)}/{len(only)} 个目标，"
                          f"继续抓取剩余 {len(tail)} 个卡片...")
                    extra = await adapter.enrich_details(tail, max_items=len(tail))
                    jobs = jobs[:detail_max] + extra

            # 抓完详情后 job_id 可能重算（如智联以面板内容为准），需要二次去重
            uniq: dict[str, object] = {}
            for j in jobs:
                uniq.setdefault(j.job_id, j)
            if len(uniq) != len(jobs):
                print(f"[{adapter.display_name}] 详情后二次去重: {len(jobs)} -> {len(uniq)}")
            jobs = list(uniq.values())

        # ---- 5) 指定标题的最终过滤（用面板标题，更准） ----
        if only:
            lowered = [o.lower() for o in only]
            kept = [j for j in jobs if any(o in (j.title or "").lower() for o in lowered)]
            print(f"[{adapter.display_name}] 按面板标题最终过滤 -> {len(kept)} 条")
            jobs = kept
        return jobs
    finally:
        pass  # 由调用方决定何时 close（apply 需要继续用同一个会话）


# ----------------------------------------------------------------------
# 命令
# ----------------------------------------------------------------------
def cmd_platforms(args) -> None:
    reg = load_builtin_platforms()
    print("已注册平台：")
    for p in reg.all():
        name = p.name
        # 检查 profile 是否存在
        profile = os.path.join(BASE_DIR, p.profile_dirname)
        logged = "已初始化" if os.path.isdir(profile) else "未初始化"
        print(f"  - {name:10s} {p.display_name:10s} profile={p.profile_dirname:18s} ({logged})")
    print("\n待接入：领英 / 脉脉")


def _load_targets(args) -> list[tuple[str, str, str]]:
    """读取直达目标：--company/--title 或 --file（每行：公司 | 岗位 | 招呼语可选）"""
    import re as _re

    items: list[tuple[str, str, str]] = []
    if getattr(args, "company", ""):
        items.append((args.company.strip(), (args.title or "").strip(), (args.message or "").strip()))
    path = getattr(args, "file", "")
    if path:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [p.strip() for p in _re.split(r"[|\t]", line)]
                company = parts[0]
                title = parts[1] if len(parts) > 1 else ""
                msg = parts[2] if len(parts) > 2 else ""
                if company:
                    items.append((company, title, msg))
    return items


def cmd_target(args) -> None:
    """直达投递：按「公司 + 岗位标题」定位到那一个卡片再投，不撒网。"""
    from jobhunter.core.db import ensure_schema, record_application
    from jobhunter.core.greeting import generate_greeting
    from jobhunter.core.scoring import score_job

    targets = _load_targets(args)
    if not targets:
        print("[error] 没有目标。用 --company/--title 或 --file 指定")
        return

    db_ok = True
    try:
        ensure_schema()
    except Exception as exc:
        db_ok = False
        print(f"[warn] 数据库不可用，记录不入库: {exc}")

    async def run():
        adapter = _get_adapter(args.platform)
        if not hasattr(adapter, "greet_direct"):
            print(f"[error] {adapter.display_name} 暂不支持直达投递")
            return
        await adapter.launch()
        try:
            login = await adapter.ensure_login()
            if not login.ok:
                print(f"[error] {login.detail}")
                return
            for company, title, msg in targets:
                print(f"\n[{adapter.display_name}] 直达：{title or '(任意)'} @ {company}")
                job = JobPosting(
                    platform=args.platform,
                    job_id=f"direct:{company}:{title}",
                    title=title,
                    company=company,
                    city=args.city,
                    raw={"direct": True, "city_code": args.city},
                )

                # 先定位并核对面板（不投）
                info = await adapter.locate_direct(job)
                if not info.get("ok"):
                    print(f"  -> 未找到：{info.get('error')}")
                    await adapter._tab.sleep(args.interval)
                    continue

                panel = info.get("panel") or {}
                job.title = (panel.get("title") or title)[:120]
                job.company = (panel.get("company") or company)[:120]
                job.jd_text = (panel.get("jd") or "").strip()
                job.raw.update({"keyword": info["keyword"], "idx": info["idx"]})

                # 投前打分：定位到的岗位也可能不合适（如标题像、JD 是 Java）
                scored = score_job(job)
                print(f"     面板标题: {job.title} | 公司: {job.company}")
                print(f"     JD: {job.jd_text[:100]}")
                print(f"     评分: [{scored.priority} {scored.score}] {scored.reasons[0]}")

                if args.dry_run:
                    await adapter._tab.sleep(args.interval)
                    continue

                if scored.priority == "SKIP" and not args.force:
                    print("  -> 跳过：规则判定不合适（确认要投可加 --force）")
                    await adapter._tab.sleep(args.interval)
                    continue

                message = msg or generate_greeting(job, max(scored.score, 60))
                print(f"  招呼语: {message[:60]}...")
                res = await adapter._apply_on_open_panel(job, message, panel)
                print(f"  -> {'OK' if res.ok else 'FAIL'}: {res.detail}")
                if db_ok:
                    try:
                        record_application(
                            job, 0, "DIRECT", message,
                            status="sent" if res.ok else "failed",
                            detail=res.detail,
                        )
                    except Exception as exc:
                        print(f"  [warn] 入库失败: {exc}")
                await adapter._tab.sleep(args.interval)
        finally:
            await adapter.close()

    asyncio.run(run())


def cmd_config(args) -> None:
    """打印当前生效的决策配置（人可读），用于确认"系统按什么规则在跑"。"""
    cfg = load_decision(getattr(args, "platform", "") or "")
    print("=" * 66)
    print("当前生效配置")
    print("=" * 66)
    print(f"简历档案   : {cfg.resume_id}  ({cfg.resume.get('display_name', '')})")
    print(f"平台       : {cfg.platform_name or '（未指定）'}")
    print(f"方向       : {cfg.direction}")
    print(f"经验年限   : {'不设限' if (cfg.profile.get('experience') or {}).get('ignore_years') else '按配置'}")
    print(f"薪资下限   : {'不过滤' if not cfg.salary_floor_k else f'{cfg.salary_floor_k}K/月'}")
    print(f"英语口语   : {'会（不排除口语要求）' if (cfg.profile.get('languages') or {}).get('english_oral') else '不会（排除口语要求岗位）'}")
    print(f"JD 闸门    : {cfg.jd_quality.get('min_chars')}~{cfg.jd_quality.get('max_chars')} 字，"
          f"校验={cfg.jd_quality.get('require_verified')}")
    th = cfg.thresholds
    print(f"优先级阈值 : HIGH>={th.get('high')} MEDIUM>={th.get('medium')} "
          f"(HIGH需FDE信号={th.get('high_requires_fde_signal')})")

    print("\n[硬排除] 能力边界外")
    print("  " + "、".join(cfg.capability_exclusions))
    print("[硬排除] 技术栈外")
    print("  " + "、".join(cfg.stack_exclusions))
    print("[硬排除] 非技术岗")
    print("  " + "、".join(cfg.non_technical_titles[:24]) + " ...")
    print("[硬排除] 校招/实习")
    print("  " + "、".join(cfg.entry_level_markers))
    print("[硬排除] 学历")
    print("  " + "、".join(cfg.education_exclusions))

    print("\n[正向闸门] JD 必须命中其一")
    print("  " + "、".join(cfg.positive_signals))

    print("\n[维度权重]")
    for group, dims in cfg.scoring_dimensions.items():
        for label, spec in dims.items():
            print(f"  {group}/{label}: {spec.get('weight')}")

    if cfg.platform_name:
        print(f"\n[平台] layout = {cfg.platform.get('layout')}")
        if cfg.platform.get("layout_decision"):
            for line in str(cfg.platform["layout_decision"]).strip().splitlines():
                print("  " + line)
        print(f"[平台] profile_dir = {cfg.platform.get('profile_dir')}")
        print(f"[平台] 日限额 = {cfg.limits.get('daily_greet')}，"
              f"间隔 = {cfg.limits.get('default_interval')}s")
        print(f"[平台] 城市码 = {json.dumps(cfg.city_codes, ensure_ascii=False)}")

    print("\n[简历绑定]")
    print(f"  文本: {cfg.resume.get('files', {}).get('text')}")
    print(f"  附件: {cfg.resume.get('files', {}).get('attachment_pdf')}")
    print(f"  期望职位: {'、'.join(cfg.resume.get('expected_positions') or [])}")
    print(f"  搜索词: {'、'.join(cfg.search_keywords)}")


def cmd_search(args) -> None:
    async def run():
        a = _get_adapter(args.platform)
        try:
            jobs = await _prepare(a, _keywords(args.keyword), args.city,
                                  args.detail, args.detail_max,
                                  only=_only_list(args))
        finally:
            await a.close()
        return jobs

    jobs = asyncio.run(run())
    path = os.path.join(OUT_DIR, f"jobs_{args.platform}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump([j.__dict__ for j in jobs], f, ensure_ascii=False, indent=2)
    print(f"\n已保存: {path}（共 {len(jobs)} 条）")
    for j in jobs[:25]:
        print(f"- {j.title} | {j.company} | {j.salary} | {j.city}")


def cmd_rank(args) -> None:
    async def run():
        a = _get_adapter(args.platform)
        try:
            jobs = await _prepare(a, _keywords(args.keyword), args.city,
                                  args.detail, args.detail_max,
                                  only=_only_list(args))
        finally:
            await a.close()
        return jobs

    jobs = asyncio.run(run())
    scored = rank_jobs(jobs)
    print(summarize(scored))
    path = os.path.join(OUT_DIR, f"ranked_{args.platform}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            [{"job": s.job.__dict__, "score": s.score, "priority": s.priority,
              "reasons": s.reasons} for s in scored],
            f, ensure_ascii=False, indent=2,
        )
    print(f"\n已保存: {path}")


def cmd_apply(args) -> None:
    """搜索 → 打分 → 生成招呼语 → 批量打招呼（全流程同一个浏览器会话）"""
    from jobhunter.core.db import (
        already_applied, already_applied_job, ensure_schema, record_application, record_run,
        save_jobs, save_scored,
    )
    from jobhunter.core.greeting import generate_greeting, make_message_factory

    db_ok = True
    try:
        ensure_schema()
    except Exception as exc:
        db_ok = False
        print(f"[warn] 数据库不可用，投递记录不入库: {exc}")

    async def run():
        adapter = _get_adapter(args.platform)
        try:
            jobs = await _prepare(adapter, _keywords(args.keyword), args.city,
                                  args.detail, args.detail_max,
                                  only=_only_list(args))
            if not jobs:
                return None, None, None

            scored = rank_jobs(jobs)

            # ---- 入库 ----
            if db_ok:
                try:
                    save_jobs([s.job for s in scored])
                    save_scored(scored)
                    print(f"\n[DB] 已入库 {len(scored)} 个职位（含 JD 与打分）")
                except Exception as exc:
                    print(f"[warn] 入库失败: {exc}")

            # ---- 选档 ----
            high = [s for s in scored if s.priority == "HIGH"]
            medium = [s for s in scored if s.priority == "MEDIUM"]
            if args.priority == "HIGH":
                targets = high
            elif args.priority == "MEDIUM":
                targets = medium
            else:
                targets = high + medium

            # ---- 去重 ----
            fresh = []
            skipped = 0
            for s in targets:
                if db_ok:
                    try:
                        if already_applied(args.platform, s.job.job_id):
                            skipped += 1
                            continue
                        if already_applied_job(args.platform, s.job.title, s.job.company):
                            skipped += 1
                            continue
                    except Exception:
                        pass
                fresh.append(s)

            # 同一岗位可能因薪资/ID 不同被当成两条（智联常见），按 标题+公司 再去重
            seen_tc: set[tuple[str, str]] = set()
            uniq_targets = []
            for s in fresh:
                key = ((s.job.title or "").strip(), (s.job.company or "").strip())
                if key in seen_tc:
                    continue
                seen_tc.add(key)
                uniq_targets.append(s)

            targets = uniq_targets[: args.limit]
            if skipped:
                print(f"[DB] 去重跳过 {skipped} 个已投递岗位")

            if not targets:
                return None, scored, None

            score_map = {s.job.job_id: s.score for s in scored}
            priority_map = {s.job.job_id: s.priority for s in scored}

            # ---- 预览 ----
            print(f"\n{'=' * 66}")
            print(f"即将投递 {len(targets)} 个岗位（dry-run={args.dry_run}）")
            print("=" * 66)
            preview_used: set[str] = set()
            for s in targets:
                msg = generate_greeting(s.job, s.score, preview_used)
                print(f"\n[{s.priority} {s.score}分] {s.job.title} | {s.job.company}")
                print(f"  {len(msg)}字: {msg}")

            if args.dry_run:
                print("\n[dry-run] 未实际发送。")
                return None, scored, targets

            # ---- 确认 ----
            print("\n" + "=" * 66)
            if args.yes:
                print("已指定 --yes，立即开始投递")
            else:
                print("输入 YES 开始真实投递（其他任意键取消）:")
                try:
                    if input().strip().upper() != "YES":
                        print("已取消")
                        return None, scored, targets
                except EOFError:
                    print("[!] 无法读取输入（后台运行），已取消。请加 --yes")
                    return None, scored, targets

            # ---- 投递 ----
            def on_result(job, msg, res, score):
                if not db_ok:
                    return
                try:
                    record_application(
                        job, score, priority_map.get(job.job_id, ""), msg,
                        status="sent" if res.ok else "failed",
                        detail=res.detail,
                    )
                except Exception as exc:
                    print(f"     [warn] 入库失败: {exc}")

            result = await adapter.greet_batch(
                [s.job for s in targets],
                message_for=make_message_factory(score_map),
                interval=args.interval,
                limit=args.limit,
                on_result=on_result,
                score_map=score_map,
            )
            return result, scored, targets
        finally:
            await adapter.close()

    result, scored, targets = asyncio.run(run())

    if result:
        print(f"\n[完成] {result.detail}")
        d = result.data or {}
        if db_ok and scored is not None:
            try:
                record_run(
                    args.platform, args.keyword, args.city, len(scored),
                    sum(1 for s in scored if s.priority == "HIGH"),
                    sum(1 for s in scored if s.priority == "MEDIUM"),
                    d.get("sent", 0), d.get("failed", 0),
                    note=f"targets={len(targets or [])}",
                )
                print("[DB] 运行记录已入库")
            except Exception as exc:
                print(f"[warn] 运行记录入库失败: {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="jobhunter", description="多平台求职自动化")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("platforms", help="列出已注册平台").set_defaults(func=cmd_platforms)

    p = sub.add_parser("config", help="查看当前生效的决策配置")
    p.add_argument(
        "--platform",
        default="",
        help="查看某平台的独立配置，如 boss / zhilian / liepin",
    )
    p.add_argument("--resume", default="", help="简历档案 id，如 example")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("target", help="直达投递：按公司+岗位标题定位单个岗位（不撒网）")
    p.add_argument("platform", help="平台标识：zhilian")
    p.add_argument("--company", default="", help="公司名（全称或品牌名，如 宇视科技）")
    p.add_argument("--title", default="", help="岗位标题（可留空，只按公司找）")
    p.add_argument("--file", default="", help="批量文件：每行『公司 | 岗位 | 招呼语(可选)』")
    p.add_argument("--city", default="", help="城市，如 杭州")
    p.add_argument("--message", default="", help="指定招呼语（留空则自动生成）")
    p.add_argument("--interval", type=float, default=15.0, help="多个目标之间的间隔秒")
    p.add_argument("--dry-run", action="store_true", help="只定位并显示面板内容，不投递")
    p.add_argument("--force", action="store_true", help="即使规则判定不合适也投")
    p.set_defaults(func=cmd_target)

    def add_common(p):
        p.add_argument("platform", help="平台标识：boss / zhilian / liepin")
        p.add_argument("keyword", nargs="?", default="",
                       help="搜索关键词，逗号分隔可多词（留空则用简历配置里的搜索词）")
        p.add_argument("--city", default="", help="城市，如 杭州")
        p.add_argument("--resume", default="", help="简历档案 id（默认取 config/resumes 里的默认档案）")
        p.add_argument("--detail", action="store_true", help="逐个抓 JD 正文（打分更准但更慢）")
        p.add_argument("--detail-max", type=int, default=30, help="最多抓多少个 JD（默认30）")
        p.add_argument("--only", default="",
                       help="只处理标题包含这些词的岗位，用竖线或逗号分隔（用于确认清单后精确执行）")

    p = sub.add_parser("search", help="搜索职位")
    add_common(p)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("rank", help="搜索 + 打分排序")
    add_common(p)
    p.set_defaults(func=cmd_rank)

    p = sub.add_parser("apply", help="搜索 → 打分 → 投递")
    add_common(p)
    p.add_argument("--limit", type=int, default=10, help="本次投递上限")
    p.add_argument("--priority", choices=["HIGH", "MEDIUM", "ALL"], default="HIGH")
    p.add_argument("--interval", type=float, default=25.0, help="投递间隔秒（默认25）")
    p.add_argument("--dry-run", action="store_true", help="只预览，不发送")
    p.add_argument("--yes", action="store_true", help="跳过确认（后台运行必须加）")
    p.set_defaults(func=cmd_apply)

    args = parser.parse_args()

    # ---- 简历档案切换（必须在任何决策之前生效）----
    if getattr(args, "resume", ""):
        os.environ["JOBHUNTER_RESUME"] = args.resume
        from jobhunter.core.config import reload_config
        from jobhunter.core import greeting, scoring
        reload_config()
        scoring.rebuild()
        greeting.reload_resume()

    # ---- 关键词留空时用简历配置里的搜索词 ----
    if hasattr(args, "keyword") and not args.keyword:
        args.keyword = ",".join(load_decision().search_keywords[:6])

    # apply 默认抓 JD
    if args.cmd == "apply" and not args.detail:
        args.detail = True
    args.func(args)


if __name__ == "__main__":
    main()
