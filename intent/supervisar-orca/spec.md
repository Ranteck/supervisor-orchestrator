# Spec: plugin de Orca `supervisar-orca` (desde intent/supervisar-orca/intent.md 2026-12-03)
Estado: aceptado

Los orígenes son puntos de "Resultado esperado" salvo que se diga otra cosa. Insumo de diseño:
`arquitectura.md` (consulta a Fable 5.2, sin aprobar).

## Requisitos
- REQ-1 MUST: Un panel en la barra lateral de Orca lista las preguntas sin respuesta de los
  supervisores de todos los proyectos, con proyecto, orquestador, pregunta, opciones y desde
  cuándo espera, y los orquestadores caídos de REQ-5(f) como «pestaña registrada ausente», con
  run, sesión, perfil y antigüedad. Origen: "Panel en la barra lateral de Orca con las preguntas sin respuesta de
  todos los supervisores".
- REQ-2 MUST: Una pregunta deja el panel cuando la bandeja tiene su respuesta (`reply` del
  supervisor o `decisión:` del orquestador) o un `cierre:` posterior de su orquestador. Dos
  respuestas distintas se muestran como conflicto. Origen: "Cada una se va cuando la contesto".
- REQ-3 MUST: El panel sale de las bandejas y estados de Orca, sin guardar preguntas propias:
  reiniciar Orca o el plugin no cambia lo que muestra. Origen: "Sale de las bandejas de Orca, sin
  estado propio".
- REQ-4 SHOULD: El panel abre las mismas preguntas que la lista numerada del supervisor, salvo las
  respondidas en la pestaña sin `decisión:` (ver D3). Origen: "el supervisor también puede
  apoyarse en ella".
- REQ-5 MUST: Un vigía sin IA ni llamadas a modelos, en el plugin y sin revisión periódica:
  reacciona a `agent.status.changed` y programa solo el aviso del próximo vencimiento. Detecta: (a) pestaña en espera ≥ umbral (15 min por defecto);
  (b) dos supervisores vivos en un repo; (c) orquestador huérfano; (d) supervisor que tras un
  traspaso no recibe lo del anterior, o dos que responden lo mismo; (e) supervisores de distintos
  proyectos que se escriben; (f) orquestador caído: el alta más reciente de un run dirigida al
  supervisor vigente, sin `cierre:` posterior de ese run, cuyo remitente no está en
  `terminal.list` y sin otra sesión viva en el worktree del alta. (f) se calcula solo en
  `estado --json` (lista `caidos`: run, id y fecha del alta, sesión, perfil, worktree y último
  estado de `worktree ps`); el panel y el vigía la leen de ahí, y (a) y (c) siguen exigiendo
  pestaña viva. Origen: "Vigía sin IA … escucha `agent.status.changed` … en vez de un
  timer".
- REQ-6 MUST: Si la pestaña tiene que moverse, el vigía la despierta una vez por causa. Si me
  espera a mí, despierta una vez al supervisor de ese proyecto. El texto dice la condición y su
  evidencia, y nada más. Para (f) despierta una vez al supervisor si está vivo, con clave
  `(f, run, id del alta)` y texto con run, sesión y perfil; si el supervisor también cayó, queda
  solo el aviso del panel. Origen: "la despierta una vez. Si me espera a mí, despierta al
  supervisor".
- REQ-7 MUST: El vigía no responde preguntas ni ejecuta acciones, y nunca escribe en una pestaña
  que trabaja o muestra un diálogo; en ese caso despierta al supervisor. Origen: intent raíz,
  Restricciones, "no actúa solo, solo revisa que estén haciendo las cosas".
- REQ-8 MUST: Corre en la Orca de la PC, sin `orca serve` ni bot de Orca. Origen: Restricciones;
  Fuera de alcance.
- REQ-9 MUST: El plugin vive en el repo `supervisar-orca`, con código, tests y README. Origen:
  "vive en su propio repo".
