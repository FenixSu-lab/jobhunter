"""确认测试内容是否保存，然后写入正式内容并再次验证"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

ADV = """· 企业级 AI Agent 落地案例获飞书 AI 先锋训练营一等奖：基于低代码平台 + 开放平台，把员工自然语言提问解析为 SQL 与接口调用，跨 ERP / PLM / MES / CRM 及多个业务小系统取数，定时自动出报表
· Python 后端编写 10 年，独立完成前后端架构、接口开发、权限体系与数据建模；SQL 熟练，做过数十 TB 级数仓建模与大规模数据处理
· 5 年制造业（线缆 / 日化）数字化交付，精通 ERP / MES / PLM / SRM 业务建模，能与客户业务方和 IT 方双向对齐
· 完整落地企业级 RAG 知识库：自建评估集 + 人工标注，以 Top3 召回率为验收口径，三段迭代收敛至 85%，全公司 400+ 人注册在用
· 全链路私有化部署：Docker + K8s + Linux 内网隔离环境，未使用任何外部托管服务；ERP/MES/PLM/CRM 五系统打通
· 自动化采集实战：Selenium / Appium / Airtest 搭建移动端执行集群 + Web 双通道，日均数万条、连续 5 年无中断
· 海外某国家级数据中心驻场交付 2 年+（60+ 台服务器规模），独立完成需求调研 → 架构设计 → 部署调优 → 交付验收
· 带教 2-3 人团队，做过客户培训与方案宣讲，能扛现场交付节奏"""

CHECK = r"""
JSON.stringify((() => {
  const t = document.body.innerText || '';
  const i = t.indexOf('个人优势');
  return {hasTest: t.indexOf('测试内容 Python 后端') >= 0,
          hasReal: t.indexOf('飞书 AI 先锋训练营一等奖') >= 0,
          seg: i>=0 ? t.slice(i, i+400) : ''};
})())
"""

CLICK = r"""
JSON.stringify((() => {
  const t = arguments[0];
  const els = Array.from(document.querySelectorAll('a,button,div,span'))
    .filter(e => (e.textContent||'').trim() === t);
  els.sort((a,b)=>(b.querySelectorAll('*').length)-(a.querySelectorAll('*').length));
  if(!els.length) return {ok:false};
  els[els.length-1].click(); return {ok:true};
})())
"""

FILL = r"""
JSON.stringify((() => {
  const val = arguments[0];
  const ta = Array.from(document.querySelectorAll('textarea')).filter(e=>e.offsetParent!==null)[0];
  if(!ta) return {ok:false, err:'no textarea'};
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
  const b=document.querySelector('button.zp-evalution-edit-btn__sure')
        || Array.from(document.querySelectorAll('button')).find(x=>/保存/.test((x.textContent||'')));
  if(!b) return {ok:false};
  b.click(); return {ok:true, text:(b.textContent||'').trim()};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        c = await a.eval_json(CHECK)
        print("测试内容已保存:", c.get("hasTest"))
        print("正式内容已在:", c.get("hasReal"))
        print("区块:", (c.get("seg") or "")[:200].replace("\n", " | "))

        if not c.get("hasReal"):
            await a.eval_json(CLICK.replace("arguments[0]", json.dumps("个人优势", ensure_ascii=False)))
            await a._tab.sleep(2)
            # 有内容时是「编辑」，无内容时是「添加个人优势」
            r = await a.eval_json(CLICK.replace("arguments[0]", json.dumps("编辑", ensure_ascii=False)))
            if not (r or {}).get("ok"):
                r = await a.eval_json(CLICK.replace("arguments[0]", json.dumps("添加个人优势", ensure_ascii=False)))
            print("打开编辑:", r)
            await a._tab.sleep(2)
            print("填入:", await a.eval_json(FILL.replace("arguments[0]", json.dumps(ADV, ensure_ascii=False))))
            await a._tab.sleep(1)
            print("保存:", await a.eval_json(SAVE))
            await a._tab.sleep(4)

            # 重新加载验证
            await a._tab.get("https://i.zhaopin.com/resume/")
            await a._tab.sleep(9)
            c2 = await a.eval_json(CHECK)
            print("\n[重载后] 正式内容存在:", c2.get("hasReal"))
            print("区块:", (c2.get("seg") or "")[:250].replace("\n", " | "))
            with io.open("output/zhilian_adv_final.txt", "w", encoding="utf-8") as f:
                f.write(json.dumps(c2, ensure_ascii=False, indent=1))
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())