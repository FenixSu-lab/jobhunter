from __future__ import annotations

import asyncio
import json
import os
import random
from typing import Any

import httpx
import nodriver
from nodriver import cdp

from jobhunter.core.base import ActionResult, JobPosting, PlatformAdapter
from jobhunter.core.config import load_decision

from .detail import parse_job_detail
from .transport import (
    SEARCH_API,
    debug_payload,
    extract_jobs,
    job_url,
    request_payload,
    response_summary,
    search_page_url,
)

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
PROFILE_DIR = os.path.join(BASE_DIR, "_profile_liepin")

_CFG = load_decision("liepin")


class LiepinAdapter(PlatformAdapter):
    name = "liepin"
    display_name = "猎聘"
    profile_dirname = "_profile_liepin"
    home_url = str(_CFG.platform.get("home_url") or "https://www.liepin.com/")
    login_url = str(
        _CFG.platform.get("login_url")
        or "https://www.liepin.com/register/"
    )

    CITY_CODES = dict(_CFG.city_codes)
    CITY_SLUGS = dict(_CFG.platform.get("city_slugs") or {})
    RESULTS_PER_PAGE = int(
        (_CFG.platform.get("search") or {}).get("results_per_page") or 40
    )
    ENRICH_INTERVAL = float(_CFG.limits.get("enrich_interval") or 2.0)

    def __init__(self, profile_dir: str | None = None):
        configured = _CFG.platform.get("profile_dir")
        self.profile_dir = profile_dir or (
            os.path.join(BASE_DIR, configured) if configured else PROFILE_DIR
        )
        self._browser = None
        self._tab = None
        self._http_headers: dict[str, str] | None = None
        self._http_cookies: httpx.Cookies | None = None
        self._user_agent = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/155.0.0.0 Safari/537.36"
        )

    async def eval_json(self, expression: str):
        if self._tab is None:
            return None
        raw = await self._tab.evaluate(expression)
        if isinstance(raw, list) and raw:
            raw = raw[0]
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return None
        return None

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
        if self._tab is None:
            return ""
        try:
            value = await self._tab.evaluate("location.href")
            if isinstance(value, list) and value:
                value = value[0]
            return value if isinstance(value, str) else ""
        except Exception:
            return ""

    async def is_logged_in(self) -> bool:
        data = await self.eval_json(
            r"""
            JSON.stringify((() => {
              const cookieText = document.cookie || '';
              const marker = /(?:^|;\s*)liepin_login_valid=([^;]+)/.exec(cookieText);
              const unique = /(?:^|;\s*)UniqueKey=([^;]+)/.exec(cookieText);
              return {
                loginCookie: Boolean(marker && marker[1] && marker[1] !== 'false'),
                uniqueKey: Boolean(unique && unique[1]),
                hasLoginEntry: /登录\s*\/\s*注册/.test(document.body?.innerText || ''),
                url: location.href
              };
            })())
            """
        )
        if not data:
            return False
        return bool(
            data.get("loginCookie")
            and data.get("uniqueKey")
            and not data.get("hasLoginEntry")
        )

    async def ensure_login(self, max_wait: int = 900) -> ActionResult:
        if self._tab is None:
            return ActionResult(False, "ensure_login", "浏览器未启动", needs_human=True)

        await self._tab.get(self.home_url)
        await self._tab.sleep(4)
        if await self.is_logged_in():
            print(f"[{self.display_name}] 已登录")
            return ActionResult(True, "ensure_login", "已登录")

        await self._tab.get(self.login_url)
        await self._tab.sleep(3)
        print()
        print("=" * 62)
        print(f"  【需要你操作】{self.display_name} 登录")
        print("=" * 62)
        print("  请在浏览器窗口完成扫码或账号登录。")
        print(f"  最多等待 {max_wait // 60} 分钟，登录后自动继续。")
        print("=" * 62)
        print()

        waited = 0
        while waited < max_wait:
            await self._tab.sleep(5)
            waited += 5
            if not await self.is_logged_in():
                if waited % 30 == 0:
                    print(f"  [{self.display_name}] 等待登录中（{waited // 60} 分钟）")
                continue
            await self._tab.get(self.home_url)
            await self._tab.sleep(3)
            if await self.is_logged_in():
                print(f"[{self.display_name}] 登录成功")
                return ActionResult(True, "ensure_login", f"登录成功（{waited} 秒）")
        return ActionResult(False, "ensure_login", "等待超时，未登录", needs_human=True)

    def _city_code(self, city: str) -> str:
        return str(self.CITY_CODES.get(city or "", self.CITY_CODES.get("全国", "410")))

    def _city_slug(self, city: str) -> str:
        if not city:
            return ""
        return str(
            self.CITY_SLUGS.get(city)
            or self.CITY_SLUGS.get(self._city_code(city), "")
        )

    async def _bootstrap_api(
        self, keyword: str, city: str
    ) -> tuple[dict[str, str], httpx.Cookies]:
        if self._tab is None or self._browser is None:
            raise RuntimeError("浏览器未启动，无法初始化猎聘接口上下文")

        captured: dict[str, Any] = {}
        ready = asyncio.Event()

        def on_request(event):
            request = event.request
            if request.method == "POST" and request.url == SEARCH_API:
                captured["request"] = request
                ready.set()

        self._tab.add_handler(cdp.network.RequestWillBeSent, on_request)
        await self._tab.send(cdp.network.enable(max_post_data_size=200_000))
        try:
            url = search_page_url(keyword, self._city_slug(city))
            await self._tab.get(url)
            timeout = float(_CFG.limits.get("bootstrap_timeout") or 30)
            await asyncio.wait_for(ready.wait(), timeout=timeout)
        finally:
            self._tab.remove_handler(cdp.network.RequestWillBeSent, on_request)

        request = captured.get("request")
        if request is None:
            raise RuntimeError("未捕获到猎聘搜索接口请求")
        headers = {
            key: value
            for key, value in (request.headers or {}).items()
            if key.lower() not in {"cookie", "host", "content-length", "origin"}
        }

        cookies = httpx.Cookies()
        for cookie in await self._browser.cookies.get_all():
            if "liepin.com" in (cookie.domain or ""):
                cookies.set(
                    cookie.name,
                    cookie.value,
                    domain=cookie.domain,
                    path=cookie.path or "/",
                )
        self._http_headers = headers
        self._http_cookies = cookies
        return headers, cookies

    async def _request_search(
        self, keyword: str, city: str, page_index: int
    ) -> httpx.Response:
        if self._http_headers is None or self._http_cookies is None:
            await self._bootstrap_api(keyword, city)
        async with httpx.AsyncClient(
            headers=self._http_headers,
            cookies=self._http_cookies,
            timeout=25,
            follow_redirects=True,
        ) as client:
            return await client.post(
                SEARCH_API,
                content=debug_payload(
                    request_payload(
                        keyword,
                        self._city_code(city),
                        page_index,
                    )
                ),
            )

    async def search_jobs(
        self, keyword: str, city: str = "", page: int = 1
    ) -> list[JobPosting]:
        page_index = max(0, int(page) - 1)
        retries = int(_CFG.limits.get("max_retries") or 1)
        for attempt in range(retries + 1):
            if attempt:
                self._http_headers = None
                self._http_cookies = None
            response = await self._request_search(keyword, city, page_index)
            summary = response_summary(response)
            if summary.get("flag") == 1:
                return extract_jobs(response.json(), keyword, city)
            if attempt >= retries:
                raise RuntimeError(f"猎聘搜索失败: {summary}")
        return []

    async def _fetch_detail(self, job: JobPosting) -> JobPosting:
        if not job.url:
            job.raw = {**(job.raw or {}), "jd_verified": False, "jd_error": "缺少岗位 URL"}
            return job
        headers = {
            "User-Agent": self._user_agent,
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        try:
            async with httpx.AsyncClient(
                headers=headers,
                cookies=self._http_cookies,
                follow_redirects=True,
                timeout=25,
            ) as client:
                response = await client.get(job.url)
            if response.status_code == 200:
                return parse_job_detail(
                    response.content.decode("utf-8", "replace"),
                    job,
                )
            http_error = f"详情页 HTTP {response.status_code}"
        except Exception as exc:
            http_error = f"{type(exc).__name__}: {exc}"

        # Browser fallback is intentionally limited to the detail page. Search
        # remains on the API path so the adapter does not regress to card clicking.
        if self._tab is not None:
            try:
                await self._tab.get(job.url)
                await self._tab.sleep(3)
                data = await self.eval_json(
                    "JSON.stringify((() => ({"
                    "jd:(document.querySelector('[data-selector=\"job-intro-content\"]')?.innerText||''),"
                    "company:(document.querySelector('[data-selector=\"company-intro-container\"]')?.innerText||'')"
                    "}))())"
                )
                if data and (data.get("jd") or ""):
                    job.jd_text = "\n".join(
                        part
                        for part in [
                            data.get("jd", ""),
                            (
                                "公司介绍\n" + data["company"]
                                if data.get("company")
                                else ""
                            ),
                        ]
                        if part
                    ).strip()
                    job.raw = {
                        **(job.raw or {}),
                        "jd_verified": len(job.jd_text) >= 40,
                        "jd_error": "" if len(job.jd_text) >= 40 else "猎聘详情页 JD 不完整",
                        "detail_transport": "browser_fallback",
                    }
                    return job
            except Exception:
                pass

        job.raw = {
            **(job.raw or {}),
            "jd_verified": False,
            "jd_error": http_error,
            "detail_transport": "failed",
        }
        return job

    async def get_job_detail(self, job: JobPosting) -> JobPosting:
        return await self._fetch_detail(job)

    async def enrich_details(
        self, jobs: list[JobPosting], max_items: int = 30
    ) -> list[JobPosting]:
        result = []
        for index, job in enumerate(jobs[:max_items]):
            result.append(await self._fetch_detail(job))
            if index + 1 < min(len(jobs), max_items):
                await asyncio.sleep(random.uniform(self.ENRICH_INTERVAL * 0.8, self.ENRICH_INTERVAL * 1.3))
        return result

    async def locate_direct(self, job: JobPosting) -> dict[str, Any]:
        if job.url:
            await self._fetch_detail(job)
            return {"ok": True, "url": job.url}
        return {"ok": False, "error": "猎聘定向岗位需要 URL"}

    async def greet(self, job: JobPosting, message: str) -> ActionResult:
        if self._tab is None:
            return ActionResult(False, "greet", "浏览器未启动", needs_human=True)
        if not await self.is_logged_in():
            return ActionResult(False, "greet", "登录状态已失效", needs_human=True)
        if not job.url:
            return ActionResult(False, "greet", "岗位缺少 URL", needs_human=True)

        await self._tab.get(job.url)
        await self._tab.sleep(4)
        job_id = str(job.job_id)
        clicked = await self.eval_json(
            "JSON.stringify((() => {"
            f"const id={json.dumps(job_id)};"
            "const els=Array.from(document.querySelectorAll('[data-selector=\"chat-chat\"]'));"
            "const el=els.find(e=>e.dataset.jobid===id && e.offsetParent!==null);"
            "if(!el)return {ok:false,reason:'chat_button_not_found'};"
            "el.click();return {ok:true};"
            "})())"
        )
        if not clicked or not clicked.get("ok"):
            return ActionResult(
                False,
                "greet",
                "没有找到该岗位的聊一聊按钮",
                needs_human=True,
            )
        await self._tab.sleep(5)
        if "/register" in (await self.current_url()):
            return ActionResult(False, "greet", "猎聘要求重新登录", needs_human=True)

        sent = await self._send_chat_message(message)
        if sent:
            return ActionResult(True, "greet", "聊天消息已确认出现")
        return ActionResult(
            False,
            "greet",
            "聊天窗口已打开，但未能确认消息发送",
            needs_human=True,
        )

    async def _send_chat_message(self, message: str) -> bool:
        if self._tab is None or not message:
            return False
        document_context = r"""
          const docs=[document];
          for(const f of Array.from(document.querySelectorAll('iframe'))){
            try{ if(f.contentDocument) docs.push(f.contentDocument); }catch(e){}
          }
          const visible=e=>e.offsetParent!==null;
        """
        setter = (
            "JSON.stringify((() => {"
            + document_context
            + "let el=null;"
            "for(const d of docs){"
            "  el=Array.from(d.querySelectorAll('textarea,[contenteditable=\"true\"]')).filter(visible)[0];"
            "  if(el)break;"
            "}"
            "if(!el)return {ok:false,reason:'input_not_found'};"
            f"const msg={json.dumps(message, ensure_ascii=False)};"
            "el.focus();"
            "if(el.tagName==='TEXTAREA'){"
            "  const desc=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value');"
            "  desc.set.call(el,msg);"
            "}else{el.textContent=msg;}"
            "el.dispatchEvent(new InputEvent('input',{bubbles:true,data:msg,inputType:'insertText'}));"
            "el.dispatchEvent(new Event('change',{bubbles:true}));"
            "return {ok:true};"
            "})())"
        )
        typed = await self.eval_json(setter)
        if not typed or not typed.get("ok"):
            return False
        await self._tab.sleep(1)

        click_send = (
            "JSON.stringify((() => {"
            + document_context
            + "for(const d of docs){"
            "  const buttons=Array.from(d.querySelectorAll('button,[role=button],div,span')).filter(visible);"
            "  const btn=buttons.find(e=>/^(发送|发 送)$/.test((e.innerText||'').trim()));"
            "  if(btn){btn.click();return {ok:true};}"
            "}"
            "return {ok:false};"
            "})())"
        )
        result = await self.eval_json(click_send)
        await self._tab.sleep(2)
        probe = message[:16]
        verify = await self.eval_json(
            "JSON.stringify((() => {"
            + document_context
            + "return {ok:docs.some(d=>(d.body?.innerText||'').includes("
            + json.dumps(probe, ensure_ascii=False)
            + "))};"
            "})())"
        )
        return bool(result and result.get("ok") and verify and verify.get("ok"))
