# 实时面试助手

> 仅用于本人可合法录音、且已明确告知面试官并获得同意的面试或模拟练习。
> 桌面浮窗是可见的普通置顶窗口，不包含规避录屏、隐形窗口或自动代答功能。

## 组成

- 现有 Web：创建面试会话、选择简历/投递记录、查看与删除记录。
- Electron：全局置顶浮窗、双轨音频采集、命令输入、问题与答案卡片。
- 本地 FastAPI：本地会话 SQLite、加密录音、转写转发、DeepSeek 问题识别与回答。
- `services/interview_asr`：Tailscale 私网中的 CPU FunASR 服务，不保存音频。

## 数据流

```text
系统回环音频（面试官） ─┐
                         ├─ 16kHz PCM → 本地 FastAPI → Tailscale → FunASR
麦克风（本人） ─────────┘

面试官最终文本 → 本地脱敏 → DeepSeek → 问题/30秒答案/证据/风险
音频录像 → AES-256-GCM + Windows DPAPI → 本机加密保存 7 天
```

## 启动 Web

```powershell
cd D:\chrome_moni
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start_web.ps1
```

打开 `http://127.0.0.1:8765`，进入“系统设置”，填写
`INTERVIEW_ASR_URL`、`INTERVIEW_ASR_TOKEN` 和 DeepSeek API Key。

## 部署 CPU 转写服务器

服务器需要 Linux x86_64、Docker Compose、Tailscale 和至少 8 个现代 CPU
核心（推荐 16 核心，支持 AVX2）。

```bash
cd services/interview_asr
cp .env.example .env
# 编辑 .env，将 INTERVIEW_ASR_TOKEN 改为至少 32 字节的随机值
docker compose up -d --build
curl http://127.0.0.1:8766/readyz
```

从本机通过 Tailscale 验证：

```powershell
curl.exe http://<TAILSCALE-IP>:8766/healthz
```

不要把 8766 端口暴露到公网。Web 设置中的地址填写：

```text
ws://<TAILSCALE-IP>:8766/v1/asr/stream
```

`INTERVIEW_ASR_ENGINE=mock` 只用于协议测试，不能用于真实转写。

## 安装桌面端

安装包：

```text
desktop\dist\JobHunter Interview Setup 0.1.0.exe
```

安装后会在 Windows 注册 `jobhunter://` 协议。也可以开发运行：

```powershell
cd D:\chrome_moni\desktop
npm install
npm start
```

## 使用

1. Web 进入“面试助手”，选择简历版本、投递岗位和相关 JD。
2. 真实面试必须勾选“已告知并获得同意”。
3. 点击“进入CLI模式”，桌面端打开顶部浮窗。
4. 点击“开始录音”，授权麦克风和屏幕/系统音频。
5. 问题识别后显示口述稿、简历证据和风险点。
6. `Ctrl+Shift+Space` 聚焦命令输入；`Ctrl+Shift+P` 暂停/恢复；
   `Ctrl+Shift+T` 展开/收起。

## 验收

- 系统回环和麦克风显示为不同音量/字幕频道。
- 面试官问题有转写时间，答案包含证据与缺口，不编造简历。
- 暂停后服务器不再收到音频。
- 服务器磁盘没有录音文件。
- 本地 `.enc` 录音无法被直接播放，删除会话后文件同步删除。
- 30–60 分钟面试可稳定运行，断线后重连不重复保存同一段答案。

## 已知边界

- 第一版只支持 Windows 桌面、单用户单场、在线会议。
- 系统回环捕获当前默认扬声器的全部声音；面试时应关闭其他媒体音频。
- CPU 实际延迟需要目标服务器基准测试，必要时改用
  `sherpa-onnx` 小模型。
- App 与安装包尚未做商业代码签名，Windows 可能显示未知发布者提示。
