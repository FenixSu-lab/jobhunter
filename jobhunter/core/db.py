"""
数据库层：记录投递历史、职位、JD 原文，用于复盘与去重。

数据库连接信息全部来自环境变量（DATABASE_*），不在代码中保存凭据。
库名默认：personal_use
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

import pymysql
from pymysql.cursors import DictCursor

from .env import load_local_env

load_local_env()

# ---- 连接配置（全部从环境变量读取，禁止在代码里写死凭据）----
DB_HOST = os.environ.get("DATABASE_HOST", "127.0.0.1")
DB_PORT = int(os.environ.get("DATABASE_PORT", "3306"))
DB_USER = os.environ.get("DATABASE_USER", "root")
DB_PASSWORD = os.environ.get("DATABASE_PASSWORD", "")
DB_NAME = os.environ.get("DATABASE_NAME", "personal_use")


def get_conn():
    if not DB_PASSWORD:
        raise RuntimeError(
            "DATABASE_PASSWORD 未设置。请复制 .env.example 为 .env，"
            "填入数据库连接信息后再运行。"
        )
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
    )


def ensure_schema() -> None:
    """建表（幂等）"""
    ddl_jobs = f"""
    CREATE TABLE IF NOT EXISTS jh_jobs (
        id            BIGINT AUTO_INCREMENT PRIMARY KEY,
        platform      VARCHAR(32)  NOT NULL,
        job_key       VARCHAR(128) NOT NULL COMMENT '平台内唯一标识(url或job_id)',
        title         VARCHAR(255) NOT NULL,
        company       VARCHAR(255) DEFAULT '',
        salary        VARCHAR(64)  DEFAULT '',
        city          VARCHAR(64)  DEFAULT '',
        experience    VARCHAR(64)  DEFAULT '',
        degree        VARCHAR(64)  DEFAULT '',
        url           VARCHAR(512) DEFAULT '',
        jd_text       LONGTEXT     COMMENT 'JD正文(清洗后，仅职位描述)',
        jd_raw        LONGTEXT     COMMENT 'JD原文(未清洗，便于人工校验)',
        company_intro LONGTEXT     COMMENT '公司介绍(与JD分离存放)',
        tags          TEXT,
        score         INT          DEFAULT 0,
        priority      VARCHAR(16)  DEFAULT '',
        reasons       TEXT         COMMENT '打分理由',
        jd_analysis   LONGTEXT     COMMENT 'JD结构分析(JSON: 维度/需求句/硬性条件)',
        raw_json      LONGTEXT,
        created_at    DATETIME     DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_platform_job (platform, job_key),
        KEY idx_priority (priority),
        KEY idx_created (created_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='jobhunter 抓取到的职位';
    """

    ddl_applications = f"""
    CREATE TABLE IF NOT EXISTS jh_applications (
        id            BIGINT AUTO_INCREMENT PRIMARY KEY,
        platform      VARCHAR(32)  NOT NULL,
        job_id        BIGINT       COMMENT '关联 jh_jobs.id',
        job_key       VARCHAR(128) NOT NULL,
        title         VARCHAR(255) NOT NULL,
        company       VARCHAR(255) DEFAULT '',
        score         INT          DEFAULT 0,
        priority      VARCHAR(16)  DEFAULT '',
        greeting      TEXT         COMMENT '实际发送的招呼语',
        status        VARCHAR(32)  DEFAULT 'sent' COMMENT 'sent/failed/skipped',
        detail        TEXT         COMMENT '执行结果/失败原因',
        applied_at    DATETIME     DEFAULT CURRENT_TIMESTAMP,
        KEY idx_platform (platform),
        KEY idx_applied_at (applied_at),
        KEY idx_job_key (job_key)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='投递记录';
    """

    ddl_runs = f"""
    CREATE TABLE IF NOT EXISTS jh_runs (
        id            BIGINT AUTO_INCREMENT PRIMARY KEY,
        platform      VARCHAR(32)  NOT NULL,
        keyword       VARCHAR(128) DEFAULT '',
        city          VARCHAR(64)  DEFAULT '',
        total_jobs    INT DEFAULT 0,
        high_count    INT DEFAULT 0,
        medium_count  INT DEFAULT 0,
        sent_count    INT DEFAULT 0,
        failed_count  INT DEFAULT 0,
        note          TEXT,
        created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='每次运行的任务汇总';
    """

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(ddl_jobs)
        cur.execute(ddl_applications)
        cur.execute(ddl_runs)
        # 兼容旧表：补 jd_analysis / jd_raw / company_intro 列
        for col, ddl in [
            ("jd_analysis", "LONGTEXT COMMENT 'JD结构分析(JSON)' AFTER reasons"),
            ("jd_raw", "LONGTEXT COMMENT 'JD原文(未清洗)'"),
            ("company_intro", "LONGTEXT COMMENT '公司介绍'"),
        ]:
            cur.execute(
                "SELECT COUNT(*) c FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='jh_jobs' AND COLUMN_NAME=%s",
                (DB_NAME, col),
            )
            if not cur.fetchone()["c"]:
                cur.execute(f"ALTER TABLE jh_jobs ADD COLUMN {col} {ddl}")
        # 便于查看"投递记录 + 对应 JD"的视图
        cur.execute("""
        CREATE OR REPLACE VIEW v_applications AS
        SELECT a.id, a.applied_at, a.platform,
               CASE a.platform WHEN 'boss' THEN 'BOSS直聘'
                               WHEN 'zhilian' THEN '智联'
                               WHEN 'liepin' THEN '猎聘'
                               WHEN 'linkedin' THEN '领英'
                               WHEN 'maimai' THEN '脉脉'
                               ELSE a.platform END AS platform_cn,
               a.job_key, a.title, a.company,
               a.score, a.priority, a.status, a.detail, a.greeting,
               j.salary, j.city, j.experience, j.degree, j.url,
               -- jd_full：优先 JD 原文；原文缺失时退回清洗文本，保证一定有内容
               COALESCE(NULLIF(j.jd_raw, ''), j.jd_text) AS jd_full,
               j.jd_raw,
               j.jd_text,
               j.company_intro,
               j.jd_analysis,
               JSON_UNQUOTE(JSON_EXTRACT(j.jd_analysis, '$.dimensions[0].dim')) AS top_dim,
               CHAR_LENGTH(COALESCE(NULLIF(j.jd_raw, ''), j.jd_text)) AS jd_len,
               CASE WHEN j.jd_raw IS NULL OR j.jd_raw = '' THEN 0 ELSE 1 END AS has_jd_raw,
               j.reasons AS score_reasons
        FROM jh_applications a
        LEFT JOIN jh_jobs j
          ON j.platform = a.platform AND j.job_key = a.job_key
        """)


def save_jobs(jobs: list) -> list[int]:
    """保存/更新职位，返回 job id 列表"""
    ids = []
    with get_conn() as conn, conn.cursor() as cur:
        for j in jobs:
            import json
            raw = json.dumps(j.raw, ensure_ascii=False) if isinstance(j.raw, dict) else str(j.raw)
            analysis = None
            if isinstance(j.raw, dict) and j.raw.get("jd_analysis"):
                analysis = json.dumps(j.raw["jd_analysis"], ensure_ascii=False)
            jd_raw = j.raw.get("jd_raw") if isinstance(j.raw, dict) else None
            company_intro = j.raw.get("company_intro") if isinstance(j.raw, dict) else None
            cur.execute(
                """
                INSERT INTO jh_jobs
                  (platform, job_key, title, company, salary, city, experience, degree,
                   url, jd_text, jd_raw, company_intro, tags, jd_analysis, raw_json)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE
                  title=VALUES(title), company=VALUES(company), salary=VALUES(salary),
                  city=VALUES(city), experience=VALUES(experience), degree=VALUES(degree),
                  url=VALUES(url), jd_text=VALUES(jd_text), jd_raw=VALUES(jd_raw),
                  company_intro=VALUES(company_intro), tags=VALUES(tags),
                  jd_analysis=VALUES(jd_analysis), raw_json=VALUES(raw_json)
                """,
                (j.platform, j.job_id[:128], j.title[:255], j.company[:255], j.salary[:64],
                 j.city[:64], j.experience[:64], j.degree[:64], j.url[:512],
                 j.jd_text, jd_raw, company_intro, "、".join(j.tags), analysis, raw),
            )
            cur.execute(
                "SELECT id FROM jh_jobs WHERE platform=%s AND job_key=%s",
                (j.platform, j.job_id[:128]),
            )
            row = cur.fetchone()
            ids.append(row["id"] if row else 0)
    return ids


def save_scored(scored: list) -> None:
    """保存打分结果（score/priority/reasons）"""
    with get_conn() as conn, conn.cursor() as cur:
        for s in scored:
            cur.execute(
                """
                UPDATE jh_jobs SET score=%s, priority=%s, reasons=%s
                WHERE platform=%s AND job_key=%s
                """,
                (s.score, s.priority, "; ".join(s.reasons),
                 s.job.platform, s.job.job_id[:128]),
            )


def record_application(
    job, score: int, priority: str, greeting: str,
    status: str = "sent", detail: str = "", job_db_id: int | None = None,
) -> None:
    """记录一条投递"""
    with get_conn() as conn, conn.cursor() as cur:
        if not job_db_id:
            cur.execute(
                "SELECT id FROM jh_jobs WHERE platform=%s AND job_key=%s",
                (job.platform, job.job_id[:128]),
            )
            row = cur.fetchone()
            job_db_id = row["id"] if row else None
        cur.execute(
            """
            INSERT INTO jh_applications
              (platform, job_id, job_key, title, company, score, priority,
               greeting, status, detail)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (job.platform, job_db_id, job.job_id[:128], job.title[:255], job.company[:255],
             score, priority, greeting, status, detail[:2000]),
        )


def already_applied(platform: str, job_key: str) -> bool:
    """是否已投递过（去重用）"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM jh_applications WHERE platform=%s AND job_key=%s LIMIT 1",
            (platform, job_key[:128]),
        )
        return cur.fetchone() is not None


def already_applied_job(platform: str, title: str, company: str) -> bool:
    """按「岗位标题 + 公司」判断是否已投过。

    智联同一岗位可能挂两个不同薪资，job_key 不同但实际是同一份工作，
    只看 job_key 会重复投递。
    """
    if not title or not company:
        return False
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM jh_applications "
            "WHERE platform=%s AND title=%s AND company=%s "
            "AND status NOT IN ('failed','wrong_jd') LIMIT 1",
            (platform, title[:255], company[:255]),
        )
        return cur.fetchone() is not None


def record_run(platform: str, keyword: str, city: str, total: int,
               high: int, medium: int, sent: int, failed: int, note: str = "") -> None:
    """记录一次运行汇总"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO jh_runs
              (platform, keyword, city, total_jobs, high_count, medium_count,
               sent_count, failed_count, note)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (platform, keyword, city, total, high, medium, sent, failed, note[:1000]),
        )


def stats(platform: str | None = None) -> dict:
    """统计投递情况"""
    with get_conn() as conn, conn.cursor() as cur:
        if platform:
            cur.execute(
                "SELECT status, COUNT(*) c FROM jh_applications WHERE platform=%s GROUP BY status",
                (platform,),
            )
        else:
            cur.execute("SELECT status, COUNT(*) c FROM jh_applications GROUP BY status")
        by_status = {r["status"]: r["c"] for r in cur.fetchall()}

        cur.execute(
            "SELECT platform, COUNT(*) c, MAX(applied_at) last FROM jh_applications GROUP BY platform"
        )
        by_platform = cur.fetchall()
    return {"by_status": by_status, "by_platform": by_platform}