# JobHunter · 多平台求职自动化

> **2026 V1 Web 工作台已实现。**
> 现在可以通过本地 Web 维护多版简历、配置策略、绑定多个平台账号、下发任务，
> 并按简历版本和平台查看投递效果。实现、启动与测试说明见
> [docs/V1_IMPLEMENTATION.md](docs/V1_IMPLEMENTATION.md)。
> 实时面试助手（腾讯云 ASR 双轨录音、置顶浮窗和模型问答）见
> [docs/INTERVIEW_ASSISTANT.md](docs/INTERVIEW_ASSISTANT.md)。

用 Python + nodriver 驱动**本机真实 Chrome**，在多个招聘平台上完成
搜索 → 岗位打分筛选 → 投递/打招呼。

> 关键突破：BOSS直聘 自 2025 年起用 `disable-devtool` 检测自动化浏览器。
> Selenium + undetected-chromedriver 会被断开会话并关窗；**nodriver 可正常绕过**。
> 详见 [docs/DECISIONS.md](docs/DECISIONS.md)。
>
> **接手项目先读**：[docs/BOSS_LOGIN_HANDOFF.md](docs/BOSS_LOGIN_HANDOFF.md)
> —— 登录态复用（不扫码）的完整方案、失败史、自检与故障排查。

> **安全**：`.env`、`_userdata/`、`_profile_*/`、`data/`、`output/`、`legacy/`
> 已被 `.gitignore` 排除。模型 Key 只放在 `.env`，不要写进代码、文档或提交记录。
> 如果 Key 曾经出现在公开位置，请立即到平台吊销并重新生成。

---

## 项目结构

```
D:\chrome_moni\
├── config\
│   ├── profile.yaml          核心决策（平台无关，唯一真相）
│   ├── resumes\
│   │   ├── example.yaml    示例简历档案（复制到 local/ 后替换成自己的）
│   │   └── local\          私人简历档案（已 gitignore，不提交）
│   └── platforms\
│       ├── boss.yaml         BOSS 平台特性
│       └── zhilian.yaml      智联平台特性（含左右分栏决策）
├── docs\
│   ├── ARCHITECTURE.md       架构说明（配置驱动，动代码前必读）
│   ├── BOSS_LOGIN_HANDOFF.md BOSS 登录态复用交接（反爬必读）
│   └── DECISIONS.md          决策与对话记录（项目台账，动工前必读）
├── jobhunter\
│   ├── core\
│   │   ├── base.py           PlatformAdapter 抽象 + 统一数据结构 + 注册表
│   │   ├── config.py         配置加载与合并（profile ← resume ← platform）
│   │   ├── scoring.py        岗位匹配打分引擎（只执行，不写规则）
│   │   ├── greeting.py       个性化招呼语（素材来自简历配置）
│   │   ├── jd.py             JD 清洗与结构分析
│   │   └── db.py             入库 / 去重 / 视图
│   ├── platforms\
│   │   ├── boss.py           BOSS直聘 适配器（已跑通）
│   │   └── zhilian.py        智联招聘 适配器（面板驱动）
│   └── cli.py                命令行入口
├── output\                   抓取/打分结果输出
├── resume_example.txt        示例简历文本（换成自己的）
├── resume_files\             私人附件简历（已 gitignore）
├── _userdata\                BOSS直聘 已登录会话（持久化 profile）
└── _profile_zhilian\         智联 已登录会话（独立 profile）
```

> **规则不写在代码里**：改筛选/权重/话术 → 改 `config/`；
> 换简历 → 复制 `config/resumes/example.yaml` 到 `config/resumes/local/<id>.yaml`，
> 再改 `files.text` 指向你的简历文本。详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 快速开始

```powershell
# 首次使用：复制 .env.example 为 .env，填写数据库与 DEEPSEEK_API_KEY
Copy-Item .env.example .env

# 查看已接入平台
python -m jobhunter.cli platforms

# 查看当前生效的筛选规则（含某平台特有配置）
python -m jobhunter.cli config
python -m jobhunter.cli config --platform zhilian

# 搜索职位（关键词可省略，默认用简历配置里的搜索词）
python -m jobhunter.cli search boss "AI应用开发" --city 杭州

# 搜索 + 打分排序（输出重点关注清单）
python -m jobhunter.cli rank boss "AI应用开发"

# 预览投递（不发送）
python -m jobhunter.cli apply zhilian --city 杭州 --limit 10 --dry-run

# 换一份简历跑
python -m jobhunter.cli apply boss --resume fde_en --city 杭州 --dry-run

# 目标已确认：直达投递（按公司 + 岗位标题，不撒网）
python -m jobhunter.cli target zhilian --company "山东华科信息技术有限公司" `
  --title "人工智能全栈工程师" --city 杭州

