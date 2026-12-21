# AgentCrew 0.3.0

首次调用 $agent-crew 时自动启动并请求打开本地看板。也可运行 python -I agent-crew/scripts/dashboard.py。优先使用 127.0.0.1:17890，端口冲突时自动改选，回环不可用时返回文件地址。以实际输出为准。详见 [首发说明](RELEASE.md)。

本地多 Agent 协作 Skill。主管在当前聊天里理解任务，Python 脚本管理队列、提问、交接、文件检查和预算。无需服务器。Windows 已完成离线测试，真实模型适配器为实验性功能。

## 两分钟体验

需要 Python 3.10 或更高版本，无第三方运行依赖。在解压后的项目根目录打开 PowerShell，选择尚不存在的目录存放演示数据。

~~~powershell
python -I agent-crew/scripts/agentcrew.py discover
python -I agent-crew/scripts/demo.py ./demo-state
python -I agent-crew/scripts/agentcrew.py --home ./demo-state show sample
~~~

演示为固定模拟样例。四条编号含一次重复，应得到三条唯一记录。脚本让模拟执行者提问、故意交错、返工、复核，并独立计算正确答案。预期最后为 accepted、live_launches 为 0。再次演示请换新目录。使用过程中可在另一终端将 show sample 换成 watch 回放和跟踪。

## 安装和使用

把 agent-crew 整个目录放入宿主支持的技能目录，重新加载技能；也可在支持读取本地文件和执行脚本的宿主里直接指定 agent-crew/SKILL.md。完整开源工程带 tests，纯 Skill 包只需其中的 agent-crew 目录。

试用指令「使用 $agent-crew，仅做本机入口探测和离线演示，报告模拟返工过程，不启动真实模型。」

[命令手册](agent-crew/references/commands.md) · [English](README.en.md)

## 边界与验证

- 默认真实预算为零。发现路径不等于已登录。实验性 Codex 与 CodeBuddy 只接收文本任务，按次启动，已在 Windows 实测 CodeBuddy CLI 2.187.0 的提问、交付和返工。Codex 适配器与其他平台未实测。新增 DSH 实验性单次适配器、Windows 桌面探测、按规则自动答复和返工，以及本地只读网页看板。自动流程已用离线数据验证。
- 运行 python -B tests/test_offline.py 做离线回归。用例覆盖真实子进程模拟、消息序号、重复提问、预算、并发争抢、错误交付、文件变更、超时、取消和重启恢复。CLI 格式验证使用合成数据。
- 本地数据是明文，只使用可信主机、可信工具路径及私有状态目录。外部 CLI 可联网。检查输入和授权范围后再派工，不向第三方共享账本。按实际输出验收，不能仅凭进程退出码判成功。

MIT · 详见 LICENSE


