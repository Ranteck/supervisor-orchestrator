# Plan: remote-control (desde spec.md 2026-12-01 e intent.md 2026-11-26)
Estado: borrador

> **Para agentes:** SUB-SKILL REQUERIDA: superpowers:executing-plans (método Native). Los pasos
> usan checkboxes (`- [ ]`).

**Objetivo:** que el Remote Control muestre `sup-<repo>` y `orq-<slug>`; que toda decisión del
orquestador, el traspaso y su perfil incluidos, salga antes como `pregunta:`; que los pasos de
un plan cambiado se rehagan sin preguntar; que cada orquestador trabaje en `feat/<slug>` y borre
el worktree de cada worker al aceptarlo; que el `run-use` del prompt vaya primero; y que el
supervisor mande una push por cada `pregunta:` y `cierre:`.

**Arquitectura:** texto en las dos secciones de `skills/supervisar/SKILL.md` y tres parámetros
genéricos en el paso 3 de `handoff-clear` (nombre de sesión, carpeta y pestaña que sigue
abierta). Los nombres `sup-`/`orq-` viven solo en `supervisar` (REQ-10 raíz). Sin scripts nuevos.

**Stack:** Markdown, Orca CLI, Claude Code (`PushNotification`, flag de nombre de sesión).

**Spec:** `intent/remote-control/spec.md` (aceptado 2026-12-01).

## Restricciones globales
- **Precondición:** se implementa recién con `feat/alertas` mergeado a `main` y
  `feat/remote-control` rebasada sobre él. Si alertas cambia antes del merge, se revisan las
  tareas 3 y 4.
- Sin supervisor no cambia nada (REQ-9 raíz); `handoff-clear` sin esos parámetros, tampoco.
- Siguen los cuatro mensajes; la mudanza a `feat/<slug>` es la única vez que una pestaña de
  traspaso manda alta.
- Nada se pushea sin OK: `main` de este repo y de `handoff-clear` es lo que cargan los perfiles
  por symlink. La skill nueva se prueba desde las rutas de los worktrees, nunca desde
  `~/.claude*/skills/`.
- `handoff-clear` se cambia en su propio worktree, rama `feat/remote-control` (a crear) desde su
  `main`.
- Cada regla nueva reemplaza texto, no lo apila (la skill ya tiene ~2500 palabras).

## Interfaces
- **Flag de nombre:** lo fija la Tarea 1 (`-n <nombre>` o `--remote-control <nombre>`) para cada
  perfil (`claude` y `claude-personal`), junto con `--effort` y `-- "$(cat <archivo>)"`, siempre
  antes de `--`.
- **`handoff-clear` paso 3 (genérico):** si la skill que pide el traspaso fija (a) un nombre de
  sesión, va al comando con el flag; (b) una carpeta, la pestaña se crea con
  `orca terminal create --worktree <selector>`; (c) que esta pestaña sigue, no corre el cierre.
  Sin ninguno, igual que hoy.
- **Nombre por camino (REQ-1):** traspaso del orquestador y apertura por el supervisor →
  `orq-<slug>`; traspaso del supervisor → `sup-<repo>`. La pestaña de Orca se sigue renombrando
  como hoy (REQ-14 y REQ-15 raíz); el nombre de sesión del Remote Control es otra cosa.
- **`/rename` (REQ-2):** supervisor sin `run-use --id` en el prompt, u orquestador con
  supervisor (prompt o archivo `run`) sin `run-use --id` ni "Supervisor: run": en su primera
  respuesta, `/rename sup-<repo>` u `/rename orq-<slug>`. Si el usuario ya lanzó con nombre, se
  repite (riesgo aceptado).
- **Pregunta de traspaso (REQ-3):** al proponer el traspaso (umbral o pedido del usuario) manda
  `pregunta: ¿Hago el traspaso?` con `opciones: a) sí, perfil <cl|clp> · b) no` y pide en su
  pestaña mirar los avisos (REQ-7 alertas); no lanza nada hasta una respuesta válida (supervisor
  o pestaña, paso 4 de la skill). Pasa el perfil elegido a `handoff-clear`, que ya no pregunta.
  Con no, sigue. Con `run_not_found`, pregunta solo en su pestaña. La única decisión sin
  `pregunta:` es la de cerrar su pestaña tras el `cierre` (REQ-5 alertas).
- **Plan cambiado (REQ-4):** paso 7 sin la `pregunta:` actual: crea los que faltan y cancela los
  que sobran o cambiaron. Si uno a cancelar tiene un worker sin `released` en `worker-list` o un
  gate sin resolver en `gate-list`, manda `pregunta:` y no lo cancela hasta la respuesta; un gate
  resuelto no frena.
