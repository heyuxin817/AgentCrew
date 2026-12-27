# AgentCrew 0.6.0

Local multi-agent collaboration with a private browser dashboard, a project ledger and independent review. Requires Python 3.10+ and SQLite. Offline demos use the Python standard library.

Install the agent-crew directory as a skill in a compatible host or run from the repository root.

~~~powershell
python -I agent-crew/scripts/dashboard.py
python -I agent-crew/scripts/agentcrew.py discover
python -I agent-crew/scripts/demo.py ./demo-state
~~~

The first dashboard launch requests a browser tab. Use the returned private URL if the tab does not open. Default data lives under ~/.agentcrew. The offline demo needs a new folder.

Add two eligible members using the chat tab. Open Project Center under Tasks and enter a goal. Drafts are local. Ask the supervisor to check assignments and confirm the tool and launch limits. Project dispatch supports Codex, Antigravity and selected WorkBuddy CLI models. Each project has a separate ledger. Approved changes are written to its workspace only after diff confirmation.

Providers may receive task data and charge for real use. Check credentials, quotas and billing before enabling dispatch. Chat and project limits are separate. Local launch caps do not cap provider bills. External tests must be trusted and are not sandboxed.

[中文](README.md) · [Project guide](agent-crew/references/project-team.md) · [MIT license](LICENSE)
