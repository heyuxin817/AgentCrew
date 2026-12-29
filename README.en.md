# AgentCrew 0.6.2

An open-source, local-first general-purpose foundation for freely combining different Agents, models, tools, and Skills to build your own personal or team AI workbench.

Offline demos, local queues, memory precipitation, and the private dashboard require only Python 3.10+ (standard library) and SQLite. Live model execution requires installing and signing in to each tool locally, or configuring your own API key with explicit per-action confirmation.

## Changes in v0.6.2

Review the local project draft, authorize lead analysis, adjust assignments and launch limits, then run independent review and preview changes before saving. The dashboard supports pause, resume, revision requests and disconnecting a tool. Chat opens at the newest message and preserves your position while reading earlier messages.

## Changes in v0.6.1

- **Bilingual Local Dashboard (EN / 简体中文)**: Four unified views (**My AI**, **Work Together**, **AI Group Chat**, **Team Notes**) with dark/light themes, obsidian-coral UI polish, and a top-bar **Settings** panel that switches and persists language preferences per workspace.
- **Custom API Connections & Encrypted Storage**: Add, edit, and remove DeepSeek, OpenAI, and OpenAI-compatible API connections, fetch model catalogs on demand, and check DeepSeek official `/user/balance` on demand (providers without a reliable balance endpoint are labeled `Unknown`). API keys are encrypted locally via Windows current-user DPAPI and never echoed back.
- **Manual Opt-In API Chatroom Turns**: After verifying a model from the provider's catalog, users may explicitly opt in to manual chatroom turns (disabled by default). Sending requires selecting the single API member and confirming the endpoint, model, and potential provider charges on every turn; `@all`, free-talk replies, and automated project dispatch never invoke API members.
- **User-Configurable Quota Guards & Instant Refresh**: Preserves Codex 5h/weekly protection, paid-balance blocking, and bidirectional handoff guards while letting users configure custom quota protection lines for Antigravity and Codex directly on the dashboard, plus an instant **Refresh Quota** action.
- **Multi-Tool Collaboration & Memory**: Goal-driven Project Center drafts, parallel isolated execution, clarifying questions, cross-model peer review and rework, diff confirmation before writing, local long-term memory, and local shared Skill discovery.

## Installation & Quick Start

Requires **Python 3.10+** (primarily verified on Windows).

1. **Install as a Skill**: Download `AgentCrew-0.6.2-skill.zip` from [Releases](https://github.com/heyuxin817/AgentCrew/releases), extract the `agent-crew` folder into your host tool's local Skills directory (e.g., `~/.agents/skills/`), reload, and ask your assistant to *"Open the AgentCrew local dashboard without calling any model"*.
2. **Run Directly from CLI**:

~~~powershell
python -I agent-crew/scripts/dashboard.py
python -I agent-crew/scripts/agentcrew.py discover
python -I agent-crew/scripts/demo.py ./demo-state
~~~

The first launch opens a private browser tab (or prints the private loopback URL if auto-open is unavailable; never share this URL publicly). Default state lives under `~/.agentcrew`, binding from port `17890` upward, with a read-only `dashboard.html` fallback if loopback binding is unavailable.

3. **Set Up & Collaborate**:
   - Add local tools or verified API connections under **AI Group Chat → Add AI** (adding members makes zero model calls).
   - Enter a goal in **Work Together → Project Center** to generate a local draft plan (zero cost). Ask the supervisor to verify assignments, limits, and diff previews before writing changes.

[中文文档](README.md) · [Release Notes](RELEASE.md) · [Dashboard Settings & API](agent-crew/references/api-settings.md) · [Project Guide](agent-crew/references/project-team.md) · [MIT License](LICENSE)

## Requirements, Costs & Current Limitations

- **Project Dispatch Scope**: Project tasks support Codex, Antigravity, and selected WorkBuddy CLI models. Detecting a desktop app does not mean it is signed in or authorized for dispatch.
- **Experimental Web / Desktop Integrations**: Doubao, Muse, and ChatExcel web channels are experimental CDP browser adapters for ordinary text collaboration and do not report unified platform quota percentages. DSH uses its official local CLI path. Personal Dot is an authorized on-demand bridge only.
- **Billing & Safety Boundaries**:
  - Local launch caps default to `0`, and chatroom vs. project budgets are authorized separately. **Local launch caps do not cap provider bills.**
  - Real calls to CLI tools or custom APIs may consume subscription allowance, credits, or pay-as-you-go API balance. Verify your provider's billing, quotas, and paid-fallback settings before enabling live calls.
  - Custom API connections currently support individually confirmed manual chatroom turns only and are **not** wired into automated Project Center dispatch. Encrypted key storage currently relies on Windows DPAPI; non-Windows hosts reject saving real API keys.
  - The dashboard is strictly local-only. Never place secrets in chat messages, task goals, or project notes; live model turns send prompt text to the selected provider.
