# 架构说明：配置驱动的求职自动化

> 一句话：**决策写在配置里，代码只负责执行。**
> 换简历 / 换方向 / 换平台，改配置即可，核心代码零改动。

---

## 1. 为什么这样分层

早期版本的规则（排除词、权重、阈值、经历素材、城市码、日限额）散落在
`scoring.py`、`greeting.py`、各平台适配器里。结果是：

- 每次调整方向，都要改代码
- BOSS 改过的规则，智联不会自动继承
- 换一份简历，就得翻代码找硬编码的话术和文件路径

现在拆成三层配置 + 一层执行器：

```
config/
├── profile.yaml            # 核心决策（平台无关，唯一真相）
├── resumes/
│   ├── example.yaml        # 示例简历档案（复制到 local/ 后替换）
│   └── local/              # 私人简历档案（不提交）
└── platforms/
    ├── boss.yaml           # 平台特性（页面形态 / 选择器 / 城市码 / 限额）
    └── zhilian.yaml        # 同上 + 智联特有的左右分栏决策

jobhunter/
├── core/
│   ├── config.py           # 加载 + 合并 + 缓存（profile ← resume ← platform）
│   ├── scoring.py          # 只做执行：读配置 → 打分
│   ├── greeting.py         # 只做执行：读简历素材 → 生成招呼语
│   ├── jd.py               # JD 清洗 / 结构分析（纯算法，无业务规则）
│   └── db.py               # 入库 / 去重 / 视图
├── platforms/
│   ├── boss.py             # 平台动作差异（详情页 / 发消息 / 送达校验）
│   └── zhilian.py          # 平台动作差异（右侧面板 / 投递或开聊）
└── cli.py                  # 命令入口
```

**判断标准**：
- 「我要不要这个岗位」→ `profile.yaml`
- 「我拿什么去投」→ `resumes/*.yaml`
- 「这个平台怎么点」→ `platforms/*.yaml`
- 「怎么把上面三件事串起来」→ 代码

## 1.1 执行原则（不要让用户重复回答）

**规则已经写在配置里，执行时不再逐条询问用户。**

| 判定 | 动作 |
|---|---|
| HIGH 且过全部闸门（薪资/学历/语言/JD 质量） | **直接投**，不问 |
| MEDIUM | 默认不投，进入待确认清单 |
| SKIP | 不投，记录原因 |
| 规则没覆盖的新情况（新平台/新行业/边界岗位） | 才需要用户决策，并**回写配置** |

这条是用户明确要求的：同一个判断不要问第二遍；能写成规则的，就写进
`config/profile.yaml`，让 BOSS / 智联 / 后续平台自动继承。

---

## 2. 配置加载与优先级

```
config/profile.yaml  →  config/resumes/<resume_id>.yaml  →  config/platforms/<name>.yaml
        基础规则                    简历覆盖                        平台覆盖
```

- 后者覆盖前者（`DecisionConfig.get()` 按 平台 → 简历 → 核心 顺序查找）
- 加载结果按 `(platform, resume_id)` 缓存
- 环境变量：
  - `JOBHUNTER_RESUME=example` 切换简历档案
  - `JOBHUNTER_PROFILE=profile` 切换核心配置文件名
  - `JOBHUNTER_CONFIG_DIR` 指向另一套配置目录（多套方案并存）

CLI 里等价写法：

```powershell
python -m jobhunter.cli config                      # 看当前生效规则
python -m jobhunter.cli config --platform zhilian   # 连平台特有决策一起看
python -m jobhunter.cli apply boss --resume example ...
```

### 确认清单后精确执行

`--only` 把「看过并确认的标题」锁死，避免搜索顺序变化导致投到别的岗位：

```powershell
python -m jobhunter.cli apply zhilian --city 杭州 --limit 2 --yes `
  --only "AI agent应用开发|AI应用开发工程师"
