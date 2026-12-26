# AgentCrew 0.5.1

Dashboard update with smoother transitions, reduced-motion support and embedded icons.

Local-first multi-agent coordination skill powered by Python 3.10+ standard library and SQLite — zero external runtime dependencies, zero servers, and zero credential scraping.

On first invocation (`$agent-crew` or `python -I agent-crew/scripts/dashboard.py`), AgentCrew starts and opens a private local dashboard on `127.0.0.1:17890` (automatically shifting ports on conflict or falling back to a local read-only HTML file if loopback sockets are blocked by a firewall).

## Quick Start (Offline Demo, 0 Tokens)

~~~powershell
python -I agent-crew/scripts/agentcrew.py discover
python -I agent-crew/scripts/demo.py ./demo-state
python -I agent-crew/scripts/agentcrew.py --home ./demo-state show sample
python -I agent-crew/scripts/agentcrew.py --home ./demo-state memory list
~~~

## What's New in 0.5.0

- **Zero-Token Local Memory Precipitation (`memory`)**: Accepted tasks automatically precipitate concise `artifact` summaries into SQLite, and tasks that required rework automatically record `pitfall` lessons. Supports pinned rules/decisions, keyword retrieval, optional cross-project `--global` memory, bounded prompt injection (`<= 1200` chars), and `MEMORY.md` export.
- **Cross-Conversation Chat & Session Continuity (`chat` & `--session`)**: Built-in SQLite chat channels (`#general`, `#handoff`, `@agent`, and per-task threads) allow multiple chat windows and different supervisor AIs to hand off context seamlessly. `--session KEY` carries structured summaries across turns and tools.
- **Universal Background CDP Adapter (`doubao` & `muse`)**: Pure Python stdlib Chromium `--remote-debugging-pipe` transport with Edge/Chrome `--headless=new`. Uses zero TCP ports, triggers zero firewall prompts, and never copies browser cookies. Run `cdp-login doubao` or `cdp-login muse` once to sign in inside an isolated `<home>/cdp/<target>` window, then dispatch silently in the background.
- **WorkBuddy Shared CLI & Task Reassignment (`reassign`)**: Links WorkBuddy directly to the verified CodeBuddy CLI channel and adds `reassign` so tasks blocked by quota exhaustion, errors, or timeouts can switch tools without losing prior answers or context.
- **Safe Interactive Local Dashboard**: Four tabs (*Tasks*, *Cross-Chat*, *Memory Bank*, *Tool Access*) supporting answering questions, approving/rejecting reviews, reassigning tasks, chatting, and curating memories over authenticated `127.0.0.1` POST requests — while strictly forbidding live model process launches from the browser UI.

## Safety & Quota Boundaries

Live launch budgets default to `0`. Codex (pauses at 5h <= 10% or weekly <= 15%) and Antigravity (pauses at 5h <= 10% or weekly < 25%) run pre-launch quota checks automatically; other live adapters require explicit `--confirm-included`. Local caps cannot disable provider-side overage billing. Project file writes remain restricted to manual Codex runs with an explicit `--workspace` outside the ledger and matching `--authorize TASK_ID`.

See [agent-crew/references/commands.md](agent-crew/references/commands.md) and [RELEASE.md](RELEASE.md). MIT License.