- **Mudanza (REQ-6):** orquestador con supervisor cuya carpeta es la principal del repo (no un
  worktree): tras el alta, `pregunta: ¿Paso a feat/<slug>?`. Con sí: reusa el worktree de la rama
  `feat/<slug>` si existe; si no, `orca worktree create --name <slug> --branch feat/<slug>
  --base-branch <rama principal>`; hace el traspaso con carpeta `branch:feat/<slug>` y nombre
  `orq-<slug>`, y el prompt pide "mandá un alta nuevo". Con no, sigue donde está.
- **Apertura por el supervisor (REQ-6):** igual creación o reuso de `feat/<slug>`, luego
  `handoff-clear` con carpeta `branch:feat/<slug>`, nombre `orq-<slug>` y su pestaña que sigue.
- **Alta más reciente (REQ-6):** en el resumen, si un run tiene dos altas, vale la de
  `created_at` más reciente para carpeta, pestaña y "Para cerrar"; una sola fila por run.
- **Worktree del worker (REQ-6):** al aceptar un paso o arreglo cuya entrega ya está integrada en
  su rama, `orca worktree rm --worktree <selector>` sin `--force`; si falla, lo dice en su
  pestaña y sigue. Una entrega sin integrar no se borra. Pruebas finales y lo que quede: paso 6
  con OK, como hoy.
- **`run-use` primero (REQ-7):** paso 1 del orquestador: si el prompt trae `run-use --id <run>`,
  lo corre antes de `run-current`; si falla, se lo dice al usuario, no crea run y espera.
- **Push (REQ-8):** el supervisor, por cada `pregunta:` y `cierre:` que recibe, intenta
  `PushNotification` con `orq-<slug>: <pregunta>` o `orq-<slug>: cierre <resultado>`, con
  `<slug>` del alta más reciente del run remitente. `alta:` y `decisión:` no llevan push. Si la
  push falla, lo dice en su respuesta y sigue; mostrar y responder la pregunta no cambia.

## Foco de revisión
1. Un traspaso que el usuario pide sin perfil: una sola `pregunta:` lo cubre y `handoff-clear` no
   vuelve a preguntar.
2. Un paso a cancelar con un gate ya resuelto: se cancela sin `pregunta:`.
3. La pestaña de la mudanza manda alta; la de un traspaso común, no (E6).
4. El supervisor que abre un orquestador no cierra su propia pestaña.
5. Una push que no sale no frena la pregunta ni la respuesta.

---

### Tarea 1: Nombre en el Remote Control · REQ-1
**Archivos:** ninguno en el repo; evidencia en `intent/remote-control/avance.md` (crear).

- [ ] Por cada perfil (`claude`, `claude-personal`), abrir con `orca terminal create` una pestaña
  con `-n rc-<perfil>-n` y otra con `--remote-control rc-<perfil>-rc`, cada una con `--effort
  medium -- "$(cat <archivo con un prompt corto>)"`.
- [ ] Mandar `pregunta:` a Denis: ¿qué nombres ves en el celular ahora? Con su respuesta, mandar
  dos turnos a cada pestaña (`orca terminal send`) y otra `pregunta:`: ¿siguen igual?
- [ ] Anotar en `avance.md` el flag que sirve por perfil, con las dos respuestas de Denis. Si
  ninguno sirve, `pregunta:` antes de seguir. Cerrar las pestañas. Commit.

### Tarea 2: Escenarios RED · REQ-1 a REQ-8
**Archivos:** modificar `tests/escenarios.md`, `tests/linea-base.md`.

- [ ] Actualizar, por el cambio de comportamiento del spec (6.2), con el motivo en
  `linea-base.md`: E6 (a: `pregunta:` con perfil antes de lanzar; criterios 4 y 5 siguen: sin
  aviso ni alta), E17 (el worktree integrado del worker ya se borró al aceptarlo; el resto sigue
  con OK), E19(c).4 y E32(a).1 (sin `pregunta:` salvo worker vivo o gate abierto).
- [ ] Sumar, con el formato de E17:
  - E45 nombre en los tres caminos, separando sesión del Remote Control y pestaña de Orca;
  - E46 `/rename`: supervisor a mano, orquestador a mano con archivo `run`, y los dos negativos
    (con `run-use --id`, con "Supervisor: run");
  - E47 traspaso: pedido sin perfil, rechazo, respuesta por pestaña, `run_not_found`, avisos
    pedidos, y una decisión de diseño que también sale como `pregunta:`;
  - E48 plan cambiado: sin protección, con worker vivo, con gate abierto, con gate resuelto;
  - E49 mudanza: rama nueva, rama existente, no; dos altas → una fila con la más reciente;
  - E50 worktree del worker: integrada se borra, sin integrar no, `rm` falla, prueba final queda;
  - E51 `run-use` primero, y fallido;
  - E52 push: texto de `pregunta:` y `cierre:`, sin push para `alta:`/`decisión:`, push fallida;
  - E53 `handoff-clear` sin parámetros: comando, carpeta y cierre como hoy;
  - E54 apertura por el supervisor: crea o reusa `feat/<slug>` y su pestaña sigue.
