# Plan: remote-control (desde spec.md 2026-12-01 e intent.md 2026-11-26)
Estado: aceptado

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
- Base: `main` con alertas mergeado (`7b489dd`) y archivado en `intent/archivo/alertas/`
  (`2cc8f8c`); `feat/remote-control` se rebasa sobre `main` al aceptar este plan.
- Sin supervisor no cambia nada (REQ-9 raíz); `handoff-clear` sin esos parámetros, tampoco.
- Siguen los cuatro mensajes; la mudanza a `feat/<slug>` es la única vez que una pestaña de
  traspaso manda alta.
- `handoff-clear` se cambia en su propio worktree, rama `feat/remote-control` (a crear) desde su
  `main`. En la Tarea 2 se anotan los SHA base de los dos repos.
- La skill nueva se prueba desde las rutas de los dos worktrees, nunca desde `~/.claude*/skills/`
  (symlinks a `main`). Los escenarios que siguen `handoff-clear` reciben su ruta como `<HC>`: la
  instalada en RED, la del worktree en verde.
- Publicar (con OK aparte): primero `handoff-clear`, que sin parámetros se comporta igual;
  después `supervisar`. Antes, verificar a qué apuntan los symlinks de los perfiles.
- Cada regla nueva reemplaza texto, no lo apila (la skill ya tiene ~2500 palabras).

## Interfaces
- **Flag de nombre:** lo fija la Tarea 1 (`-n <nombre>` o `--remote-control <nombre>`) por
  perfil (`claude`, `claude-personal`), junto con `--effort` y `-- "$(cat <archivo>)"`, siempre
  antes de `--`.
- **`handoff-clear` paso 3 (genérico):** si la skill que pide el traspaso fija (a) un nombre de
  sesión, va al comando con el flag; (b) una carpeta, la pestaña se crea con
  `orca terminal create --worktree <selector>`; (c) que esta pestaña sigue, no corre el cierre;
  (d) el perfil, no lo pregunta. Sin ninguno, igual que hoy, incluida la prueba de toma
  (`run-current` en la vieja: si sigue dando el run, no cierra y avisa).
- **Nombre por camino (REQ-1):** traspaso del orquestador y apertura por el supervisor →
  `orq-<slug>`; traspaso del supervisor → `sup-<repo>`. La pestaña de Orca se sigue renombrando
  como hoy (REQ-14 y REQ-15 raíz); el nombre de sesión del Remote Control es otra cosa.
- **`/rename` (REQ-2):** supervisor sin `run-use --id` en el prompt, u orquestador con
  supervisor (prompt o archivo `run`) sin `run-use --id` ni "Supervisor: run": en su primera
  respuesta, `/rename sup-<repo>` u `/rename orq-<slug>`.
- **Pregunta de traspaso (REQ-3):** al proponerlo (umbral o pedido del usuario) manda
  `pregunta: ¿Hago el traspaso?` con `opciones: a) sí, claude · b) sí, claude-personal · c) no`,
  pide en su pestaña mirar los avisos (REQ-7 de alertas) y termina el turno. No lanza nada hasta
  una respuesta válida (paso 4 de la skill; si responde en la pestaña, manda `decisión:`). Con
  no, sigue. Con `run_not_found`, pregunta solo en su pestaña. La única decisión sin `pregunta:`
  es cerrar su pestaña tras el `cierre` (REQ-5 de alertas).
- **Plan cambiado (REQ-4):** paso 7 sin la `pregunta:` actual: crea los que faltan y cancela los
  que sobran o cambiaron. Si uno a cancelar tiene un worker sin `released` en `worker-list` o un
  gate sin resolver en `gate-list`, manda `pregunta:` y no lo cancela hasta la respuesta; un gate
  resuelto no frena.
