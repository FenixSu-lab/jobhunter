"""
智联招聘（zhaopin.com）适配器。

当前采用页面状态优先：
    1. 搜索页直接读取 window.__INITIAL_STATE__.positionList
    2. 岗位列表和详情一次取得，不再逐张点击两排卡片
    3. 投递打开稳定岗位 URL，调用页面自带 job-apply 组件
    4. 以最终 application 接口响应确认结果
旧卡片/面板流程保留为页面改版时的兼容兜底。

已知平台特性：
    - 当前岗位项包含稳定 positionURL
    - 薪资用「万」，已换算成 K 便于打分
    - 部分岗位只有「先聊一聊」没有「立即投递」→ 也算成功（开启对话）
    - 城市码：杭州=653（实测）、北京=530（实测）
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
from difflib import SequenceMatcher
from urllib.parse import quote

import nodriver

from ...core.base import ActionResult, JobPosting, PlatformAdapter, ResumeProfile
from ...core.config import load_decision
from .state import state_to_jobs

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROFILE_DIR = os.path.join(BASE_DIR, "_profile_zhilian")
IM_URL = "https://i.zhaopin.com/im?refcode=4017"


def _norm_title(s: str) -> str:
    return re.sub(r"[\s\-_/()（）【】\[\]{}:：.·,，、]+", "", (s or "").lower())


def _norm_company(s: str) -> str:
    x = re.sub(r"[\s\-_/()（）【】\[\]{}:：.·,，、]+", "", (s or "").lower())
    for suf in ("股份有限公司", "有限责任公司", "有限公司", "集团有限公司", "集团", "公司"):
        x = x.replace(suf, "")
    for pre in ("浙江省", "浙江", "杭州市", "杭州", "北京市", "北京", "上海市", "上海",
                "深圳市", "深圳", "苏州市", "苏州", "南京市", "南京", "广东省", "广东"):
        if x.startswith(pre):
            x = x[len(pre):]
    return x


def _companies_match(a: str, b: str) -> bool:
    x, y = _norm_company(a), _norm_company(b)
    if not x or not y:
        return False
    if x in y or y in x:
        return True
    return SequenceMatcher(None, x, y).ratio() >= 0.6


def _company_variants(name: str) -> list[str]:
    """公司名搜索变体：全称 -> 去后缀 -> 去地域前缀后的品牌名。"""
    out = []
    full = (name or "").strip()
    if not full:
        return out
    out.append(full)
    core = re.sub(r"(股份有限公司|有限责任公司|有限公司|集团有限公司|集团|公司)$", "", full).strip()
    if core and core not in out:
        out.append(core)
    for pre in ("浙江省", "浙江", "杭州市", "杭州", "北京市", "北京", "上海市", "上海",
                "深圳市", "深圳", "苏州市", "苏州", "南京市", "南京", "广东省", "广东"):
        if core.startswith(pre):
            brand = core[len(pre):].strip()
            if brand and brand not in out:
                out.append(brand)
            break
    return out


def _titles_match(a: str, b: str, threshold: float = 0.6) -> bool:
    """卡片标题与面板标题是否指同一个岗位。

    智联卡片常是简称、面板是全称（如「全栈工程师」vs「全栈开发工程师(J10293)」），
    所以用「包含关系 + 相似度」判断，避免误杀。
    """
    x, y = _norm_title(a), _norm_title(b)
    if not x or not y:
        return True
    if x in y or y in x:
        return True
    # 取前 6 个字符做前缀比较，处理「…工程师」这种后缀差异
    if x[:6] and (x[:6] in y or y[:6] in x):
        return True
    return SequenceMatcher(None, x, y).ratio() >= threshold


class ZhilianAdapter(PlatformAdapter):
    name = "zhilian"
    display_name = "智联招聘"
    profile_dirname = "_profile_zhilian"
    home_url = "https://www.zhaopin.com"
    login_url = "https://www.zhaopin.com"

    DAILY_GREET_LIMIT = 90

    CITY_CODES = {
        "全国": "",
        "杭州": "653",
        "北京": "530",
        "上海": "538",
        "广州": "763",
        "深圳": "765",
        "成都": "801",
        "南京": "635",
        "武汉": "736",
        "西安": "854",
        "苏州": "639",
        "天津": "531",
        "重庆": "551",
    }

    def __init__(self, profile_dir: str | None = None):
        self.profile_dir = profile_dir or PROFILE_DIR
        self._browser = None
        self._tab = None
        self._city_code = ""

    # ------------------------------------------------------------------
    # 基础
    # ------------------------------------------------------------------
    async def eval_json(self, js: str):
        raw = await self._tab.evaluate(js)
        if isinstance(raw, list) and raw:
            raw = raw[0]
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return None
        return None

    async def current_url(self) -> str:
        try:
            u = await self._tab.evaluate("location.href")
            if isinstance(u, list) and u:
                u = u[0]
            return u if isinstance(u, str) else ""
        except Exception:
            return ""

    async def launch(self) -> None:
        self._browser = await nodriver.start(
            user_data_dir=self.profile_dir, headless=False
        )
        self._tab = await self._browser.get(self.home_url)
        await self._tab.sleep(6)

    async def close(self) -> None:
        try:
            if self._browser is not None:
                self._browser.stop()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 登录
    # ------------------------------------------------------------------
    async def is_logged_in(self) -> bool:
        data = await self.eval_json(
            r"""
            JSON.stringify((() => {
              const txt = document.body.innerText || '';
              return {
                hasLoginReg: /登录\/注册|登录\s*\/\s*注册/.test(txt),
                hasMine: /我的简历|个人中心|我的求职|退出/.test(txt),
                cookies: document.cookie
              };
            })())
            """
        )
        if not data:
            return False
        cookies = data.get("cookies", "")
        if any(m in cookies for m in ("at=", "rt=", "zp_passport_deepknow_sessionId=")):
            return True
        return bool(data.get("hasMine")) and not data.get("hasLoginReg")

    async def ensure_login(self, max_wait: int = 900):
        if self._tab is None:
            return ActionResult(False, "ensure_login", "浏览器未启动", needs_human=True)
        await self._tab.get(self.home_url)
        await self._tab.sleep(5)
        if await self.is_logged_in():
            print(f"[{self.display_name}] 已登录")
            return ActionResult(True, "ensure_login", "已登录")

        print("\n" + "=" * 60)
        print(f"  【需要你操作】{self.display_name} 登录")
        print("=" * 60)
        print("  请在浏览器窗口点右上角「登录/注册」，扫码或短信登录")
        print(f"  最多等待 {max_wait // 60} 分钟，登录后自动继续")
        print("=" * 60 + "\n")

        waited = 0
        while waited < max_wait:
            await self._tab.sleep(5)
            waited += 5
            if await self.is_logged_in():
                print(f"[{self.display_name}] 登录成功（{waited} 秒）")
                return ActionResult(True, "ensure_login", f"登录成功（{waited} 秒）")
        return ActionResult(False, "ensure_login", "等待超时，未登录", needs_human=True)

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------
    @classmethod
    def _city_param(cls, city: str) -> str:
        if not city:
            return ""
        city = city.strip()
        return city if city.isdigit() else cls.CITY_CODES.get(city, "")

    async def _wait_cards_ready(self, timeout: int = 30) -> int:
        """等职位卡片真正渲染（标题是后渲染的，容器出现不代表可用）"""
        n = 0
        for _ in range(max(1, timeout // 2)):
            await self._tab.sleep(2)
            d = await self.eval_json(
                "JSON.stringify((() => {"
                "const cs = document.querySelectorAll('.job-card');"
                "const t = cs.length ? cs[0].querySelector('.vue-clamp__text') : null;"
                "return {n: cs.length, title: t ? (t.textContent||'').trim() : ''};"
                "})())"
            )
            n = (d or {}).get("n") or 0
            if n > 0 and (d or {}).get("title"):
                return n
        return n

    def _search_url(self, keyword: str, code: str) -> str:
        template = (_CFG.platform.get("search") or {}).get("url_template")
        if template:
            url = template.format(keyword=quote(keyword), city_code=code)
            # 城市码为空时不要留下 `&jl=` 这种空参数
            return url if code else url.replace("&jl=", "")
        url = f"https://www.zhaopin.com/jobs/?kw={quote(keyword)}"
        if code:
            url += f"&jl={code}"
        return url

    async def search_jobs(self, keyword: str, city: str = "", page: int = 1):
        if self._tab is None:
            raise RuntimeError("浏览器未启动")

        code = self._city_param(city)
        if city and not code:
            print(f"[warn] 智联未知城市码「{city}」，不筛选城市")
        self._city_code = code
        url = self._search_url(keyword, code)
        if page > 1:
            url += f"{'&' if '?' in url else '?'}p={int(page)}"

        await self._tab.get(url)
        state_jobs = await self._load_state_jobs(keyword, code)
        if state_jobs:
            return state_jobs

        # Fallback for page variants that still render cards without exposing
        # the expected initial state.
        n = await self._wait_cards_ready(30)
        if not n:
            print("  [!] 未检测到职位卡片，重试一次...")
            await self._tab.get(url)
            n = await self._wait_cards_ready(30)
        if not n:
            print("  [!] 搜索页无结果")
            return []

        raw = await self.eval_json(
            r"""
            JSON.stringify(
              Array.from(document.querySelectorAll('.job-card')).map(c => {
                const pick = s => { const n = c.querySelector(s); return n ? (n.textContent||'').trim() : ''; };
                const titleEl = c.querySelector('.vue-clamp__text');
                const spans = Array.from(c.querySelectorAll('span')).filter(e => !e.className && (e.textContent||'').trim());
                let area = '';
                for (const s of spans) {
                  const t = (s.textContent||'').trim();
                  if (/^(北京|上海|杭州|深圳|广州|成都|南京|武汉|西安|苏州|天津|重庆|长沙|青岛|郑州|合肥|东莞|佛山|宁波|无锡|昆明)/.test(t)) { area = t; break; }
                }
                return {
                  text: (c.textContent||'').trim(),
                  title: titleEl ? (titleEl.textContent||'').trim() : '',
                  salary: pick('.job-card__salary'),
                  company: pick('.job-card__company-name'),
                  area,
                  tags: Array.from(c.querySelectorAll('.job-card__skill-tag')).map(n => (n.textContent||'').trim()).filter(Boolean).slice(0, 12),
                };
              }).slice(0, 40)
            )
            """
        )

        jobs = []
        for i, item in enumerate(raw or []):
            job = self._parse_card(item, i, keyword, code)
            if job:
                jobs.append(job)
        return jobs

    async def _load_state_jobs(
        self, keyword: str, city_code: str
    ) -> list[JobPosting]:
        for _ in range(30):
            data = await self.eval_json(
                "JSON.stringify((() => {"
                "const s=window.__INITIAL_STATE__;"
                "const p=s&&Array.isArray(s.positionList)?s.positionList:[];"
                "return {ready:Boolean(s&&Array.isArray(s.positionList)),"
                "count:p.length,empty:Boolean(s&&s.listEmptyReason)};"
                "})())"
            )
            if data and data.get("ready") and (
                data.get("count") or data.get("empty")
            ):
                break
            await self._tab.sleep(1)
        raw = await self._tab.evaluate(
            "JSON.stringify(window.__INITIAL_STATE__?.positionList || [])"
        )
        if isinstance(raw, list) and raw:
            raw = raw[0]
        if not isinstance(raw, str):
            return []
        try:
            positions = json.loads(raw)
        except json.JSONDecodeError:
            return []
        return state_to_jobs(positions, keyword, city_code)

    def _parse_card(self, item: dict, idx: int, keyword: str, city_code: str) -> JobPosting | None:
        text = item.get("text", "")
        if not text or len(text) < 8:
            return None

        title = (item.get("title") or "").strip()
        salary = item.get("salary") or ""
        company = item.get("company") or ""
        area = item.get("area") or ""
        tags = item.get("tags") or []

        city = ""
        m = re.search(
            r"(北京|上海|杭州|深圳|广州|成都|南京|武汉|西安|苏州|天津|重庆|长沙|青岛|郑州|合肥|东莞|佛山|宁波|无锡|昆明)",
            area or text)
        if m:
            city = m.group(1)

        experience = degree = ""
        joined = " ".join(tags)
        m = re.search(r"(\d+-\d+年|经验不限|应届|在校|1年以下|10年以上)", joined)
        if m:
            experience = m.group(1)
        m = re.search(r"(本科|硕士|博士|大专|中专|学历不限)", joined)
        if m:
            degree = m.group(1)

        salary_k = salary
        mm = re.search(r"([\d.]+)\s*-\s*([\d.]+)\s*万", salary)
        if mm:
            try:
                salary_k = f"{int(float(mm.group(1))*10)}-{int(float(mm.group(2))*10)}K"
            except ValueError:
                pass

        # 临时 ID（抓完面板后会按面板内容重算）
        tmp_id = f"zl_{keyword}_{idx}"
        return JobPosting(
            platform=self.name, job_id=tmp_id, title=title, company=company,
            salary=salary_k, city=city, experience=experience, degree=degree,
            tags=tags, jd_text=text, url="",
            raw={"idx": idx, "keyword": keyword, "city_code": city_code,
                 "salary_raw": salary, "area": area},
        )

    # ------------------------------------------------------------------
    # 详情（以面板为准）
    # ------------------------------------------------------------------
    async def _cta(self) -> dict:
        """给卡片索引点击后，读面板"""
        return await self._read_panel()

    async def _read_panel(self) -> dict:
        return await self.eval_json(
            r"""
            JSON.stringify((() => {
              const panel = document.querySelector('.job-split-layout__right');
              if (!panel) return {ok:false};
              const txt = (panel.textContent || '').trim();

              let title = '';
              const tEl = panel.querySelector('.job-detail-summary__title, [class*="summary"] [class*="title"], h2, h1');
              if (tEl) title = (tEl.textContent || '').trim();
              if (!title) title = txt.slice(0, 60).split(/收藏|分享|举报|\s{2,}/)[0].trim();
              // 去掉标题里可能粘上的薪资
              title = title.replace(/\s*\d+([.-]\d+)?\s*[-~]\s*\d+([.-]\d+)?\s*[万kK元].*$/, '').split('\n')[0].trim().slice(0, 80);

              let company = '';
              const cEl = panel.querySelector('.job-detail-summary__company, [class*="company-name"], [class*="company"] a');
              if (cEl) company = (cEl.textContent || '').trim();
              if (!company) {
                const m = txt.match(/客户公司[:：]\s*([^\s|，,]{2,30})/);
                if (m) company = m[1];
              }
              // 去掉 "/A轮 · 100-299人" 这类附加信息
              company = company.split(/[\n\/·|]/)[0].trim().slice(0, 40);

              const secs = Array.from(panel.querySelectorAll('.job-detail-section, [class*="section"]'));
              const wanted = [];
              for (const s of secs) {
                const h = ((s.querySelector('h3,h4,[class*="title"]') || {}).textContent || '').trim().slice(0, 12);
                if (/职位描述|岗位职责|工作职责|岗位要求|任职要求|职位要求/.test(h)) wanted.push((s.textContent||'').trim());
              }
              let jd = wanted.join('\n').trim();
              if (!jd) {
                // 找包含 JD 关键词的最大容器（排除整个面板外层），
                // 之前取最短容器会把「标签行」当成 JD
                const blocks = Array.from(panel.querySelectorAll('div,section'))
                  .map(e => (e.textContent || '').trim())
                  .filter(t => /岗位职责|任职要求|职位描述|工作职责/.test(t)
                               && t.length > 80 && t.length < 6000
                               && t.length < txt.length * 0.95);
                blocks.sort((a, b) => b.length - a.length);
                jd = blocks.length ? blocks[0] : txt.slice(0, 3000);
              }
              return {ok:true, title, company, jd: jd.slice(0, 6000), panelText: txt.slice(0, 100)};
            })())
            """
        )

    async def _click_card(self, idx: int) -> bool:
        r = await self.eval_json(
            "JSON.stringify((() => {"
            "const cs = document.querySelectorAll('.job-card');"
            f"const i = {int(idx)};"
            "if (i < 0 || i >= cs.length) return false;"
            "cs[i].scrollIntoView({block:'center'});"
            "cs[i].click(); return true;"
            "})())"
        )
        return bool(r)

    async def get_job_detail(self, job: JobPosting) -> JobPosting:
        """点开该索引卡片 -> 以面板为准回填 标题/公司/JD"""
        if self._tab is None:
            return job
        raw = job.raw or {}

        # 确保在正确的搜索页
        url = self._search_url(raw.get("keyword") or job.title,
                               raw.get("city_code") or self._city_code)
        try:
            await self._tab.get(url)
        except Exception as exc:
            raw["jd_error"] = f"打开搜索页失败: {exc}"
            raw["jd_verified"] = False
            return job

        n = await self._wait_cards_ready(30)
        if not n:
            raw["jd_error"] = "搜索页无卡片"
            raw["jd_verified"] = False
            return job

        if not await self._click_card(raw.get("idx", 0)):
            raw["jd_error"] = "点击卡片失败"
            raw["jd_verified"] = False
            return job

        await self._tab.sleep(2)
        # 展开「查看更多/展开」以拿到完整 JD
        try:
            await self.eval_json(
                "JSON.stringify((() => {"
                "const p = document.querySelector('.job-split-layout__right');"
                "if (!p) return false;"
                "const b = Array.from(p.querySelectorAll('span,a,div,button'))"
                "  .find(x => /^(展开|查看更多|展开全部|查看全部)$/.test((x.textContent||'').trim()));"
                "if (b) { b.click(); return true; }"
                "return false;"
                "})())"
            )
        except Exception:
            pass

        panel = None
        for _ in range(8):
            panel = await self._read_panel()
            if panel and panel.get("ok"):
                jd_probe = panel.get("jd") or ""
                rich = len(jd_probe) >= 150 or bool(
                    re.search(r"岗位职责|任职要求|职位描述|工作职责", jd_probe)
                )
                if rich:
                    break
            await self._tab.sleep(2)

        if not panel or not panel.get("ok"):
            raw["jd_error"] = "详情面板未加载"
            raw["jd_verified"] = False
            return job

        jd = (panel.get("jd") or "").strip()
        if len(jd) < 40:
            raw["jd_error"] = f"JD过短({len(jd)}字)"
            raw["jd_verified"] = False
            return job

        # 只有标签行（技能词堆叠）的 JD 不能作为决策依据：
        # 特征是没有成句标点、长度又短。宁可跳过，也不用标签猜匹配度。
        if len(jd) < 500 and len(re.findall(r"[。；;！!]", jd)) < 2:
            raw["jd_error"] = f"JD不完整(仅标签 {len(jd)}字)"
            raw["jd_verified"] = False
            return job

        # 以面板为准回填（再在 Python 侧清洗一次，双保险）
        p_title = (panel.get("title") or "").strip()
        p_title = re.sub(r"\s*\d+(\.\d+)?\s*[-~]\s*\d+(\.\d+)?\s*[万kK元].*$", "", p_title).strip()
        p_title = p_title.split("\n")[0].strip()

        # ---- 面板标题校验：避免"点 A 卡片、读到 B 的 JD" ----
        card_title = (job.title or "").strip()
        if card_title and p_title and not _titles_match(card_title, p_title):
            new_idx = await self._find_card_index_by_title(card_title)
            if new_idx >= 0 and new_idx != raw.get("idx", 0):
                if await self._click_card(new_idx):
                    await self._tab.sleep(2)
                    panel2 = await self._read_panel()
                    if panel2 and panel2.get("ok"):
                        panel = panel2
                        raw["idx"] = new_idx
                        p_title = (panel.get("title") or "").strip()
                        p_title = re.sub(
                            r"\s*\d+(\.\d+)?\s*[-~]\s*\d+(\.\d+)?\s*[万kK元].*$", "", p_title
                        ).strip()
                        p_title = p_title.split("\n")[0].strip()
                        jd = (panel.get("jd") or "").strip()

        if card_title and p_title and not _titles_match(card_title, p_title):
            raw["jd_error"] = f"面板标题不一致({card_title} != {p_title})"
            raw["jd_verified"] = False
            job.raw = raw
            return job

        if p_title:
            job.title = p_title[:120]

        p_company = (panel.get("company") or "").strip()
        p_company = re.split(r"[\n/·|]", p_company)[0].strip()
        if p_company:
            job.company = p_company[:120]
        elif not job.company:
            job.company = f"未知（{raw.get('keyword','')}#{raw.get('idx',0)}）"

        from ...core.jd import analyze_jd
        analysis = analyze_jd(jd)
        job.jd_text = analysis["clean_text"]
        raw["jd_analysis"] = analysis
        raw["jd_raw"] = jd
        raw["jd_verified"] = True
        job.raw = raw

        # 用面板内容重算稳定 ID（去重更准）
        job.job_id = self._stable_job_id(job.title, job.company, panel.get("salary") or job.salary)
        return job

    async def enrich_details(self, jobs, max_items: int = 30, delay: float = 1.5):
        ready = [
            job
            for job in jobs[:max_items]
            if len((job.jd_text or "").strip()) >= 40
            and (job.raw or {}).get("jd_verified")
        ]
        if len(ready) == min(len(jobs), max_items):
            print(
                f"[{self.display_name}] 详情已从页面初始化状态获取，"
                f"跳过 {len(ready)} 次卡片点击"
            )
            return jobs
        out = []
        targets = jobs[:max_items]
        print(f"[{self.display_name}] 抓取 {len(targets)} 个职位详情（以右侧面板为准，间隔 {delay}s）...")
        for i, job in enumerate(targets, 1):
            try:
                out.append(await self.get_job_detail(job))
            except Exception as exc:
                job.raw["jd_error"] = str(exc)[:60]
                out.append(job)
            print(f"  [{i}/{len(targets)}] {job.title[:30]}")
            await self._tab.sleep(delay)
        out.extend(jobs[max_items:])
        return out

    @staticmethod
    def _stable_job_id(title: str, company: str, salary: str) -> str:
        h = hashlib.md5(f"{title}|{company}|{salary}".encode("utf-8")).hexdigest()[:16]
        return f"zhilian_{h}"

    # ------------------------------------------------------------------
    # 投递 / 开启对话
    # ------------------------------------------------------------------
    async def _find_card_index_by_title(self, title: str) -> int:
        """列表顺序/文案变化时，按标题模糊定位卡片索引。"""
        titles = await self.eval_json(
            "JSON.stringify(Array.from(document.querySelectorAll('.job-card .vue-clamp__text'))"
            ".map(t => (t.textContent || '').trim()))"
        )
        if not isinstance(titles, list) or not titles:
            return -1
        want = _norm_title(title)
        best_idx, best_ratio = -1, 0.0
        for i, t in enumerate(titles):
            if _titles_match(title, t):
                return i
            ratio = SequenceMatcher(None, want, _norm_title(t)).ratio()
            if ratio > best_ratio:
                best_idx, best_ratio = i, ratio
        return best_idx if best_ratio >= 0.5 else -1

    async def _find_card_by_company_title(self, company: str, title: str) -> int:
        """在当前搜索页里按「公司 + 岗位标题」定位卡片。"""
        cards = await self.eval_json(
            "JSON.stringify(Array.from(document.querySelectorAll('.job-card')).map((c, i) => {"
            "  const t = c.querySelector('.vue-clamp__text');"
            "  const co = c.querySelector('.job-card__company-name');"
            "  return {i, title: t ? (t.textContent||'').trim() : '',"
            "          company: co ? (co.textContent||'').trim() : ''};"
            "}))"
        )
        if not isinstance(cards, list):
            return -1

        best_idx, best_score = -1, 0.0
        for c in cards:
            t_ok = _titles_match(title, c.get("title", "")) if title else False
            c_ok = _companies_match(company, c.get("company", "")) if company else False
            if title and company:
                if not c_ok:
                    continue
                score = 2.0 if t_ok else SequenceMatcher(
                    None, _norm_title(title), _norm_title(c.get("title", ""))).ratio()
                if not t_ok and score < 0.45:
                    continue
            elif title:
                if not t_ok:
                    continue
                score = 1.0
            else:
                if not c_ok:
                    continue
                score = 1.0
            if score > best_score:
                best_idx, best_score = c.get("i", -1), score
        return best_idx

    async def _locate_in_page(self, company: str, title: str, max_clicks: int = 10):
        """在当前搜索结果页里定位目标：逐个点开卡片，用右侧面板核对标题/公司。

        智联的公司搜索页卡片标题是空的（.vue-clamp__text 不渲染），
        只能靠点开后面板内容来确认 —— 这也是防"点 A 读到 B"的唯一可靠方式。
        """
        cards = await self.eval_json(
            "JSON.stringify(Array.from(document.querySelectorAll('.job-card')).map((c, i) => {"
            "  const t = c.querySelector('.vue-clamp__text');"
            "  const co = c.querySelector('.job-card__company-name');"
            "  return {i, title: t ? (t.textContent||'').trim() : '',"
            "          company: co ? (co.textContent||'').trim() : ''};"
            "}))"
        )
        if not isinstance(cards, list) or not cards:
            return -1, None

        has_titles = any((c.get("title") or "").strip() for c in cards)

        if has_titles:
            ranked = []
            for c in cards:
                t_ok = _titles_match(title, c.get("title", "")) if title else False
                ratio = SequenceMatcher(
                    None, _norm_title(title), _norm_title(c.get("title", ""))
                ).ratio() if title else 0.0
                c_ok = _companies_match(company, c.get("company", "")) if company else True
                ranked.append((1 if t_ok else 0, ratio, 1 if c_ok else 0, c.get("i", 0)))
            ranked.sort(reverse=True)
            order = [i for _, r, _, i in ranked if r >= 0.45][:max_clicks]
            if not order:
                order = [c.get("i", 0) for c in cards[:max_clicks]]
        else:
            order = [c.get("i", 0) for c in cards[:max_clicks]]

        for idx in order:
            if not await self._click_card(idx):
                continue
            await self._tab.sleep(2)
            panel = await self._read_panel()
            if not panel or not panel.get("ok"):
                continue
            p_title = (panel.get("title") or "").strip()
            p_company = (panel.get("company") or "").strip()
            title_ok = _titles_match(title, p_title) if title else True
            company_ok = _companies_match(company, p_company) if company else True
            if title_ok and company_ok:
                return idx, panel
        return -1, None

    async def locate_direct(self, job: JobPosting) -> dict:
        """只定位不投递：返回命中的搜索词、索引、面板内容（供 dry-run 核对）。"""
        if self._tab is None:
            return {"ok": False, "error": "浏览器未启动"}
        code = self._city_param(job.city or "")

        keywords = []
        if job.title:
            keywords.append(job.title)
        keywords += _company_variants(job.company)

        for kw in keywords:
            if not kw:
                continue
            await self._tab.get(self._search_url(kw, code))
            n = await self._wait_cards_ready(30)
            if not n:
                print(f"  搜索「{kw}」无结果")
                continue
            idx, panel = await self._locate_in_page(job.company, job.title)
            print(f"  搜索「{kw}」-> {n} 个卡片，匹配索引 {idx}")
            if idx >= 0 and panel:
                return {"ok": True, "keyword": kw, "idx": idx, "panel": panel}
        return {"ok": False, "error": "未找到匹配卡片"}

    async def greet_direct(self, job: JobPosting, message: str = "") -> ActionResult:
        """直达投递：按公司名/岗位标题定位那一个卡片，不撒网。

        用于"目标已确认"的场景（如某个岗位在批量筛选里漏掉）。
        """
        if self._tab is None:
            return ActionResult(False, "greet_direct", "浏览器未启动", needs_human=True)
        if not await self.is_logged_in():
            return ActionResult(False, "greet_direct", "未登录", needs_human=True)

        info = await self.locate_direct(job)
        if not info.get("ok"):
            return ActionResult(
                False, "greet_direct",
                f"未找到目标岗位：{job.company} / {job.title}",
                needs_human=False,
            )

        panel = info.get("panel") or {}
        raw = job.raw if isinstance(job.raw, dict) else {}
        raw.update({
            "keyword": info["keyword"],
            "city_code": self._city_param(job.city or ""),
            "idx": info["idx"],
            "direct": True,
        })
        job.raw = raw

        # 已经点开并核对过面板，直接走投递动作
        return await self._apply_on_open_panel(job, message, panel)

    async def greet(self, job: JobPosting, message: str) -> ActionResult:
        if self._tab is None:
            return ActionResult(False, "greet", "浏览器未启动", needs_human=True)
        if not await self.is_logged_in():
            return ActionResult(False, "greet", "未登录", needs_human=True)

        api_result = await self._apply_via_job_detail_api(job)
        if api_result is not None:
            return api_result

        # Legacy panel fallback for pages that do not expose the job-apply
        # widget or whose initial state is unavailable.
        raw = job.raw or {}
        url = self._search_url(raw.get("keyword") or job.title,
                               raw.get("city_code") or self._city_code)
        try:
            await self._tab.get(url)
        except Exception as exc:
            return ActionResult(False, "greet", f"打开搜索页失败: {exc}")

        n = await self._wait_cards_ready(30)
        if not n:
            return ActionResult(False, "greet", "搜索页无卡片", needs_human=False)

        idx = raw.get("idx", 0)
        if not await self._click_card(idx):
            return ActionResult(False, "greet", "点击卡片失败", needs_human=False)
        await self._tab.sleep(2)

        panel = await self._read_panel()
        # 若面板标题与记录不一致（列表顺序变了），按标题重新定位；
        # 重新定位失败就放弃，绝不把消息发到别的岗位
        if panel and panel.get("ok"):
            cur_title = (panel.get("title") or "").strip()
            want = (job.title or "").strip()
            if want and cur_title and not _titles_match(want, cur_title):
                print(f"  [!] 面板标题不一致：{want} != {cur_title}，按标题重新定位")
                new_idx = await self._find_card_index_by_title(job.title)
                if new_idx >= 0 and new_idx != idx:
                    if await self._click_card(new_idx):
                        await self._tab.sleep(2)
                        panel = await self._read_panel()
                        cur_title = (panel.get("title") or "").strip() if panel else ""
                        raw["idx"] = new_idx
                        job.raw = raw
                if not panel or not panel.get("ok") or not _titles_match(want, cur_title):
                    return ActionResult(
                        False, "greet",
                        f"面板标题不一致，已放弃投递({want} != {cur_title})",
                        needs_human=False,
                    )

        if not (panel and panel.get("ok")):
            return ActionResult(False, "greet", "详情面板未加载", needs_human=False)

        return await self._apply_on_open_panel(job, message, panel)

    async def _apply_via_job_detail_api(
        self, job: JobPosting
    ) -> ActionResult | None:
        """Submit through the site's own job-apply widget on the detail page.

        The widget performs the preparation and final application calls with the
        logged-in browser context. We observe the final XHR so success is based
        on the server response rather than a button click.
        """
        if not job.url or self._tab is None:
            return None
        try:
            await self._tab.get(job.url)
        except Exception:
            return None

        component = None
        for _ in range(30):
            component = await self.eval_json(
                "JSON.stringify((() => {"
                "const s=document.querySelector('.job-detail-summary');"
                "const vm=s&&s.__vue__;"
                "return {ready:Boolean(vm&&vm.handleApply),"
                "hasApplied:Boolean(vm&&vm.deliverBar&&vm.deliverBar.hasApplied)};"
                "})())"
            )
            if component and component.get("ready"):
                break
            await self._tab.sleep(1)
        if not component or not component.get("ready"):
            return None
        if component.get("hasApplied"):
            return ActionResult(True, "apply", "该岗位已投递")

        installed = await self.eval_json(
            r"""JSON.stringify((() => {
              if (window.__zhilianApplyObserverInstalled) {
                window.__zhilianApplyCapture = null;
                return {ok:true};
              }
              window.__zhilianApplyCapture = null;
              const target = u => {
                try {
                  const value = new URL(u, location.href);
                  return value.hostname === 'fe-api.zhaopin.com' &&
                    value.pathname === '/c/pc/alan/jobs/application';
                } catch (error) { return false; }
              };
              const record = (transport, url, status, body) => {
                let payload = null;
                try { payload = JSON.parse(body || ''); } catch (error) {}
                window.__zhilianApplyCapture = {
                  transport, url, status, payload
                };
              };
              const originalOpen = XMLHttpRequest.prototype.open;
              const originalSend = XMLHttpRequest.prototype.send;
              XMLHttpRequest.prototype.open = function(method, url) {
                this.__zhilianMethod = method;
                this.__zhilianUrl = url;
                return originalOpen.apply(this, arguments);
              };
              XMLHttpRequest.prototype.send = function(body) {
                if (target(this.__zhilianUrl)) {
                  this.addEventListener('loadend', () => {
                    record(
                      'xhr',
                      this.__zhilianUrl,
                      this.status,
                      this.responseText || ''
                    );
                  });
                }
                return originalSend.apply(this, arguments);
              };
              const originalFetch = window.fetch;
              window.fetch = function(input, init) {
                const url = typeof input === 'string' ? input : input.url;
                const result = originalFetch.apply(this, arguments);
                if (target(url)) {
                  result.then(response => response.clone().text())
                    .then(text => record('fetch', url, 200, text))
                    .catch(() => {});
                }
                return result;
              };
              window.__zhilianApplyObserverInstalled = true;
              return {ok:true};
            })())"""
        )
        if not installed or not installed.get("ok"):
            return ActionResult(
                False,
                "apply",
                "投递观测器初始化失败",
                needs_human=True,
            )

        triggered = await self.eval_json(
            "JSON.stringify((() => {"
            "const s=document.querySelector('.job-detail-summary');"
            "const vm=s&&s.__vue__;"
            "if(!vm||!vm.handleApply)return {ok:false};"
            "vm.handleApply();return {ok:true};"
            "})())"
        )
        if not triggered or not triggered.get("ok"):
            return None

        capture = None
        for _ in range(30):
            await self._tab.sleep(1)
            capture = await self.eval_json(
                "JSON.stringify(window.__zhilianApplyCapture || null)"
            )
            if capture:
                break
        if not capture:
            return ActionResult(
                False,
                "apply",
                "投递组件已启动，但未观察到最终接口响应",
                needs_human=True,
            )

        payload = capture.get("payload") or {}
        data = payload.get("data") or {}
        status = int(capture.get("status") or 0)
        error = bool(payload.get("error")) or bool(
            isinstance(data, dict) and data.get("error")
        )
        if status == 200 and not error:
            raw = job.raw if isinstance(job.raw, dict) else {}
            raw["has_applied"] = True
            raw["apply_transport"] = "zhilian_widget_api"
            job.raw = raw
            return ActionResult(
                True,
                "apply",
                "智联投递接口已确认成功",
            )
        message = payload.get("message") or (
            data.get("message") if isinstance(data, dict) else ""
        )
        return ActionResult(
            False,
            "apply",
            f"智联投递失败（HTTP {status}）：{message or '无错误详情'}",
            needs_human=True,
        )

    async def _apply_on_open_panel(self, job: JobPosting, message: str, panel: dict) -> ActionResult:
        """在已打开并核对过的详情面板上执行投递/开聊（不重新搜索定位）。"""
        # 动作：投递优先，其次开启对话
        act = await self.eval_json(
            r"""
            JSON.stringify((() => {
              const vis = e => e.offsetParent !== null;
              const pick = re => Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
                .filter(vis).find(x => re.test((x.textContent||'').trim()));
              const cont = pick(/^继续沟通$|^继续聊$/);
              if (cont) { cont.click(); return {ok:true, kind:'already_chat', label:(cont.textContent||'').trim()}; }
              const apply = pick(/^(立即投递|投递简历|立即申请|投递)$/);
              if (apply) { apply.click(); return {ok:true, kind:'apply', label:(apply.textContent||'').trim()}; }
              const chat = pick(/先聊一聊|先聊聊|聊一聊|立即沟通|开始沟通/);
              if (chat) { chat.click(); return {ok:true, kind:'chat', label:(chat.textContent||'').trim()}; }
              return {ok:false, kind:'none'};
            })())
            """
        )
        if not (act and act.get("ok")):
            return ActionResult(False, "greet",
                                f"无投递/沟通入口 | 面板: {(panel.get('panelText') or '')[:50]}",
                                needs_human=False)

        kind, label = act.get("kind"), act.get("label")

        # 「继续沟通」也要真正把招呼语发出去，不能只算"对话已开启"
        if kind == "already_chat":
            await self._tab.sleep(3)
        await self._tab.sleep(2)
        if kind == "apply":
            await self.eval_json(
                r"""
                JSON.stringify((() => {
                  const vis = e => e.offsetParent !== null;
                  const bs = Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
                    .filter(vis).filter(b => /^(确定|确认|确认投递|立即投递|投递)$/.test((b.textContent||'').trim()));
                  if (bs.length) bs[bs.length-1].click();
                  return true;
                })())
                """
            )
            await self._tab.sleep(3)

        verify = await self.eval_json(
            r"""
            JSON.stringify((() => {
              const vis = e => e.offsetParent !== null;
              const txt = document.body.innerText || '';
              const bts = Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
                .filter(vis).map(x => (x.textContent||'').trim());
              const hasInput = Array.from(document.querySelectorAll('textarea,[contenteditable="true"]')).filter(vis).length > 0;
              return {
                applied: /投递成功|已投递|简历已投递|投递完成/.test(txt) || bts.some(t => /^已投递$/.test(t)),
                greetingSent: /已向对方发送打招呼语|打招呼语已发送/.test(txt)
                              || !!document.querySelector('.deliver-greeting-modal__wrapper'),
                chatOpened: hasInput || bts.some(t => /^继续沟通$|^继续聊$/.test(t))
                            || /chat|message/i.test(location.href),
                hasInput: hasInput,
                btns: bts.filter(t => /投递|沟通|聊/.test(t)).slice(0, 6)
              };
            })())
            """
        )

        sent = False
        if message and kind in ("chat", "already_chat", "apply"):
            # 智联的「先聊聊」只发平台模板，同页通常没有输入框；
            # 定制招呼语要去消息页（i.zhaopin.com/im）对应会话里发。
            if (verify or {}).get("hasInput"):
                sent = await self._try_send_chat(message)
            if not sent:
                sent = await self.send_im_message(job.company, message, job.title)

        if (verify or {}).get("greetingSent"):
            return ActionResult(
                True, "greet",
                f"已发送打招呼语（平台默认）：{job.title}" + ("，已补发定制招呼语" if sent else ""),
                data=verify,
            )
        if (verify or {}).get("applied"):
            return ActionResult(True, "greet", f"已投递：{job.title}", data=verify)
        if (verify or {}).get("chatOpened"):
            return ActionResult(True, "greet",
                                f"已开启对话{'，已发招呼语' if sent else ''}：{job.title}", data=verify)
        return ActionResult(False, "greet",
                            f"动作已执行但未确认(kind={kind}, btn={label})", needs_human=False)

    async def send_im_message(self, company: str, message: str, title: str = "") -> bool:
        """在智联消息页（i.zhaopin.com/im）向指定公司的会话补发定制招呼语。

        「先聊聊」只会发平台模板；定制话术必须进 IM 页发。
        """
        if not message:
            return False
        try:
            await self._tab.get(IM_URL)
            await self._tab.sleep(5)
        except Exception:
            return False

        clicked = await self.eval_json(
            "JSON.stringify((() => {"
            "const norm = s => (s||'').replace(/[\\s\\-_/()（）【】\\[\\]:：.·,，、]/g,'');"
            f"const want = norm({json.dumps(company, ensure_ascii=False)});"
            f"const wantT = norm({json.dumps(title or '', ensure_ascii=False)});"
            "const items = Array.from(document.querySelectorAll('.im-session-item'));"
            "for (const it of items) {"
            "  const nEl = it.querySelector('.im-session-item__company-name');"
            "  const jEl = it.querySelector('.im-session-item__job');"
            "  const n = norm(nEl ? (nEl.textContent||'') : '');"
            "  const j = norm(jEl ? (jEl.textContent||'') : '');"
            "  const okC = !!(n && want && (n.indexOf(want) >= 0 || want.indexOf(n) >= 0"
            "                             || (want.length >= 4 && n.indexOf(want.slice(0,4)) >= 0)));"
            "  const okT = !wantT || !!(j && (j.indexOf(wantT) >= 0 || wantT.indexOf(j) >= 0));"
            "  if (okC && okT) { it.click(); return {ok:true, company:n}; }"
            "}"
            "return {ok:false};"
            "})())"
        )
        if not (clicked and clicked.get("ok")):
            print(f"  [!] IM 未找到会话：{company}")
            return False
        await self._tab.sleep(3)

        typed = await self.eval_json(
            "JSON.stringify((() => {"
            "const ta = document.querySelector('textarea.im-sender__input');"
            "if (!ta) return {ok:false};"
            f"const msg = {json.dumps(message, ensure_ascii=False)};"
            "const desc = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value');"
            "desc.set.call(ta, msg);"
            "ta.dispatchEvent(new InputEvent('input', {bubbles:true, data:msg, inputType:'insertText'}));"
            "ta.dispatchEvent(new Event('change', {bubbles:true}));"
            "return {ok:true};"
            "})())"
        )
        if not (typed and typed.get("ok")):
            print("  [!] IM 输入框未找到")
            return False
        await self._tab.sleep(1)

        await self.eval_json(
            "JSON.stringify((() => {"
            "const b = Array.from(document.querySelectorAll('button'))"
            "  .find(x => /^发送$/.test((x.textContent||'').trim()));"
            "if (b) { b.click(); return true; }"
            "return false;"
            "})())"
        )
        await self._tab.sleep(2)

        probe = message[:14]
        chk = await self.eval_json(
            "JSON.stringify((() => {"
            "const t = document.body.innerText || '';"
            f"const p = {json.dumps(probe, ensure_ascii=False)};"
            "return {ok: t.indexOf(p) >= 0};"
            "})())"
        )
        return bool(chk and chk.get("ok"))

    async def _try_send_chat(self, message: str) -> bool:
        """在已打开的聊天气泡里输入并发送招呼语。

        关键点：
          - 智联聊天框可能是 textarea，也可能是 contenteditable
          - 也可能在 iframe 里，所以遍历 document + 同源 iframe
          - 输入必须用原生 setter + InputEvent，否则 Vue 不认
          - 发送按钮文本可能是「发送」，找不到就回车兜底
          - 最后用「会话里出现我们消息的片段」做端到端校验
        """
        if not message:
            return False

        doc_ctx = (
            "const vis = e => e && e.offsetParent !== null;"
            "const docs = [document];"
            "for (const f of Array.from(document.querySelectorAll('iframe'))) {"
            "  try { if (f.contentDocument) docs.push(f.contentDocument); } catch (err) {}"
            "}"
        )

        # 1) 等输入框出现（最多 12s）
        find_js = (
            "JSON.stringify((() => {"
            + doc_ctx
            + "for (const d of docs) {"
            "  const el = Array.from(d.querySelectorAll('textarea,[contenteditable=\"true\"]')).filter(vis)[0];"
            "  if (el) return {ok:true, tag: el.tagName};"
            "}"
            "return {ok:false};"
            "})())"
        )
        found = False
        for _ in range(12):
            r = await self.eval_json(find_js)
            if r and r.get("ok"):
                found = True
                break
            await self._tab.sleep(1)
        if not found:
            return False

        # 2) 写入文本
        set_js = (
            "JSON.stringify((() => {"
            + doc_ctx
            + "let el = null;"
            "for (const d of docs) {"
            "  el = Array.from(d.querySelectorAll('textarea,[contenteditable=\"true\"]')).filter(vis)[0];"
            "  if (el) break;"
            "}"
            "if (!el) return {ok:false};"
            f"const msg = {json.dumps(message, ensure_ascii=False)};"
            "el.focus();"
            "if (el.tagName === 'TEXTAREA') {"
            "  const desc = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value');"
            "  desc.set.call(el, msg);"
            "} else { el.textContent = msg; }"
            "el.dispatchEvent(new InputEvent('input', {bubbles:true, data:msg, inputType:'insertText'}));"
            "el.dispatchEvent(new Event('change', {bubbles:true}));"
            "return {ok:true, len:(el.value || el.textContent || '').length};"
            "})())"
        )
        r = await self.eval_json(set_js)
        if not (r and r.get("ok")):
            return False
        await self._tab.sleep(1)

        # 3) 发送：优先点按钮
        click_js = (
            "JSON.stringify((() => {"
            + doc_ctx
            + "for (const d of docs) {"
            "  const b = Array.from(d.querySelectorAll('button,a,div[class*=\"btn\"],span[class*=\"btn\"],div[class*=\"send\"]'))"
            "    .filter(vis).find(x => /^(发送|send)$/i.test((x.textContent||'').trim()));"
            "  if (b) { b.click(); return {ok:true, how:'button'}; }"
            "}"
            "return {ok:false};"
            "})())"
        )
        s = await self.eval_json(click_js)
        await self._tab.sleep(1)

        # 3b) 回车兜底
        if not (s and s.get("ok")):
            try:
                from nodriver import cdp

                await self._tab.send(cdp.input_.dispatch_key_event(
                    "keyDown", key="Enter", code="Enter", windows_virtual_key_code=13,
                ))
                await self._tab.send(cdp.input_.dispatch_key_event(
                    "keyUp", key="Enter", code="Enter", windows_virtual_key_code=13,
                ))
            except Exception:
                pass
            await self._tab.sleep(1)

        # 4) 校验：会话正文里出现消息片段
        probe = message[:12]
        chk = await self.eval_json(
            "JSON.stringify((() => {"
            "const t = document.body.innerText || '';"
            f"const p = {json.dumps(probe, ensure_ascii=False)};"
            "return {ok: t.indexOf(p) >= 0};"
            "})())"
        )
        if chk and chk.get("ok"):
            return True
        # 按钮点到了但正文还没刷出来，按已发送处理（避免重复发送）
        return bool(s and s.get("ok"))

    async def greet_batch(self, jobs, message_for, interval: float = 20.0,
                          limit: int | None = None, on_result=None, score_map=None):
        cap = min(limit or self.DAILY_GREET_LIMIT, self.DAILY_GREET_LIMIT)
        print(f"[{self.display_name}] 批量投递：最多 {cap} 个，间隔 ~{interval}s")
        sent = failed = 0
        for job in jobs:
            if sent >= cap:
                break
            msg = message_for(job)
            res = await self.greet(job, msg)
            if on_result:
                try:
                    on_result(job, msg, res, (score_map or {}).get(job.job_id, 0))
                except Exception:
                    pass
            if res.ok:
                sent += 1
                print(f"  OK [{sent}/{cap}] {job.title[:30]} | {job.company}")
            else:
                failed += 1
                print(f"  FAIL {job.title[:30]} -> {res.detail}")
                if res.needs_human:
                    print(f"[{self.display_name}] 需人工介入，停止")
                    break
            await self._tab.sleep(random.uniform(interval * 0.7, interval * 1.5))
        return ActionResult(True, "greet_batch", f"成功 {sent}，失败 {failed}",
                            data={"sent": sent, "failed": failed})

    async def get_resumes(self):
        # 简历绑定来自 config/resumes/<id>.yaml
        files = _CFG.resume.get("files") or {}
        rel = files.get("text") or "resume_example.txt"
        p = rel if os.path.isabs(rel) else os.path.join(BASE_DIR, rel)
        text = ""
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                text = f.read()
        return [ResumeProfile(
            platform=self.name,
            profile_name=_CFG.resume.get("display_name", "FDE脱敏版"),
            resume_text=text,
            expect_position="/".join(_CFG.resume.get("expected_positions") or []),
            tags=list(_CFG.resume.get("skill_tags") or []),
        )]


# ======================================================================
# 平台配置覆盖（config/platforms/zhilian.yaml）
# 智联特有决策（左右分栏 layout=split-panel）也在这份配置里声明
# ======================================================================
_CFG = load_decision("zhilian")
if _CFG.city_codes:
    ZhilianAdapter.CITY_CODES = {**ZhilianAdapter.CITY_CODES, **_CFG.city_codes}
if _CFG.limits.get("daily_greet"):
    ZhilianAdapter.DAILY_GREET_LIMIT = int(_CFG.limits["daily_greet"])
if _CFG.platform.get("profile_dir"):
    PROFILE_DIR = os.path.join(BASE_DIR, _CFG.platform["profile_dir"])