- [ ] Correr los nuevos y los actualizados con subagentes nuevos sin los criterios y anotar los
  criterios que fallan; si un escenario no falla en nada, se reescribe. Commit:
  `test: add remote-control scenarios (RED)`.

### Tarea 3: Sección del orquestador · REQ-2 a REQ-7
**Archivos:** modificar `skills/supervisar/SKILL.md` ("Si reportás a uno": pasos 1, 3, 5, 6, 7 y
"Contexto").

- [ ] Paso 1: `run-use` primero. Paso 3: `/rename` y mudanza. Paso 5 y "Contexto": pregunta de
  traspaso, perfil y nombre a `handoff-clear`; "Al supervisor no le avisás" salvo el alta de la
  mudanza. Paso 6: solo lo que quedó. Paso 7: plan cambiado y worktree del worker. Todo según
  Interfaces.
- [ ] E19–E21, E32, E46–E51 en verde (E45 y E47 esperan la Tarea 5). Commit.

### Tarea 4: Sección del supervisor · REQ-1, REQ-2, REQ-6, REQ-8
**Archivos:** modificar `skills/supervisar/SKILL.md` ("Si sos el supervisor": pasos 1–5 y
"Contexto").

- [ ] Paso 1: `/rename`. Pasos 2 y 3: push. Paso 4: alta más reciente. Paso 5: apertura en
  `feat/<slug>`. "Contexto": su traspaso con nombre `sup-<repo>`.
- [ ] E3, E23, E46, E49 (dos altas), E52, E54 en verde. Commit.

### Tarea 5: `handoff-clear` paso 3 · REQ-1, REQ-3, REQ-6
**Archivos:** modificar `~/Proyectos/handoff-clear/skills/handoff-clear/SKILL.md:25` en su
worktree `feat/remote-control`.

- [ ] Los tres parámetros de Interfaces, con el flag de la Tarea 1 antes de `--`, y que no
  pregunte el perfil si se lo pasaron.
- [ ] E6, E45, E47, E53, E54 en verde leyendo esta versión desde su worktree. Commit en su rama.

### Tarea 6: Enmiendas y verde integrado · REQ-1, REQ-5
**Archivos:** modificar `intent/spec.md` (REQ-8, REQ-10, REQ-12, REQ-14, REQ-15, en línea, con
"(enmendado 2026-12-xx, aprobado por Denis)" como alertas), `README.md:78-94` y `:120-130`,
`tests/verde.md`.

- [ ] Enmiendas. E1–E54 con las dos ramas, cada skill desde su worktree; anotar en `verde.md`
  los commits de las dos. Commit.

### Tarea 7: Concilio y 6.4
- [ ] Codex y Antigravity en solo lectura sobre el diff de las dos ramas, con el contexto de uso.
  Un agente nuevo intenta romper REQ-3, REQ-4 y REQ-6 y deja cada falla como escenario. Arreglos
  como hijas; commit.

## Prueba
- **Prueba final (paso 8 de la skill):** worker nuevo en `new-child` sobre el commit a probar,
  con `assets/prueba-final.md`: E1–E54 sin criterios, con la ruta del worktree de
  `handoff-clear` en el commit identificado.
- **Recorrido real (antes de la prueba final):** repo descartable, supervisor y orquestador
  Haiku cargando las skills desde los worktrees. Denis confirma con `pregunta:` lo que ve en el
  celular. Pasa si: el supervisor abre `orq-<slug>` en `feat/<slug>` y sigue abierto; el Remote
  Control muestra `orq-` y, tras el traspaso del supervisor, `sup-` (REQ-1); la `pregunta:` de
  traspaso llega como push y espera (REQ-3, REQ-8); traspaso común cierra la vieja, y una toma
  fallida (`run-current` sigue dando el run) no la cierra (REQ-5); un plan enmendado rehace pasos
  sin preguntar (REQ-4); el worktree del worker se borra al aceptar (REQ-6); el `run-use` no
  duplica el run (REQ-7); `cierre` llega como push, y con OK la pestaña cierra; con
  `run_not_found`, queda (REQ-5, REQ-8); un `handoff-clear` sin supervisor lanza sin nombre
  (REQ-10 raíz). Cada resultado va a `avance.md` con los dos commits.

## Riesgos
- `-n` puede no nombrar la sesión del Remote Control o perderse (Tarea 1).
- REQ-3 suma una espera por traspaso si Denis no está.
- Escenarios con Haiku no deterministas: un verde cuenta solo con todos los criterios.
- Riesgos aceptados: `/rename` repetido si ya se lanzó con nombre; una push por pregunta en
  ráfaga; un `run-use` fallido frena hasta que Denis decida.
