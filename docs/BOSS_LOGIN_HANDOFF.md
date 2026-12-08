# BOSS直聘 登录态复用 · 交接文档

> 写给下一个接手的人/智能体：**先读完这一页再动手**。
> 这套方案是踩了很多次坑才跑通的，别再用 Selenium / undetected-chromedriver 重来一遍。

---

## 0. 三句话结论

1. 用 **nodriver**（不是 Selenium）驱动本机真实 Chrome，`headless=False`。
2. **固定 `user_data_dir = D:\chrome_moni\_userdata`**，首次人工扫码，之后每次运行自动复用，不再扫码。
   > 注意：服务端会让会话过期（实测静置 2 天后失效），此时需要**重新扫码一次**，之后继续复用。
3. 关闭浏览器必须走 **`cdp.browser.close()` 并等进程退出**，让 Chrome 把 cookie/profile 落盘。

---

## 1. 为什么之前的方案不行（失败史）

| 方案 | 结果 | 原因 |
|---|---|---|
| Selenium + ChromeDriver | 页面被检测 | `navigator.webdriver`、自动化启动参数 |
| Selenium + undetected-chromedriver | **会话被断开、窗口被关** | BOSS 页面里有 `disable-devtool`，检测到受控浏览器/CDP 调试端口后主动断连 |
| 每次新建临时 profile | 每次都要扫码 | cookie 不持久化 |
| `headless=True` | 被识别 / 行为异常 | 无头模式特征明显 |
| 同时开两个实例（同 profile） | `Failed to connect to browser` | Chrome profile 被锁 |

**关键认知：BOSS 不是"验证码挡你"，而是"发现你在自动化后直接掀桌子"（断连 + 关窗）。**
所以要解决的不是验证码，而是**让浏览器看起来就是本人日常用的那个 Chrome**。

---

## 2. 最终方案（当前线上代码）

文件：`jobhunter/platforms/boss.py`

### 2.1 启动

```python
# boss.py
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")   # 固定目录，绝对不要用临时目录

async def launch(self) -> None:
    self._browser = await nodriver.start(
        user_data_dir=self.profile_dir,   # ← 复用登录态的核心
        headless=False,                   # ← 必须可见窗口
    )
    self._tab = await self._browser.get(self.home_url)
    await self._tab.sleep(5)
```

要点：

- `user_data_dir` 必须是**同一个绝对路径**，每次运行都一样
- 这个目录里存着 `Default/Cookies`、`Local Storage`、`Preferences`
- 不要手动删除它；删了就要重新扫码
- 不要用 `chrome_options` 加 `--enable-automation`、`--remote-debugging-port` 之类
  （nodriver 自己管理调试连接，额外暴露端口会被页面检测）

### 2.2 关闭（非常关键，很多人栽在这）

```python
async def close(self) -> None:
    browser = self._browser
    self._browser = None
    self._tab = None
    try:
        # 让 Chrome 自己退出，cookie/profile 才会 flush 到磁盘
        await browser.send(cdp.browser.close())
    except Exception:
        pass
    for _ in range(20):          # 最多等 2 秒
        if browser.stopped:
            return
        await asyncio.sleep(0.1)
    try:
        browser.stop()
    except Exception:
        pass
```

**反例**：直接 `taskkill /F` 或 `Stop-Process -Force` 杀 Chrome，
本次会话的 cookie 可能没落盘 → 下次又要扫码。

### 2.3 登录判定（不要看页面文字）

```python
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
    hasUserData: Boolean(payload && payload.zpData && typeof payload.zpData === "object")
  });
})()
"""
```

判定条件：`httpStatus == 200 && code == 0 && hasUserData == true`

为什么不用页面文本：

- 未登录时首页也会显示"登录/注册"，但页面 DOM 经常变
- 登录后也可能出现"完善简历"等弹层，文本判断容易误判
- 这个接口是**页面内 fetch**（带 cookie），不是外部 HTTP 客户端，不违反"浏览器内操作"的约束

### 2.4 首次登录（只发生一次）

```python
async def ensure_login(self, max_wait: int = 900):
    await self._tab.get(self.home_url); await self._tab.sleep(5)
    if await self.is_logged_in():
        return ActionResult(True, "ensure_login", "已登录")

    await self._tab.get(self.login_url)
    print("请在弹出的 Chrome 窗口里用 BOSS App 扫码登录…")
    # 每 5 秒轮询一次，最长等 15 分钟
```

扫码成功后**不要立刻关浏览器**，等 `ensure_login` 返回，
再让程序走正常 `close()`，cookie 才会保存。

