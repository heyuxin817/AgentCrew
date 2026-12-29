# AgentCrew 0.6.2

一个开源、本地优先、可自由组合不同 Agent、模型、工具及 Skill，搭建个人或团队专属 AI 工作台的通用底座。

离线演练与本地队列、记忆、看板仅依赖 Python 3.10+ 标准库和 SQLite；真实模型调用需另行安装并登录对应客户端，或配置自己的 API 密钥并明确确认授权与计费边界。

## 0.6.2 快速上手

在「一起干活」新建项目，核对本地草案，点击「请主管分析」。确认任务、审查人和次数预算后再开工。审查通过后可预览差异、打回或写入。详见[项目工作台](agent-crew/references/project-team.md)。每次进入群聊都会显示最新消息。可在「我的 AI」卡片上断开或重新连接工具。

## 核心能力（v0.6.2）

- **本地四页统一看板（中 / 英双语）**：包含「我的 AI」「一起干活」「AI 群聊」「团队笔记」四页；支持深浅双主题与右上角 **⚙ 设置** 全局切换简体中文 / English（语言偏好持久保存于本地工作区）。
- **自定义 API 连接与加密托管**：在设置面板可添加、编辑、删除 DeepSeek、OpenAI 及兼容 OpenAI 协议的自定义 API，按需拉取模型目录；DeepSeek 支持按需查询官方 `/user/balance` 余额（不支持或查询失败时明确标为「未知」）。密钥仅在本机通过 Windows 当前用户 DPAPI 加密保存，列表绝不回显。
- **手动选择 API 成员入群对话**：经模型目录验证后，可手动开启「启用手动群聊」（默认关闭）并加入群聊成员；每条消息须单独选择并逐次确认目标地址、模型及可能产生的服务商费用后才会发出单条 Chat Completions 文本请求；`@所有人`、自由接话与项目自动派工均不会自动调用 API 成员。
- **多工具协同、交叉审查与记忆沉淀**：支持多模型并发隔离、项目中心草案拆解、主动提问答复、交叉审查与返工、差异预览确认后写入、本地长期记忆与共享 Skill 库索引。
- **额度保护与自定义保护线**：保留 Codex 5 小时 / 周额度保护、付费余额防误扣、双向交接护栏与反重力免费窗口保护；支持在看板中为反重力与 Codex 分别自定义保护线及一键立即刷新额度。
- **多通道接入**：支持 Codex、Antigravity、WorkBuddy/CodeBuddy CLI、DSH、豆包工作 CLI / 网页通道、Muse 旁聊、元空ChatExcel 桌面端识别与网页通道，以及已授权的个人 Dot 按需桥接。

## 安装与快速上手

需要 **Python 3.10 或更高版本**（主要验收平台为 Windows）。

1. **安装 Skill**：从 [Releases](https://github.com/heyuxin817/AgentCrew/releases) 下载 `AgentCrew-0.6.2-skill.zip`，解压得到 `agent-crew` 目录，放入你的 AI 工具本地 Skills 目录（如 `~/.agents/skills/`），重启或新开对话后说：「使用 AgentCrew 打开本地看板，先不调用模型」。
2. **直接命令行启动**：在项目根目录或解压后的目录运行：

~~~powershell
python -I agent-crew/scripts/dashboard.py
~~~

首次启动会尝试打开浏览器；如未自动打开，复制终端返回的本机私人地址访问（请勿公开分享）。默认数据保存在 `~/.agentcrew`，端口从 `17890` 开始自动选择；如无法监听回环端口，则回落为只读 `dashboard.html` 文件模式。

3. **组建团队与协作**：
   - 在 **AI 群聊 → 添加 AI** 中加入本机工具或已验证的 API 成员（添加成员本身不消耗模型额度）。
   - 在 **一起干活 → 项目中心** 输入目标生成本地分工草案（不扣额度），核对后交由主管按[项目协作说明](agent-crew/references/project-team.md)在授权预算内执行、互审并确认差异落盘。

[版本说明](RELEASE.md) · [命令手册](agent-crew/references/commands.md) · [看板设置与 API 说明](agent-crew/references/api-settings.md) · [English](README.en.md)

## 两分钟离线体验（零费用）

在项目根目录打开 PowerShell，使用一个尚不存在的临时目录运行固定离线模拟样例：

~~~powershell
python -I agent-crew/scripts/agentcrew.py discover
python -I agent-crew/scripts/demo.py ./demo-state
python -I agent-crew/scripts/agentcrew.py --home ./demo-state show sample
python -I agent-crew/scripts/agentcrew.py --home ./demo-state memory list
~~~

该演示完全离线，模拟执行者主动提问、故意交错、被审查打回返工、最终复核通过并自动沉淀成果与避坑记忆，预期 `state` 为 `accepted`、`live_launches` 为 `0`。

## 接入条件、费用与当前限制

- **项目自动派工范围**：项目候选支持 Codex、Antigravity 和部分 WorkBuddy CLI 模型；不同工具或同一工具的不同模型可互相审查。桌面客户端被识别不代表已登录或已授权派工。
- **实验与网页通道**：豆包、Muse、元空ChatExcel 的网页通道属于实验适配，依赖本机 Chrome/Edge 登录态，不提供统一平台余量百分比，且仅用于普通文字协作；DSH 默认走官方通道；个人 Dot 仅支持已授权的按需桥接。详见[命令手册](agent-crew/references/commands.md)。
- **费用与安全边界**：
  - 本地启动预算默认 `0`，群聊与项目分别授权；**本地启动次数上限不能替代服务商账单上限**。
  - 真实调用客户端或自定义 API 可能产生套餐消耗、积分扣除或按量计费，请在启用前核对各自服务商的计费、余额与付费回退设置。
  - 自定义 API 目前仅支持手动单条确认的群聊对话，**尚未接入项目中心自动派工**；密钥加密存储当前依赖 Windows DPAPI，非 Windows 环境不接受保存真实密钥。
  - 看板仅供本机使用，切勿在聊天、任务目标或项目约定中写入敏感密钥；模型调用会将当次内容发送至对应服务商。

MIT · [许可证](LICENSE)