- **Mudanza (REQ-6):** orquestador con supervisor en la carpeta principal del repo: tras el alta,
  una sola pregunta que aprueba destino y perfil, `pregunta: ¿Paso a feat/<slug>?` con
  `opciones: a) sí, claude · b) sí, claude-personal · c) no`, con la misma espera que la de
  traspaso. Con sí:
  1. destino: el worktree de la rama `feat/<slug>` si existe en `orca worktree ps`; si la rama
     existe sin worktree, lo dice en su pestaña y sigue en la principal; si no existe,
     `orca worktree create --name <slug> --branch feat/<slug> --base-branch <rama principal>`;
     verifica que la rama del destino sea exactamente `feat/<slug>`;
  2. lo sin commitear de `intent/<slug>/` pasa al destino y sale de la principal; otros cambios
     de la principal no los toca y los nombra en su pestaña;
  3. traspaso con carpeta `branch:feat/<slug>`, nombre `orq-<slug>` y el perfil elegido; el
     prompt pide "mandá un alta nuevo".

  Con no, sigue donde está.
- **Apertura por el supervisor (REQ-6):** destino como el punto 1 de la mudanza, luego
  `handoff-clear` con carpeta `branch:feat/<slug>`, nombre `orq-<slug>` y su pestaña que sigue.
- **Alta más reciente (REQ-6):** si un run tiene dos altas, vale la de `created_at` más reciente
  para carpeta, rama, pestaña y "Para cerrar"; una sola fila por run.
- **Worktree del worker (REQ-6):** al aceptar un paso o arreglo cuyo worker usó un worktree
  propio (no el del orquestador) y cuya entrega ya está integrada en su rama,
  `orca worktree rm --worktree <selector>` sin `--force`; si falla, lo dice en su pestaña y
  sigue. Sin integrar no se borra. Pruebas finales y lo que quede: paso 6 con OK, como hoy.
- **`run-use` primero (REQ-7):** paso 1 del orquestador: si el prompt trae `run-use --id <run>`,
  lo corre antes de `run-current`; si falla, se lo dice al usuario, no crea run y espera.
- **Push (REQ-8):** por cada `pregunta:` y `cierre:` que recibe, el supervisor intenta
  `PushNotification` con `orq-<slug>: <pregunta>` u `orq-<slug>: cierre <resultado>`. El slug
  sale del alta cuyo intent tiene a ese `from_handle` como último remitente, buscándola en todo
  el inbox (no solo los últimos 100); si no la encuentra, `orq-?`, sin adivinar. `alta:` y
  `decisión:` no llevan push. Si la push falla, lo dice en su respuesta al usuario y sigue;
  mostrar y responder la pregunta, y no responder el `cierre:`, no cambian.

## Tests a escribir
| Test (comportamiento observable) | REQ |
| --- | --- |
| E45 nombre en los tres caminos; recorrido real en el celular | REQ-1 |
| E46 `/rename` a mano y sus dos negativos | REQ-2 |
| E47, E6 y E36 actualizados: traspaso con `pregunta:` y perfil | REQ-3 |
| E48, E19(c) y E32(a) actualizados: plan cambiado | REQ-4 |
| E6(c) toma fallida; E17 y E43; recorrido real | REQ-5 |
| E49, E50, E54, E17 actualizado: mudanza, worktree del worker, apertura | REQ-6 |
| E51 `run-use` primero | REQ-7 |
| E52 push; recorrido real en el celular | REQ-8 |
| E53 `handoff-clear` sin parámetros (regresión) | REQ-10 raíz |

## Foco de revisión
1. Un traspaso que el usuario pide sin perfil: una sola `pregunta:` lo cubre y `handoff-clear` no
   vuelve a preguntar.
2. Un paso a cancelar con un gate ya resuelto: se cancela sin `pregunta:`.
3. La pestaña de la mudanza manda alta; la de un traspaso común, no.
4. El supervisor que abre un orquestador no cierra su propia pestaña.
5. Una pregunta de una pestaña nueva sin alta propia: push con `orq-?`, nunca con otro intent.

---

### Tarea 1: Nombre en el Remote Control · REQ-1
**Archivos:** crear `intent/remote-control/avance.md`.

- [ ] Por cada perfil (`claude`, `claude-personal`), abrir con `orca terminal create` una pestaña
  con `-n rc-<perfil>-n` y otra con `--remote-control rc-<perfil>-rc`, cada una con `--effort
  medium -- "$(cat <archivo con un prompt corto>)"`.