### 2.5 登录态失效了怎么判断、怎么恢复

**判断（两条都要看）**：

1. 页面内 `document.cookie` 里没有 `wt2` / `bst` / `geek_zp_token` / `zp_token`
2. `is_logged_in()` 返回 `False`，页面右上角出现「登录/注册」

只缺 1 或只缺 2 都可能，但**两者同时成立就是真的掉登录了**，别怀疑探测代码。

**恢复**：

```powershell
# 一键登录（会打开 Chrome 窗口，扫码后自动等待并保存）
python -u tools\boss_login.py
```

脚本会：打开 BOSS → 检测是否已登录 → 未登录则停在登录页等你扫码 →
扫码成功后等 3 秒 → 用 `cdp.browser.close()` 优雅退出（保存 cookie）→ 打印结果。

**会话能撑多久？** 实测：正常使用可持续数天；静置约 2 天后服务端会失效。
这不是 profile 的问题，重新扫一次即可。

---

## 3. 运行时纪律（不遵守会随机失败）

1. **单会话贯穿全流程**
   搜索 → 抓 JD → 打分 → 投递，必须在同一个 `launch()` 会话里完成。
   中途 `close()` 再 `launch()` 容易抢 profile 锁。
2. **一次只跑一个实例**
   BOSS 和智联是不同 profile（`_userdata` / `_profile_zhilian`），可以并行；
   同一个 profile 绝对不能开两个。
3. **启动要 30–90 秒**
   - 必须后台运行：`python -u -m jobhunter.cli ...`
   - 不加 `-u` 会看不到日志（stdout 缓冲）
4. **跑之前清理残留**

```powershell
# 只关 BOSS 的 Chrome（不影响智联）
powershell -ExecutionPolicy Bypass -File tools\close_boss_chrome.ps1
# 关掉可能卡住的 python 任务
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  ForEach-Object { "{0} | {1}" -f $_.ProcessId, $_.CommandLine }
```

> ⚠️ **CLI、`jobhunter.webapp`、`jobhunter.worker` 共用同一个 `_userdata`。
> 三者不能同时操作 BOSS**，否则抢 profile 锁 / 互相杀掉浏览器 / 丢登录态。
> 跑 CLI 前先确认没有 webapp/worker 正在用 BOSS：
>
> ```powershell
> Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
>   Where-Object { $_.CommandLine -like '*_userdata*' } | Measure-Object
> ```
>
> 返回 0 才能安全启动 CLI 的 BOSS 任务。

5. **nodriver 的两个坑**

```python
# 坑 1：导航后 tab.url 可能为空
u = await self._tab.evaluate("location.href")   # 用这个

# 坑 2：evaluate 返回对象会被包成 list
raw = await self._tab.evaluate("JSON.stringify(obj)")
data = json.loads(raw[0] if isinstance(raw, list) else raw)
```

---

## 4. 接手后 5 分钟自检

```powershell
cd D:\chrome_moni
powershell -ExecutionPolicy Bypass -File tools\close_boss_chrome.ps1

# 1) 配置能读
python -m jobhunter.cli config --platform boss

# 2) 登录态能复用（不会弹扫码）
python -u tools\check_boss_login.py
```

第 2 步打印 `logged in: True` 就说明登录态复用成功，**不需要扫码**。

---

## 5. 故障排查表

| 现象 | 最可能原因 | 处理 |
|---|---|---|
| `Failed to connect to browser` | profile 被占用 / 有残留 Chrome | `tools\close_boss_chrome.ps1`，再查 python 进程 |
| 浏览器刚打开就关闭、日志断连 | 用了 Selenium / UC / 暴露 CDP 端口 | 换回 nodriver，删掉自定义 chrome 参数 |
| 每次运行都要求扫码 | `user_data_dir` 变了 / 用了临时目录 / 被强制 kill / **服务端会话过期** | 固定 `_userdata`；用 `close()` 正常退出；过期就 `python -u tools\boss_login.py` 重扫一次 |
| `is_logged_in()` 返回 False 但页面明明已登录 | 探针接口变更或网络失败 | 打开 DevTools 看 `/wapi/zpuser/wap/getUserInfo.json` 返回；必要时更新 `LOGIN_PROBE_JS` |
| 投递显示成功但聊天里没有 | 未做端到端校验 | 必须以"聊天记录出现我方文本"为准（`boss.py::greet` 已实现） |
| 启动很久没有输出 | 没加 `-u` / 前台阻塞 | 后台运行 `python -u ...` |
| 薪资显示乱码、低于下限的岗位也投了 | BOSS 私有区数字字体 | `_fix_pua_digits()` 已处理（`\ue030..\ue039` → `0..9`） |

