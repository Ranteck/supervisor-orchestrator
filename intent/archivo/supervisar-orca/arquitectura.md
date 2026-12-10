# Arquitectura propuesta: `supervisar-orca`

Consulta de diseño a Fable 5.2 (solo lectura), 2026-12-03, sobre Orca 1.4.287. Es un insumo para
el spec, no un artefacto aprobado. Las citas `ref X.md:N` salen de
`orca skills get orca-plugin-authoring --reference references/X.md`; `SKILL:N` es
`skills/supervisar/SKILL.md` en `main` de ese día.

## 1. Componentes y flujo
- `src/protocolo.ts` (puro): fila de bandeja → `alta | pregunta | decisión | cierre | re | otro`.
  Ignora asuntos fuera del protocolo (en la bandeja real hay "Plugin de Orca", "idea de…").
- `src/abiertas.ts` (puro): mensajes → preguntas abiertas y conflictos.
- `src/vigia.ts` (puro): `evaluar(snapshot, ahora) → Hallazgo[]` con las 5 reglas.
- `src/fuentes.ts`: único módulo que llama a Orca y arma el `snapshot`.
- `src/worker.ts`: `export default function activate(orca)` (ref recipes.md:22-25). Escucha
  `agent.status.changed`, responde `orca.panels.handle('pendientes')` y empuja con
  `orca.panels.post` (ref recipes.md:15-17).
- `src/panel.tsx`: panel `components`; solo `plugin.request` y `plugin.on`. Un panel no puede
  escribir en terminales (ref authoring.md:51-52).

Flujo: evento o pedido del panel → `fuentes.snapshot()` → parser → `abiertas` + `vigia` → panel,
barra de estado y despertar.

## 2. Datos sin estado propio
**Supervisores de cada repo.** `project.list` (`workspace:read`, ref host-api.md:118) da la ruta
de cada repo; el supervisor vigente es el de `<git-common-dir>/supervisar/run` y `terminal`
(SKILL:9-12). No sirve `run-list` por `objective == "supervisor"`: devuelve supervisores viejos.

**Bandeja.** Una sola terminal por lectura (`terminal.create` con `command`, `terminal.read`,
`terminal.close`; ref host-api.md:124-127,140) que imprime los dos archivos de cada repo y
`orca orchestration inbox --limit 500 --json --full`. Sin `--terminal` ni `--run` lista todos
los buzones; `--full` trae `from_handle`, `to_handle`, `thread_id`, `read`, `created_at`,
`sender_pane_key`.

**Pregunta abierta** (SKILL:43-47): `pregunta:` con `to_handle == run:<run del archivo>`, salvo
que exista un `decisión: <id>` a ese run, un mensaje con `thread_id == id` (el `Re:` queda en el
run del orquestador con ese `thread_id`) o un `cierre:` posterior del mismo `from_handle`. Dos
respuestas distintas van como fila "conflicto". La parte de `orca search` (respondida en la
pestaña sin `decisión:`) no se reproduce sin IA: esas quedan en el panel.

**Estados.** `workspace.list` más `agents.list({workspaceId})` (`state`, `stateStartedAt`,
`terminalId`, `title`; ref host-api.md:106-107,116-117), y después el evento
(ref events.md:13-14). Títulos con `terminal.list` (ref host-api.md:136-137).

**Las 5 condiciones**

| Condición | Criterio |
| --- | --- |
| Inactiva que espera | `state ∈ {blocked, waiting}` ("needs a person", ref events.md:13) y `ahora - stateStartedAt ≥ umbral` (setting, 15 min). Con pregunta abierta suya, me espera a mí; con un `Re:` de `created_at > stateStartedAt`, tiene que moverse. |
| Dos supervisores | Dos o más pestañas `sup-<repo>` con agente, o una `sup-<repo>` distinta de la del archivo `terminal`. |
| Orquestador huérfano | Último `alta:` de un intent con `to_handle ≠ run:<archivo run>` y su pestaña viva; o dos `from_handle` vivos en el mismo run de alta. |
| Traspaso | Mensajes a `run:<sup>` con `read == 0` más viejos que el umbral y el supervisor vivo sin trabajar; o dos mensajes con el mismo `thread_id` y distinto `from_handle`. |
| Entre proyectos | `from_handle` es la pestaña o el run de un supervisor y `to_handle` es el run de otro repo. |

No hay evento de tiempo y "an idle worker stops" (ref recipes.md:24). Un
`contributes.statusBarItems` mantiene vivo el worker (ref host-api.md:110): sirve de contador
"N preguntas" y permite un `setTimeout` al próximo vencimiento, recalculado con `agents.list` al
activar.

## 3. Despertar
- API: `terminal.sendText({terminalId, text, enter: true})`, solo worker, `terminal:send`
  (ref host-api.md:76-77).
- Texto, una línea: `vigía: <condición> · <evidencia con msg_id> · si ya está resuelto, ignorá
  esto`. Al supervisor: `vigía: orq-<slug> espera hace 17 min por msg_x; avisale a Denis`.
- Nunca escribir en una pestaña `working` ni `blocked`: `blocked` puede ser un diálogo de
  permisos y el Enter lo contestaría. En ese caso se despierta al supervisor.
- No despertar dos veces: clave `(condición, causa)`, con la causa un `msg_id` o un par
  pestaña+run, nunca `stateStartedAt`. Se borra cuando la causa desaparece.
- El despertar no cuenta como actividad: ninguna regla mira "última actividad", y la clave por
  causa evita el rebote aunque cambie `stateStartedAt`. El panel muestra "espera desde" con el
  `created_at` de la pregunta.
- El worker filtra los `terminalId` de sus propias terminales de bandeja y lee como mucho una
  vez por minuto, con debounce de 5 s.

