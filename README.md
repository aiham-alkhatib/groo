<p align="center">
  <img src="assets/groo/groo-logo-dark.svg" alt="Groo" width="260">
</p>

<p align="center"><b>A desktop home for coding agents, built around one question:<br>
what is an agent allowed to do, and who decides?</b></p>

---

Groo is a Windows desktop app that runs **Claude Code** or **Codex** as a coding agent with its own
memory, its own folder and a set of hands the program controls: a terminal, a browser, a board for
charts and drawings, and a work page. It uses the engine and the subscription you already have; Groo
itself has no server and sends nothing anywhere you did not point it at.

It is also a portfolio piece. Most of the code is about the parts of agentic engineering that are
easy to skip in a demo and hard to add later: taking the engine's own tools away and giving it
narrower ones, putting a gate in front of every action that leaves the machine, treating everything
the agent reads as data rather than instructions, and testing an agent's setup the way you test code.

## What is in it

| Area | What it does | Where |
|---|---|---|
| **Locked engine** | Claude Code starts with every built-in tool removed. Its only hands are a broker's tools, served over MCP, which resolve every path against the agent's own folder and refuse the rest. Who a session is gets decided by the server, never by whoever builds the command. | `broker.py`, `broker_guard.py`, `broker_policy.py`, `brokered.py` |
| **Watched engine** | Codex has no switch that removes its built-in tools, so it cannot be locked the same way. Everything that can be shut is shut (features, user config, web search, the sandbox read-only, the broker as its only MCP server), and every event is read as it arrives. That last check is a tripwire, not a lock: it stops the next action, not the one already done, and the code says so. | `brokered_codex.py` |
| **Action gate** | A connector tool that sends, publishes or changes something off the machine runs only after the user approves that exact call. A `PreToolUse` hook binds the approval to the input that actually executes; paid tools and unknown connectors are refused. | `action_gate.py`, `tools/gate_hook.py` |
| **Code wall** | Opt-in: folders of code that agents may not read or write, whatever they are asked. | `code_wall.py`, `walls.py` |
| **The box** | A skill that ships a program runs it inside a Windows AppContainer, with pinned, hash-checked wheels only. | `box.py`, `box_packages.py` |
| **Fencing** | Text from files, pages and tools reaches the model inside a fence that labels it as data. | `fencing.py` |
| **Skills** | An index of public skills pinned to a commit. A skill is read, never run, before it is listed: programs are refused and the text is checked for hidden instructions. It is fetched from its own repository only when installed. | `skill_check.py`, `skills.py`, `catalog/skills-index.json` |
| **Model cards** | Each ready-made agent has a card: the model and effort advised on each engine, the skills it needs, its red lines, and 3–5 tests with a written pass condition. Claims on a card carry a source and the date it was checked. | `model_cards.py`, `catalog/cards/` |
| **Restore points** | A snapshot before every turn, and one press to go back. | `history.py` |
| **Context inspector** | What went into a turn, layer by layer, and how long each part of a turn took. | `context_manifest.py`, `timing.py` |
| **Memory** | One folder and one memory per agent, several conversations, and a profile the user can read and edit. | `conversations.py`, `profile_memory.py`, `focus.py` |
| **Agent maker** | Describe an agent in a sentence; the program drafts its card, its powers in plain words, and its skills. | `conceive.py`, `newborn.py`, `powers.py` |
| **The eye** | Screen pictures sent with a message, and marks the agent can draw back on the screen. | `eye.py`, `eye_contract.py`, `winsnap.py` |
| **Voice** | Talk instead of typing, with the user's own Google key: speech in and out, talking over the agent, and a voice gate so only speech leaves the machine. | `ear.py`, `cloud_ear.py`, `barge.py`, `voice_gate.py`, `tts/` |

## How it fits together

```mermaid
flowchart LR
  subgraph Desktop["Desktop shell (Electron)"]
    UI["Panel UI<br/>ui/"]
    Term["Terminal<br/>node-pty + xterm.js"]
    Web["In-app browser"]
  end
  UI <-->|"loopback HTTP + token"| Server["server.py / hub.py"]
  Server --> Bridge["bridge.py<br/>one agent, one process, one session"]
  Bridge -->|"tools removed"| Claude["Claude Code<br/>(CLI or Agent SDK)"]
  Bridge -->|"watched"| Codex["Codex CLI"]
  Claude <-->|"MCP"| Broker["Broker<br/>path guard + policy"]
  Broker --> Folder[("Agent's folder")]
  Server --> Gate["Action gate"] --> Connectors["MCP connectors"]
  Server --> Box["AppContainer box"] --> Skills["Skill programs"]
```

The server is the Python standard library on loopback, with a per-run token. The UI is plain ES
modules with no build step. The desktop shell is a thin Electron window around it.

## Running it

Requirements: Windows 10 or 11, Python 3.14, Node.js, and at least one engine installed and logged
in: [Claude Code](https://docs.claude.com/en/docs/claude-code) or [Codex](https://github.com/openai/codex).
Voice is optional and needs your own Google Cloud key.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd desktop; npm install; cd ..
.venv\Scripts\python.exe run.py
```

`run.py` opens the panel in its own window and puts an icon in the tray; the tray menu is how you
close it. A second launch opens the running panel instead of starting another.

## Tests

About two thousand Python tests and four hundred JavaScript tests, most of them about the safety
parts above. Several are guards on the repository itself: no personal names, no private product
names, no dates in comments, nothing shaped like a live key (`tests/test_identity.py`,
`tests/test_public_clean.py`).

```powershell
.venv\Scripts\python.exe tools\run_tests.py -j 4
node --test --test-concurrency=1 "tests/*.mjs"
```

`tools/run_tests.py` is `python -m unittest discover -s tests` spread over worker processes.

## Status

A working personal tool, published to show how it is built. Windows only. It is not a product and is
not maintained as one: issues are welcome, but fixes are not promised.

## Licence

Apache License 2.0 — see [LICENSE](LICENSE). Third-party material is listed in [NOTICE](NOTICE).
Claude and Claude Code are products of Anthropic; Codex is a product of OpenAI. Groo is not
affiliated with either.
