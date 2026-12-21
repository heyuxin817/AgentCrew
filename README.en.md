# AgentCrew 0.3.0

Run python -I agent-crew/scripts/dashboard.py for your private local URL. Use --stop to stop the board.

Local-first supervisor skill for Python 3.10+. No third-party runtime dependencies. Copy agent-crew into your host's skills directory. The current chat handles decisions and scripts keep a private SQLite queue.

From the repository root run `python -I agent-crew/scripts/demo.py ./demo-state` with a fresh directory. Expect one rejected delivery, a retry, a peer review, accepted status and zero live launches. Run `python -B tests/test_offline.py` for the offline suite.

Use `python -I agent-crew/scripts/agentcrew.py discover` to check PATH and Windows desktop entries. Codex, CodeBuddy and DSH have experimental text runners. DSH has not been live-tested. The auto command checks approved JSON rules and supports offline workers or explicitly authorized CodeBuddy runs. monitor.py renders a local private dashboard. CodeBuddy CLI 2.187.0 was tested on Windows for clarification, delivery and rework. The Codex runner remains unverified. Each turn reconstructs context. No native chat injection, unattended model wakeups or credential access by the scheduler. External CLIs use their own configuration and may bill your account. Default launch limit is zero. A launch cap cannot guarantee a token or payment limit.

Keep plaintext state outside your repository. Trust only your own state directories and binaries. See [commands](agent-crew/references/commands.md) and [Chinese README](README.md). MIT license.

