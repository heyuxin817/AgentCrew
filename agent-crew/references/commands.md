# 本地命令手册

在 Skill 目录用 Python 3.10+。以下 PowerShell 函数仅简写命令，目录自行选择可信且不被同步的位置。项目状态不能放在源代码或公开包内。

~~~powershell
$state = Join-Path (Get-Location).Drive.Root 'AgentCrew-local-demo'
function Invoke-AgentCrewLocal { python -I .\scripts\agentcrew.py --home $state @args }
Invoke-AgentCrewLocal init --mode eco
Invoke-AgentCrewLocal add first "统计清单 [ask]" --json-object --peer mock-peer
Invoke-AgentCrewLocal add second "准备摘要" --after first
Invoke-AgentCrewLocal run
Invoke-AgentCrewLocal show first
~~~

默认 mock 只产生固定测试数据，不会完成真实业务。命令以 JSON 行输出。以下占位符替换为实际值，ID 限小写英文开头，后续可用数字和短横线。

| 命令 | 行为 |
|---|---|
| init --mode eco --budget 0 | 新建独立账本，已存在则拒绝覆盖。eco / standard / deep 的并行上限分别为 1 / 2 / 4，每任务返工上限 1 / 2 / 3，账本真实启动预算最高 3 / 6 / 10，默认全部为零 |
| add ID "目标" --pool mock mock-peer | 在指定候选中按未结束任务数选负载最小者；不会自动验证登录。可改成 --agent 指定。--peer 是独立审查人。--after 依赖必须已经登记且通过后才会运行 |
| run --timeout 90 | 只处理模拟队列。每个工具一个执行槽。可用 --only ID 限制。失败状态写到账本，进程返回零也要检查任务状态 |
| status / show ID / watch | 快照、单项详细记录、从头回放并跟踪事件。Ctrl+C 退出观察。stdout_bytes 只表示收到了数据 |
| answer ID 序号 "by ID" | 对应 show 最后一条 waiting 事件的 seq。答复后重新 run。最多保留最近三条答复重新构造上下文 |
| send 来源ID 目标ID "消息" | 主管向排队或等答的任务附加上下文。最近三条下一轮传入，不会自动答复或启动模型 |
| review ID | 对 review 状态发起独立复核，指定了 peer 才能使用。下一次 run 执行，真实复核另占一次启动。复核通过仍需主管验收 |
| approve ID 哈希 "检查依据" | 仅对 review 使用。先读状态目录下 artifact 对应文件，核对业务结果，用 show 的 hash 批准。文件有变拒收 |
| reject ID "修复说明" | 审查不通过、失败、超时或人工确认中断后重排。修复说明中给出最小必要差异；不自动重放旧输出 |
| cancel ID | 撤销排队项或请求结束直接子进程，核实最终状态。工具另起的进程可能仍需人工确认 |
| recover ID --checked | 仅在已核实原执行进程退出及副作用后，将卡住的运行标为中断，不自动重试 |

## 真实接入限制

提供实验性 codex、codebuddy 和 dsh 文本适配器。本人在可信本机核对 discover 显示的绝对路径与厂商登录状态后，在单独新账本 init 时显式给出正预算。使用 add ID "目标" --agent codex 、codebuddy 或 dsh。每次授权后运行：

~~~text
python -I scripts/agentcrew.py --home STATE run --only ID --live TOOL --exe ABSOLUTE_CLI_PATH
~~~

不同终端可并发不同工具，仍受共享账本限制。不会扫描其他聊天窗口。按次启动并用摘要续接，没有原生会话注入。Codex 请求只读、临时会话；CodeBuddy 请求关闭内置工具。两者都可能使用现有账户、配置和网络，程序不提供系统级隔离。在输入文件和 SQLite 中明文保存任务及消息，不传密码、令牌或隐私资料；不要把第三方账本作为可信项目打开。

