# JobHunter V1 实现说明

## 核心链路

```text
简历版本 + 平台账号 + 策略快照
  -> 任务队列
  -> 平台搜索 / 定向定位
  -> JD 校验
  -> 确定性硬规则
  -> DeepSeek 语义评审
  -> 自动投递 / 人工审核 / 跳过
  -> 投递记录与结果漏斗
```

## 启动

1. 复制 `.env.example` 为 `.env`，填写数据库密码和 `DEEPSEEK_API_KEY`。
2. 运行 `.\scripts\init_database.ps1` 初始化新表和增量字段。
3. 运行 `.\scripts\start_worker.ps1` 启动单进程任务 Worker。
4. 运行 `.\scripts\start_web.ps1` 启动 Web，访问 `http://127.0.0.1:8765`。

Worker 和 Web 必须同时运行。Web 只负责创建任务和读取结果，真实浏览器操作在
Worker 中串行执行。Worker 使用本地单实例锁；重复启动会被拒绝，崩溃退出后锁由
操作系统自动释放。

## 数据与兼容

- 新表统一使用 `jh_` 前缀，生产数据仍保存在 MySQL `personal_use`。
- 首次初始化会把当前选中的简历档案（默认 `example.yaml`）导入为第一份简历版本和默认策略。
- 现有 BOSS/智联 Chrome profile 会注册为两个平台账号并完成初始绑定。
- 旧 `jh_jobs`、`jh_applications`、`jh_runs` 不删除。`jh_applications`
  只做增量加列，旧记录在 Web 中显示为“历史未归属”。
- 所有任务使用创建时的策略快照；修改策略不会影响已排队或运行中的任务。

## 匹配规则

- 确定性规则先过滤岗位类型、能力边界、学历、语言、校招、薪资、JD 完整性、
  JD 技术栈和重复投递。
- 规则分与 DeepSeek 语义分按 `40% / 60%` 合成最终分。
- 自动投递同时要求最终分和语义分不低于 80、证据覆盖率不低于 70%、置信度为高，
  且没有阻断缺口或反证。
- 70–79 分或证据不足进入审核；低于 70 分或硬规则失败则跳过。
- DeepSeek 不可用时绝不自动投递，候选岗位进入人工审核。
- LLM 只收到本地脱敏后的简历文本和结构化事实。手机号、邮箱、URL、姓名/联系
  字段及雇主名称不会外发。

## DeepSeek

使用固定 DeepSeek Chat Completions 接口和 JSON 输出：

```text
DEEPSEEK_API_KEY=...
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

缓存键由岗位、JD、策略快照、简历版本、模型和提示词版本共同组成。密钥只由
后端读取，不通过 API 返回前端，也不写入任务或日志。

## 前端

前端源代码在 `frontend/src`，采用 React 18 + TypeScript。由于当前构建环境
不能访问 npm registry，仓库同时提供离线编译后的 `frontend/dist` 和本地 React
运行时，FastAPI 可直接托管。联网环境可以安装 `frontend/package.json` 中的依赖，
使用 Vite 构建。

## 测试

```powershell
python -B -m pytest -q
python -B tests\test_scoring.py
```

当前测试覆盖简历版本不可变、账号绑定、脱敏、匹配门槛、AI 不可用转审核、
任务自动投递、同账号去重和任务取消。

