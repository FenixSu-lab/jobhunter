"""用真实键盘输入替换个人优势（解决 JS setValue 未被 Vue 识别的问题）"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

ADV = """· 企业级AI Agent落地获飞书AI先锋训练营一等奖：低代码+开放平台，把自然语言提问解析为SQL/接口调用，跨ERP/PLM/MES/CRM取数并定时自动出报表
· Python后端10年，独立完成前后端架构、接口开发、权限体系与数据建模；SQL熟练，做过数十TB级数仓建模
· 5年制造业（线缆/日化）数字化交付，精通ERP/MES/PLM/SRM业务建模，能与业务方和IT方双向对齐
· 企业级RAG知识库：自建评估集+人工标注，Top3召回率迭代至85%，全公司400+人注册在用
· 全链路私有化部署：Docker+K8s+Linux内网隔离，未用外部托管；ERP/MES/PLM/CRM五系统打通
· 自动化采集：Selenium/Appium/Airtest移动端集群+Web双通道，日均数万条、连续5年无中断
· 海外某国家级数据中心驻场交付2年+（60+台服务器），独立完成调研→架构→部署调优→验收
· 带教2-3人团队，做过客户培训与方案宣讲，能扛现场交付节奏"""

OPEN_EDIT = r"""
JSON.stringify((() => {
  const title = Array.from(document.querySelectorAll('*'))
    .find(e => e.children.length === 0 && (e.textContent||'').trim() === '个人优势');
  if (title) title.scrollIntoView({block:'center'});
  const blk = document.querySelector('.zp-evalution-title') || (title && title.parentElement);
  if (blk) ['mouseenter','mouseover','mousemove'].forEach(t => blk.dispatchEvent(new MouseEvent(t,{bubbles:true})));
  const ed = document.querySelector('.zp-evalution-edit-text') || document.querySelector('.zp-evalution-edit-icon');
  if (!ed) return {ok:false};
  ed.click(); return {ok:true};
})())
"""

SAVE = r"""
JSON.stringify((() => {
  const d = document.querySelector('div.zp-evalution-edit-btn');
  if (d) { d.click(); return {ok:true, via:'div'}; }
  const b = document.querySelector('button.zp-evalution-edit-btn__sure');
  if (b) { b.click(); return {ok:true, via:'button'}; }
  return {ok:false};
})())
"""

CHECK = r"""
JSON.stringify((() => {
  const t = document.body.innerText || '';
  const i = t.indexOf('个人优势');
  const ta = Array.from(document.querySelectorAll('textarea')).filter(e=>e.offsetParent!==null);
  return {hasReal: t.indexOf('飞书AI先锋训练营一等奖')>=0,
          editorOpen: ta.length>0,
          editorVal: ta.length ? ta[0].value.slice(0,40) : '',
          seg: i>=0 ? t.slice(i, i+160) : ''};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        print("打开编辑:", await a.eval_json(OPEN_EDIT))
        await a._tab.sleep(2)

        # 真实键盘输入
        ta = await a._tab.select("textarea.ivu-input")
        if not ta:
            print("!! 没找到 textarea")
            return
        await ta.click()
        await a._tab.sleep(0.5)
        await ta.clear_input()
        await a._tab.sleep(0.5)
        await ta.send_keys(ADV)
        await a._tab.sleep(1)

        v = await a.eval_json("JSON.stringify((() => { const t=Array.from(document.querySelectorAll('textarea')).filter(e=>e.offsetParent!==null)[0]; return t? t.value.length : -1; })())")
        print("输入后长度:", v)

        print("保存:", await a.eval_json(SAVE))
        await a._tab.sleep(4)

        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        c = await a.eval_json(CHECK)
        print("\n[重载后] 正式内容存在:", c.get("hasReal"))
        print("区块:", (c.get("seg") or "").replace("\n", " | ")[:200])
        with io.open("output/zhilian_adv_real.txt", "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=1)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())