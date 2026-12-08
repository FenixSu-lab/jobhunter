"""智联登录：打开窗口等待人工登录，登录后自动检测并保持/关闭"""
import asyncio
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.db import ensure_schema
from jobhunter.platforms.zhilian import ZhilianAdapter


async def main():
    ensure_schema()
    a = ZhilianAdapter()
    await a.launch()
    try:
        # 先看一眼当前状态
        info = await a.eval_json(
            r"""
            JSON.stringify((() => ({
              url: location.href,
              hasLoginReg: /登录\/注册|登录\s*\/\s*注册/.test(document.body.innerText || ''),
              hasMine: /我的简历|个人中心|我的求职|退出/.test(document.body.innerText || ''),
              head: (document.body.innerText || '').slice(0, 200)
            }))())
            """
        )
        print("[初始状态]", info.get("url"))
        print("  有登录/注册:", info.get("hasLoginReg"), "| 有个人入口:", info.get("hasMine"))

        res = await a.ensure_login(max_wait=900)
        print("[登录结果]", res.ok, res.detail)

        if res.ok:
            # 登录后把在线简历页打开，方便用户填
            await a._tab.get("https://www.zhaopin.com/resume/")
            await a._tab.sleep(4)
            print("[已打开]", await a.current_url())
            # 保持窗口 10 分钟，方便用户查看/填写
            await a._tab.sleep(600)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())