- REQ-10 MUST: Al cierre, `supervisar`, `handoff-clear` y sus hooks se instalan como un plugin de
  Claude Code con versión, sin MCP ni symlinks por perfil. Este repo publica un marketplace de
  Claude Code y un catálogo de Orca, sin submódulos, y cada versión del catálogo nombra una
  versión compatible de cada pieza. Origen: "Cierre del proyecto".

- REQ-11 MUST: Cada alta de orquestador trae su sesión de Claude Code y su perfil (`claude` o
  `claude-personal`). Toda sesión nueva de orquestador manda alta, también tras un traspaso, y vale
  la más reciente del run. `estado` y el plugin validan la sesión (`^[A-Za-z0-9_-]{1,110}$`) y el
  perfil antes de usarlos en un texto o un comando; un alta sin esos datos se muestra «sin
  sesión» y la skill propone `orca orchestration run-use --id <run>`. Origen: "el alta de cada orquestador dice con qué sesión y perfil se
  retoma".
- REQ-12 MUST: Un script sin IA ni estado propio arma, desde la CLI de Orca en JSON, el resumen y la
  lista de preguntas abiertas del supervisor. Con las mismas fuentes da la misma salida, y el
  supervisor lee solo esa salida. Origen: "un script sin IA arma el resumen y las preguntas
  abiertas"; intent raíz, Restricciones, "lo que Orca ya guarda se relee de ahí".
- REQ-13 SHOULD: El resumen suma "Sesiones": por alta sin `cierre:`, su intent, si la pestaña vive
  y el comando para retomarla (`<perfil> --resume <sesión>` en su carpeta; si falla, sesión nueva
  con `run-use --id <run>`). Origen: el mismo de REQ-11.

## Capacidades y escenarios
### Panel (REQ-1–4)
- GIVEN `pregunta:` sin respuesta en los supervisores de dos proyectos · WHEN abro el panel ·
  THEN veo las dos con su proyecto y antigüedad.
- GIVEN una pregunta en el panel · WHEN respondo "3: a" al supervisor y este manda el `reply` ·
  THEN la pregunta deja el panel.
- GIVEN un `reply` y una `decisión:` distintas para un mismo `msg_id` · THEN el panel la muestra
  como conflicto.
- GIVEN mensajes ajenos al protocolo ("idea de…") · THEN no aparecen.

### Vigía (REQ-5–7)
- GIVEN un orquestador en espera 17 min con una pregunta abierta · THEN el supervisor recibe un
  despertar con el `msg_id`; a los 30 min no recibe otro.
- GIVEN una pestaña en espera con un `Re:` posterior sin leer · THEN se despierta esa pestaña,
  una vez.
- GIVEN una pestaña con un diálogo de permisos · THEN no se escribe en ella.
- GIVEN dos pestañas `sup-<repo>` vivas, o una distinta de la registrada · THEN avisa al
  supervisor registrado.
- GIVEN un `alta:` reciente a un run que no es el del supervisor vigente, con su pestaña viva ·
  THEN se marca como huérfano.
- GIVEN un supervisor que manda a un run de otro repo · THEN se detecta (e).
- Rechazo: GIVEN una pestaña trabajando 40 min · THEN no hay despertar.
- GIVEN un alta sin `cierre:`, sin su pestaña y sin otra sesión en su worktree, con el supervisor
  vivo · THEN el panel la muestra y el supervisor recibe un despertar con run, sesión y perfil; a
  los 30 min no recibe otro. Con el supervisor también caído · THEN solo el panel.
- GIVEN Orca recién abierto tras un reinicio, sin eventos de agente · THEN el aviso de (f)
  aparece en la primera lectura.
- Rechazo: GIVEN un run con un alta más reciente desde una pestaña viva (traspaso o `--resume`),
  o con `cierre:` · THEN no hay aviso de (f).
