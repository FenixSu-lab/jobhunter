"""替换个人优势（控制在 500 字内），带长度预检与保存后校验"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

LIMIT = 500

# 精简版：保留全部关键数字与卖点，控制在 500 字内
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

FILL = r"""
JSON.stringify((() => {
  const val = arguments[0];
  const ta = Array.from(document.querySelectorAll('textarea')).filter(e=>e.offsetParent!==null)[0];
  if(!ta) return {ok:false};
  ta.focus();
  const s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;
  s.call(ta,val);
  ta.dispatchEvent(new Event('input',{bubbles:true}));
  ta.dispatchEvent(new Event('change',{bubbles:true}));
  return {ok:true, len:ta.value.length};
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

AFTER = r"""
JSON.stringify((() => {
  const vis = e => e.offsetParent !== null;
  const tas = Array.from(document.querySelectorAll('textarea')).filter(vis).map(t=>t.value.slice(0,40));
  const msgs = Array.from(document.querySelectorAll('[class*="toast"],[class*="message"],[class*="tip"],[class*="success"],[class*="error"]'))
    .map(e=>(e.textContent||'').trim()).filter(t=>t && t.length<40).slice(0,6);
  const t = document.body.innerText || '';
  const i = t.indexOf('个人优势');
  return {textareas: tas, msgs, hasReal: t.indexOf('飞书AI先锋训练营一等奖')>=0 || t.indexOf('飞书 AI 先锋训练营一等奖')>=0,
          seg: i>=0 ? t.slice(i, i+160) : ''};
})())
"""


async def main():
    print(f"内容长度: {len(ADV)} 字（上限 {LIMIT}）")
    if len(ADV) > LIMIT:
        print("!! 超限，终止")
        return

    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        print("打开编辑:", await a.eval_json(OPEN_EDIT))
        await a._tab.sleep(2)
        print("填入:", await a.eval_json(FILL.replace("arguments[0]", json.dumps(ADV, ensure_ascii=False))))
        await a._tab.sleep(1)
        print("保存:", await a.eval_json(SAVE))
        await a._tab.sleep(3)
        r = await a.eval_json(AFTER)
        print("保存后提示:", r.get("msgs"))

        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        f = await a.eval_json(AFTER)
        print("\n[重载后] 正式内容存在:", f.get("hasReal"))
        print("区块:", (f.get("seg") or "").replace("\n", " | ")[:220])
        with io.open("output/zhilian_adv_ok.txt", "w", encoding="utf-8") as fp:
            json.dump(f, fp, ensure_ascii=False, indent=1)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())