## 4. Repo, tests y versiones
```
orca-plugin.json   # trusted-worker; main, panels, events, statusBarItems, settings
src/{protocolo,abiertas,vigia,fuentes,worker}.ts  src/panel.tsx  src/protocol.ts
test/{protocolo,abiertas,vigia,worker,panel}.test.ts
test/fixtures/     # bandejas reales sin datos sensibles
```
- Tests: tablas sobre `evaluar()` con una fixture por condición, su caso negativo y "ya
  despertado". El worker con `mountWorker` y `mockHost`, afirmando
  `callsOf('terminal.sendText')` y `refusals == []` (ref workflow.md:240-257); corre con
  `orca plugin test`.
- Sin build ni `node_modules` (ref authoring.md:54-62).
- Versiones: `supervisar` publica ejemplos dorados de los cuatro mensajes; el plugin los copia
  como fixture y declara `PROTOCOLO = n`. El catálogo de Orca se arma con
  `orca plugin release-entry` (ref plugins.md:193-195) y el marketplace fija la versión de
  `supervisar` con el mismo `n`.

## 5. Decisiones abiertas (recomendación de Fable)
1. Marca de "ya desperté": `orca.storage` (`storage:own`) solo para esas claves. En memoria
   repite el aviso en cada reinicio del worker.
2. Bandeja por terminal (probada) en vez de `node:child_process` (no documentado). Costo: una
   pestaña que aparece ~2 s por lectura; hay que elegir el workspace.
3. Respuestas dadas en la pestaña sin `decisión:` quedan en el panel; aceptarlo (SKILL:148).
4. Permisos nuevos: `agent:read` para el evento (ref events.md:13) y el ítem de barra de estado.
5. Ventana global de 500 mensajes: si se llena, el panel muestra "bandeja truncada".

## Supuestos sin verificar
- Que el `terminalId` del plugin sea el handle `term_…` del CLI, y `paneKey` igual a
  `sender_pane_key`.
- Que `<ruta del proyecto>/.git` sea el git-common-dir.
- El esquema completo de `orca-catalog.json` (solo se vieron `releases` y `source.path`).
- El piso de `engines.orca` para `project.list` y `terminal.list` (host API 1.7).
- Que `terminal.create` dispare eventos de agente.

Riesgo principal: el Enter de `sendText` sobre una pestaña con un diálogo abierto.

## Verificación 2026-12-05: evento de mensaje nuevo (Orca 1.4.291)
Pedido por el supervisor (`msg_84a378b125c9`). Fuente: `orca skills get orca-plugin-authoring
--reference references/events.md` y `references/host-api.md`, sección Hooks.

- Confirmado: los eventos de worker son `workspace.created|removed|changed`,
  `agent.status.changed` y `editor.typography.changed`. No hay "llegó un mensaje".
- Lo que ya lo cubre con `agent.status.changed`, sin probar en un plugin dev:
  - el emisor de una `pregunta:` termina su turno por protocolo (SKILL paso 2) y cambia a
    `waiting`/`done`;
  - si el receptor está vivo, Orca le escribe "You have N orchestration message" y pasa a
    `working` (observado en esta sesión, 2026-12-05 10:49).
- Hueco: un mensaje de un emisor que sigue trabajando, con el receptor muerto o quieto, espera
  al próximo evento de cualquier pestaña o al vencimiento programado.
- Alternativa sin revisión periódica ni bot: el hook `agent.tool.after` (desde 1.4.248, solo
  observa, Orca no lo espera) ve cada tool call de los agentes en terminales de Orca; filtrando
  `orca orchestration send|reply` da el instante exacto del envío. También
  `agent.prompt.before` con `inputKind: "orchestration"` marca la entrega al receptor, pero frena
  la escritura mientras decide (2 s por plugin). No hooka agentes en SSH o WSL.
- Decisión (Denis, `msg_77ac7acde27c`): opción b, solo `agent.status.changed`; REQ-5 no cambia.
- Event listener de mensaje nuevo (nota de Denis): `orca.events.on` no tiene uno en 1.4.291.
  Alternativas sin revisión periódica ni bot, si el hueco molesta en el uso:
  - `orca orchestration check --run <run del supervisor> --peek --wait --timeout-ms <n>` bloquea
    hasta que llega un mensaje a ese buzón. Con `--peek` no consume lo que debe leer el agente
    (nunca `--ack`). El plugin lo correría en una terminal propia por supervisor, que queda
    abierta mientras espera.
  - Los hooks `agent.tool.after` (envío: filtrar `orca orchestration send|reply`) y
    `agent.prompt.before`/`terminal.send` con `inputKind: "orchestration"` (entrega).

## Evaluación de bots de Orca 2026-12-05
Pedido por Denis vía supervisor (`msg_ecd13596c1fb`), con el análisis de Fable del 2026-12-04
(`msg_594477c996ba`, Orca 1.4.290). Comprobado hoy en 1.4.291: `orca bot list` muestra
`bot:Supervisor` (claude, 1 chat, sin vínculos); `--type status` no despierta a un bot y
`question`/`handoff` sí (`orca bot --help`). Lo demás sale del análisis de Fable, sin probar.

| Parte del intent | Con un bot por proyecto como supervisor |
| --- | --- |
| Panel de preguntas | Activity inbox (1.4.288, experimental) junta los "Needs you" de los bots, también en el celular. Sin probar si una `question` de un orquestador aparece ahí. |
| Vigía (a): pestaña que espera 15–20 min | No lo cubre: "Look around" corre "a few times a day", por defecto cada 4 h de 8 a 20 en días hábiles, y usa el plan del agente (docs, `bots/index.mdx`). Sigue haciendo falta el plugin. |
| Vigía (b)–(e): supervisores que se pisan | Los evita la dirección fija `bot:<nombre>`: no hay dos vivos ni traspaso de supervisor. |
| Restricción raíz "no compacto" | Que el chat del bot se compacte solo lo dijo el bot (2026-12-05), sin fuente oficial. Se rota con `orca bot new-chat` (`--help`), que haría de traspaso. |
| Cuenta por sesión (`claude`/`claude-personal`) | Se pierde: el bot usa la cuenta elegida en Orca. |
| Skills y hooks de `supervisar` en el bot | Sin probar (Fable: deberían cargar, por el código de la app). |

