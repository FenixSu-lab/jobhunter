"""点『上传新附件』后捕获 file input 并上传 PDF"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

PDF = os.environ.get("JOBHUNTER_RESUME_PDF", "")

DUMP_FILES = r"""
JSON.stringify((() => {
  const all = Array.from(document.querySelectorAll('input[type=file]'));
  return all.map((e,i) => ({i, vis: e.offsetParent!==null, accept:e.accept||'',
                            cls:(e.className||'').toString().slice(0,40),
                            id: e.id||''}));
})())
"""


async def main():
    if not PDF or not os.path.exists(PDF):
        print("请设置环境变量 JOBHUNTER_RESUME_PDF，指向你的简历 PDF")
        return
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)

        # 打开导入面板
        await a.eval_json(
            "JSON.stringify((() => {"
            "const e=Array.from(document.querySelectorAll('span,div,a,button'))"
            ".find(x=>x.offsetParent!==null && (x.textContent||'').trim()==='导入简历');"
            "if(e) e.click(); return !!e; })())")
        await a._tab.sleep(3)

        # 点『上传新附件』
        r = await a.eval_json(
            "JSON.stringify((() => {"
            "const e=Array.from(document.querySelectorAll('a,button,div,span'))"
            ".filter(x=>x.offsetParent!==null && /上传新附件|上传附件|选择文件/.test((x.textContent||'').trim()))[0];"
            "if(!e) return {ok:false}; e.click(); return {ok:true, text:(e.textContent||'').trim()}; })())")
        print("点击上传按钮:", r)
        await a._tab.sleep(3)

        files = await a.eval_json(DUMP_FILES)
        print("file inputs:", files)

        if not files:
            print("!! 仍无 file input")
            # dump 所有 input 看看
            allinp = await a.eval_json(
                "JSON.stringify(Array.from(document.querySelectorAll('input')).map(e=>({type:e.type,vis:e.offsetParent!==null,cls:(e.className||'').toString().slice(0,30)})))")
            print("所有 input:", json.dumps(allinp, ensure_ascii=False)[:600])
            return

        fi = await a._tab.select("input[type=file]")
        if not fi:
            print("!! select 失败")
            return
        await fi.send_file(PDF)
        print("已上传，等待解析...")
        for i in range(12):
            await a._tab.sleep(8)
            st = await a.eval_json(
                "JSON.stringify((() => { const t=document.body.innerText||'';"
                "return {parse:/解析中|正在解析|导入中|上传中/.test(t),"
                "done:/解析完成|导入成功|上传成功/.test(t),"
                "head:t.slice(0,100)}; })())")
            print(f"  [{(i+1)*8}s]", (st or {}).get("parse"), (st or {}).get("done"), "|", ((st or {}).get("head") or "")[:50].replace("\n", " "))
            if (st or {}).get("done"):
                break
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())