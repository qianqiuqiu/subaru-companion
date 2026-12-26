# Subaru · 桌面语音伴侣

> **早期个人项目 · 2026 年 3 月至 5 月**
> 原工程于 **2026-03-21** 开始，最后一次代码变动是 **2026-05-19**（北京时间）。这里保留的是当时的桌面原型。**2026-12-26** 整理为公开副本，主要调整了素材和本地配置。

当时做这个项目，是想让喜欢的角色陪我待在桌面上。能接上一句刚才聊过的话，偶尔看懂我选中的一块屏幕，在我专心做事时少打扰，就很好。

开发过程中，最影响体验的一个问题是语音延迟。一句话本来只需要说三秒，等它生成却可能要七八秒。后来我把这部分工作单独整理成了 [Qwen-3-TTS-accel](https://github.com/qianqiuqiu/Qwen-3-TTS-accel)。

## 当时做到了哪里

| 时间 | 原工程记录 |
| --- | --- |
| 2026-03-21 至 03-26 | 搭建桌面端、Python 对话进程和语音链路。Windows 本地副本停在 3 月 26 日。 |
| 2026-04-13 | 更新记忆模块、事实图谱、视觉记忆和主动交互。 |
| 2026-05-19 | 最后一次提交，涉及向量存储、桌面形象的交互与窗口尺寸，以及相关测试。公开版以这次提交为基础。 |

公开时换用了简洁的对话气泡图标，移除了原画、音色配置、个人运行数据和安装包，也没有导入原仓库的提交历史。角色文字设定保留在 [配置文件](agent_runtime/character/awa_subaru.json) 中，可以自行替换。这是受《Girls Band Cry》启发的个人同人项目。

## 从一次对话读代码

```mermaid
flowchart LR
    A[桌面窗口] -->|文字 · 语音 · 选区截图| B[Electron 主进程]
    B <-->|标准输入输出| C[Python 对话进程]
    C <--> D[近期对话与长期记忆]
    C <--> E[对话模型]
    C --> F[语音合成]
    F -->|音频分块| B
```

- [桌面端](src/main/agentProcessController.ts) 启动 Python 进程，传递输入、状态与音频事件。
- [对话流程](agent_runtime/graph/app.py) 组织本轮上下文，调用模型，再把回复送到语音模块。
- [记忆模块](agent_runtime/memory) 分开保存对话片段、事实和视觉观察。[主动交互模块](agent_runtime/proactive) 负责选择话题和判断开口时机。
- [本地语音服务](tts_server) 是可选实验，需自行准备模型、硬件环境和获授权的音色。仓库里没有模型权重或声音样本。

## 在本地试用

开发环境使用 Node.js 24、npm、uv 和 Python 3.12。下面以 Windows PowerShell 为例，先关闭需要单独配置的本地语音服务。

```powershell
npm ci
uv sync --locked --python 3.12 --group dev
$env:LOCAL_TTS_ENABLED = "false"
$env:VITE_LOCAL_TTS_ENABLED = "false"
npm start
```

启动后可右键点击桌面气泡进入设置。使用在线模型时需要自行配置对应服务，环境变量见 [.env.example](.env.example)。建议先用文字对话测试。

**数据说明**　设置和记忆会写入 Electron 用户数据目录下的 `runtime-data`。设置文件可能包含明文密钥，请勿分享。启用云端服务后，对话、语音或截图可能发往所选服务，请只提供可以发送的内容。公开版默认关闭本地记忆调试面板。

## 验证范围

```sh
npm run typecheck
npm run build
npm test
uv run --locked --python 3.12 --group dev pytest agent_runtime/tests tests/scripts -q
```

整理时验证了 TypeScript 类型检查、桌面端构建、167 项 Vitest 测试和 201 项 Python 测试。没有使用真实 API 密钥、麦克风输入或 GPU 语音模型进行端到端测试。早期版本所用的外部服务可能已经发生变化。