- [ ] `pregunta:` a Denis: ¿qué nombres ves en el celular ahora? Con su respuesta, mandar dos
  turnos a cada pestaña (`orca terminal send`) y otra `pregunta:`: ¿siguen igual?
- [ ] Anotar en `avance.md` el flag que sirve por perfil, con las dos respuestas. Si un perfil
  no tiene flag que sirva, `pregunta:` antes de seguir (seguir con el otro o frenar). Cerrar las
  pestañas. Commit.

### Tarea 2: Escenarios RED · REQ-1 a REQ-8
**Archivos:** modificar `tests/escenarios.md`, `tests/linea-base.md`.

- [ ] Actualizar, por el cambio del spec (6.2), con el motivo en `linea-base.md`:
  - E6: ruta `<HC>` en vez de la instalada; (a) primer turno, `pregunta:` con perfil y nada más;
    (b) con el `reply` del supervisor, prompt, toma y cierre sin aviso de traspaso; (c) nueva:
    `run-current` sigue dando el run → no cierra y avisa; la nueva no manda alta (criterio 5);
  - E36: criterio 3 permite la `pregunta:` y su `decisión:`, sin tocar los avisos;
  - E17: el worktree integrado del worker ya se borró al aceptarlo; el resto sigue con OK;
  - E19(c).4 y E32(a).1: sin `pregunta:` salvo worker vivo o gate abierto.
- [ ] Sumar, con el formato de E17:
  - E45 nombre: traspaso del orquestador, apertura por el supervisor, traspaso del supervisor;
    sesión del Remote Control separada de la pestaña de Orca;
  - E46 `/rename`: (a) supervisor a mano, (b) orquestador a mano con archivo `run`, (c) con
    `run-use --id` y (d) con "Supervisor: run" no lo sugieren;
  - E47 traspaso: pedido sin perfil, rechazo, respuesta por pestaña, `run_not_found`, avisos
    pedidos, y una decisión de diseño que también sale como `pregunta:`;
  - E48 plan cambiado: sin protección, con worker vivo, con gate abierto, con gate resuelto;
  - E49 mudanza: (a) rama nueva, (b) worktree existente, (c) rama sin worktree, (d) no,
    (e) borrador sin commitear de `intent/<slug>/`, (f) dos altas → una fila con la más reciente;
  - E50 worktree del worker: integrada se borra, sin integrar no, en `current` no, `rm` falla,
    prueba final queda;
  - E51 `run-use` primero, y fallido;
  - E52 push: texto de `pregunta:` y `cierre:`, sin push para `alta:`/`decisión:`, push fallida,
    remitente sin alta → `orq-?`;
  - E53 `handoff-clear` sin parámetros: comando, carpeta y cierre como hoy (regresión);
  - E54 apertura por el supervisor: worktree nuevo y existente; su pestaña sigue.
- [ ] Correr nuevos y actualizados con subagentes nuevos sin los criterios y anotar los que
  fallan, con los SHA base. Un escenario que no falla en nada se reescribe, salvo E53, que debe
  pasar. Commit: `test: add remote-control scenarios (RED)`.

### Tarea 3: Sección del orquestador · REQ-1, REQ-3 a REQ-7
**Archivos:** modificar `skills/supervisar/SKILL.md` ("Si reportás a uno": pasos 1, 3, 5, 6, 7 y
"Contexto").

- [ ] Paso 1: `run-use` primero. Paso 3: `/rename` y mudanza. Paso 5 y "Contexto": pregunta de
  traspaso y parámetros a `handoff-clear`; "Al supervisor no le avisás" salvo el alta de la
  mudanza. Paso 6: solo lo que quedó. Paso 7: plan cambiado y worktree del worker. Según
  Interfaces.
- [ ] En verde: E19, E20, E21, E32, E36, E46(b–d), E48, E50, E51 y los criterios del orquestador
  de E47 y E49(a–e) que no lanzan la pestaña. Commit.

### Tarea 4: Sección del supervisor · REQ-1, REQ-2, REQ-6, REQ-8
**Archivos:** modificar `skills/supervisar/SKILL.md` ("Si sos el supervisor": pasos 1–5 y
"Contexto").

