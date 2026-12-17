# supervisar

> **Mirror:** this repository is a mirror of the `supervisar/` folder in [Ranteck/project-supervisor](https://github.com/Ranteck/project-supervisor). Edits and pull requests belong there; the rest of this README still applies for standalone installation.

A Claude Code skill to manage, from a single session (the **supervisor**), the orchestrators
working in parallel on one project. It runs on [Orca](https://onorca.dev). The skill text and its
prompts are in Spanish.

Orca is a desktop app that runs coding agents in git worktrees and exposes their orchestration
(runs, messages, inbox, workers) through a CLI; the skill is only instructions that tell Claude
which `orca` commands to run.

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Related repos](#related-repos)
- [Installation](#installation)
- [Usage](#usage)
- [Question channels](#question-channels)
- [Telegram questions](#telegram-questions)
- [Common problems](#common-problems)
- [Why it works better on Orca](#why-it-works-better-on-orca)
- [Porting it to Herdr](#porting-it-to-herdr)

## What it does

For every idea it is easy to end up with four or five orchestrator chats open, each with its own
tasks, questions and pending decisions. The supervisor:

- summarizes the state: which orchestrators are alive, which questions are still open, what is
  duplicated or blocked;
- collects the questions that need your decision and sends your answer back to the orchestrator;
- tells you whether a new idea belongs to an existing intent or needs a new one;
- asks for your OK before launching or redirecting orchestrators and handles routine cleanup.

You can answer from the supervisor or from the orchestrator's tab: either way, the decision
reaches the other side.

## How it works

There are three levels. **Workers** (Codex, Antigravity or other agents) implement and review.
Each **orchestrator** owns an intent and splits the work among its workers. The **supervisor**
coordinates the orchestrators of one project, which is a repo with all its worktrees.

The supervisor and the orchestrators are always Claude Code (tested with Opus in real use and
Haiku in the scenario tests). Workers and reviews were tested with Codex and Antigravity; other
CLIs (Cline, etc.) were not tested.

```mermaid
flowchart TB
  U([You])
  subgraph P["Project: one repo and its worktrees"]
    S["Supervisor<br/>run:sup"]
    OA["Orchestrator A<br/>run:orqA · intent/a"]
    OB["Orchestrator B<br/>run:orqB · intent/b"]
    WA1["Worker"]
    WA2["Worker"]
    WB1["Worker"]
    I[("intent/<br/>ai-native-sdlc")]
  end
  U <-->|summary, questions, OK| S
  U <-.->|you can also answer here| OA
  OA -->|alta · pregunta · decisión · cierre| S
  OB -->|alta · pregunta · decisión · cierre| S
  S -->|reply| OA
  OA -->|worker-start| WA1 & WA2
  WA1 & WA2 -->|worker_done| OA
  OB -->|worker-start| WB1
  WB1 -->|worker_done| OB
  S -.->|reads| I
  OA & OB -.->|read| I
```

Arrows between agents are Orca messages or commands addressed to a run (`run:<id>`). The rules
that keep it light:

- **Four messages, no progress reports.** An orchestrator sends the supervisor only `alta`
  (sign-on) when it starts, `pregunta` (question) when it needs your decision, `decisión`
  (decision) when you answered in its tab, and `cierre` (close) when it finishes. The supervisor
  reads progress from Orca and `intent/` when it needs it, so its context fills up more slowly.
- **One supervisor per project.** Its address lives in `.git/supervisar/run`. Every worktree of
  the repo shares that `.git`, and git does not track it. An orchestrator that starts in the repo
  finds the supervisor on its own; in a repo without one, it works as usual.
- **One run per orchestrator.** Its workers and reviews run inside that run, and a handoff carries
  the whole run.
- **Done means tested.** With a supervisor, each step of the accepted plan is an Orca task that
  counts only once the orchestrator accepts its result, and `cierre` says `terminado` only after a
  fresh worker's final test passes on the integrated commit, running the full suites of every
  package in the repo and the closing review against the intent (failing on any `no cumple`).
  Before `cierre`, the orchestrator archives the feature in `intent/archivo/` once the review
  passes or you accept the outstanding findings.
  The summary shows accepted and blocked steps, and marks a closure "sin verificar" (unverified)
  when the run lacks that test.
- **No private notes.** The supervisor rebuilds everything from Orca and `intent/`, except for `.git/supervisar/respuestas.jsonl`, where `responder` records each reply's channel.
- **Own branch per intent.** With a supervisor, each orchestrator works on `feat/<slug>`. The
  supervisor opens approved orchestrators there, and an orchestrator started on the main worktree
  moves there after checking the destination.
- **Push on closures.** For each `cierre:`, the supervisor sends a one-line push notification with
  `orq-<slug>` and the outcome (across all channels); `pregunta:` never sends push notifications.
- **Clean exit.** An orchestrator removes a worker's own merged worktree when it accepts the
  delivery. At the end it stops any live workers, removes clean, merged worktrees and local
  branches, and closes its tab after reporting the closure. The supervisor processes "Para cerrar"
  during the summary and reports any tabs or worktrees it had to leave open.
- **Side-agent alerts are surfaced across summary, close and handoff.** The "✦ Heads up" alerts of
  Claude Code's "You should know" mod live only on screen and are cleared by any new turn. The
  summary shows those visible in orchestrator tabs, read through `scripts/avisos`, which passes
  nothing else from the screen. The supervisor rechecks each tab before closing it and leaves it
  open if a new alert appeared or the screen is unreadable. A handoff carries the alerts you discussed.

Two skills complete the scheme:

- [handoff-clear](https://github.com/Ranteck/handoff-clear) does the handoffs. It opens the new tab
  with the line "Supervisor: run `<id>`" and the session name (`sup-<repo>` or `orq-<slug>`) for
  Remote Control, closes the old one once the new one has taken the run, and measures context.
  The supervisor proposes a handoff at 30 %. An orchestrator hands off at 40 % using the profile
  from its registration.
- [ai-native-sdlc](https://github.com/Ranteck/ai-native-sdlc) defines `intent/`, the durable state
  of each project. The supervisor reads it for the summary and to classify new ideas.

## Related repos

`supervisar` is part of a set of modular repos:

- `supervisar`: this skill (the supervisor and the orchestrator protocol).
- [handoff-clear](https://github.com/Ranteck/handoff-clear): handoffs between sessions.
- `claude-orquestador`: provides the `orquestar` skill, an orchestrator that delegates reads,
  mechanical changes and checks to cheaper subagents.
- [ai-native-sdlc](https://github.com/Ranteck/ai-native-sdlc): the `intent` → `spec` → `plan`
  chain and the closing review against the intent.
- `supervisar-orca`: an Orca plugin for the supervisor workflow.

## Installation

Use Claude Code and Orca in a Git project. [ai-native-sdlc](https://github.com/Ranteck/ai-native-sdlc)
is recommended for the intent workflow.

After publication, run these commands with the Claude Code executable for each profile you
use, for example `claude` or `claude-personal`.

```bash
claude plugin marketplace add Ranteck/supervisor-orchestrator
claude plugin install supervisar@supervisar
claude plugin install handoff-clear@supervisar
```

Open a new session and check for `/supervisar:supervisar` and `/handoff-clear:handoff-clear`.
These plugins replace the per-profile skill symlinks. Remove those links when you're ready
to migrate.

Add the Orca catalog and install its qualified plugin ID.

```bash
orca plugin catalog add Ranteck/supervisor-orchestrator --json
orca plugin install ranteck.supervisar-orca --json
```

Review the source and access Orca reports for each command. To approve, rerun the exact
command Orca returns with its fingerprint. If more than one catalog lists the plugin, use
`--catalog` with the registered catalog ID from `orca plugin catalog list --json`.

In Orca's plugin settings, set **Ruta de la skill supervisar** to the installed
`supervisar@supervisar` plugin's `installPath` plus `/skills/supervisar`. Get the path with
`claude plugin list --json` using the same profile you installed into. Update this path
after an upgrade that changes the install directory.

### Release compatibility

The three pieces share one version for each coordinated release. The initial set is
`supervisar` **0.1.0**, `handoff-clear` **0.1.0**, and `supervisar-orca` **0.1.0**.
The first ships inside the marketplace checkout, the second is pinned by Git SHA in
`.claude-plugin/marketplace.json`, and the third is pinned by Git SHA and content hash in
`orca-catalog.json`. Update both catalogs together when shipping a new set.

`python3 -m unittest discover tests` checks the pins against local Git objects. By
default it uses the sibling projects `~/Proyectos/handoff-clear` and
`~/Proyectos/supervisar-orca`. Set `HANDOFF_CLEAR_REPO` and `SUPERVISAR_ORCA_REPO`
to use other checkouts containing the pinned commits.

## Usage

1. In an Orca tab inside the project, open Claude Code and type:

   ```text
   Sos el supervisor; cargá `supervisar`.
   ```

   The supervisor creates its run, saves it in `.git/supervisar/run`, renames its tab to
   `sup-<repo>` (and gives `/rename sup-<repo>` in its first reply for Remote Control, while
   handoffs start with that session name), and waits for messages.

2. Ask the supervisor to open an approved orchestrator on `feat/<slug>`, or open one as usual:

   ```text
   Sos el orquestador del intent intent/<slug>/intent.md.
   ```

   Each one loads the skill, finds the supervisor, sends its `alta`, renames its tab to
   `orq-<slug>` (starting with that Remote Control session name when opened by the supervisor or a
   handoff, or giving `/rename orq-<slug>` if started by hand), and moves to `feat/<slug>`
   after verifying the destination if it started on the main worktree.

3. When an orchestrator needs a decision, the question shows up in the supervisor and in its tab.
   Answer on either side.

4. Ask the supervisor for "resumen" (summary) to see the state of the project.

5. Ask the supervisor for the metrics of an intent or a UTC date range (running
   `scripts/metricas <slug>` or `scripts/metricas --desde <fecha> [--hasta <fecha>]`, where
   omitting `--hasta` runs through now). The report shows question wait times, replies by channel,
   token usage and estimated cost by task, untasked role, and rework loops (`vueltas`), plus
   telemetry coverage. Antigravity does not report telemetry, so totals marked "parcial" are not
   comparable across runs.

   It also shows, per run: subagents (key, name, model, effort, tokens, cost), model and effort per
   role, cost per supervisor/orchestrator turn (context size, "cold" when the cache expired), a
   verification table (per step: reviews, confirmed findings by severity, list-price dollars next to
   tokens, confirmed findings per dollar, unique findings, escapes; "sin datos: sin registro" when a
   step has no recorded review) and cost per accepted step (the orchestrator is not split by step).
   The range summary adds each step aggregated, cost per closed intent and a turn summary.
   Antigravity usage is read from its local databases (numbers only, never conversation text) and
   is a floor, not a total. Langfuse does not show Antigravity, so its total stays below the
   `metricas` total.

   The orchestrator records each verification step's findings with `scripts/hallazgo` (alongside `responder`), appending to `<git common dir>/supervisar/hallazgos.jsonl`, which `metricas` reads.

## Question channels

Orchestrator questions notify you through a single chosen channel so every alert does not fire everywhere at once. The three channels and their recommended uses are:

- **`panel`** — when you are already in a terminal with a single project (*"cuando estoy ya en una terminal con un solo proyecto"*).
- **`bot`** (Orca's `Supervisor` bot) — when you are working on several projects at the same time (*"si estoy con varios proyectos al mismo tiempo"*).
- **`telegram`** — when you are away (*"si estoy afuera"*).

You choose a channel by naming it to the supervisor in chat (for example, `"use the bot"`, `"usá Telegram"`, `"volvé al panel"`), or from your configured Telegram chat with `/canal <panel|bot|telegram>` (which works even when Telegram is not the active channel). If you do not name a channel (for example, `"estoy afuera"`), the supervisor asks which one you want without changing it. You can also switch directly from the shell with `supervisar/skills/supervisar/scripts/canal <panel|bot|telegram>`.

The choice is saved in `~/.local/state/supervisar/canal`, applies globally across all projects and Claude Code profiles (`claude` and `claude-personal`), and persists across restarts. If no choice has been saved yet, `panel` is the default.

- **Only the chosen channel notifies.** With `panel`, the supervisor opens `AskUserQuestion` dialogs as usual. With `bot` or `telegram`, only that channel sends the question; the supervisor does not open `AskUserQuestion` dialogs and does not send push notifications for orchestrator questions (`pregunta:` never triggers push notifications in any channel; `cierre:` push notifications still run across all channels).
- **The panel always shows everything.** Regardless of the chosen channel, Orca's **Preguntas pendientes** panel shows and lets you answer all open questions and conflicts, and displays the active channel (`Avisos por: …`).

Run `supervisar/skills/supervisar/scripts/canal` without arguments (or `/canal` in Telegram) to check the active channel and whether it is delivering: `panel` always delivers; `bot` checks via `orca bot chats --bot Supervisor --json` that the bot named `Supervisor` has an open Home chat (it always checks that name, even if `botName` is changed); and `telegram` checks that `~/.local/state/supervisar/telegram/latido` was updated within the last 3 minutes.

> **Updating together:** Keep the skill, the Orca plugin, and the Telegram service on matching versions. After pulling `main`, update the plugin and restart the Telegram user service together (`orca plugin update ranteck.supervisar-orca --json` and `systemctl --user restart supervisar-telegram`, or `orca plugin update --all`). An older component ignores `~/.local/state/supervisar/canal` and keeps sending notifications outside the chosen channel.

## Telegram questions

You can receive open supervisor questions and answer them from Telegram without opening Orca remotely. The service only publishes new questions when `telegram` is the chosen channel (`~/.local/state/supervisar/canal`).

1. Create a bot with `@BotFather` on Telegram and copy the bot token.
2. Create the configuration directory and file with restricted permissions (`0700` and `0600`) and a placeholder `chat_id = 0`:

   ```sh
   (umask 077
    mkdir -p ~/.config/supervisar && chmod 700 ~/.config/supervisar
    cat <<'EOF' > ~/.config/supervisar/telegram.toml
   token = "<bot-token>"
   chat_id = 0
   EOF
    chmod 600 ~/.config/supervisar/telegram.toml
   )
   ```

   Replace `<bot-token>` with the token from BotFather.

3. Send a message to your new bot in a private chat, then run the command below. It lists each sender's ID, first name, and username (`null` when absent). Find your ID and replace `chat_id = 0` with that positive number:

   ```sh
   ~/Proyectos/project-supervisor/supervisar/skills/supervisar/scripts/telegram --chat-id
   ```

4. Enable and start the `systemd --user` service. The installed `supervisar-telegram.service` unit from your dotfiles already includes the Orca shim in `PATH`, which the bot needs to read and answer questions:

   ```sh
   systemctl --user enable --now supervisar-telegram
   ```

From the configured private chat (`chat_id`), `/canal` reports the active channel and delivery status, and `/canal <panel|bot|telegram>` switches channels even when Telegram is not active; messages from any other chat are ignored. When updating after pulling `main`, run `systemctl --user restart supervisar-telegram` together with `orca plugin update` so all pieces enforce the chosen channel.

If you manually delete a Telegram message for an open question, the bot will leave it deleted until the question changes.

> **Security:** Anyone with access to that Telegram account can answer orchestrator questions, so enabling Telegram two-step verification is strongly recommended. Never store the bot token in the repo, environment variables, or unit files; in Claude Code, `Read(~/.config/supervisar/telegram.toml)` and `Edit(~/.config/supervisar/telegram.toml)` are blocked via `permissions.deny` in each profile's `settings.json`. A shell command such as `cat` can still read the file.

## Channels as connectors

The channels are different connectors of one product: the panel, the Orca `Supervisor` bot, Telegram, and the supervisor session itself (called "Duet" when you use it from the phone through the Claude app or Remote Control). They share no code, and none is planned: each one meets the same contract on its own. Which one gets notified is covered in [Question channels](#question-channels), and Telegram's setup in [Telegram questions](#telegram-questions).

### The contract

1. **Show the open questions.** The source of truth is the orchestration inbox, as `scripts/estado` reads it. A connector never keeps its own list.
2. **Answer through the existing path.** Send the exact option label (or `a) <your text>`) with `scripts/responder --id <msg_id> --canal <name> --proyecto <dir> --body ...`, never with `orca orchestration reply` directly.
3. **Record the channel.** `responder` appends `{reply_id, canal}` to `<git common dir>/supervisar/respuestas.jsonl`, and `metricas` reads it for "replies by channel".
4. **Hide answered questions.** Re-read `estado` before showing or answering, and drop anything no longer open (answered elsewhere, closed, changed).
5. **Report when it cannot deliver.** `canal` reports `entrega: si|no|sin verificar` for the chosen channel; a connector must surface a failed or unconfirmed send instead of hiding it.

### How each connector meets it

| Connector | Code | Show / hide | Answer and record | Reports failures |
| --- | --- | --- | --- | --- |
| Panel | `supervisar-orca/src` (TypeScript) | Reads the `estado` data; always shows all questions | `sendPanelResponse` runs `responder --canal panel` | Shows «Respuesta sin confirmar» (`panel.tsx`) |
| Bot (`Supervisor`) | `supervisar-orca/src/bot*.ts` | Relays only questions without a sent mark or linked chat item; only when the channel is `bot` | Same `sendPanelResponse`, with `--canal bot` | Shows «Envío sin confirmar» while the bot has not confirmed the item; `canal` checks for an open Home chat. A bot that is paused never confirms, so those notices pile up. |
| Telegram | `scripts/telegram` (Python service) | Publishes only open questions from `estado --json`, and only when the channel is `telegram`; re-reads before answering and replies «Pregunta <reason>.» for closed ones and «La pregunta cambió.» for changed ones | **Exception, by design:** it has no terminal, so it calls `orca orchestration reply --from run:<supervisor>` itself instead of `responder`; nothing goes to `respuestas.jsonl`, and `metricas` recognizes `telegram` from that `--from` | Replies «No se pudo confirmar la respuesta en Orca.»; `canal` checks the service heartbeat (under 3 minutes) |
| Duet (supervisor session) | `SKILL.md`, step for `pregunta:` | With `panel`, shows the question with `AskUserQuestion`; with `bot` or `telegram`, stays silent | `responder --canal supervisor` | Warns once when `canal` reports `entrega: no` or `sin verificar` |

`scripts/canal` stores the choice in `~/.local/state/supervisar/canal`. Each connector reads that file itself and stays quiet when it is not the chosen one; the supervisor session does the same when it consults `canal`.

### Adding a connector

1. Read open questions from `scripts/estado --json`, not from your own store.
2. Answer with the exact option label through `scripts/responder`, so the reply goes out the same way as the others.
3. Add your name to `CANALES` in `scripts/responder` and to `CANALES_REGISTRO`, `CANALES_DENIS` and `ORDEN_CANALES` in `scripts/medidas.py`, so the answer is recorded and counted as a reply from you.
4. Re-read `estado` before publishing or answering, and hide questions that are no longer open.
5. Report a failed or unconfirmed send to the person, and give `canal` a way to check delivery.
6. If it should be selectable, add the name to `CANALES` in `scripts/canal` and its delivery check to `verificar_entrega`, and make the connector stay quiet unless it is the chosen one.
7. Add tests next to the existing ones in `supervisar/tests` (`test_responder.py`, `test_canal.py`, `test_telegram.py`) and, for the panel and bot side, in `supervisar-orca/test`.

## Common problems

| Symptom | Cause | What to do |
| --- | --- | --- |
| An orchestrator does not send its `alta` | It started with the "Trust this folder?" dialog of a new folder and did not load the skill | Trust the folder before launching it, or start it with "Supervisor: run `<id>`" in the prompt |
| The supervisor asks whether to replace another one | `.git/supervisar/terminal` names a tab that is still open | If it is an old supervisor, accept; otherwise cancel and use the open one |
| The orchestrator says it continues without a supervisor | The saved run no longer exists (`run_not_found`), for example after resetting Orca | Open a new supervisor: it creates another run and rewrites the file |

## Why it works better on Orca

Orca's orchestration (tested with 1.4.257) already provides what the scheme needs, without a
custom event bus:

- **A run is a stable address, not a tab.** Any session can take it with
  `orca orchestration run-use`, and messages to `run:<id>` reach whoever coordinates it at that
  moment.
- **Messages wake up their recipient.** Orca notifies inside the Claude Code session ("You have 1
  orchestration message"), so nobody polls: your answer wakes the orchestrator, and a question
  wakes the supervisor.
- **The inbox persists.** Messages reach the recipient's Claude Code session even mid-turn, and
  they stay in the run's inbox, so a new session that takes the run can reread them with
  `orca orchestration inbox`. Replies (`reply`) stay in the orchestrator's run.
- **Workers report to the run, not to the tab.** `worker-start` launches the worker and its
  `worker_done` goes back to the orchestrator's run.
- **Each message carries the tab that sent it.** With `orca terminal list` the supervisor knows
  whether an orchestrator's tab is still open. `orca worktree ps` (sessions in the worktrees Orca
  knows about) and `orca search` (full-text search over agent sessions) fill in the rest.

The handoff is where this shows most: the new tab takes the run and receives whatever was pending,
even while a worker is still running.

```mermaid
sequenceDiagram
  participant V as Old tab
  participant R as run:orqA
  participant N as New tab
  participant W as Worker
  V->>W: worker-start
  V->>N: handoff-clear opens the tab with the prompt
  N->>R: run-use
  Note over V: run-current returns none, the tab closes
  W->>R: worker_done
  R-->>N: Orca wakes it up
```

## Porting it to Herdr

[Herdr](https://herdr.dev) also organizes agents in tabs and panes. The table compares what the
scheme uses from Orca with what the Herdr 0.9.5 CLI exposes (`herdr --help`, `herdr agent`,
`herdr notification`). It was not tested on Herdr: it lists what would have to be built on top.

| The scheme needs | On Orca | On Herdr today | What would have to be added |
| --- | --- | --- | --- |
| An address that survives a handoff | `run:<id>`, taken with `run-use` | Agents by name or pane id; the name is cleared when the agent exits | A registry of each role's name (for example in `.git/supervisar/`), handed to the new tab with `herdr agent rename` |
| Messages that wait | One inbox per run | `agent prompt` types into the pane and rejects a `blocked` agent; there is no queue | One mailbox per recipient, for example files in `.git/supervisar/inbox/` |
| Wake-up without polling | Notice inside the session | `agent prompt` wakes an `idle` agent | A process that delivers the mailbox when the recipient turns `idle` (`herdr agent wait --until idle`) |
| Threaded replies | `reply --id <msg>` | None | A message id and a reply-to recipient in the mailbox |
| Workers reporting to the orchestrator | `worker-start` and `worker_done` | `agent start` and `agent prompt --wait`, which block the caller | Workers write their result to the orchestrator's mailbox |
| Knowing whether an orchestrator is alive | Sender tab in `terminal list` | `agent list` and `agent get` report `idle`, `working`, `blocked` or `done` | Nothing: here Herdr gives more information than Orca |
| Seeing whether you answered in a tab | `orca search` | `agent read` on each pane | Read the panes or the Claude Code transcripts |

`herdr notification show` displays a desktop notification for you, not a message for another
agent.

## License

MIT