- GIVEN una sesión con caracteres fuera del formato · THEN no se copia a ningún texto.

### Registro y relectura (REQ-11–13)
- GIVEN un orquestador que arranca · WHEN manda el alta · THEN trae sesión y perfil.
- GIVEN Orca reiniciado, con dos orquestadores sin cierre y sus pestañas muertas · WHEN pido el
  resumen · THEN "Sesiones" da el comando para retomar cada uno.
- GIVEN las mismas bandejas · WHEN corro el script dos veces · THEN da la misma salida y no escribe
  nada.
- Rechazo: GIVEN un traspaso con alta nuevo en el mismo run · THEN no figura como duplicado ni
  como huérfano.

### Distribución (REQ-9–10)
- GIVEN una versión del catálogo · WHEN instalo desde el marketplace y desde el catálogo de Orca ·
  THEN obtengo versiones compatibles de las tres piezas.

## Prueba en rama aparte (`feat/supervisar-orca-bot`; solo local, sin push ni merge sin OK)
- REQ-14 MAY: Los orquestadores escriben a `bot:Supervisor`, y cada `pregunta:` queda como item
  "Te necesita". Respondido desde la PC o el celular, vuelve con `reply` al run del orquestador.
  Origen: En revisión (2026-12-09).
- GIVEN una `pregunta:` de un orquestador · WHEN la respondo en "Te necesita" desde el celular ·
  THEN la respuesta llega al run del orquestador.

## Decisiones para aprobar (recomendación de Fable en la opción a)
- D1 Marca de "ya desperté": a) guardada por el plugin (solo esas claves; roza "sin estado
  propio" del REQ-3); b) en memoria, que repite el aviso tras cada reinicio.
- D2 Lectura de la bandeja: a) terminal temporal (probada, se ve ~2 s una pestaña); b) proceso
  hijo, no documentado.
- D3 Respondidas en la pestaña sin `decisión:`: a) quedan en el panel hasta que llegue la
  `decisión:`; b) botón para descartarlas (necesita estado).
- D4 Permisos y barra de estado: a) sumar `agent:read` y un contador en la barra de estado, que
  además mantiene vivo el worker; b) sin contador, aceptando que el worker se pare inactivo y
  pierda vencimientos.
- D5 Ventana de mensajes: a) los últimos 500 globales, con aviso "bandeja truncada"; b) leer por
  run.

## Concerns
- Riesgo principal: el Enter del despertar sobre un diálogo abierto. REQ-7 lo evita si el estado
  de Orca distingue diálogo de espera; si no, solo despertar al supervisor.
- El texto del despertar entra a un agente como prompt: formato fijo, sin contenido copiado de
  mensajes.
- Supuestos a verificar antes del plan: el `terminalId` del plugin es el handle `term_…` y
  `paneKey` es `sender_pane_key`; `<proyecto>/.git` es el git-common-dir; esquema de
  `orca-catalog.json`; versión mínima de Orca para `project.list` y `terminal.list`; si
  `terminal.create` dispara eventos de agente.
- Las fixtures de bandejas reales deben quedar sin datos sensibles.
- El alta tras un traspaso no tiene que disparar el huérfano de REQ-5(c): el vigía toma el alta más
  reciente del run.
- `--resume` de una sesión que murió al reiniciar la PC funciona (2026-12-10, con otro handle).
- Riesgos aceptados de (f): una pestaña cerrada a mano sin `cierre:` figura como caída hasta el
  cierre; un traspaso lento entre worktrees puede dar un aviso único; con lecturas truncadas al
  arrancar, el vigía reintenta en la próxima lectura.
- En la rama del bot: ~80k de arranque, rotación solo a pedido de Denis (prueba 6) y nada debe caer
  en el Home Chat. Arranca sin symlinks: `CLAUDE.md` y skills ya coinciden; si una prueba muestra
  que faltan, se pide OK.
