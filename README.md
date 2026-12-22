# AgentCrew 0.4.0

首次调用 $agent-crew 时自动启动并请求打开本地看板。也可运行 python -I agent-crew/scripts/dashboard.py。优先使用 127.0.0.1:17890，端口冲突时自动改选，回环不可用时返回文件地址。以实际输出为准。详见 [版本说明](RELEASE.md)。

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

## 这版解决了什么

- Codex 手动派工可指定可信工作目录，通过同名任务授权后在项目内写文件。普通文本也可作为最终回执，工具过程不再要求只返回 JSON。原审查通道保持只读。
- 反重力根据本机清单选择模型，按目标长度和关键词区分难度。支持覆盖模型、总超时和空闲超时。用 AGENTCREW_AGY 指定可信 agy.exe。
- 真实启动次数与并发、返工分离。支持账本总额、每天、每任务、单独任务覆盖，保留历史和并发锁。默认真实预算仍为零。
- 不需要重装旧版。建议用独立状态目录测试。详细参数和权限矩阵见命令手册，控制台仍只读。仅在本地验证过，不代表任意工具、模型已通过真实派工。

## 安全与费用

脚本不能替你关闭提供商的付费回退。真实派工先确认账号保障、预算和数据范围，无法确认时停止。反重力还有模型组周额度和五小时额度检查。所有本地账本与项目分开保存。工作区授权不等于允许敏感操作。不要把密钥发给 Agent。

Codex 与反重力逐次自动检查，不需 --confirm-included。Codex 五小时剩余 ≤10% 或周剩余 ≤15% 暂停。反重力五小时 ≤10% 或周剩余 <25% 暂停。查询失败停止，恢复后重新派工。检查不能限制单次消耗或关闭平台超额计费。

