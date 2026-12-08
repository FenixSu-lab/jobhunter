"""填写智联「个人优势」并保存，然后回读校验"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

ADVANTAGE = """· 企业级 AI Agent 落地案例获飞书 AI 先锋训练营一等奖：基于低代码平台 + 开放平台，把员工自然语言提问解析为 SQL 与接口调用，跨 ERP / PLM / MES / CRM 及多个业务小系统取数，定时自动出报表
· Python 后端编写 10 年，独立完成前后端架构、接口开发、权限体系与数据建模；SQL 熟练，做过数十 TB 级数仓建模与大规模数据处理
· 5 年制造业（线缆 / 日化）数字化交付，精通 ERP / MES / PLM / SRM 业务建模，能与客户业务方和 IT 方双向对齐
· 完整落地企业级 RAG 知识库：自建评估集 + 人工标注，以 Top3 召回率为验收口径，三段迭代收敛至 85%，全公司 400+ 人注册在用
· 全链路私有化部署：Docker + K8s + Linux 内网隔离环境，未使用任何外部托管服务；ERP/MES/PLM/CRM 五系统打通
· 自动化采集实战：Selenium / Appium / Airtest 搭建移动端执行集群 + Web 双通道，日均数万条、连续 5 年无中断；做过代理池 IP 轮换、滑块验证码破解等反爬对抗
· 海外某国家级数据中心驻场交付 2 年+（60+ 台服务器规模），独立完成需求调研 → 架构设计 → 部署调优 → 交付验收
· 带教 2-3 人团队，做过客户培训与方案宣讲，能扛现场交付节奏"""

CLICK = r"""
JSON.stringify((() => {
  const t = arguments[0];
  const els = Array.from(document.querySelectorAll('a,button,div,span'))
    .filter(e => (e.textContent||'').trim() === t);
  els.sort((a,b) => (b.querySelectorAll('*').length) - (a.querySelectorAll('*').length));
  const el = els.length ? els[els.length-1] : null;
  if (!el) return {ok:false};
  el.click();
  return {ok:true, tag:el.tagName, cls:(el.className||'').toString().slice(0,60)};
})())
"""

FILL = r"""
JSON.stringify((() => {
  const val = arguments[0];
  const ta = Array.from(document.querySelectorAll('textarea'))
    .filter(e => e.offsetParent !== null)
    .sort((a,b) => (b.placeholder||'').length - (a.placeholder||'').length)[0];
  if (!ta) return {ok:false, err:'no textarea'};
  ta.focus();
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
  setter.call(ta, val);
  ta.dispatchEvent(new Event('input', {bubbles:true}));
  ta.dispatchEvent(new Event('change', {bubbles:true}));
  return {ok:true, len: ta.value.length, ph: (ta.placeholder||'').slice(0,20)};
})())
"""

SAVE = r"""
JSON.stringify((() => {
  const b = document.querySelector('button.zp-evalution-edit-btn__sure')
        || Array.from(document.querySelectorAll('button')).find(x => /保存/.test((x.textContent||'')));
  if (!b) return {ok:false, err:'no save btn'};
  const txt = (b.textContent||'').trim();
  b.click();
  return {ok:true, text:txt};
})())
"""

READBACK = r"""
JSON.stringify((() => {
  const t = document.body.innerText || '';
  return {hasAdvantage: t.indexOf('飞书 AI 先锋训练营一等奖') >= 0,
          snippet: t.slice(Math.max(0, t.indexOf('个人优势')), Math.max(0, t.indexOf('个人优势')) + 200)};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(9)

        r1 = await a.eval_json(CLICK.replace("arguments[0]", json.dumps("个人优势", ensure_ascii=False)))
        print("1) 点导航 个人优势:", r1)
        await a._tab.sleep(2)

        # 若已存在内容则点「编辑」，否则点「添加个人优势」
        r2 = await a.eval_json(CLICK.replace("arguments[0]", json.dumps("添加个人优势", ensure_ascii=False)))
        if not (r2 or {}).get("ok"):
            r2 = await a.eval_json(CLICK.replace("arguments[0]", json.dumps("编辑", ensure_ascii=False)))
        print("2) 打开编辑:", r2)
        await a._tab.sleep(3)

        r3 = await a.eval_json(FILL.replace("arguments[0]", json.dumps(ADVANTAGE, ensure_ascii=False)))
        print("3) 填入:", r3)

        await a._tab.sleep(1)
        r4 = await a.eval_json(SAVE)
        print("4) 保存:", r4)
        await a._tab.sleep(4)

        r5 = await a.eval_json(READBACK)
        print("5) 回读校验: 页面出现内容 =", (r5 or {}).get("hasAdvantage"))

        with io.open("output/zhilian_adv_saved.txt", "w", encoding="utf-8") as f:
            f.write(json.dumps({"fill": r3, "save": r4, "readback": r5}, ensure_ascii=False, indent=1))
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())