```

抓 JD 之前还会做一轮**标题预筛**（非技术岗/算法/校招/专员级等），
既省抓取额度，也让 dry-run 的清单可复现。

### 目标已确认时：直达投递

如果某个岗位已经确认（例如批量筛选时漏掉），不要重新撒网，
用 `target` 按公司 + 岗位标题直达：

```powershell
python -m jobhunter.cli target zhilian `
  --company "浙江宇视科技有限公司" --title "软件开发工程师(RD19)" `
  --city 杭州 --dry-run          # 只定位核对
python -m jobhunter.cli target zhilian `
  --company "浙江宇视科技有限公司" --title "软件开发工程师(RD19)" `
  --city 杭州                    # 确认后实投

# 批量：每行『公司 | 岗位 | 招呼语(可选)』
python -m jobhunter.cli target zhilian --file output/targets.txt --city 杭州
```

定位时会逐个点开卡片、用右侧面板核对标题与公司，不匹配就换下一张，
找不到就报错，绝不投近似岗位。

### 智联投递的两步：平台动作 + 定制话术

智联点「先聊聊」只会发平台模板（并附送附件简历），**没有输入框**。
所以完整链路是：

```
定位 → 面板核对 → 投前打分 → 「先聊聊 / 立即投递」
      → 进 i.zhaopin.com/im → 按公司名找到会话
      → 输入定制招呼语 → 发送 → 校验会话正文出现消息片段
```

实现：`ZhilianAdapter._apply_on_open_panel()` + `send_im_message()`。
成功后投递记录会写「已补发定制招呼语」。

---

## 3. 核心决策文件：`config/profile.yaml`

| 区块 | 作用 | 换了会怎样 |
|---|---|---|
| `direction` | 一句话方向 | 影响 `summarize` 的标题展示 |
| `capability_exclusions` | 能力边界外（算法/训练/推理/微调/芯片/嵌入式） | 标题命中即 SKIP |
| `stack_exclusions` | 非本人技术栈（Java/前端/端上） | 标题命中即 SKIP |
| `non_technical_titles` | 非技术岗（销售/HR/财务/产品经理…） | 标题命中即 SKIP |
| `entry_level_markers` | 校招/实习/应届 | 标题或 JD 命中即 SKIP |
| `education_exclusions` | 学历门槛 | 命中即 SKIP |
| `languages.english_oral` | 会不会英语口语 | `false` 时排除要求口语的岗位；学会后改 `true` 自动放开 |
| `experience.ignore_years` | 是否按年限筛 | `true` = 不设年限门槛 |
| `ai_signals` | AI 本体信号（**准入**，必须命中） | 一个都不命中 → SKIP（如 ERP/OA 运维岗） |
| `delivery_signals` | 交付场景信号（弱，只加分） | 不参与准入，避免"实施"二字放进无关岗位 |
| `salary_floor_k` | 薪资下限（K/月） | 当前 15；低于下限直接 SKIP，`0` = 不过滤 |
| `jd_quality` | JD 可信度闸门（长度/校验） | 防止拿残缺 JD 做决策 |
| `scoring_dimensions` | 四层画像与权重 | 直接决定分数与 HIGH/MEDIUM |
| `thresholds` | 优先级阈值 | HIGH 是否必须命中 FDE 场景 |

**改方向 = 只改这份文件。** 例如以后想兼顾纯数据平台岗，
把 `positive_signals` 里加上「数据中台 / 数仓 / 数据治理」即可。

---

## 4. 简历档案：`config/resumes/<id>.yaml`

一份简历一个文件，绑定四类东西：

1. **文件**：在线简历文本、附件 PDF、源文件
2. **定位**：`expected_positions`、`search_keywords`、`skill_tags`
3. **素材**：`experience_bank`（键=能力标签，值=口语化真实经历，数字保留）
4. **话术**：`closing_lines`（按分档收尾）、`greeting_max_chars`

换简历的操作：

```powershell
copy config\resumes\example.yaml config\resumes\local\fde_en.yaml
# 编辑 fde_en.yaml：换 files / expected_positions / experience_bank
python -m jobhunter.cli apply boss --resume fde_en --dry-run
```

不需要改任何 Python 文件。`greeting.py` 里的素材库只作为**兜底默认值**，
配置存在时以配置为准。

---

## 5. 平台配置：`config/platforms/<name>.yaml`

平台之间**只应该有动作差异**，不应该各写一套筛选逻辑。

### 已接入配置项

| 键 | 是否被代码使用 | 说明 |
|---|---|---|
| `city_codes` | ✅ | 搜索 URL 的城市码（BOSS 数字码 / 智联短码） |
| `limits.daily_greet` | ✅ | 日投递上限 |
| `limits.default_interval` | ✅ | 投递间隔 |
| `profile_dir` | ✅ | 独立 Chrome profile 目录 |
| `search.url_template` | ✅ | 搜索 URL 模板 |
| `layout` | ✅（声明式） | 页面形态，决定适配器走「详情页」还是「右侧面板」 |
| `selectors` | 📄（文档） | 选择器清单，改版时对照代码修改 |
| `action` | 📄（文档） | 投递动作与成功判据说明 |
| `known_issues` | 📄（文档） | 已知坑，维护时先看这里 |

> 说明：选择器和投递动作目前仍以代码为准，配置里是**同步的说明性清单**。
> 这样做是为了避免 DOM 选择器被字符串拼接后难以调试；等第三个平台接入时
> 再抽成统一的选择器表。

### 智联特有决策（必须单独声明）

智联是**左右分栏**：左边卡片、右边详情面板，投递按钮作用在右侧面板上。

```yaml
layout: split-panel
layout_decision: |
  1. 点第 N 张卡片
  2. 读面板的标题 / 公司 / JD
  3. 用面板的 JD 打分
  4. 对同一面板执行投递
  左边卡片标题只用于定位，不参与决策。
