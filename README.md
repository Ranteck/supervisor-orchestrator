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
- [Unsent questions](#unsent-questions)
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
- **Messages to itself.** The supervisor uses `scripts/sin-eco` for its own questions (including forwarded
  ones), decisions to its run and replies to its own questions. It handles any other mail the script
  prints right away because Orca has already marked it as read.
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
  when the run lacks that test, or the test has no check line or a failed check that was not rerun.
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
  Remote Control, and closes the old one once the new one has taken the run.
  With the `project-supervisor` plugin, a hook measures context and orders the handoff at 30 %: the
  supervisor hands off without asking, and an orchestrator finishes the review in progress and uses
  the registered profile. The standalone plugins have no hook: there the agent runs `contexto` itself.
  After plan acceptance it creates the steps and hands off immediately to medium effort.
  Orchestrators use medium effort with steps or, without a supervisor, with an accepted plan;
  otherwise high. They always use `--autocompact 500k`.
  The handoff commits decisions, discarded options with reasons, open findings and next steps
  to the intent's `avance.md`; the prompt references it and the old session.
- [ai-native-sdlc](https://github.com/Ranteck/ai-native-sdlc) defines `intent/`, the durable state
  of each project. The supervisor reads it for the summary and to classify new ideas.

With indices, orchestrators and workers consult graphify for documents and CodeGraph for code, and
read directly if the index fails or is absent. `scripts/grafos` gives a worktree its own copy of the
main checkout's indices and creates none if the main checkout has none. The `project-supervisor`
plugin runs it when a session starts or resumes; the orchestrator runs it after integrating a worker.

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

   The date range and `--piloto` also count regressions: defects that were already in the main branch before
   the change that fixes them, each with the commit that caused it, its severity and the feature that brought
   it. It reads the local reflog of the main branch and only sees fixes with a `Fixes:` trailer, so zero does
   not prove there were none. What it cannot attribute is listed as «sin resolver».

   The orchestrator records each verification step's findings with `scripts/hallazgo` (alongside `responder`), appending to `<git common dir>/supervisar/hallazgos.jsonl`, which `metricas` reads.

## Background projects

A project runs in one of two levels, stored per repository and read with `scripts/nivel`:

- **`foco`** (default): you approve intent, spec and plan, as always.
- **`segundo-plano`**: you answer one batch of questions and approve the intent. The orchestrator then signs the spec and the plan after a fresh review and goes on until the merge. It stops for real money, publishing, deleting, secrets, a change to the intent, or a change to agent rules and permissions.

Only you change the level: tell the supervisor, which runs `scripts/nivel fijar foco|segundo-plano --proyecto <worktree>`. Agents in the background run inside `scripts/aislado`, and only the executors certified by `supervisar/tests/probar-frenos <executor>` may run there. `antigravity` cannot be certified: its login needs the session bus, which the isolation closes.

If a merged background feature causes a critical regression, no spec or plan is signed in that project until you answer the question «regresión crítica» in the panel, the bot or the supervisor chat. If you answer `a`, signing also waits until the project has gone to `foco` and then back to `segundo-plano`, both after your answer.

An important regression (it breaks normal use, without losing data) also brings you one question, «regresión importante», with going back to `foco` as the recommended answer. Signing continues while you decide.

To authorize something (an intent, a brake, a closing exception, the end of a critical regression or an important regression), pick the option as it is. An answer with a comment or a condition, such as `a, but not yet`, does not authorize; the orchestrator asks again.

### Setup

Do this once per machine, except step 2, before moving a project to `segundo-plano`. `<scripts>` is the absolute path of `supervisar/skills/supervisar/scripts`.

1. List the files the agents must not read in `~/.config/supervisar/secretos`, one absolute path per line. To let some executors read one, add a tab and their names separated by commas. The file must exist, even if empty. An entry whose file is gone only gives a warning with its line number, so check the lines it names for typos. Claude's session keys are hidden without listing them:

   ```text
   /home/me/.config/example/token
   /home/me/.config/other/credentials	codex,claude
   ```

2. In each repository, run `<scripts>/freno instalar`. It adds the Git hooks described below, sets `gc.packRefs=false` and sets the main branch's `gc.refs/heads/<main branch>.reflogExpire` and `reflogExpireUnreachable` to `never`, so `metricas` keeps its history. Run it again after every plugin update: the hooks hold the scripts' path, and the brake refuses hooks from another version. If the script is missing, the hooks still let through anything that neither touches the main branch nor deletes a remote branch.
3. Copy `supervisar-freno.socket`, `supervisar-freno@.service`, `supervisar-guardia.service` and `supervisar-guardia.timer` from `supervisar/skills/supervisar/assets/` to `~/.config/systemd/user/`. In the two `.service` files, replace `<RUTA_FRENO>` and `<RUTA_GUARDIA>` with the absolute paths of `freno` and `guardia`, and `<DIR_ORCA>` with the output of `dirname "$(command -v orca)"`. Then run:

   ```bash
   systemctl --user daemon-reload   # again after replacing a unit file
   systemctl --user enable --now supervisar-freno.socket supervisar-guardia.timer
   ```

   The guard notifies on the desktop (even without Orca) and sends an Orca question with `a) Visto` to each affected project's supervisor while Orca responds, once per episode. It does not send Claude mobile push notifications. An entry appears under undelivered notices if an Orca-sent episode closes without Orca accepting it for a project with a supervisor, or if Orca is down and the desktop notification fails. A reboot with open work drops the earlier episodes without listing them, since the reboot notice covers them; the ones about questions missing from the bot stay. Legacy push fields and `guardia-envios/` are ignored; previously saved rows remain and are cleared with `guardia limpiar`.

   With the `bot` channel on, the guard also reports the questions that do not show up in the bot: those still open that after 10 minutes are missing from `~/.local/state/supervisar/bot-reconocidas.json`, which the Orca plugin writes. Questions already answered in free text and `a) Visto` notices do not count, and questions older than the activation count only if they were handed to the bot. One notice per project and pass, never with the question text, and not repeated while its questions stay open. If that file is invalid, stale or from another activation on two passes in a row, one notice says the bot does not confirm the overdue questions not reported yet; a question that becomes overdue later gets its own notice. If the file is missing (a plugin that has not been updated) nothing is evaluated and the pass ends `degraded` with `sin_archivo_bot`.

   The guard can also tell the supervisor when the last finished `push` run of a GitHub Actions workflow on `main` did not succeed, or when it cannot be read two passes in a row. It is off by default and set per repository, in its local git config, with the workflow file name:

   ```bash
   git config --local supervisar.chequeos chequeos.yml   # on
   git config --local --unset supervisar.chequeos        # off
   ```

   `gh` must be on the `PATH` set by `supervisar-guardia.service`, and logged in for the user that runs it.

4. Certify each executor you want to use with `supervisar/tests/probar-frenos <executor>`. Repeat it when the executor, `git` or the isolation scripts change: `aislado` refuses an outdated certificate. `supervisar/tests/probar-telemetria <claude|claude-personal|codex>` runs the installed program inside `aislado` against a simulated API on loopback only, using no quota or credentials, and fails if usage does not reach the collector or if content, secrets or another destination get through the telemetry. It is separate from certification: run it too when `aislado`, the collector or one of those programs changes. Inside `aislado`, each worktree writes to its own object store (`<common>/supervisar/objetos/<worktree>`) and the host incorporates objects after recalculating their hashes: commits become visible outside before the ref moves when the `freno` socket is up; pending ones are also incorporated at launch (own store first, other worktrees' for at most 30 s, without waiting), on exit (own store only) and by `freno incorporar` on the host (all stores). Other `freno` requests do not incorporate. Uncommitted staged objects stay inside the worktree store until the next incorporation (so meanwhile `git diff --cached` outside fails on that worktree and `git gc` fails, losing nothing); without the socket (foco only) a rejected object is found only on exit, the warning shows in that tab and the branch stays incomplete outside until it is fixed; and another session in the same worktree shares that writable view (read with `GIT_OBJECT_DIRECTORY=/run/supervisar/objetos` or use another worktree to see only verified objects). The `incorporar` request (and `freno incorporar` by hand) succeeds only if everything in the store got in; otherwise the ref does not move. A file that is not the object its name says is deleted and that request fails once (`objetos_descartados`), unless it cannot be deleted: then it fails until removed by hand. Everything else is kept and blocks that worktree's refs until it gets in or is removed: an object `git` rejects (`objeto_rechazado`; only trees whose defects are all among `zeroPaddedFilemode`, `gitignoreSymlink`, `gitattributesSymlink` and `mailmapSymlink` are tolerated), one declaring more than 600 MiB (`objeto_excede_tope`), or one that could not be read or written. The message names each kept object by oid, up to ten per cause (an unreadable folder by its name, only the first failed write, nothing for what a deadline left pending). The store is named after the worktree, so a new worktree reusing a removed one's name inherits its kept object (recognition and removal in `assets/segundo-plano.md`). To unblock it, remove the object from inside the worktree, only if no commit needs it (steps in `assets/segundo-plano.md`).

### Quota reader (`repartir`)

The `repartir` skill picks models from the quota each provider has left. A user timer reads it every 5 minutes, outside `aislado`.

To install it, copy `supervisar-cuotas.service` and `supervisar-cuotas.timer` from `supervisar/skills/repartir/assets/` to `~/.config/systemd/user/`, replace the path placeholders of the `.service` file as its comments say (the script is `supervisar/skills/repartir/scripts/leer-cuotas` in your clone of this repository, not in the plugin cache, whose path changes with every version), and run:

```bash
systemctl --user daemon-reload
systemctl --user enable --now supervisar-cuotas.timer
```

To remove it:

```bash
systemctl --user disable --now supervisar-cuotas.timer
rm ~/.config/systemd/user/supervisar-cuotas.{service,timer}
systemctl --user daemon-reload
```

The last readings are in `~/.local/state/supervisar-control/cuotas.json` and their history in `~/.local/state/supervisar-control/cuotas/<YYYY-MM-DD>.jsonl`. The launch log is `~/.local/state/supervisar/despachos.jsonl`, and the reader's own log is in `journalctl --user -u supervisar-cuotas.service`.

### Merging by hand

`scripts/freno instalar` adds two Git hooks to a repository. If `origin/HEAD` is not set there, first run `git config supervisar.principal <main branch>`. With the hooks in place:

- **A normal merge or push works as before.** You do not need any extra command. Deleting a remote branch that is not merged is refused.
- **A merge that changes protected paths is refused** with «Falta OK vigente». Protected paths are `CLAUDE.md`, `AGENTS.md`, an accepted `intent.md`, `supervisar-orca/scripts/`, anything at any depth under `skills/`, `agents/`, `hooks/`, `.claude/`, `.codex/` or `.claude-plugin/`, and the ones you list in `~/.config/supervisar/rutas-sensibles`. Run `git reset --merge` to drop the half-done merge.

To authorize that merge:

1. In the feature's worktree, bring in the main branch and run `scripts/freno pedir --operacion integrar --destino <main branch>`. It prints the subject and the body of a question.
2. Send them to the supervisor's run with `orca orchestration send`. If the supervisor sends the question, prefix the command with `python3 <skill folder>/scripts/sin-eco`. Answer `a` in the panel, the bot or the supervisor chat.
3. In the same worktree, run `scripts/freno habilitar --pregunta <msg_id>` and then `scripts/freno integrar <feature branch>`. The second command needs `supervisar-freno.socket` running (see [Setup](#setup)) and the repository's main folder on the main branch with no uncommitted changes.

The approval is valid once, for that destination and that exact content: if either branch changes, ask again. It is also spent if the push does not reach the remote. When the result is «Resultado desconocido», look at the remote before you repeat the push.

`scripts/freno desinstalar` removes the hooks and restores those three settings. Run it before you revert or uninstall the plugin: without the script, the hooks refuse any commit on the main branch, the revert included.

### Touched tests

With the `freno` hooks installed, integrating into the main branch (by merge, push, PR targeting it, or the `freno` service) also stops when a change deletes, renames, removes or edits lines in, or adds skip markers to an existing test file, or adds an entry to `tests/ci-exclusiones.txt`. New test files, purely added lines, exact reverts of the main branch's reflog, and unchanged files moved to `intent/archivo/` do not stop it.

- **Declare:** in the approved `plan.md` of an intent changed by the advance, add `## Pruebas existentes que cambian` with one `` - `<path>`: <reason> `` line per exact path (no braces or wildcards), or `Ninguna.`. A renamed test is declared by its old path. Additions after approval do not count; in `foco`, if commits are squashed, what the plan says in the resulting commit is what counts. In `segundo-plano`, only a plan with a valid orchestrator signature declares tests; unsigned plans and non-delegated features declare nothing and are unblocked by their final test.
- **Unblock:** run `scripts/pruebas.py mirar --rama <branch>` before the final test (or before integrating a fix without a plan). Restore tests no request justifies. For the rest, another agent who did not edit them reads each diff and reports `prueba tocada:` lines (the final test worker, or a read-only `revisión de pruebas <branch>` reviewer for fixes without a plan); then run `scripts/pruebas.py destrabar --worker <ctx>`. Only when approved work cannot be met without changing a test, run `scripts/pruebas.py mirar --rama <branch> --pregunta '<reason>'`, send its exact subject and body as `pregunta:`, and after Denis answers `a`, run `scripts/pruebas.py destrabar --pregunta <msg_id>`. Each receipt covers that exact content: if the test changes again, repeat. Inside `aislado`, `mirar --rama` and `destrabar` go through the `freno` service.
- **Count:** `scripts/pruebas.py cuenta` prints blocked files grouped by path and previous content, split into `legítimas`, `restauradas`, `preguntas`, and `pendientes`. A stopped PR is not counted until you run `mirar --rama <branch>`.
- **When to revisit removing it:** at 30 blocked files or on 2027-02-28 (if fewer than 10, wait one more month), another agent rereads 10 unblocks: if none were restored or wrongly unblocked, propose removing the check; if more than 1 in 10 needed a question, adjust it.

### Integrity review

An optional second opinion before code reaches the main branch: Codex (`gpt-6.3-astra`, effort `high`) reads a read-only copy, without network, and compares the change with what was asked and approved. It looks for removed features, skipped requirements, faked results, swallowed errors and weakened tests. It covers all code of an accepted intent, and loose changes to the paths `freno` protects. It needs the `freno` hooks, the `codex` CLI and `repartir`, which reserves the quota before each run.

- **Modes, per repository:** `apagado` (off, the default), `ensayo` (records what it would have stopped) and `freno` (stops the integration; loose fixes only with `--sueltos`).
- **Turn it on:** `python3 <scripts>/integridad.py pedir modo ensayo` prints a question; send its exact subject and body as `pregunta:` and, once answered `a`, run `integridad.py habilitar --pregunta <msg_id>`. `pedir modo freno` is refused until a trial passes: six cases run with `integridad.py ensayo --caso <file>` that include four seeded faults, at least three of them detected and no false critical finding. `--sueltos` also needs quota use measured in that trial.
- **Unblock:** run `integridad.py correr --rama <branch>`. A confirmed critical finding stays blocking until a later pass sees it fixed, another non-Codex agent disproves it and Codex withdraws it (`refutar`), or the owner accepts it (`pedir aceptar <k>`). Without quota, wait, or ask the owner to skip that change (`pedir saltear --rama <branch>`). A failed or incomplete run does not count.
- **Cost:** estimated before any trial at 23 to 52 % of a ChatGPT Plus weekly Codex quota for the author's pace of work. `integridad.py cuenta` shows what it actually used and found. In `freno`, every 20 closures or four weeks it asks to be evaluated (`evaluar`).
- **Turn it off:** `pedir modo apagado`, answered and applied the same way. Off, the gate lets everything through. Its record is `integridad.jsonl` in the control folder of the repository.

## Product questions

For a 20-question trial, pure product decisions (choices a user notices that no data, measurement, or cost settles) are sent through `scripts/preguntar-producto` instead of `orca orchestration send`. The script validates that each option brings its own argument without recommendation marks, shuffles the option order, logs the agent's preferred option and reason locally before sending, and keeps both out of the message until you ask for them. If you reply asking what the agent would do, the agent re-asks with `--reemplaza <msg_id> --decir-preferida`, keeping the same options and order so both messages count once. Rephrasing or forwarding a product question uses `--reemplaza` too (through `scripts/sin-eco` for the supervisor). Other questions keep their `(recomendada)` mark, and answering "todas las recomendadas" leaves product questions open while telling you how many remain.

## Unsent questions

A `Stop` hook (`scripts/sin-mandar`) keeps a question for you from ending a turn without reaching the panel. It ships with the `project-supervisor` plugin; the standalone plugins have no hook.

It acts only in the tabs of the flow, in a repo with a supervisor: the supervisor's and those of orchestrators that have not sent `cierre`. It does nothing in workers, subagents, SDK or loose sessions, or during `turno-noche`.

**What counts as a question,** in the final text of the turn:

- every sentence with `?`, rhetorical ones included, outside code and quotes (a `?` inside a URL does not count);
- these requests, with or without `?`, in any case: `decime`, `avisame`, `confirmame`, `contestame`, `respondeme`, `necesito tu`, `necesito que`, `falta tu`, `espero tu` and `esperando tu`; the last five do not count right after `no` («no necesito que…»);
- these orders, only with their accent and only at the start of a sentence or list item, or after a comma, a colon or «y»: `corré`, `corrélo`, `corrélos`, `ejecutá`, `abrí`, `entrá a`, `entrá al`, `entrá en`, `tocá`, `pegá` and `hacé clic`.

A question is in the panel when an open one has the same text, or the line carries the `msg_…` of an open one. If both have inline code, that code must be identical, including case and characters such as `_` and `*`. One you answered with free text no longer counts: the panel hides it.

**What happens otherwise.** The agent gets the turn back once, with the sentence and the command to send it as `pregunta:`. A supervisor that repeats an answered question also gets the answer. If the agent ends the turn again without sending it (whether it repeats the question or not, or even if it cites another open question), the turn ends and the panel shows a tab notice without the question's text, which goes away when the tab goes back to work. Sending a question after the block clears the pending notice, even if two sentences were blocked, as long as the final text does not add a new unsent one; otherwise, repeating every blocked sentence with it in the panel clears it. Unsent questions added after the block need their own send, one more for each later turn end that adds any. If the hook cannot check the panel, the turn ends and the tab says so. The panel also shows a notice for a flow tab stopped at a permission or auto mode prompt, without the command or file.

**Where it records.** Neither file holds the text of a question:

- `~/.local/state/supervisar/sin-mandar.log`: one line per turn with questions, or that it failed to check (time, session, role, run, outcome, count, duration).
- `~/.local/state/supervisar/avisos-pestana/<terminal>.json`: one file per tab, read by `scripts/estado`, storing SHA-256 hashes of blocked sentences (never their text).

**Removing it.** Delete the `sin-mandar` entry from the `Stop` hooks in the plugin's `.claude-plugin/plugin.json`, update the plugin in each profile and open new sessions. `pregunta:`, the panel's questions and `estado` keep working. Both paths above can then be deleted.

## Question channels

Orchestrator questions notify you through any enabled channels. You can enable several or none:

- **`panel`** — the supervisor's dialog on the PC.
- **`bot`** — Orca's `Supervisor` bot.
- **`telegram`** — the Telegram bot.

Open the three-dot menu next to **Actualizar** in Orca's **Preguntas pendientes** panel to turn each channel on or off and check delivery. In the supervisor chat, say "use the bot" to leave only that channel enabled, or "turn Telegram on/off" to change only Telegram. If you do not name a channel (for example, "estoy afuera"), the supervisor asks which one you want. You can also use `scripts/canal <canal>`, `scripts/canal prender <canal>` or `scripts/canal apagar <canal>` from the skill directory, or the equivalent `/canal` commands in Telegram.

The switches apply globally across all projects and Claude Code profiles (`claude` and `claude-personal`) and persist in `~/.local/state/supervisar/canales.json`. Before the first change, the old `canal` file supplies the initial selection; if absent, `panel` is the default. After migration the old file is kept at `panel` for compatibility. If an older skill changes it, `canal` and the menu warn; the saved switches still apply. An invalid channel state disables notifications and makes `canal` exit with code 4. Run `canal <channel>` (or tell the supervisor «usá X») to recover with only that channel enabled.

- The supervisor opens `AskUserQuestion` dialogs only if `panel` is enabled. Questions (`pregunta:`) never trigger push notifications; `cierre:` notifications continue across all channels.
- The Orca panel always shows all open questions and conflicts, even with all switches off.
- When enabling the bot or Telegram, new questions become eligible immediately. Earlier open questions are offered for that activation: choose **Sí** to send those still open once, or **No** to skip them. Without an answer they remain pending; turning the channel off expires the offer. Answer in the chat where it was offered or in the panel menu. Turning a channel off stops new notifications and retries, while previously published questions can still be answered.

Run `supervisar/skills/supervisar/scripts/canal` without arguments (or `/canal` in Telegram) to list enabled channels and their delivery status. The panel always delivers; `bot` checks for an open Home chat of the bot named `Supervisor` (even if `botName` is changed); `telegram` checks for a recent heartbeat (within 3 minutes) with contract 2. A running old Telegram service must be restarted to deliver.

> **Updating together:** After pulling `main`, update the marketplace and `supervisar` skill/plugin in both profiles (`claude` and `claude-personal`), update Orca with `orca plugin update ranteck.supervisar-orca --json` (or `orca plugin update --all`), and run `systemctl --user restart supervisar-telegram`. Refresh the configured skill path if it changed and open new supervisor sessions so they load the switches.

## Telegram questions

You can receive open supervisor questions and answer them from Telegram without opening Orca remotely. The service only publishes new questions when `telegram` is enabled.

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

From the configured private chat (`chat_id`), `/canal` reports the enabled channels and delivery status, `/canal <panel|bot|telegram>` leaves only that channel enabled, and `/canal prender <canal>` or `/canal apagar <canal>` changes just one switch. These commands work even when Telegram is disabled; messages from any other chat are ignored. When Telegram is enabled from this chat, use the **Sí** or **No** buttons to decide whether to send earlier open questions. You can also answer a pending offer with `/canal anteriores <canal> <id> si|no` using the activation ID from `/canal`.

If you manually delete a Telegram message for an open question, the bot will leave it deleted until the question changes.

> **Security:** Anyone with access to that Telegram account can answer orchestrator questions, so enabling Telegram two-step verification is strongly recommended. Never store the bot token in the repo, environment variables, or unit files; in Claude Code, `Read(~/.config/supervisar/telegram.toml)` and `Edit(~/.config/supervisar/telegram.toml)` are blocked via `permissions.deny` in each profile's `settings.json`. A shell command such as `cat` can still read the file.

## Channels as connectors

The channels are different connectors of one product: the panel, the Orca `Supervisor` bot, Telegram, and the supervisor session itself (called "Duet" when you use it from the phone through the Claude app or Remote Control). They follow the same notification contract and share the saved channel state. Which channels get notified is covered in [Question channels](#question-channels), and Telegram's setup in [Telegram questions](#telegram-questions).

### The contract

1. **Show the open questions.** The source of truth is the orchestration inbox, as `scripts/estado` reads it. A connector never keeps its own list.
2. **Answer through the existing path.** Send the exact option label (or `a) <your text>`) with `scripts/responder --id <msg_id> --canal <name> --proyecto <dir> --body ...`, never with `orca orchestration reply` directly.
3. **Record the channel.** `responder` appends `{reply_id, canal}` to `<git common dir>/supervisar/respuestas.jsonl`, and `metricas` reads it for "replies by channel".
4. **Hide answered questions.** Re-read `estado` before showing or answering, and drop anything no longer open (answered elsewhere, closed, changed).
5. **Report when it cannot deliver.** `canal` reports `entrega: sí|no|sin verificar` for each enabled channel; a connector surfaces a failed or unconfirmed send while enabled.

### How each connector meets it

| Connector | Code | Show / hide | Answer and record | Reports failures |
| --- | --- | --- | --- | --- |
| Panel | `supervisar-orca/src` (TypeScript) | Reads the `estado` data; always shows all questions | `sendPanelResponse` runs `responder --canal panel` | Shows «Respuesta sin confirmar» (`panel.tsx`) |
| Bot (`Supervisor`) | `supervisar-orca/src/bot*.ts` | Relays eligible questions without a sent mark or linked chat item while `bot` is enabled | Same `sendPanelResponse`, with `--canal bot` | Shows «Envío sin confirmar» while the bot has not confirmed the item; `canal` checks for an open Home chat. Turning the bot off hides its notices; after reactivation, an earlier unconfirmed send may require an explicit retry if sending earlier questions was accepted. |
| Telegram | `scripts/telegram` (Python service) | Publishes eligible open questions from `estado --json` while `telegram` is enabled; re-reads before answering and replies «Pregunta <reason>.» for closed ones and «La pregunta cambió.» for changed ones | **Exception, by design:** it has no terminal, so it calls `orca orchestration reply --from run:<supervisor>` itself instead of `responder`; nothing goes to `respuestas.jsonl`, and `metricas` recognizes `telegram` from that `--from` | Replies «No se pudo confirmar la respuesta en Orca.»; `canal` checks the service heartbeat (under 3 minutes, contract 2) |
| Duet (supervisor session) | `supervisor.md`, step for `pregunta:` | Shows the question with `AskUserQuestion` only while `panel` is enabled | `responder --canal supervisor` | Warns once per enabled external channel when `canal` reports `entrega: no` or `sin verificar` |

`scripts/canal` stores the switches and activation details in `~/.local/state/supervisar/canales.json`. Each connector checks that state before notifying; the supervisor session consults `canal`. An external connector admits new questions from its activation time and earlier open questions only after explicit approval.

### Adding a connector

1. Read open questions from `scripts/estado --json`, not from your own store.
2. Answer with the exact option label through `scripts/responder`, so the reply goes out the same way as the others.
3. Add your name to `CANALES` in `scripts/responder` and to `CANALES_REGISTRO`, `CANALES_DENIS` and `ORDEN_CANALES` in `scripts/medidas.py`, so the answer is recorded and counted as a reply from you.
4. Re-read `estado` before publishing or answering, and hide questions that are no longer open.
5. Report a failed or unconfirmed send to the person, and give `canal` a way to check delivery.
6. If it should be selectable, add the name to `CANALES` in `scripts/canales.py` and its delivery check to `verificar_entrega` in `scripts/canal`; enforce the activation and earlier-question rules.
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