---

## 6. 不要做的事（反模式清单）

- ❌ 用 Selenium / undetected-chromedriver / Playwright 重新实现
- ❌ `headless=True`
- ❌ 每次 `mktemp` 新建 profile
- ❌ 并发跑两个同 profile 的实例
- ❌ `taskkill /F` 直接杀 Chrome
- ❌ 用页面文本判断登录
- ❌ 用 `tab.url` 判断导航结果
- ❌ 把 `evaluate()` 的对象返回值直接当 dict 用
- ❌ 用"接口没报错"当作发送成功（必须看聊天记录）

---

## 7. 最小可运行骨架（复制即用）

```python
import asyncio, json, os, sys
sys.path.insert(0, ".")
import nodriver
from nodriver import cdp

PROFILE = r"D:\chrome_moni\_userdata"
HOME = "https://www.zhipin.com"

LOGIN_JS = r"""
(async function () {
  const r = await fetch("/wapi/zpuser/wap/getUserInfo.json?__t=" + Date.now(),
                        { credentials: "include", cache: "no-store" });
  const t = await r.text();
  let p = null; try { p = JSON.parse(t); } catch (e) {}
  return JSON.stringify({s: r.status, c: p ? Number(p.code) : null,
                         u: Boolean(p && p.zpData)});
})()
"""

async def main():
    browser = await nodriver.start(user_data_dir=PROFILE, headless=False)
    tab = await browser.get(HOME)
    await tab.sleep(5)

    raw = await tab.evaluate(LOGIN_JS, await_promise=True, return_by_value=True)
    raw = raw[0] if isinstance(raw, list) else raw
    d = json.loads(raw)
    print("logged in:", d["s"] == 200 and d["c"] == 0 and d["u"])

    try:
        await browser.send(cdp.browser.close())   # 优雅退出，cookie 落盘
    except Exception:
        pass
    for _ in range(20):
        if browser.stopped:
            break
        await asyncio.sleep(0.1)

asyncio.run(main())
```

---

## 8. 与智联的差异（别混用）

| 项 | BOSS | 智联 |
|---|---|---|
| profile 目录 | `_userdata` | `_profile_zhilian` |
| 登录探测 | `/wapi/zpuser/wap/getUserInfo.json`（页面内 fetch） | 页面文本（登录/注册、我的简历）+ `document.cookie` |
| 关闭脚本 | `tools\close_boss_chrome.ps1` | `tools\close_zhilian_chrome.ps1` |
| 投递方式 | 自定义招呼语直接发送 | 「先聊聊」发平台模板 + 附件简历，定制话术要去 `i.zhaopin.com/im` 补发 |
| 岗位 URL | 有稳定 `/job_detail/xxx` | 无稳定 URL，靠卡片 + 右侧面板 |

---

## 9. 其它已知反爬/混淆（同一平台，非登录问题）

- **JD 噪声注入**：正文插入 `kanzhun`、`来自BOSS直聘`（会插在词中间）
- **CJK 兼容字替换**：`⽅`(U+2F45)、`⼯`、`⾼` 等，需 NFKC 归一化，否则关键词大量漏判
- **薪资数字私有区编码**：`\ue031..\ue039` → `1..9`，不还原会导致薪资过滤失效
- 处理位置：`jobhunter/core/jd.py`、`jobhunter/platforms/boss.py::_fix_pua_digits`

---

## 10. 相关文件

| 文件 | 作用 |
|---|---|
| `jobhunter/platforms/boss.py` | 启动 / 登录 / 搜索 / 抓 JD / 发送 / 送达校验 |
| `jobhunter/core/config.py` | 平台配置合并（profile_dir、city_codes、limits） |
| `config/platforms/boss.yaml` | 平台参数（改配置不改代码） |
| `tools/close_boss_chrome.ps1` | 只关 BOSS 的 Chrome |
| `tools/check_boss_login.py` | 登录态自检（不扫码应为 True） |
| `tools/boss_login.py` | 登录态失效后一键扫码恢复 |
| `tools/diag_boss_login.py` | 掉登录时排查：cookie 名单 / 页面状态 |
| `docs/DECISIONS.md` | 全部决策与踩坑记录 |
| `docs/ARCHITECTURE.md` | 配置驱动的整体架构 |

---

**最后一句**：登录态复用不是"某个神奇参数"，而是三件事同时成立——
**nodriver + 固定 profile + 优雅关闭**。
只要这三条不破，BOSS 就不会断连，也不会再让你扫码。