```

对应的代码路径在 `platforms/zhilian.py::enrich_details / get_job_detail`，
并且因为「以面板为准」，岗位 ID 要用面板内容重算 —— 所以 CLI 在抓完详情后
会做**二次去重**（否则同一岗位可能被投两次）。

BOSS 则是 `layout: page`，每个岗位有独立 URL，投递前校验 URL 即可。

---

## 6. 新增一个平台（猎聘 / 脉脉 / 领英）

1. 新建 `config/platforms/<name>.yaml`：城市码、限额、页面形态、动作说明
2. 新建 `jobhunter/platforms/<name>.py`，实现 `PlatformAdapter`：
   - `launch / ensure_login`（用 cookie 判断登录，不看页面文本）
   - `search_jobs`（返回 `JobPosting`）
   - `enrich_details`（抓 JD；分栏布局要在这里读面板）
   - `greet`（投递/开聊 + **端到端校验**）
3. 在 `core/base.py` 的注册表里注册
4. `python -m jobhunter.cli platforms` 确认已加载
5. `python -m jobhunter.cli config --platform <name>` 确认配置生效

**不要**在新平台里重写排除词/权重/话术 —— 那是 `profile.yaml` 和
`resumes/*.yaml` 的职责。

---

## 7. 决策边界：哪些事代码不做

- 不做接口请求，一切操作走浏览器内点击/输入
- 不在没有 JD 的情况下打分（JD 质量闸门）
- 不在未校验岗位身份的情况下发送消息（BOSS 校验 URL，智联校验面板标题）
- 不把「接口没报错」当成投递成功（必须端到端看到消息/状态）

---

## 8. 相关文档

- [DECISIONS.md](DECISIONS.md)：决策与踩坑记录（含平台反爬实测结论）
- [README.md](../README.md)：快速开始与目录结构
- [V1_IMPLEMENTATION.md](V1_IMPLEMENTATION.md)：Web 工作台、版本化简历、任务队列和 AI 匹配实现
