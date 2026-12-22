# AgentCrew 0.4.0

Use Python 3.10+ and run python -I agent-crew/scripts/demo.py ./new-demo for an offline review loop. See agent-crew/references/commands.md for the complete CLI. Project writes require manual Codex dispatch, an absolute workspace outside the ledger and explicit task authorization. Configure per-agent models and timeouts via config. Use budget to set total, daily and task launch limits. Live launches default to zero. Verify included quota and provider-side spending limits independently before using --confirm-included. No live billing guarantee.

Codex and Antigravity check available quota before launch and stop on unavailable readings. A single run may still exceed the remaining allowance. CodeBuddy and DSH require --confirm-included.
