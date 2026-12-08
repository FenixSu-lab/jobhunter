"""
BOSS直聘 平台适配器（基于 nodriver，已验证可绕过 disable-devtool 反爬）。

关键技术结论见 docs/DECISIONS.md：
- Selenium + uc 会被断开会话并关窗；nodriver 可正常加载
- BOSS 的「发送」按钮是 DIV.send-message，不是 <button>，必须不限标签查找
- 「成功」判定必须以"消息气泡中出现我的文本"为准，不能用"没报错"
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
from urllib.parse import quote

import nodriver
from nodriver import cdp

from ...core.base import ActionResult, JobPosting, PlatformAdapter, ResumeProfile
from ...core.config import load_decision

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

LOGIN_PROBE_JS = r"""
(async function () {
  const response = await fetch(
    "/wapi/zpuser/wap/getUserInfo.json?__t=" + Date.now(),
    { credentials: "include", cache: "no-store" }
  );
  const text = await response.text();
  let payload = null;
  try { payload = JSON.parse(text); } catch (error) {}
  return JSON.stringify({
    httpStatus: response.status,
    code: payload ? Number(payload.code) : null,
    hasUserData: Boolean(
      payload &&
      payload.zpData &&
      typeof payload.zpData === "object"
    )
  });
})()
"""


class BossZhipinAdapter(PlatformAdapter):
    name = "boss"
    display_name = "BOSS直聘"
    profile_dirname = "_userdata"
    home_url = "https://www.zhipin.com"
    login_url = "https://www.zhipin.com/web/user/?ka=header-landing"

    # BOSS 日沟通限额保护：用户设定 90/天（官方约 100/天，留余量避免封号）
    DAILY_GREET_LIMIT = 90

    # BOSS城市码（URL 参数 city 需要数字码，中文名无效）
    CITY_CODES = {
        "全国": "100010000", "北京": "101010100", "上海": "101020100",
        "广州": "101280100", "深圳": "101280600", "杭州": "101210100",
        "成都": "101270100", "南京": "101190100", "武汉": "101200100",
        "西安": "101110100", "苏州": "101190400", "天津": "101030100",
        "重庆": "101040100", "长沙": "101250100", "青岛": "101120200",
        "郑州": "101180100", "合肥": "101220100", "东莞": "101281600",
        "佛山": "101280800", "宁波": "101210400", "无锡": "101190200",
        "昆明": "101290100", "厦门": "101230200", "济南": "101120100",
    }

    def __init__(self, profile_dir: str | None = None):
        self.profile_dir = profile_dir or PROFILE_DIR
        self._browser = None
        self._tab = None

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------
    async def eval_json(self, js: str):
        """执行 JS 并把返回值当作 JSON 解析。

        nodriver 的 evaluate 会把对象返回值包装成 list，
        因此统一约定：JS 里返回 JSON.stringify(...)，这里再解析。
        """
        raw = await self._tab.evaluate(js)
        if isinstance(raw, list) and raw:
            raw = raw[0]
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return None
        return None

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    async def launch(self) -> None:
        self._browser = await nodriver.start(
            user_data_dir=self.profile_dir,
            headless=False,
        )
        self._tab = await self._browser.get(self.home_url)
        await self._tab.sleep(5)

    async def close(self) -> None:
        browser = self._browser
        self._browser = None
        self._tab = None
        if browser is None:
            return
        try:
            # Browser.close lets Chrome flush cookies and profile state.
            await browser.send(cdp.browser.close())
        except Exception:
            pass
        for _ in range(20):
            if browser.stopped:
                return
            await asyncio.sleep(0.1)
        try:
            browser.stop()
        except Exception:
            pass

    async def current_url(self) -> str:
        """可靠获取当前 URL。

        nodriver 的 tab.url 属性在导航后可能为空，改用 JS 读 location.href。
        """
        try:
            u = await self._tab.evaluate("location.href")
            if isinstance(u, list) and u:
                u = u[0]
            return u if isinstance(u, str) else ""
        except Exception:
            try:
                return self._tab.url or ""
            except Exception:
                return ""

    # ------------------------------------------------------------------
    # 登录
    # ------------------------------------------------------------------
    async def is_logged_in(self) -> bool:
        if self._tab is None:
            return False
        try:
            raw = await self._tab.evaluate(
                LOGIN_PROBE_JS,
                await_promise=True,
                return_by_value=True,
            )
            if isinstance(raw, list) and raw:
                raw = raw[0]
            if not isinstance(raw, str):
                return False
            data = json.loads(raw)
        except Exception:
            return False
        return (
            data.get("httpStatus") == 200
            and data.get("code") == 0
            and data.get("hasUserData") is True
        )

    async def ensure_login(self, max_wait: int = 900) -> ActionResult:
        if self._tab is None:
            return ActionResult(False, "ensure_login", "浏览器未启动", needs_human=True)

        await self._tab.get(self.home_url)
        await self._tab.sleep(5)

        if await self.is_logged_in():
            print(f"[{self.display_name}] 已登录")
            return ActionResult(True, "ensure_login", "已登录")

        await self._tab.get(self.login_url)
        await self._tab.sleep(3)

        print()
        print("=" * 62)
        print(f"  【需要你操作】{self.display_name} 扫码登录")
        print("=" * 62)
        print("  浏览器窗口已打开，请在其中完成登录：")
        print("     1) 点击右上角「登录/注册」")
        print("     2) 用 BOSS直聘 App 扫描二维码")
        print()
        print("  登录成功后本脚本会自动检测到并继续，无需你再操作。")
        print(f"  最多等待 {max_wait // 60} 分钟。")
        print("=" * 62)
        print()

        waited = 0
        while waited < max_wait:
            await self._tab.sleep(5)
            waited += 5
            if await self.is_logged_in():
                # Reload once so the authenticated profile state is committed
                # before the Worker closes Chrome.
                await self._tab.get(self.home_url)
                await self._tab.sleep(3)
                if not await self.is_logged_in():
                    continue
                print(f"\n[{self.display_name}] 登录成功（等待 {waited} 秒）")
                return ActionResult(True, "ensure_login", f"登录成功（{waited} 秒）")
            if waited % 30 == 0:
                print(f"  [{self.display_name}] 已等待 {waited // 60} 分钟，尚未检测到登录态...")

        return ActionResult(False, "ensure_login", "等待超时，未登录", needs_human=True)

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------
    @classmethod
    def _city_param(cls, city: str) -> str:
        if not city:
            return ""
        city = city.strip()
        if city.isdigit():
            return city
        return cls.CITY_CODES.get(city, "")

    async def search_jobs(
        self, keyword: str, city: str = "", page: int = 1
    ) -> list[JobPosting]:
        if self._tab is None:
            raise RuntimeError("浏览器未启动，请先 await launch()")

        template = (_CFG.platform.get("search") or {}).get("url_template")
        city_code = self._city_param(city)
        if template:
            url = template.format(keyword=quote(keyword), city_code=city_code)
            if not city_code:
                url = url.replace("&city=", "")
        else:
            url = f"https://www.zhipin.com/web/geek/jobs?query={quote(keyword)}"
            if city_code:
                url += f"&city={city_code}"
        if city and not city_code:
            print(f"[warn] 未知城市「{city}」，按全国搜索")
        await self._tab.get(url)
        await self._tab.sleep(7)

        raw = await self.eval_json(
            r"""
            JSON.stringify(
              Array.from(document.querySelectorAll('.job-card-box'))
                .map(el => {
                  const a = el.querySelector('a[href*="/job_detail/"]');
                  const pick = (sel) => {
                    const n = el.querySelector(sel);
                    return n ? (n.textContent||'').trim() : '';
                  };
                  return {
                    text: (el.textContent||'').trim(),
                    href: a ? (a.getAttribute('href') || '') : '',
                    name: pick('.job-name'),
                    salary: pick('.job-salary'),
                    company: pick('.boss-name'),
                    area: pick('.company-location, .job-area'),
                    tags: Array.from(el.querySelectorAll('li'))
                            .map(n => (n.textContent||'').trim())
                            .filter(t => t && t.length < 12).slice(0, 8)
                  };
                })
                .filter(x => x.text.length > 10)
                .slice(0, 30)
            )
            """
        )

        jobs: list[JobPosting] = []
        for i, item in enumerate(raw or []):
            job = self._parse_card(item, i, keyword)
            if job:
                jobs.append(job)
        return jobs

    @staticmethod
    def _fix_pua_digits(s: str) -> str:
        """BOSS 用私有区字体混淆数字：\\ue031..\\ue039 对应 1..9，\\ue030 对应 0。

        不还原的话：薪资显示乱码、薪资下限过滤失效。
        """
        if not s:
            return s
        return re.sub(r"[\ue030-\ue039]", lambda m: str(ord(m.group(0)) - 0xE030), s)

    @staticmethod
    def _is_salary(s: str) -> bool:
        return bool(re.search(r"\d+[-~]\d+\s*[KkWw]", BossZhipinAdapter._fix_pua_digits(s)))

    def _parse_card(self, item: dict, idx: int, keyword: str) -> JobPosting | None:
        text = self._fix_pua_digits(item.get("text", ""))
        if not text:
            return None

        title = self._fix_pua_digits(item.get("name") or "").strip() or (text.split("\n")[0].strip())
        company = self._fix_pua_digits(item.get("company") or "")
        salary = self._fix_pua_digits(item.get("salary") or "")
        area = self._fix_pua_digits(item.get("area") or "")
        tags = [self._fix_pua_digits(t) for t in (item.get("tags") or [])]
        href = item.get("href") or ""

        if not company:
            for cand in text.split("\n"):
                cand = cand.strip()
                if not cand or self._is_salary(cand):
                    continue
                if re.search(r"(公司|集团|科技|有限|银行|研究院|事业部)$", cand):
                    company = cand
                    break
        if not salary:
            m = re.search(r"\d+-\d+\s*[KkWw]", text)
            if m:
                salary = m.group(0)

        city = area
        if not city:
            m = re.search(
                r"(北京|上海|杭州|深圳|广州|成都|南京|武汉|西安|苏州|天津|重庆|长沙|青岛|郑州|合肥|东莞|佛山|宁波|无锡|昆明)",
                text,
            )
            city = m.group(1) if m else ""

        experience = degree = ""
        joined_tags = " ".join(tags) + " " + text
        m = re.search(r"(\d+-\d+年|经验不限|应届|在校)", joined_tags)
        if m:
            experience = m.group(1)
        m = re.search(r"(本科|硕士|博士|大专|学历不限)", joined_tags)
        if m:
            degree = m.group(1)

        return JobPosting(
            platform=self.name,
            job_id=self._stable_job_id(href, title, company),
            title=title,
            company=company,
            salary=salary,
            city=city,
            experience=experience,
            degree=degree,
            tags=tags,
            jd_text=text,
            url=("https://www.zhipin.com" + href) if href.startswith("/") else href,
        )

    @staticmethod
    def _stable_job_id(href: str, title: str, company: str) -> str:
        """生成跨运行稳定的职位 ID（去重的关键）。

        BOSS 详情页 URL 形如 /job_detail/636b7fdbe5be68f00nN-2t68FltY.html，
        中间那段就是稳定的职位标识，优先用它。
        没有 URL 时退化为「标题+公司」哈希 —— 仍比含索引的 ID 稳定得多。
        """
        m = re.search(r"/job_detail/([A-Za-z0-9~\-]+?)\.html", href or "")
        if m:
            return f"boss_{m.group(1)}"
        import hashlib
        h = hashlib.md5(f"{title}|{company}".encode("utf-8")).hexdigest()[:16]
        return f"boss_h{h}"

    # ------------------------------------------------------------------
    # JD 详情
    # ------------------------------------------------------------------
    async def get_job_detail(self, job: JobPosting) -> JobPosting:
        """进入职位详情页，抓取并【清洗 + 结构分析】JD。

        三个必须做的校验/处理（见 docs/DECISIONS.md 决策 15）：
          1. 校验 URL —— 跳转失败时不能把上一页 JD 记到当前职位
          2. 只取第一个 .job-sec-text —— 第二个是公司介绍，会污染分析
          3. 清洗 BOSS 注入的噪声 + 兼容汉字，再做结构分析
        """
        if self._tab is None or not job.url:
            return job

        # --- 打开并校验 URL ---
        ok = False
        for attempt in range(2):
            try:
                await self._tab.get(job.url)
                await self._tab.sleep(4)
            except Exception as exc:
                job.raw["detail_error"] = f"打开详情失败: {exc}"
                continue
            cur = await self.current_url()
            target = job.url.split("?")[0].rstrip("/")
            if target in cur.rstrip("/"):
                ok = True
                break
            job.raw["detail_error"] = f"URL 不匹配(第{attempt+1}次): 期望 {target[-40:]} 实际 {cur[-40:] or '空'}"

        if not ok:
            job.raw["jd_verified"] = False
            return job

        data = await self.eval_json(
            r"""
            JSON.stringify((() => {
              // 按 section 标题 + 父级 class 判定每个 .job-sec-text 属于"职位描述"还是"公司介绍"
              const secs = Array.from(document.querySelectorAll('.job-sec-text'));
              const items = secs.map(s => {
                const sec = s.closest('.job-detail-section');
                const h = sec ? sec.querySelector('h3, .section-title, [class*="title"]') : null;
                const title = h ? (h.textContent || '').trim().slice(0, 20) : '';
                let inCompany = /公司|简介|介绍|工商/.test(title);
                if (!inCompany) {
                  let p = s;
                  for (let k = 0; k < 5 && p; k++) {
                    p = p.parentElement;
                    if (!p) break;
                    if (/company/i.test((p.className || '').toString())) { inCompany = true; break; }
                  }
                }
                return { text: (s.textContent || '').trim(), title, inCompany };
              });

              const jdParts = items.filter(x => !x.inCompany && x.text).map(x => x.text);
              const introParts = items.filter(x => x.inCompany && x.text).map(x => x.text);

              // 兜底：没有 .job-sec-text 时，退到整个职位区块文本
              let fallback = '';
              if (!jdParts.length) {
                const d = document.querySelector('.job-detail-section, .job-detail');
                if (d) fallback = (d.textContent || '').trim();
              }

              const pick = s => { const n = document.querySelector(s); return n ? (n.textContent||'').trim() : ''; };
              return {
                jd: jdParts.join('\n') || fallback,
                company_intro: introParts.join('\n'),
                sec_count: secs.length,
                sec_titles: items.map(x => x.title),
                sec_lens: items.map(x => x.text.length),
                title: pick('.job-banner .name, .job-name, h1'),
                salary: pick('.job-banner .salary, .salary'),
                company: pick('.company-info .name, .company-name, .sider-company .name'),
                tags: Array.from(document.querySelectorAll('.job-keyword-list li, [class*="job-tags"] span'))
                        .map(n => (n.textContent||'').trim()).filter(Boolean).slice(0, 12)
              };
            })())
            """
        )

        if data and data.get("jd") and len(data["jd"]) > 30:
            from ...core.jd import analyze_jd

            # 详情页薪资也可能带私有区数字
            if data.get("salary"):
                job.salary = self._fix_pua_digits(data["salary"])
            if data.get("title"):
                job.title = self._fix_pua_digits(data["title"])[:120]
            if data.get("company"):
                job.company = self._fix_pua_digits(data["company"])[:120]

            analysis = analyze_jd(data["jd"])
            job.raw["jd_verified"] = True
            job.jd_text = analysis["clean_text"]
            job.raw["jd_analysis"] = analysis
            job.raw["jd_raw"] = data["jd"]              # 原始文本，供人工校验
            job.raw["jd_raw_len"] = len(data["jd"])
            job.raw["jd_sec_count"] = data.get("sec_count")
            job.raw["jd_sec_titles"] = data.get("sec_titles")
            # 公司介绍单独存放，不再污染 JD
            if data.get("company_intro"):
                from ...core.jd import clean_jd
                job.raw["company_intro"] = clean_jd(data["company_intro"])[:1000]
            if data.get("tags"):
                job.tags = list(dict.fromkeys(job.tags + data["tags"]))
        else:
            job.raw["jd_verified"] = False

        return job

    async def enrich_details(
        self, jobs: list[JobPosting], max_items: int = 12, delay: float = 2.5
    ) -> list[JobPosting]:
        enriched: list[JobPosting] = []
        targets = jobs[:max_items]
        print(f"[{self.display_name}] 抓取 {len(targets)} 个职位详情（间隔 {delay}s）...")
        for i, job in enumerate(targets, 1):
            if not job.url:
                enriched.append(job)
                continue
            try:
                enriched.append(await self.get_job_detail(job))
            except Exception as exc:
                job.raw["detail_error"] = str(exc)
                enriched.append(job)
            print(f"  [{i}/{len(targets)}] {job.title[:28]}")
            await self._tab.sleep(delay)
        for j in jobs[max_items:]:
            enriched.append(j)
        return enriched

    # ------------------------------------------------------------------
    # 打招呼（每步真实验证）
    # ------------------------------------------------------------------
    async def _ensure_alive(self) -> bool:
        """检查浏览器连接是否还活着；断了就重启一次（长批次必备）。"""
        try:
            if self._tab is not None:
                await self._tab.evaluate("1")
                return True
        except Exception:
            pass
        # 连接已断 -> 重建
        try:
            await self.close()
        except Exception:
            pass
        self._browser = None
        self._tab = None
        try:
            await self.launch()
            return True
        except Exception as exc:
            print(f"[warn] 浏览器重连失败: {exc}")
            return False

    async def greet(self, job: JobPosting, message: str) -> ActionResult:
        """打招呼语。

        校验链（任何一步失败即返回 False）：
          1. 打开详情页并确认 URL 正确（防止停留上页 → 重复投递）
          2. 点击「立即沟通 / 继续沟通」
          3. 写入消息并回读校验长度
          4. 点击「发送」（BOSS 是 DIV.send-message，不限标签查找）
          5. 校验消息气泡中出现我的文本 —— 送达的唯一可信证据
        """
        if self._tab is None:
            return ActionResult(False, "greet", "浏览器未启动", needs_human=True)
        if not job.url:
            return ActionResult(False, "greet", "职位缺少链接")

        # 1) 打开详情页（连接断了先重连再试）
        opened = False
        for attempt in range(2):
            if attempt == 1:
                if not await self._ensure_alive():
                    return ActionResult(False, "greet", "浏览器连接丢失且重连失败",
                                        needs_human=True)
            try:
                await self._tab.get(job.url)
                await self._tab.sleep(5)
                opened = True
                break
            except Exception as exc:
                if attempt == 1:
                    return ActionResult(False, "greet", f"打开详情失败: {exc}")

        if not opened:
            return ActionResult(False, "greet", "打开详情失败")

        cur = await self.current_url()
        if job.url.split("?")[0].rstrip("/") not in cur.rstrip("/"):
            return ActionResult(False, "greet", f"详情页未正确打开(当前 {cur[-40:] or '空'})")

        # 2) 点击沟通
        clicked = await self.eval_json(
            r"""
            JSON.stringify((() => {
              const b = Array.from(document.querySelectorAll('a,button'))
                .find(x => /立即沟通|继续沟通/.test((x.textContent||'').trim()));
              if (!b) return null;
              const label = (b.textContent||'').trim();
              b.click();
              return label;
            })())
            """
        )
        if not clicked:
            return ActionResult(
                False, "greet", "未找到沟通按钮（可能已投递或需人工确认）", needs_human=True
            )
        await self._tab.sleep(4)

        # 3) 写入消息并回读校验
        msg_lit = json.dumps(message, ensure_ascii=False)
        fill = await self.eval_json(
            "JSON.stringify((() => {"
            "const msg = " + msg_lit + ";"
            "const area = document.querySelector('textarea.input-area') || document.querySelector('textarea');"
            "if (!area) return {ok:false, err:'no textarea'};"
            "area.focus();"
            "const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;"
            "setter.call(area, msg);"
            "area.dispatchEvent(new Event('input',{bubbles:true}));"
            "area.dispatchEvent(new KeyboardEvent('keyup',{bubbles:true}));"
            "return {ok:true, len: area.value.length, value: area.value};"
            "})())"
        )
        if not (fill and fill.get("ok")):
            return ActionResult(False, "greet", f"消息写入失败: {fill}")
        if fill.get("len", 0) < 10:
            return ActionResult(False, "greet", f"消息过短({fill.get('len')}字)，疑似未写入")

        await self._tab.sleep(1)

        # 4) 点击发送（不限标签）
        sent = await self.eval_json(
            r"""
            JSON.stringify((() => {
              const cands = Array.from(document.querySelectorAll('*')).filter(e => {
                const t = (e.textContent||'').trim();
                return e.offsetParent !== null && t === '发送';
              });
              if (!cands.length) return {ok:false, err:'no send button'};
              cands.sort((a,b) => (a.textContent||'').length - (b.textContent||'').length);
              const btn = cands[0];
              const cls = (btn.className||'').toString();
              btn.click();
              return {ok:true, tag: btn.tagName, cls: cls.slice(0,60)};
            })())
            """
        )
        if not (sent and sent.get("ok")):
            return ActionResult(False, "greet", f"发送按钮点击失败: {sent}")

        await self._tab.sleep(3)

        # 5) 校验送达
        key = message[:15]
        verify = await self.eval_json(
            "JSON.stringify((() => {"
            "const key = " + json.dumps(key, ensure_ascii=False) + ";"
            "const msgs = Array.from(document.querySelectorAll("
            "'[class*=\"message\"], [class*=\"bubble\"], [class*=\"chat-record\"], [class*=\"message-content\"]'))"
            "  .map(n => (n.textContent||'').trim()).filter(t => t.length > 4);"
            "return {delivered: msgs.some(m => m.indexOf(key) >= 0), last: msgs.slice(-3)};"
            "})())"
        )

        if not (verify and verify.get("delivered")):
            return ActionResult(
                False, "greet",
                f"未确认送达 last={verify.get('last') if verify else None}",
                needs_human=True,
            )

        return ActionResult(
            True, "greet", f"已确认送达：{job.title}",
            data={"send_btn": sent.get("cls"), "verify": verify.get("last")},
        )

    async def greet_batch(
        self,
        jobs: list[JobPosting],
        message_for,
        interval: float = 25.0,
        limit: int | None = None,
        on_result=None,
        score_map: dict[str, int] | None = None,
    ) -> ActionResult:
        """批量打招呼（日限额保护 + 随机间隔 + 失败即停）"""
        cap = min(limit or self.DAILY_GREET_LIMIT, self.DAILY_GREET_LIMIT)
        print(f"[{self.display_name}] 批量打招呼：最多 {cap} 个，间隔 ~{interval}s")

        sent = 0
        failed = 0
        for job in jobs:
            if sent >= cap:
                print(f"[{self.display_name}] 已达本次上限 {cap}，停止")
                break
            msg = message_for(job)
            res = await self.greet(job, msg)

            if on_result:
                try:
                    score = (score_map or {}).get(job.job_id, 0)
                    on_result(job, msg, res, score)
                except Exception:
                    pass

            if res.ok:
                sent += 1
                print(f"  OK [{sent}/{cap}] {job.title[:32]} | {job.company}")
            else:
                failed += 1
                print(f"  FAIL {job.title[:32]} -> {res.detail}")
                if res.needs_human:
                    print(f"[{self.display_name}] 需人工介入，停止批量投递")
                    break
            wait = random.uniform(interval * 0.7, interval * 1.5)
            print(f"     等待 {wait:.0f}s ...")
            await self._tab.sleep(wait)

        return ActionResult(
            True, "greet_batch", f"成功 {sent} 个，失败 {failed} 个",
            data={"sent": sent, "failed": failed},
        )

    # ------------------------------------------------------------------
    async def get_resumes(self) -> list[ResumeProfile]:
        # 简历绑定来自 config/resumes/<id>.yaml，换简历只改配置
        files = _CFG.resume.get("files") or {}
        rel = files.get("text") or "resume_example.txt"
        p = rel if os.path.isabs(rel) else os.path.join(BASE_DIR, rel)
        text = ""
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                text = f.read()
        return [
            ResumeProfile(
                platform=self.name,
                profile_name=_CFG.resume.get("display_name", "FDE脱敏版"),
                resume_text=text,
                expect_position="/".join(_CFG.resume.get("expected_positions") or []),
                tags=list(_CFG.resume.get("skill_tags") or []),
            )
        ]


# ======================================================================
# 平台配置覆盖（config/platforms/boss.yaml）
# 改城市码 / 日限额 / profile 目录只改配置，不用动代码
# ======================================================================
_CFG = load_decision("boss")
if _CFG.city_codes:
    BossZhipinAdapter.CITY_CODES = {**BossZhipinAdapter.CITY_CODES, **_CFG.city_codes}
if _CFG.limits.get("daily_greet"):
    BossZhipinAdapter.DAILY_GREET_LIMIT = int(_CFG.limits["daily_greet"])
if _CFG.platform.get("profile_dir"):
    PROFILE_DIR = os.path.join(BASE_DIR, _CFG.platform["profile_dir"])