# 批量直达：每行『公司 | 岗位 | 招呼语(可选)』
python -m jobhunter.cli target zhilian --file output/targets.txt --city 杭州
```

首次运行会启动 Chrome（nodriver 初始化约需 30-90 秒，**请耐心等待**）。
若提示未登录，脚本会暂停等你扫码，按回车继续。

- 数据库连接和模型 Key 全部从 `.env` 读取；`.env` 不会进入 Git。
- 附件简历放到 `resume_files/`（该目录已忽略），不要提交真实 PDF。
- 换简历：复制 `config/resumes/example.yaml` 到 `config/resumes/local/<id>.yaml`，再改 `files.text` 指向你的简历文本。

---

## 简历如何进入系统

系统不按姓名或公司硬编码，简历是运行时输入：

- **Web V1**：`POST /api/resumes/{id}/upload` 支持 PDF / DOCX / TXT / Markdown，
  解析出的文本进入简历草稿；发布版本后，任务用该版本生成匹配和招呼语。
- **CLI**：在 `config/resumes/local/<id>.yaml` 建档案，`files.text` 指向该候选人的
  简历文本；`--resume <id>` 或 `JOBHUNTER_RESUME=<id>` 选择档案。
- 换人 = 换档案：搜索词、经历素材、附件、招呼语都跟着档案走，核心代码不变。

仓库里的 `example.yaml` / `resume_example.txt` 只是占位示例；真实简历、PDF 和
解析结果都不进入 Git。

---

## 核心设计

### 平台适配器
新增平台只需实现 `PlatformAdapter` 接口并注册，上层逻辑无需改动：

```python
class PlatformAdapter(abc.ABC):
    async def launch(self) -> None: ...
    async def ensure_login(self) -> ActionResult: ...
    async def search_jobs(self, keyword, city="", page=1) -> list[JobPosting]: ...
    async def greet(self, job, message) -> ActionResult: ...
```

### 打分引擎
按用户画像（FDE/AI应用交付）给岗位打分，输出 **HIGH/MEDIUM/LOW/SKIP** 四档：

- **核心岗位命中**：FDE、前线部署、AI应用交付、RAG、Agent 等
- **强信号加权**：驻场、私有化、内网、客户现场（FDE 岗最强匹配信号）
- **排除信号**：算法微调、CUDA、LoRA、硕士要求等 → 直接 SKIP

画像来源：`config/profile.yaml` 与当前选中的简历档案（默认 `config/resumes/example.yaml`）。
换成你自己的简历时，把档案放进 `config/resumes/local/` 并替换经历素材即可。

---

## 平台接入进度

| 平台 | 状态 | profile 目录 |
|---|---|---|
| BOSS直聘 | ✅ **端到端跑通**（搜索/JD/打分/投递/入库） | `_userdata` |
| 智联招聘 | 🟡 **页面状态 + API 投递已实现**（搜索/详情实测，最终投递待真实目标验证） | `_profile_zhilian` |
| 猎聘 | 🟡 **适配器已实现**（API 搜索/详情已实测，账号动作待登录验证） | `_profile_liepin` |
| 领英 LinkedIn | ⬜ 待接入 | `_profile_linkedin` |
| 脉脉 | ⬜ 待接入 | `_profile_maimai` |

## 常用命令

```powershell
# 列出平台
python -m jobhunter.cli platforms

# 搜索（快，只抓列表）
python -m jobhunter.cli search boss "AI应用开发" --city 杭州

# 搜索 + 抓JD + 打分排序
python -m jobhunter.cli rank boss "AI应用开发" --city 杭州 --detail

# 预览招呼语（不发送）
python -m jobhunter.cli apply boss "AI应用开发" --city 杭州 --limit 5 --dry-run

# 真实投递（后台运行必须加 --yes）
python -m jobhunter.cli apply boss "AI应用开发" --city 杭州 --limit 5 --yes

# 只投 HIGH 档，间隔 30 秒
python -m jobhunter.cli apply boss "AI应用开发" --city 杭州 --limit 20 --priority HIGH --interval 30 --yes
```

## 数据查询

```sql
-- 投了哪些（含实际发出的招呼语）
SELECT applied_at, score, priority, status, title, company, greeting
FROM jh_applications ORDER BY applied_at DESC;

-- 对方 JD 全文
SELECT title, company, salary, score, LEFT(jd_text, 1000) AS jd
FROM jh_jobs WHERE priority = 'HIGH' ORDER BY score DESC;

-- 今日投递量
SELECT COUNT(*) FROM jh_applications WHERE DATE(applied_at) = CURDATE();

-- 排除误发记录
SELECT * FROM jh_applications WHERE status = 'wrong_target';
```

## 安全与限额

| 项 | 值 | 说明 |
|---|---|---|
| 日沟通上限 | **90** | 官方约 100/天，留余量防封号 |
| 投递间隔 | 25s × 随机 0.7~1.5 | 避免机器节奏 |
| 发送校验 | **5 步校验链** | 只认"聊天记录中出现我方文本"为成功 |
| 自动去重 | ✅ | 基于 URL 稳定 ID，跨运行有效 |
| 失败处理 | 遇 `needs_human` 立即停 | 不硬刚验证码/风控 |

---

## 反爬备忘

| 平台 | 检测手段 | 应对 |
|---|---|---|
| BOSS直聘 | `disable-devtool` 检测受控浏览器/CDP 端口 | nodriver + 持久化 profile |
| 其他平台 | 待调研 | 待验证 |

**通用原则：**
1. 每个平台独立持久化 profile，首次人工登录
2. 不暴露 CDP 调试端口给网页检测层
3. 低频操作 + 随机间隔
4. 遇验证码/安全验证 → 暂停交人工，不硬刚
