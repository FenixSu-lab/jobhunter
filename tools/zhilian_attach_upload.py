"""用 CDP 拦截文件选择框，上传附件简历（智联自定义上传组件）"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter
from nodriver.cdp import page as cdp_page

PDF = os.environ.get("JOBHUNTER_RESUME_PDF", "")


def raw_cmd(method, params):
    """构造原始 CDP 命令（nodriver 未生成 handleFileChooser）"""
    resp = yield {"method": method, "params": params}
    return resp


async def enable_intercept(tab):
    await tab.send(cdp_page.set_intercept_file_chooser_dialog(enabled=True, cancel=False))


async def accept_file(tab, path):
    await tab.send(raw_cmd("Page.handleFileChooser", {"action": "accept", "files": [path]}))


CHECK = r"""
JSON.stringify((() => {
  const t = document.body.innerText || '';
  return {
    hasFileName: /\.pdf/i.test(t),
    attachSeg: (() => { const i = t.indexOf('附件'); return i>=0 ? t.slice(i, i+260) : ''; })(),
    toasts: Array.from(document.querySelectorAll('[class*="toast"],[class*="message"],[class*="tip"]'))
      .map(e=>(e.textContent||'').trim()).filter(t=>t && t.length<50).slice(0,5)
  };
})())
"""


async def main():
    if not os.path.exists(PDF):
        print("PDF 不存在"); return
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        await enable_intercept(a._tab)
        print("已开启文件选择框拦截")

        # 点「添加附件」
        r = await a.eval_json(
            "JSON.stringify((() => {"
            "const b=document.querySelector('button.picture-enclosure__add-btn');"
            "if(b){b.click(); return {ok:true, text:(b.textContent||'').trim()};}"
            "const e=Array.from(document.querySelectorAll('button,a,div,span'))"
            ".filter(x=>x.offsetParent!==null && (x.textContent||'').trim()==='添加附件')[0];"
            "if(e){e.click(); return {ok:true, text:'添加附件'};}"
            "return {ok:false}; })())")
        print("点击添加附件:", r)
        await a._tab.sleep(2)

        # 接受文件选择
        try:
            await accept_file(a._tab, PDF)
            print("已提交文件到选择框")
        except Exception as exc:
            print("提交文件失败:", exc)

        for i in range(10):
            await a._tab.sleep(5)
            c = await a.eval_json(CHECK)
            seg = (c.get("attachSeg") or "").replace("\n", " ")[:120]
            print(f"  [{(i+1)*5}s] toasts={c.get('toasts')} | 附件区={seg}")
            if ".pdf" in (c.get("attachSeg") or "").lower():
                print("\n>>> 附件已出现")
                break

        with io.open("output/zhilian_attach_result.txt", "w", encoding="utf-8") as f:
            f.write(json.dumps(await a.eval_json(CHECK), ensure_ascii=False, indent=1))
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())