Lectura: el bot resuelve la identidad del supervisor, pero no el problema que abre este intent
(una pestaña que espera horas sin que me entere), y choca con dos restricciones vigentes. Con el
bot, el plugin quedaría reducido al vigía (a) y quizás al panel; sin el bot, sigue completo.

### Bandeja "Needs you" vs panel de preguntas
Pedido por Denis vía supervisor (`msg_9027bedf11b9`). Fuente: notas de versión de Orca 1.4.288 y
1.4.291 (`gh release view -R stablyai/orca`); "sin probar" donde no hay fuente.

| Qué | Activity inbox (bots) | Panel del plugin (spec) |
| --- | --- | --- |
| Qué junta | "Every Needs you from all your bots" (1.4.288); no las `pregunta:` de supervisores en pestañas. | Las `pregunta:` sin respuesta de los supervisores de todos los repos (REQ-1). |
| Varios proyectos | Sí, si cada proyecto tiene su bot. | Sí. |
| Celular | Sí: se sincroniza entre dispositivos, se responde desde la fila y sale en el ícono de la app (1.4.288, 1.4.291). | No; Denis dijo que no hace falta. El aviso al celular lo da el supervisor por el Remote Control. |
| Respuestas viejas | El bot las rechaza (análisis de Fable, sin probar). | Marca conflicto cuando hay dos respuestas distintas (REQ-2). |
| Remote Control de Claude | Sin probar: el chat de un bot es un chat de Orca, no una sesión de Claude Code. | No aplica: el panel vive en Orca; el Remote Control lo usa el supervisor. |
| Estado | Experimental, se activa en Settings → Experimental → Activity Center. | A construir. |

Lectura: hoy se complementan, porque cada una ve una fuente distinta. La bandeja reemplaza al
panel solo si los supervisores pasan a ser bots (opción c de `msg_7cf7ce5dd4cf`).

### Respuestas del bot Supervisor 2026-12-05
`bot:Supervisor` respondió al supervisor (`msg_93e3ae1cd009` y su agregado `msg_722e7daa58df`)
en `msg_d4a6012d4dd0`, que reemplaza a `msg_90641ca71310`. Marca [V] lo que verificó y [I] lo
que infiere; no lo comprobé aparte.

- **Contexto del bot:** no arranca limpio en cada despertar: sigue en el mismo Home Chat, que se
  compacta al llenarse; solo `bot new-chat` arranca de cero [V]. Con un solo chat, ~90
  despertares por día de 2–5k tokens serían 200–450k tokens y varias compactaciones que mezclan
  intents [I].
- **Un chat o item por intent:** `send --to bot:Supervisor --chat new --subject '<intent>'` o
  `send --item <n>` separan cada intent [V en la ayuda, sin probar]; serían 15–100k tokens por
  chat y por día, sin compactar en el día [I]. El estado se reconstruye en cada despertar desde
  inbox, task-list e items, como el paso 6 de `supervisar`.
- **"Te necesita":** `bot item set --status needs-you --ask … --option …` muestra la pregunta con
  botones y la respuesta despierta al bot, que la pasa con `reply --id` [V en sus reglas, sin
  probar; tampoco desde el celular]. Si cada `pregunta:` termina ahí, el panel podría sobrar [I].
- **Listener:** no hace falta para los mensajes: un `send --to bot:Supervisor --type question`
  despierta al bot solo [V]. Los mensajes a un `bot:` no salen en `orchestration inbox` [V], así
  que el resumen tendría que leer los chats o items del bot [I].
- **Orquestadores callados:** ningún mensaje los delata; sigue haciendo falta el vigía con
  `agent.status.changed` [V en los tipos, sin probar]. El plugin no puede mandar un mensaje de
  orquestación ni despertar a un bot [V con grep, no exhaustivo]; el aviso quedaría en el panel o
  iría por una automatización con `webhook.call` [I].
- **Lo que se pierde con un bot general:** resumen, filtro de avisos, "Para cerrar" y traspaso al
  30 % viven hoy en la pestaña del supervisor; el bot tendría que cargar `supervisar` o una skill
  propia [I].

Lectura: el bot como supervisor general cambia a dónde escriben los orquestadores y deja al
plugin solo con el vigía; los orquestadores callados no se resuelven sin el plugin. Choca con lo
aceptado: el intent raíz (un supervisor por proyecto), "Fuera de alcance" de este intent (bot en
el uso diario) y REQ-8. Reemplaza a las preguntas `msg_7cf7ce5dd4cf` y `msg_cbdf13600501`.

## Experimento del bot (borrador, 2026-12-06)
Denis eligió b en `msg_cffb37c82d17`: primero el experimento y el plan después. Se prueba con
`bot:Supervisor`, en chats e items nuevos, sin tocar su Home Chat. Lo corre el orquestador desde
su pestaña; cada prueba anota qué se vio, sin inferir.

