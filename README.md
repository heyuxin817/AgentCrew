# AgentCrew 0.6.0

在本地用一个看板管理多个 AI 助手。任务页负责分工、审查、返工和项目交接，聊天室用于日常交流。离线演练只依赖 Python 3.10+ 标准库和 SQLite。真实调用需另装对应客户端、登录并确认额度。

## 新版怎么用

1. 将压缩包中的 `agent-crew` 放进宿主的技能目录，重新加载后说「使用 AgentCrew 打开本地看板，先不调用模型」。直接运行也可以，执行 `python -I agent-crew/scripts/dashboard.py`。
2. 首次运行会尝试打开浏览器。打不开时复制命令返回的私人地址，不要公开分享。默认数据目录是用户主目录中的 `.agentcrew`，端口从 17890 开始选择。若无法监听回环端口，则提供只读文件模式。
3. 在「AI 聊天室 → 添加 AI」选择本机工具和型号。要创建协作项目，至少需要两个可独立派工的成员。在「任务动态 → 项目中心」填写目标，核对分工草案。创建草案不会启动模型。
4. 把项目编号告诉主管，让它按[项目协作说明](agent-crew/references/project-team.md)核对任务、权限和预算。通过审查并生成预览后，由主管在授权范围内确认差异并写入。工作区与主群分开保存。

[版本说明](RELEASE.md) · [命令手册](agent-crew/references/commands.md) · [English](README.en.md)

## 两分钟体验

需要 Python 3.10 或更高版本。在项目根目录打开 PowerShell，选择尚不存在的目录存放演示数据：

~~~powershell
python -I agent-crew/scripts/agentcrew.py discover
python -I agent-crew/scripts/demo.py ./demo-state
python -I agent-crew/scripts/agentcrew.py --home ./demo-state show sample
python -I agent-crew/scripts/agentcrew.py --home ./demo-state memory list
~~~

演示为固定离线模拟样例：模拟执行者主动提问、故意交错、被审查打回返工、最终复核通过并自动沉淀成果与避坑记忆，预期 `state` 为 `accepted`、`live_launches` 为 `0`。

## 使用边界

- 项目候选支持 Codex、反重力和部分 WorkBuddy CLI 模型。不同工具或同一工具的不同模型可以互审。桌面程序被识别不代表已经登录或可以派工。
- 豆包、Muse 是实验接入。DSH 默认走官方通道。个人 Dot 仅支持已授权的按需桥接。详细规则见[接入说明](agent-crew/references/commands.md)。
- 项目预算默认 0。真实调用可能使用套餐、积分或余额。群聊和项目分别授权，启动次数不能代表费用。请先核对服务商的付费回退和用量设置。
- 看板仅供本机使用。模型可能将任务内容发送到各自的服务商。不要在聊天、产物或项目约定中写入密钥。

MIT · [许可证](LICENSE)
