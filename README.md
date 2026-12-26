# AgentCrew 0.5.1

本次更新整合新版看板动效和内嵌图标，支持跟随系统减少动态效果，包含 Windows 看板独立运行修复。

首次调用 `$agent-crew` 时自动启动并请求打开本地协作看板，也可运行 `python -I agent-crew/scripts/dashboard.py`。优先使用 `127.0.0.1:17890`（端口冲突自动顺延，防火墙拦截回环连接时自动回退无闪烁文件同步只读模式）。详见 [发布说明与验证边界](RELEASE.md)。

本地优先的多 Agent 协作底座（MIT 开源）。任意接入的 AI 都可担任主管，在当前对话理解需求与拆解分工；Python 标准库脚本负责 SQLite 队列、**0 Token 本地记忆沉淀**、**跨对话交接**、**换工具接力**、审查返工与多维预算保护。无需服务器，无第三方 Python 依赖。

## 两分钟体验

需要 Python 3.10 或更高版本。在项目根目录打开 PowerShell，选择尚不存在的目录存放演示数据：

~~~powershell
python -I agent-crew/scripts/agentcrew.py discover
python -I agent-crew/scripts/demo.py ./demo-state
python -I agent-crew/scripts/agentcrew.py --home ./demo-state show sample
python -I agent-crew/scripts/agentcrew.py --home ./demo-state memory list
~~~

演示为固定离线模拟样例：模拟执行者主动提问、故意交错、被审查打回返工、最终复核通过并自动沉淀成果与避坑记忆，预期 `state` 为 `accepted`、`live_launches` 为 `0`。

## 安装与使用

将 `agent-crew` 整个目录放入宿主支持的技能目录并重新加载，或在支持读取本地文件与运行脚本的宿主中直接指定 `agent-crew/SKILL.md`。完整开源工程含 `tests`，纯 Skill 分发包仅需 `agent-crew` 目录。

试用指令：「使用 `$agent-crew` 打开任务看板，检查本机可用工具并运行一次离线演示，不启动真实模型。」

[命令手册](agent-crew/references/commands.md) · [English](README.en.md)

## 0.5.0 核心升级

- **精简三视图本地看板（`额度看板` · `任务动态` · `团队记忆`）**：首屏直读实时额度与回血倒计时，无刷新增量同步，支持深浅色切换；HTTP 模式下可安全回复提问、批准/打回验收、记录规矩/交接、弹出独立 CDP 登录窗，严禁网页端直接拉起真实模型进程。
- **0 Token 本地记忆沉淀（`memory`）**：任务验收通过时自动沉淀成果摘要，经历打回返工的任务自动提炼 `pitfall` 避坑教训；支持手动置顶规范、关键词检索、归档清理、`--global` 跨项目记忆库与一键导出 `MEMORY.md`，派工时限量（`≤1200` 字）自动注入提示词。
- **跨对话交接与会话续接（`chat` + `--session`）**：内置 `#handoff` / `#general` 本地消息总线与 `@工具` 定向留言，换窗口或换主管 AI 不断档；`--session` 支持跨轮次、跨工具携带阶段摘要。
- **豆包与 Muse 通用后台 CDP 接入**：纯 Python 标准库基于 Chromium `--remote-debugging-pipe` 匿名管道 + 默认浏览器 `--headless=new` 后台静默收发，零 TCP 端口、零“允许调试”弹窗、不复制原软件凭据（首次在独立小窗登录一次，状态保存在 `~/.agentcrew/cdp/<target>` 跨项目通用，掉线自动撤销就绪标记）。
- **WorkBuddy 共用通道与换工具接力（`reassign`）**：自动识别 WorkBuddy 与 CodeBuddy 共用 CLI；当某工具额度耗尽、超时或报错时，一条 `reassign` 命令即可携带上下文无缝转派给其他工具继续执行。

## 工具支持与验证现状

- **已适配 CLI**：Antigravity（反重力，自动选模与额度守卫）、Codex（只读/工作区写入授权与额度守卫，用户确认已通）、CodeBuddy / WorkBuddy（共用 CLI 零费用回执校验，无总积分查询接口）、DSH（实验适配，默认官方 profile）。
- **实验适配 · CDP 后台**：豆包（`doubao`）、Muse（`muse`），使用默认浏览器无头管道与独立登录目录（无头独立登录后的端到端实测待复核）。
- **桌面/命令探测**：Claude、Gemini、OpenCode、Kimi。

## 安全与费用边界

脚本不能替你关闭服务商侧的超额付费回退。默认真实启动预算为 `0`。Codex（五小时 ≤10% 或周 ≤15% 暂停）与反重力（五小时 ≤10% 或周 <25% 暂停）每次启动前自动查额度，查询失败立即暂停；其余工具须独立确认套餐余额与关闭付费回退。账本与工作区严格分离，请勿向 Agent 发送密钥。

MIT · 详见 [LICENSE](LICENSE)
