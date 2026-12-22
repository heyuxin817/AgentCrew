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
| init --mode eco --budget 0 | 新建独立账本，已存在则拒绝覆盖。eco / standard / deep 的并行上限分别为 1 / 2 / 4，每任务返工上限 1 / 2 / 3，真实启动预算独立设置，默认为零 |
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

## 0.4.0 账本与额度

命令示例沿用上面的 Invoke-AgentCrewLocal。在真实账本执行前先备份 crew.sqlite 并停止旧版调度。旧账本首次通过新版 CLI 打开会增加表，保留原总额和已用次数，按旧的 running 事件恢复日计数和任务计数。禁止新旧版同时操作同一账本。

- budget 查看本账本。budget --total 100 --daily 20 --per-task 4 设置累计、每日和单任务上限。budget --task first --cap 2 单独覆盖这项任务的默认值。budget --task first 查询。
- 每一层的 0 表示暂停，-1 只解除该层限制。默认累计 0，其他层不限。若只想按日限制，可显式设置 budget --total -1 --daily 20 --per-task 4。重配不清零。每日按本机日历日期计算，跨账本不共享。
- 一次真实启动预留一次，问答续跑、返工、复核分别计数。启动后失败不退还，模拟不扣。启动次数不等于费用或 Token。看板只读，命令行或宿主 Skill 负责修改。
- auto ID --policy references/example.json --limit 3 限本次启动次数，允许其他正整数，不影响其他保护。每次自动验收依赖 JSON 字段检查，未知问题会暂停。保留每任务独立返工与重复问题保护。真实自动任务必须有覆盖整个批次的授权和计费保障。需人工逐次查额度时使用 run。

## 探测与选模

~~~powershell
Invoke-AgentCrewLocal discover
Invoke-AgentCrewLocal models codex
Invoke-AgentCrewLocal models antigravity
Invoke-AgentCrewLocal config antigravity --model gemini-4-hydrogen-medium --easy-model gemini-4-hydrogen-low --hard-model gemini-4-neon-medium --timeout 1800 --idle-timeout 0
Invoke-AgentCrewLocal config antigravity
~~~

config TOOL --reset 清除此工具设置。run 和 auto 可临时传 --model ID 或 --difficulty auto/easy/normal/hard。单次指定优先，其次是该档配置、工具默认、内置预设。auto 通过目标长度、批量、多 SKU、跨文件等关键字做本地分档。反重力内置简单 Hydrogen Low、普通 Hydrogen Medium、复杂 Neon Medium。仅在 agy models 当前列出的 Gemini、Claude 范围派工；发现列表不表示已授权。找不到 agy 时可将环境变量 AGENTCREW_AGY 指向可信的 agy.exe 绝对路径。

Codex 读取本机模型缓存，也可手填模型 ID，未指定沿用 CLI 默认。CodeBuddy 的 --help 用于列举候选，但免费保护只允许原 hy4flash-free 通道且核对零费用回执，不代表预先保证免费。DSH 仍读官方 profile，不能覆盖模型。已配置私人 WorkBuddy 的用户保留原机器本地 .agentcrew-dsh 即可，不把私人配置装进公开包。没有接入独立 Gemini CLI 的派工。

## 超时与进度

默认 --timeout 600 --idle-timeout 0，单位秒，取值 0 到 86400。前者为总时长，后者按 stdout 新字节刷新，先到先停。--timeout 0 --idle-timeout 300 表示只在连续 300 秒没有输出时停止。两者不可同时关闭。仅最终返回结果的 CLI 应保留充足的总时长并关闭空闲超时。反重力内部计时跟随总时长。取消或超时后请核实外部 CLI 是否仍有后台作业，不能保证提供商立即停止计费。

## 真实执行与安全边界

真实任务使用 add ID "目标" --agent TOOL。run --only ID --live TOOL --exe ABSOLUTE_CLI_PATH 每次最多一次。仅 CodeBuddy 和 DSH 必须传 --confirm-included，表示操作者已单独确认剩余套餐额度和付费回退关闭。程序不会为你关闭服务商计费。无法确认就不要启动。检测到常见付费 API 环境变量会暂停。反重力额外在每次启动前检查相应模型组的周额度和五小时额度（最低 25% 和 10%），查询失败停止。其他 CLI 没有统一余额接口。不要将凭证放在任务中。

Codex 工作区示例，先确认工作目录可托管、已备份且与账本互不包含。以下命令仅用于已确认用量与授权的场景。

~~~powershell
Invoke-AgentCrewLocal add fix "修复导出并运行现有测试" --agent codex
Invoke-AgentCrewLocal run --only fix --live codex --exe $CodexExe --workspace $ProjectDir --permission workspace --authorize fix --timeout 1800 --confirm-included
Invoke-AgentCrewLocal show fix
~~~

- read-only 默认。无 workspace 时沿用隔离任务目录与严格结构化结果。指定 Codex 工作目录时允许读项目，不能改文件。
- workspace 使用 Codex workspace-write 与 untrusted 审批策略。authorized 仍限工作区，使用 on-request。两者只用于手动 run，都需显式目录及同名任务授权，不允许自动批量写入。敏感操作在非交互 CLI 中可能直接被拒绝，返回主管核实，不自动放行。AgentCrew 本身不是系统沙箱，只使用可信 CLI 和可信项目。
- Codex 指定工作目录后正常执行工具与文件操作。最后单独一行 AGENTCREW: {"kind":"result","text":"改动及测试摘要"}；提问用 question。也能接收普通最终文本。严格模式仍使用 JSON，复核只认 pass 或 reject。result.txt 的哈希不覆盖项目文件，主管须独立检查变更。
- monitor.py 和 dashboard.py 仍为本地只读看板，先用 dashboard.py --home PATH --no-open 检查返回地址；--stop 关闭。日志明文保存在本机，避免敏感任务。

Codex 与反重力逐次自动检查，不需 --confirm-included。Codex 五小时剩余 ≤10% 或周剩余 ≤15% 暂停。反重力五小时 ≤10% 或周剩余 <25% 暂停。查询失败停止，恢复后重新派工。检查不能限制单次消耗或关闭平台超额计费。

