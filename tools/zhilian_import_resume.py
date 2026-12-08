"""用智联「导入简历 / 一键更新在线简历」上传 PDF，自动填充在线简历"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

PDF = os.environ.get("JOBHUNTER_RESUME_PDF", "")

FIND_ENTRY = r"""
JSON.stringify((() => {
  const vis = e => e.offsetParent !== null;
  const hits = Array.from(document.querySelectorAll('a,button,div,span'))
    .filter(vis)
    .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,55),
                text:(e.textContent||'').trim().slice(0,18)}))
    .filter(x => /导入简历|一键更新|上传简历|导入/.test(x.text));
  const seen = new Set();
  return hits.filter(h => { if (seen.has(h.text)) return false; seen.add(h.text); return true; });
})())
"""

DUMP = r"""
JSON.stringify((() => {
  const vis = e => e.offsetParent !== null;
  const files = Array.from(document.querySelectorAll('input[type=file]'))
    .map((e,i) => ({i, vis: vis(e), accept: e.accept||'', cls:(e.className||'').toString().slice(0,40)}));
  const texts = Array.from(document.querySelectorAll('[class*="dialog"],[class*="modal"],[class*="upload"]'))
    .filter(vis).map(e => (e.textContent||'').trim().slice(0,120)).filter(Boolean).slice(0,5);
  return {fileInputs: files, dialogTexts: texts, bodyHead: (document.body.innerText||'').slice(0,150)};
})())
"""


async def main():
    if not os.path.exists(PDF):
        print("PDF 不存在:", PDF); return
    print("PDF:", os.path.basename(PDF), os.path.getsize(PDF), "bytes")

    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)

        hits = await a.eval_json(FIND_ENTRY)
        print("\n导入类入口:")
        for h in hits or []:
            print(f"  {h['tag']} .{h['cls'][:40]} -> {h['text']}")

        # 点击「导入简历」或「一键更新在线简历」
        clicked = None
        for label in ("导入简历", "一键更新在线简历", "上传简历"):
            r = await a.eval_json(
                "JSON.stringify((() => {"
                "const t=arguments[0];"
                "const e=Array.from(document.querySelectorAll('a,button,div,span'))"
                ".filter(x=>x.offsetParent!==null && (x.textContent||'').trim()===t)[0];"
                "if(!e) return {ok:false}; e.click(); return {ok:true, tag:e.tagName, cls:(e.className||'').toString().slice(0,50)};"
                "})())".replace("arguments[0]", json.dumps(label, ensure_ascii=False)))
            if (r or {}).get("ok"):
                clicked = label
                print(f"\n已点击: {label} -> {r}")
                break
        if not clicked:
            print("\n[!] 没找到导入入口，dump 当前状态：")
            print(json.dumps(await a.eval_json(DUMP), ensure_ascii=False)[:600])
            return

        await a._tab.sleep(4)
        d = await a.eval_json(DUMP)
        print("\n弹窗/上传区:")
        print("  fileInputs:", d.get("fileInputs"))
        print("  dialogTexts:", d.get("dialogTexts"))

        # 上传文件
        fi = None
        try:
            fi = await a._tab.select("input[type=file]")
        except Exception:
            fi = None
        if not fi:
            print("!! 没有找到 file input，需要进一步定位")
            return

        print("\n开始上传 PDF ...")
        await fi.send_file(PDF)
        print("已发送文件，等待解析（最多 90 秒）...")

        for i in range(9):
            await a._tab.sleep(10)
            st = await a.eval_json(
                "JSON.stringify((() => { const t=document.body.innerText||'';"
                "return {len:t.length, hasParse:/解析|正在上传|上传成功|导入成功|解析中/.test(t),"
                "head:t.slice(0,120)}; })())")
            print(f"  [{i*10+10}s] 状态:", (st or {}).get("hasParse"), "|", ((st or {}).get("head") or "")[:60].replace("\n", " "))
            if st and st.get("hasParse"):
                break
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())