| # | Qué se prueba | Cómo | Necesita a Denis |
| --- | --- | --- | --- |
| 1 | Chat por intent | `send --to bot:Supervisor --type question --chat new --subject 'exp supervisar-orca'`; ver si el envío devuelve el id del chat y si sale en `orca bot chats --bot Supervisor`; mandar un segundo mensaje con `--chat <id>`. | No |
| 2 | La vuelta | El bot responde con `orchestration reply --id`; ver si despierta la pestaña del orquestador y si queda en algún inbox que lea el resumen. | No |
| 3 | Skills, hooks y cuenta | Pedirle al bot, en ese chat, que diga si tiene `supervisar` y `handoff-clear`, qué contexto le inyectaron los hooks de SessionStart y qué `CLAUDE_CONFIG_DIR` usa. | No |
| 4 | Tokens por despertar | El bot corre `handoff-clear/scripts/contexto` antes y después de cada mensaje de prueba; con el volumen ya medido (~90 por día, 5–21 por intent) se estima el día de un chat y cuándo compactaría. | No |
| 5 | "Te necesita" | Pedirle un item para `supervisar-orca` con `item set --status needs-you --ask … --option …`; Denis responde una vez en la PC y otra en el celular; ver si la respuesta despierta al bot y si llega al orquestador con `reply`. | Sí: activar Activity Center (Settings → Experimental) y responder dos veces |

No se mide un día real de uso (habría que mandar al bot el tráfico de los orquestadores); la
prueba 4 lo estima.

### Resultados (2026-12-07)
Denis aprobó las 5 pruebas en `msg_c6d0dd90aa23`, con el bot en la cuenta claude-personal como
requisito. Chat del experimento: `chat:c83970f3-6047-43f8-916e-0021c71ca3f3`.

1. **Chat por intent:** `send --chat new` devuelve solo el `messageId` (`msg_eb51360987bc`), sin el
   id del chat. El chat aparece en `orca bot chats --bot Supervisor` como "your owner's agent: exp
   supervisar-orca", y de ahí sale el id. Un segundo envío con `--chat <id>` (`msg_95db356a0f2b`)
   cayó en el mismo chat: el bot vio la conversación previa. El Home Chat no se tocó.