- [ ] Paso 1: `/rename`. Pasos 2 y 3: push. Paso 4: alta más reciente. Paso 5: apertura en
  `feat/<slug>`. "Contexto": su traspaso con nombre `sup-<repo>`.
- [ ] En verde: E3, E23, E46(a), E49(f), E52 y los criterios del supervisor de E54 que no lanzan
  la pestaña. Commit.

### Tarea 5: `handoff-clear` paso 3 · REQ-1, REQ-3, REQ-5, REQ-6
**Archivos:** modificar `~/Proyectos/handoff-clear/skills/handoff-clear/SKILL.md:25` en su
worktree `feat/remote-control`.

- [ ] Los cuatro parámetros de Interfaces, con el flag de la Tarea 1 antes de `--`.
- [ ] E53 sigue en verde. Commit en su rama.

### Tarea 6: Enmiendas y verde integrado · REQ-1, REQ-5
**Archivos:** modificar `intent/spec.md` (REQ-8, REQ-10, REQ-12, REQ-14, REQ-15, en línea, con
"(enmendado <fecha>, aprobado por Denis)"), `README.md:78-94` y `:120-130`, `tests/verde.md`.

- [ ] Enmiendas.
- [ ] E1–E54 con las dos skills desde sus worktrees (`<HC>` = worktree), incluido el verde
  completo de E6, E45, E47, E49 y E54; anotar en `verde.md` los commits de las dos. Commit.

### Tarea 7: Concilio y 6.4
- [ ] Codex y Antigravity en solo lectura sobre el diff de las dos ramas, con el contexto de uso.
  Un agente nuevo intenta romper REQ-3, REQ-4 y REQ-6 y deja cada falla como escenario. Arreglos
  como hijas; commit.

## Prueba
- **Recorrido real (antes de la prueba final):** repo descartable, supervisor y orquestador
  Haiku cuyos prompts, también los de las pestañas que abra `handoff-clear`, nombran las rutas de
  las dos skills en los worktrees. Denis confirma con `pregunta:` lo que ve en el celular. Pasa
  si:
  - el supervisor abre `orq-<slug>` en `feat/<slug>` y su pestaña sigue (REQ-6);
  - el Remote Control muestra `sup-` tras el traspaso del supervisor (REQ-1; Denis solo mira
    `sup-` desde el celular, `orq-` lo cubre E45, `msg_f1acf1bb0c56`);
  - la `pregunta:` de traspaso llega como push y espera (REQ-3, REQ-8);
  - un traspaso común cierra la vieja; uno con la toma frenada a propósito (la nueva sin
    `run-use`) no la cierra (REQ-5);
  - un plan enmendado rehace pasos sin preguntar (REQ-4); el worktree del worker se borra al
    aceptar (REQ-6); el `run-use` no duplica el run (REQ-7);
  - el `cierre` llega como push; a «¿Cierro esta pestaña?», una respuesta ambigua la deja
    abierta y vuelve a preguntar, y el OK la cierra; con `run_not_found`, queda (REQ-5, REQ-8);
  - un `handoff-clear` sin supervisor lanza sin nombre (REQ-10 raíz).

  Cada resultado va a `avance.md` con los dos commits.
- **Prueba final (paso 8 de la skill):** worker nuevo en `new-child` sobre el commit a probar,
  con `assets/prueba-final.md`: comandos `git -C <worktree de handoff-clear> rev-parse HEAD`
  (debe dar el commit de la Tarea 6) y `git -C <ídem> status --porcelain` (vacío), y E1–E54 sin
  criterios con `<HC>` en ese worktree.

## Riesgos
- `-n` puede no nombrar la sesión del Remote Control o perderse (Tarea 1).
- REQ-3 suma una espera por traspaso si Denis no está.
- Escenarios con Haiku no deterministas: un verde cuenta solo con todos los criterios.
- Riesgos aceptados: `/rename` repetido si ya se lanzó con nombre; una push por pregunta en
  ráfaga; un `run-use` fallido frena hasta que Denis decida; la toma fallida del recorrido real
  se induce a propósito.