结果协议为单个 JSON 对象，kind 取 question 或 result，text 为非空字符串；审查取 pass 或 reject。交付物固定为本地 runs/任务/轮次/result.txt，可选 --contains 和 --json-object。默认只验证非空、格式约束和哈希，语义由主管核验。结果最多 64 KiB，同行审查输入产物最多 12000 字节。只接收文本，不执行 AI 输出命令。超限、空输出或解析失败均保留失败状态。

预算按调度器预留的真实进程启动计数。启动失败也计数，模拟不计。无法测量 CLI 内部调用或宿主会员余量。不要用新账本绕过已约定上限。此版本不能强制阻止厂商自动扣费，需要保证零额外消费时保持离线。


### Windows 上的 CodeBuddy
CodeBuddy 使用 hy4flash-free，模型名无法保证免费。若本机原生入口返回空内容，可将 AGENTCREW_CODEBUDDY 指向可信的 @tencent-ai/codebuddy-code 包中 bin/codebuddy 的绝对路径，AGENTCREW_NODE 指向可信 node.exe 的绝对路径。核对两者后再运行 discover。--exe 仍需指定前者。仅复用 CLI 自身的登录状态。未连接 WorkBuddy 桌面聊天。只解析最终结果，空响应、末尾缺失结果或失败回执均不能作为完成证据。


## 自动主管与离线验收

在 Skill 目录执行下面的例子。STATE 换成新的私有目录。

~~~powershell
python -I scripts/agentcrew.py --home STATE init
python -I scripts/agentcrew.py --home STATE add sample "[ask]" --json-object
python -I scripts/agentcrew.py --home STATE auto sample --policy references/example.json --limit 3
python -I scripts/monitor.py --home STATE --preview STATE/summary.html
~~~

示例用模拟执行者完成提问、自动答复、错误交付、打回和验收。主管在派发前根据任务编写独立规则文件，不读取执行者提供的策略。answers 使用完整问题匹配，也可约定执行者仅发送固定问题编号。checks 按 JSON 路径检查。equals 校验值和类型，max_chars 限制非空文本长度，contains 要求全部指定词出现。每个字段只选一种规则。

~~~json
{"answers":{"AUDIENCE":"面向新用户，语言简短"},"checks":{"waiting.title":{"equals":"待答复"},"waiting.hint":{"max_chars":24,"contains":["主管","答复"]}}}
~~~

检查只覆盖所列字段，不判断其他内容。开放式、主观或高风险任务保留人工验收。遇到未知问题、重复问题、异常退出或预算不足时查看 show 的事件，paused 是主管事件，原任务状态保留。处理后可再次 auto，不会重置账本。自动主管只处理一个任务，不支持自动同行复核。

明确授权的 CodeBuddy 批次需要 auto 额外参数 --live codebuddy --exe ABSOLUTE_CLI_PATH。--limit 是本次运行最多启动次数，账本总预算仍生效。每轮要求 CLI 费用回执为零，异常时停下。回执在调用后才返回，不能防止首笔扣费。若需逐次检查外部余额或禁止额外付费又没有可靠保障，请用离线模式。

## 探测与看板

discover 只读检查 PATH、Windows 开始菜单、桌面快捷方式和部分安装目录。仅桌面表示没有找到可派工的命令行。首次探测可能需几秒，常驻看板缓存桌面探测约两分钟。登录和商业授权需单独确认。

DSH 默认使用官方 headless 通道，启动前核对 deepseek-official，未确认则停止。使用者需有自己的官方配置和费用授权。若需 WorkBuddy，在 agent-crew 文件夹的上级目录创建 .agentcrew-dsh 并写入 workbuddy，仅对该位置有效。两条通道不自动互相回退，均不承诺免费。

运行 python -I scripts/monitor.py --home STATE --watch-file STATE/live.html 后，手动用浏览器打开该文件。Ctrl+C 停止写入。仅供本机查看，页面包含明文任务、事件、成果和路径，请勿公开。一次性快照用 --preview 并选择新文件名。省略文件参数可使用随机本地端口。
