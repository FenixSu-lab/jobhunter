# 实时面试助手（腾讯云 ASR 2.0 版）

> 仅用于本人可合法录音、且已明确告知面试官并获得同意的面试或模拟练习。
> 桌面浮窗是可见的普通置顶窗口，不包含规避录屏、隐形窗口或自动代答功能。

## 组成

- 现有 Web：创建面试会话、选择简历/投递记录、查看与删除记录。
- Electron：全局置顶浮窗、双轨音频采集、命令输入、问题与答案卡片。
- 本地 FastAPI：本地会话 SQLite、加密录音、腾讯云 ASR 转发、DeepSeek 问题识别与回答。
- **腾讯云实时 ASR 2.0**：面试官（系统回环）和候选人（麦克风）两条独立 WebSocket，云端转写。
- **不部署本地 ASR**：生产链路不调用 `services/interview_asr`。

## 数据流

```text
系统回环音频（面试官） ─┐
                         ├─ 16k PCM → 本地 FastAPI → 腾讯云 ASR #1（interviewer）
麦克风（本人） ─────────┘                       → 腾讯云 ASR #2（candidate）

面试官最终文本 → 本地脱敏 → DeepSeek → 问题/30秒答案/证据/风险
音频录像 → AES-256-GCM + Windows DPAPI → 本机加密保存 7 天
```

两条 ASR 连接必须分开：问题检测只读 `interviewer` 通道，候选人通道只用于回答覆盖度和自适应提示。

## 配置

打开 `http://127.0.0.1:8765`，进入“系统设置”，填写：

```text
TENCENT_ASR_APP_ID=125xxxxxxxxx
TENCENT_ASR_SECRET_ID=...
TENCENT_ASR_SECRET_KEY=...
TENCENT_ASR_ENGINE=Hy-ASR-3.0-preview
TENCENT_ASR_HOTWORD_ID=（可选）
TENCENT_ASR_HOTWORD_LIST=（可选，如 RAG|10,Agent|10）
```

也可以直接写入本机 `.env`。`.env` 已被 gitignore，不会进入仓库。

配置完成后先跑一次鉴权检查（不发送音频）：

```powershell
python tools\check_tencent_asr.py
```

返回 `✅ 腾讯云 ASR 鉴权成功` 再进入录音测试。

- `Hy-ASR-3.0-preview`：大模型 2.0，单次约 5 分钟；客户端会在 4.5 分钟无缝重连，推荐默认。
- `16k_zh_en`：大模型 1.0 中英引擎，长连接稳定，作为连续会议备选。
- 腾讯云 ASR 2.0 约 1 元/小时/路；双通道一场 1 小时约 2 元。
- 腾讯 2.0 的 `slice_type=2` 可能只在结束包返回；客户端会在 partial 稳定约 0.9 秒、且本地音频静音 0.6 秒后合成 `transcript.final`，保证问题检测实时触发。
- 旧版 `INTERVIEW_ASR_URL` / `INTERVIEW_ASR_TOKEN` 已废弃，生产链路不再读取。

## 启动 Web

```powershell
cd D:\chrome_moni
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start_web.ps1
```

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

## 音频通道要求

- **必须使用耳机**（有线 USB 耳机最稳），避免外放导致麦克风收到面试官声音。
- 腾讯会议 → 设置 → 音频 → 扬声器，选择你要用的耳机；Windows 默认播放设备也设为同一设备。
- 腾讯会议输出到哪个设备，就抓哪个设备的 WASAPI loopback；不要用 Stereo Mix。
- 蓝牙耳机可能切到 HFP 通话模式，改变采样率和设备路由，面试不建议使用。
- 浮窗显示“面试官/我”两路音量与通道状态；任何一路异常应立即检查设备。

## 验收

- 只有面试官说话时，`interviewer` 通道出字，`candidate` 通道无字。
- 只有本人说话时，`candidate` 通道出字，`interviewer` 通道无字。
- 外放时 AEC 后 `candidate` 通道不出现面试官重复文本。
- 暂停后服务器不再收到音频。
- 服务器磁盘没有录音文件。
- 本地 `.enc` 录音无法被直接播放，删除会话后文件同步删除。
- 30–60 分钟面试可稳定运行，4.5 分钟重连不丢关键句。

## 已知边界

- 第一版只支持 Windows 桌面、单用户单场、在线会议。
- 系统回环捕获当前默认扬声器的全部声音；面试时应关闭其他媒体音频。
- 腾讯云 ASR 需要网络；断网会暂停转写，恢复后自动重连，不做本地 ASR 兜底。
- App 与安装包尚未做商业代码签名，Windows 可能显示未知发布者提示。
