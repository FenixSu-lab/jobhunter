"""替换个人优势为正式内容（hover 显示编辑入口）"""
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

OPEN_EDIT = r"""
JSON.stringify((() => {
  // 1) 滚到个人优势
  const title = Array.from(document.querySelectorAll('*'))
    .find(e => e.children.length === 0 && (e.textContent||'').trim() === '个人优势');
  if (title) title.scrollIntoView({block:'center'});
  // 2) 触发 hover
  const blk = document.querySelector('.zp-evalution-title') || (title && title.parentElement);
  if (blk) {
    ['mouseenter','mouseover','mousemove'].forEach(t =>
      blk.dispatchEvent(new MouseEvent(t, {bubbles:true})));
  }
  // 3) 点编辑
  const ed = document.querySelector('.zp-evalution-edit-text')
          || document.querySelector('.zp-evalution-edit-icon');
  if (!ed) return {ok:false, err:'edit entry not found'};
  ed.click();
  return {ok:true, cls:(ed.className||'').toString().slice(0,50)};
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
        || Array.from(document.querySelectorAll('button')).find(x=>/保存/.test((x.textContent||'').trim()));
  if(!b) return {ok:false};
  b.click(); return {ok:true, text:(b.textContent||'').trim()};
})())
"""

CHECK = r"""
JSON.stringify((() => {
  const t = document.body.innerText || '';
  const i = t.indexOf('个人优势');
  return {hasReal: t.indexOf('飞书 AI 先锋训练营一等奖') >= 0,
          hasTest: t.indexOf('测试内容') >= 0,
          seg: i>=0 ? t.slice(i, i+180) : ''};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)

        r1 = await a.eval_json(OPEN_EDIT)
        print("1) 打开编辑:", r1)
        await a._tab.sleep(2)

        r2 = await a.eval_json(FILL.replace("arguments[0]", json.dumps(ADV, ensure_ascii=False)))
        print("2) 填入:", r2)
        if not (r2 or {}).get("ok"):
            print("   [失败] 未找到输入框，放弃")
            return

        await a._tab.sleep(1)
        r3 = await a.eval_json(SAVE)
        print("3) 保存:", r3)
        await a._tab.sleep(4)

        # 重新加载验证
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        c = await a.eval_json(CHECK)
        print("\n4) 重载校验 → 正式内容:", c.get("hasReal"), "| 测试内容残留:", c.get("hasTest"))
        print("   区块:", (c.get("seg") or "").replace("\n", " | ")[:220])

        with io.open("output/zhilian_adv_result.txt", "w", encoding="utf-8") as f:
            f.write(json.dumps(c, ensure_ascii=False, indent=1))
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())