2. **La vuelta:** la `reply` del bot despertó la pestaña del orquestador ("You have 1
   orchestration message") y quedó en el inbox del run del orquestador (`run:run_58bdc7cc5cb5`),
   que es donde el supervisor lee los `Re:`. El remitente figura como
   `orca_session_id:c83970f3-…`, no como pestaña, y el payload trae `botAnswer` con la indicación
   de que Denis ya ve la respuesta en la tarjeta del bot.
3. **Skills, hooks y cuenta:** la cuenta es la de claude-personal (max_5x; `accountUuid` y org
   iguales a `~/.claude-personal/.claude.json`): **cumple el requisito**. Pero el config dir no es
   `~/.claude-personal`, sino un perfil de Orca
   (`~/.config/orca/claude-profiles/b3b285b3-…/home`):
   - skills, hooks, plugins, agents y projects son symlinks a `~/.claude`; tiene `supervisar` y
     `handoff-clear`;
   - su `CLAUDE.md` importa `~/.claude/CLAUDE.md`, igual al de `~/.claude-personal` (mismas
     reglas);
   - su `settings.json` es propio y difiere del de claude-personal: no tiene `claude-mem` ni
     `testing-handbook-skills`, suma hooks de otros eventos (Stop, UserPromptSubmit,
     PostToolUse, etc.), corre Opus en effort `xhigh` (claude-personal: `high`) y tiene
     `permissions.defaultMode: auto`.
   - En SessionStart recibe: REMEMBER (`.remember/`), Ponytail, los output styles y
     `using-superpowers`, y la instrucción de Serena.
4. **Tokens por despertar:** el chat nuevo arrancó en 8 % y quedó en 9 % tras el primer mensaje,
   que tuvo varias herramientas. El segundo (un alta simulado, sin acción) llegó en 10 % y terminó
   en 10 %. El script redondea a 1 %, así que cada despertar cuesta entre 5k y 10k tokens.
   Estimación con ~90 mensajes por día: un chat único sumaría 450k–900k por día y llegaría al
   30 % del supervisor con 25–45 mensajes. Un chat por intent (5–21 por día) sumaría 105k–290k
   por día, más los ~80k de arranque. Sin medir: un día real de uso.
5. **"Te necesita":** el item #2 tenía dos preguntas (PC y celular) con un solo Enviar. Denis
   respondió "Sí, PC" a las 00:41 y Orca omitió la otra ("they skipped the rest of that set"):
   un item con varias preguntas se responde de una vez, no una parte en cada dispositivo
   (`msg_61e2e6bb13dd`). El bot repuso la del celular sola (evento e9). Denis la respondió desde
   el celular a las 12:10, después de apagar y prender la PC. En los dos casos la respuesta
   despertó al bot (mail de `orca:items`) y llegó con `reply` al inbox del run del orquestador
   (`msg_b9aaf9997fd8`, `msg_4428319e3b2e`). Ni el mail ni `bot item show` dicen desde qué
   dispositivo vino. La del celular despertó al bot con la sesión reanudada, en el mismo chat.

### Después de apagar la PC (2026-12-07, visto por Denis)
- Sobrevivieron: el item "Te necesita", que se vio y se respondió en el celular; el chat del bot;
  su revisión (a las 12:01 su "Sugerencias" listó las decisiones pendientes de todos los
  proyectos); los runs y sus inbox, con las preguntas pendientes.
- No sobrevivieron: las pestañas. Cada orquestador se relanzó con un prompt armado a mano
  (`run-use --id`, run del supervisor, estado), en una sesión nueva, sin la conversación previa.
- La ventana del bot es de 400k, no de 1M: el Home Chat está en 208k (52 %). Con eso cambia la
  estimación de la prueba 4: si vale el mismo umbral del 30 %, son 120k; con ~80k de arranque
  quedan 40k, de 4 a 8 despertares. El Home Chat ya lo pasó.
- Rotar el contexto (solo por `--help`, sin probar): el bot puede abrirse un chat nuevo con
  `send --to bot:Supervisor --chat new --type handoff` ("All three work for your own bot too").
  Pero el correo sin `--chat` sigue cayendo en el Home Chat.
- Rotar el Home Chat (corregido 2026-12-07, verificado por el supervisor en `msg_03a8cc983260`):
  `orca bot new-chat [--bot <name>]` arranca un Home Chat nuevo. El bot olvida la conversación,
  conserva `SOUL.md` y `MEMORY.md`, y el chat viejo queda en el historial. No figura en la lista
  de `orca bot --help`; solo sale con `orca bot new-chat --help`. Su nota: "Run from a bot's Home
  Chat it starts that bot's, once its owner asks". Sin probar: si "once its owner asks" exige
  que Denis lo pida cada vez o alcanza un permiso dado una vez, y si `--bot <name>` desde la
  pestaña de un supervisor lo rota sin preguntar.

### Registro de sesiones (propuesta de Denis, evaluada con Fable 5.2, `msg_ad9203e1e01f`)
Denis propone que el bot o el supervisor lleve un registro (json, md o similar) de qué sesión es
cada una y qué hace. Choca con el paso 6 de `supervisar` ("no guardes notas propias").
- A favor del paso 6: al reiniciar sobrevivió lo que vive en Orca (runs, inbox, items, chats) y
  falló el único estado propio sobre sesiones, el archivo `terminal`, que quedó apuntando a una
  pestaña muerta. Un registro propio habría listado las mismas pestañas muertas.
- A favor de Denis: faltó un dato. El `alta:` trae intent, proyecto, rama y run, pero no con qué
  sesión de Claude ni con qué perfil se retoma; por eso los prompts se armaron a mano y nadie
  retomó su conversación.
- Recomendación: que el inbox sea el registro, sin archivo propio.
  - El `alta:` suma `· sesión: $CLAUDE_CODE_SESSION_ID · perfil: <binario>`.
  - Toda sesión nueva manda alta, también tras un traspaso (hoy solo en la mudanza), y el paso 4
    ya toma el alta más reciente del run en vez de adivinar «posible traspaso».
  - El resumen suma "Sesiones", que se arma al pedirlo: por alta sin `cierre:`, su intent, avance,
    si la pestaña vive y el comando para relanzarla (`<perfil> --resume <sesión>` en su carpeta;
    si falla, sesión nueva con `run-use --id <run>`).
- Verificado: `handoff-clear/scripts/contexto` ya lee `CLAUDE_CODE_SESSION_ID`, y existe
  `claude --resume <id>`. Sin probar: `--resume` de una sesión que murió al apagar, y que el
  alta tras un traspaso no dé duplicados u orquestadores huérfanos falsos. Costo: un mensaje más
  por traspaso.

### Conclusión del experimento
- **Supervisor de supervisores con contexto propio: no.** Tiene 400k de ventana, ~80k de arranque
  y 5–10k por despertar; el Home Chat ya va en 52 %. Además `contexto` fija la ventana en 1M
  (`VENTANA = 1_000_000`): en el bot su "30 %" son 300k, el 75 % real, y el traspaso no saltaría.
  Sigue un supervisor por proyecto. **Corregido:** el Home Chat sí se rota con `orca bot
  new-chat` (ver arriba), así que el contexto deja de ser un impedimento si el bot puede rotarlo
  solo; ver "Supervisor por proyecto como bot".
- **Relé sin memoria hacia el celular: posible.** Es lo único que el experimento mostró que nada
  más da: "Te necesita" se ve y se responde en el celular, sobrevive al apagado y vuelve con
  `reply` al run. Tiene que cumplir las tres condiciones:
  1. nada cae en el Home Chat: todo envío al bot lleva `--chat <id|new>` o `--item <n>`;
  2. el bot no guarda nada entre despertares (`pregunta:` → item → `reply --id`);
  3. baja el arranque: con ~80k, un chat por pregunta son ~90k; hace falta un perfil del bot
     recortado y volver a medir. Si no baja, el bot queda afuera.
- Usar el bot como relé contradice "Fuera de alcance" del intent (bot en el uso diario): necesita
  enmienda con OK de Denis.

### Supervisor por proyecto como bot (revisión 2026-12-07, `msg_03a8cc983260`)
- **Rotación como traspaso:** `new-chat` haría para un bot lo que `handoff-clear` hace para una
  pestaña, y encaja con el paso 6: el supervisor reconstruye todo de las fuentes, así que olvidar
  la conversación no pierde nada. La dirección (`bot:<nombre>`) no cambia al rotar, que es lo que
  pide el intent raíz para el traspaso del supervisor. Falta saber si el bot o el supervisor lo
  pueden correr sin que Denis lo pida cada vez (ver la nota de la ayuda arriba).
- **Cada cuánto rotaría** (400k de ventana, ~80k de arranque, 5–10k por despertar):
  - con traspaso al 30 % (120k): cada 4–8 despertares;
  - con traspaso al 50 % (200k): cada 12–24.
  Con 5–21 mensajes por día por intent y uno o dos intents vivos por proyecto, serían de 1 a 10
  rotaciones por día, y cada una paga de nuevo los ~80k de arranque.
- **Para usarlo hace falta:** un bot por proyecto (`orca bot create`, que Denis acepta una vez
  por bot); que `contexto` acepte la ventana de 400k; que los orquestadores escriban a
  `bot:<nombre>` en vez de `run:<id>` y que la `reply` del bot llegue a su run (ya probado en la
  prueba 2); y una enmienda de "Fuera de alcance" (bot en el uso diario).
- **Registro:** el bot ya trae `MEMORY.md`, que sobrevive a la rotación. Es estado propio y puede
  desincronizarse como el archivo `terminal`; sigue valiendo que el registro esté en el alta.

### Fuentes de lo dicho sobre bots (contraste 2026-12-07, `msg_5ab042cd371a`)
Pedido por Denis vía supervisor. Fuentes: docs oficiales de Orca en
`stablyai/orca/docs/site/content/docs/` (`bots/index.mdx`, `bots/security.mdx`, `activity.mdx`),
`orca skills get orca-cli --reference bots`, el `--help` de cada comando (Orca 1.4.292) y las
notas de versión. "Observado" es lo que vimos en el experimento; "sin fuente" es que la
documentación no lo dice.

| Afirmación | Fuente |
| --- | --- |
| `new-chat` arranca un Home Chat nuevo; el bot olvida la conversación y conserva `SOUL.md` y `MEMORY.md`; el viejo queda en el historial | `orca bot new-chat --help`, `orca bot chats --help` |
| "once its owner asks": si hace falta un pedido cada vez | Sin fuente |
| `new-chat` y `item` no salen en `orca bot --help` | `orca bot --help` |
| Los chats son por trabajo y la memoria pasa de uno a otro ("start a new chat for each job without repeating yourself") | `bots/index.mdx:42` |
| El chat del bot se compacta solo | Sin fuente (lo dijo el bot el 2026-12-05) |
| Ventana de 400k | Captura de Denis (UI del bot); sin fuente en docs |
| ~80k de arranque y 5–10k por despertar | Observado (prueba 4), con `contexto` fijado en 1M |
| La cuenta es la del agente con sesión iniciada en esa PC y gasta su plan | `bots/index.mdx:18`, `bots/security.mdx:16`; observado (prueba 3) |
| Perfil propio en `~/.config/orca/claude-profiles/` con `settings.json` distinto | Observado (prueba 3); sin fuente en docs |
| `--type status` no despierta a un bot; `question` y `handoff` sí | `orca orchestration send --help` |
| `--chat new` abre un chat titulado con `--subject`; sin `--chat` cae en el Home Chat | `orca orchestration send --help`, referencia `bots` |
| Varias `--ask` en un set: "each waits for its own answer" | `orca bot item set --help`. **Contradice lo observado** en la prueba 5: un solo Enviar y la segunda omitida ("they skipped the rest of that set", en el mail de `orca:items`) |
| Un set nuevo reemplaza las preguntas sin responder | `orca bot item set --help` |
| No se ve desde qué dispositivo vino la respuesta | Observado; sin fuente |
| Activity Center junta los Needs you de todos los bots y se sincroniza entre dispositivos | `activity.mdx`; notas de 1.4.288 y 1.4.291 |
| Los chats sobreviven a un reinicio de Orca en macOS y Linux | `bots/index.mdx:52`; observado tras apagar la PC |
| Look around: "a few times a day", por defecto cada 4 h de 8 a 20 en días hábiles; usa el plan; deja Sugerencias | `bots/index.mdx:123-125` |
| Memory upkeep: tras un día con chats nuevos, ordena `MEMORY.md` de noche, con Undo | `bots/index.mdx:126` |
| Un bot trabaja solo mientras su PC está prendida; Orca Cloud retiene pedidos de Slack, GitHub o Linear hasta un día | `bots/index.mdx:90`, `bots/security.mdx:17` |
| Reasignar un item a otro bot lo despierta; asignárselo a uno mismo no | `bots/index.mdx:66` |

Corrección: la respuesta del bot del 2026-12-05 ya decía "solo `bot new-chat` arranca de cero",
y la conclusión del 2026-12-07 la pasó por alto.

### Decisión de Denis: script que relee las fuentes de Orca (2026-12-07, `msg_0b5558a2ca5a`)
Denis descartó guardar el historial de sesiones en una SQLite propia, porque duplica lo que Orca
ya guarda. En su lugar, un script relee las fuentes de Orca y arma el estado o el resumen, para que
el supervisor (pestaña o bot) no gaste tokens en recordar: "me iría con el script que relea esa
base de datos. Más que nada para evitar que consuma tokens en el recordarlo. No importa si lo
tiene que relear."
- Lee solo por la CLI de Orca en JSON (`orchestration inbox`, `task-list`, `worktree ps`,
  `terminal list`, `bot chats`), no los archivos internos de Orca, que no son API pública.
- Va junto con el registro en el alta (sesión y perfil): el script toma de ahí qué sesión es cada
  una y cómo retomarla.
- Mantiene el paso 6 de `supervisar`: no hay estado propio, solo una lectura repetible.
- Choca con la restricción raíz "Es una skill, no una CLI"; el supervisor está pidiendo a Denis
  el OK para levantarla.
- Entra en el plan; antes hay que sumarlo a la spec aceptada, con OK de Denis.

### Prueba 6: rotación del Home Chat (2026-12-07)
Denis eligió b en `msg_157117a6df48` y aprobó la rotación con `new-chat`, corrida desde el bot.
Pedido al Home Chat: `msg_bd406aa29055`.
- Antes de rotar, el Home Chat estaba en "22 %" según `contexto`, que mide sobre 1M (~220k).
- **El bot no rotó** (`msg_fd49e2a4a925`): según sus reglas de Orca, corre `new-chat` solo cuando
  Denis se lo pide a él, nunca a pedido de otro, y la aprobación le llegó reenviada por un
  agente. Así se lee "once its owner asks" de `orca bot new-chat --help`. No lo intentó, así que
  no se sabe si la CLI lo habría rechazado. Le pidió permiso a Denis en su Home Chat.
- Consecuencia: ni el bot por su cuenta ni un supervisor pueden rotarlo como traspaso automático;
  cada rotación necesita que Denis la pida en el chat del bot.
- La rotación está pendiente de que Denis le responda que sí en el Home Chat.

### Criterio de Denis: Remote Control y dictado (2026-12-07, `msg_e40ef3ebf359`)
"Parte de la ventaja de esto es que lo corro con control remoto desde Claude y el bot de Orca no
tiene eso porque es otra función. Y la forma remota, por ejemplo, si quiero usar el dictado de voz,
es sí o sí utilizando Parakeet. Y la verdad que funciona muchísimo mejor el dictado de voz de
Claude."

**Corrección de Denis (`msg_bf4f119e3510`), que reemplaza a la conclusión que se sacaba de esa
cita:** "también es una limitación porque ver las tareas es muchísimo más cómodo hacerlo de la PC y
no del celular. Así que creo que esa limitación se podría aceptar." Que el chat del bot no tenga
Remote Control ni el dictado de Claude queda como **limitación aceptada** y no descarta al bot
supervisor. La prueba 6 sigue: Denis le responde que sí en el Home Chat del bot.

### Configuración del bot frente a la de Denis (2026-12-09, `msg_d64e16e8ff10`)
Pedido por Denis vía supervisor. Criterio (`msg_44c4fba02eb1`): si el bot no puede cargar sus
reglas de forma confiable, sin que Orca las pise al actualizarse, se descarta el bot y se vuelve a
la pestaña + plugin de la spec aceptada, con el registro en el alta y el script que relee las
fuentes. Comparado con Orca 1.4.300. Fuentes: los perfiles en `~/.config/orca/claude-profiles/`
(observado), el código de Orca (`resources/app.asar`, función de armado del perfil: copia, desde
`CLAUDE_CONFIG_DIR` del proceso de Orca o desde `~/.claude`, los archivos de primer nivel y fusiona
`settings.json` y `.claude.json`) y `bots/security.mdx`. La documentación no describe los perfiles.

| Qué | Denis (`claude-personal`) | Bot (perfil de Orca) | Fuente |
| --- | --- | --- | --- |
| `CLAUDE.md` e imports (`RTK.md`, `HOUSE-RULES.md`, `AI-NATIVE-SDLC.md`) | dotfile | `@~/.claude/CLAUDE.md`: mismo contenido, porque los dos `CLAUDE.md` son el mismo dotfile | código (`CLAUDE.md` se reemplaza por ese import si el origen es `~/.claude`); observado |
| `rules/` (`context7.md`) | sí | no: `~/.claude` no tiene `rules/` | observado |
| `settings.json` | propio | copia fusionada de `~/.claude/settings.json`: sin `claude-mem` ni `testing-handbook-skills`, Opus en `xhigh` (Denis: `high`), hooks de Orca en 16 eventos | código; observado |
| Skills, agents, plugins | `~/.claude/skills` | symlinks a `~/.claude`: iguales | observado |
| Memoria | `~/.claude-personal/projects/` | symlink a `~/.claude/projects/`: no ve la memoria de `claude-personal` | observado |
| Reglas del bot | — | su carpeta trae `AGENTS.md` y `CLAUDE.md` (`@AGENTS.md`), que Orca reescribe ("Orca writes this file, CLAUDE.md and bot.json; edits to them are replaced"); de ahí sale la regla que frenó la rotación (prueba 6) | código; `bots/security.mdx:48-66` ("rules every bot is given") |
| Cuenta | `claude-personal` | el `oauthAccount` del perfil hoy coincide con el de `~/.claude` (principal); en la prueba 3 coincidía con `claude-personal`. Las credenciales del perfil se reescribieron el 2026-12-08 00:29. Sin verificar qué cuenta usa hoy | observado |

- **Cómo igualarlo:** el código trata como "user-owned", y no pisa, un `settings.json`,
  `.claude.json` o archivo de primer nivel que sea symlink en el perfil. Podrían apuntar a
  `~/.claude-personal` (`settings.json`) y sumarse `rules/`. No está documentado: sale de código
  minificado y puede cambiar en cualquier versión. Tampoco se sabe si Orca escribe sus hooks a
  través del symlink, en el `settings.json` de Denis. La memoria y las reglas del bot no tienen
  forma de igualarse.
- **Según el criterio de Denis, el bot no cumple:** `CLAUDE.md` coincide por diseño, pero
  `rules/`, `settings.json`, la memoria y quizá la cuenta no. El único arreglo es no documentado, y
  Orca reescribe las reglas propias del bot. Recomendación: descartar el bot y volver a la pestaña
  + plugin de la spec aceptada.

### Verificación de supuestos (2026-12-09, Orca 1.4.300)

Verificado contra Orca `1.4.300-adhoc.20261208100023` (`orca --version`), `orca skills get orca-plugin-authoring` (y `--reference`), `orca plugin --help` y el repo `stablyai/orca` en GitHub.

| # | Supuesto | Estado | Qué cambia / detalle | Fuente |
| --- | --- | --- | --- | --- |
| 1 | `terminalId` del plugin = handle `term_…` de la CLI; `paneKey` = `sender_pane_key` de la bandeja | Confirmado | `terminalId` es `terminal.handle` (`term_…`). `paneKey` es `${tabId}:${leafId}`, igual que `sender_pane_key` (que puede ser `null` en mensajes del sistema). | `src/main/plugins/workers/host-api/plugin-workspace-projection.ts:27-39`; `plugin-host-terminal-method-bindings.ts:62`; `orca terminal list --json`; `orca orchestration inbox --limit 3 --json --full` |
| 2 | `<proyecto>/.git` es el git-common-dir (y qué pasa con worktrees) | Refutado en worktrees / Confirmado en `project.list` (`kind: "git"`) | `project.list` devuelve `kind: "git" \| "folder"`: en `folder` no hay `.git`; en `git` apunta al repo principal donde `<path>/.git` es el common-dir. En un worktree (`workspace.list`), `<path>/.git` es un archivo (`gitdir: …`), no el common-dir. Conviene usar solo `project.list` (`kind === "git"`) o `git rev-parse --git-common-dir`. | `references/host-api.md:121-122`; `git rev-parse --git-common-dir` vs `--git-dir` en este worktree; `orca repo list --json` |
| 3 | Esquema de `orca-catalog.json` y cómo se arma (`orca plugin release-entry`) | Confirmado | Raíz v2: `catalogVersion: 2`, `name`, `owner`, `plugins` (`id`, `source: { kind: "git", url, ref, path? }`, `releases`: `version`, `commit`, `contentHash`, `execution`, `minimumOrca`). `orca plugin release-entry <dir> [--json]` valida y hashea `HEAD` (ignora cambios sin commitear) e imprime la entrada lista para `releases` (y `source.path`). | `docs/reference/plugin-catalog.md`; `orca plugin release-entry --help`; `orca-cli` `references/plugins.md:193-195` |
| 4 | Versión mínima de Orca para `project.list`, `terminal.list`, `agents.list` y `agent.status.changed` | Confirmado (piso real `1.4.260` si usa `agents.list({ workspaceId })`) | `project.list` y `terminal.list`: `1.4.259` (Host API 1.7). `agents.list`: `1.4.246` (1.2) sin args, pero `1.4.260` (1.10) con `{ workspaceId }`. `agent.status.changed`: `1.4.160` (`workspaceListId` en 1.7 / `1.4.259`, `sessionId` en 1.8 / `1.4.259`). `engines.orca` debe ser `>=1.4.260` si se llama a `agents.list({ workspaceId })`. | `src/shared/plugins/workers/plugin-host-api-releases.ts:18-30`; `plugin-host-api-workspace-methods.ts:16`; `plugin-host-api-1-10.ts:3`; `references/host-api.md:109,121,139`; `references/events.md:13` |
| 5 | Si `terminal.create` de un plugin dispara eventos de agente | Refutado (no dispara) | `agent.status.changed` solo se emite desde `agentHookServer.subscribeEnrichedStatus`, no al crear una terminal con `terminal.create`. Sí dispara `workspace.changed` si se crea en el workspace enfocado. | `src/main/startup/plugin-startup/main-process-plugins.ts:255-267`; `references/events.md:15` |
| 6 | Existencia de `orca plugin test` (y `mountWorker`/`mockHost`) y cómo se corre | Confirmado | `orca plugin test [dir] [--json]` corre `*.test.ts(x)` con `node:test` (Node >= 20.6 o el embebido en Orca) o `vitest` local, resolviendo `orca` y `orca/testing` sin conectar con la app. `mountWorker` y `mockHost` están en `orca/testing`. | `orca plugin test --help`; `references/testing.md`; `references/workflow.md:225-257` |
| 7 | Vigencia de las citas `ref X.md:N` de `arquitectura.md` §1–4 en 1.4.300 | Confirmado en APIs; citas de línea/archivo desactualizadas en parte | Ninguna API fue renombrada ni quitada. Siguen exactas: `recipes.md:15-17`, `22-25`, `24`; `events.md:13`, `13-14`; `host-api.md:76-77`; `plugins.md:193-195` (en `orca-cli`). Desplazadas: `host-api.md` (`agents.list` 109-110, `statusBar.update` 113-114, `workspace.list` 119-120, `project.list` 121-122, `terminal.create` 127-128, `terminal.read` 129-130, `terminal.list` 139-140, `terminal.close` 143-144) y `workflow.md:225-257`. `authoring.md` ya no existe como `--reference` (su contenido está en `SKILL.md`, `references/cli.md` y `docs/reference/plugin-manifest.md:272`). | `orca skills get orca-plugin-authoring --references`; `references/{recipes,events,host-api,workflow}.md`; `orca skills get orca-cli --reference references/plugins.md` |
| 8 | Si el worker puede correr un comando con `terminal.create` y leer su salida completa | Confirmado con límites (requiere polling y marcador; tope 2000 líneas) | `terminal.create` devuelve `{ terminalId }` de inmediato sin esperar fin ni exit code. `terminal.read({ terminalId, maxLines })` devuelve `{ lines, truncated }` del final del stream de PTY (máx. `2000` líneas, default `200`), sin `cursor` ni paginación. Requiere polling con marcador de fin y que la salida de `estado --json` no exceda 2000 líneas ni el buffer del runtime. | `src/main/plugins/workers/host-api/plugin-host-workspace-method-bindings.ts:112-142`; `references/host-api.md:127-130` |

### Despertar sin foco (2026-12-09, paso 6)
`terminal.sendText` de un plugin solo escribe en pestañas del worktree activo: "terminal is outside the active worktree" (`stablyai/orca`, `src/main/plugins/workers/host-api/plugin-host-method-bindings.ts:199`, verificado en el checkout local). Fuera de la PC casi nada está enfocado, así que con §3 el vigía no despertaría a nadie. Cambio: el vigía despierta mandando un mensaje de Orca (`orca orchestration send --to run:<run> --subject "vigía: …"`) desde su terminal temporal, que Orca entrega y despierta sin depender del foco. Va al run del orquestador si tiene que moverse y al del supervisor si me espera a mí o si el orquestador está `working`, `blocked` o con un diálogo. El plugin ya no escribe en pestañas, y el asunto `vigía:` queda fuera del protocolo, así que `estado` lo ignora.

### Prueba del bot en rama local (2026-12-10, paso 8)
Rama `feat/supervisar-orca-bot` (`58acc93`, solo local), skill `supervisar-bot`, repo de prueba `~/Proyectos/bot-recorrido`. Funcionó: el alta y la `pregunta:` a `bot:Supervisor` con `--type question` quedan como chats e item «Te necesita» fuera del Home Chat. No funcionó: Denis respondió «a» dos veces desde el celular y no llegó nada al run del orquestador en 10 minutos; el item siguió en «Needs you». Al terminar su turno sin responder, el bot genera un `Re:` automático de Orca («Supervisor ended its turn without answering…», `msg_84fa5e809a5d`) que no trae la elección y que `estado` contaría como respuesta. REQ-14 (MAY) queda no demostrado; se borró el symlink `~/.claude/skills/supervisar-bot`.
