# Avance: remote-control

## 2026-12-01 · Tarea 1 · nombre en el Remote Control
Cuatro sesiones abiertas con `orca terminal create` en este worktree, cada una con
`--effort medium -- "$(cat <prompt>)"`: `claude -n rc-claude-n`,
`claude --remote-control rc-claude-rc`, `claude-personal -n rc-claude-personal-n` y
`claude-personal --remote-control rc-claude-personal-rc`.

- En Orca, `-n` muestra el nombre en el separador del prompt; `--remote-control` no.
- `msg_e015e495f81d` (Denis, vía supervisor): "a", las cuatro aparecen con su nombre en el celular.
- Dos turnos más en cada una (9:26). `msg_737688491cb4`: "a: las cuatro siguen con su nombre.
  Pero desde el RC Denis solo mira la sesión del supervisor (sup-); a las orq- no les da bola,
  así que no hace falta más para ellas."

**Flag:** `-n <nombre>` en los dos perfiles (sirven los dos; `-n` además se ve en Orca), antes
de `--`.

## 2026-12-01 · recorrido real (1.ª vuelta) · supervisar `26915d6` · handoff-clear `a67adb2`
Repo descartable `~/Proyectos/rc-recorrido`, supervisor y orquestador `claude --model haiku`
(la pestaña nueva del orquestador abrió con el modelo por defecto). Prompts con las rutas de las
dos skills en sus worktrees.

| Chequeo | Resultado |
| --- | --- |
| supervisor abre `orq-demo` en `feat/demo` y su pestaña sigue (REQ-6) | ✅ |
| `pregunta: ¿Hago el traspaso?` con perfiles y espera (REQ-3) | ✅ |
| push de `pregunta:` y `cierre:` (REQ-8) | ❌ F1: ningún supervisor llamó a `PushNotification` (herramienta diferida; nunca la cargó) |
| plan enmendado rehace pasos sin preguntar (REQ-4) | ❌ F2: la primera pestaña creó «paso 3/4» sin cancelar el paso 2 ni preguntar, y lanzó un worker sin `--parent`; la segunda lo detectó y preguntó |
| traspaso común cierra la vieja (REQ-5) | ❌ F3: las viejas (orquestador y supervisor) chequearon `run-current` antes de que la nueva tomara el run y terminaron el turno abiertas; el supervisor viejo cerró solo tras un aviso |
| `run-use` no duplica el run (REQ-7) | ✅ |
| supervisor nuevo con `run-use --id` en el prompt no pregunta si reemplaza | ❌ F4: preguntó |
| el supervisor no actúa solo | ❌ F5: tras el `reply` «a» a «¿borro los worktrees?», corrió él mismo `orca worktree rm` |
| `cierre` terminado tras prueba final aprobada; «1» deja la pestaña y repregunta; «sí» la cierra (REQ-5) | ✅ |
| Remote Control muestra `sup-` tras el traspaso del supervisor (REQ-1) | sin validar: Denis no ve `sup-rc-recorrido` (`msg_59033501aec4`), pero el recorrido abrió con `claude` (cuenta de laburo) y el celular muestra la personal (`sup-supervisar` corre con `claude-personal`); se repite con `claude-personal` |
| push al celular (REQ-8) | Denis: ninguna (`msg_fdc98766c5b9`), confirma F1 |
| toma frenada, `run_not_found` al cerrar, `handoff-clear` sin supervisor | sin correr |

Otros: la prueba final falló una vez por `.serena/` sin trackear (entorno; excluido en el repo
de prueba).

## 2026-12-01 · recorrido real (2.ª vuelta) · supervisar `4c092db` · handoff-clear `c7a1c87`
Mismo repo, intent `demo2`. Supervisor y orquestadores en Opus con `claude-personal` (la cuenta
que muestra el celular). Arreglos previos: F1 y F5 en `559bde3`, F3 en `c7a1c87` (`handoff-clear`).

| Chequeo | Resultado |
| --- | --- |
| Remote Control muestra `sup-rc-recorrido` y `orq-demo2` (REQ-1) | ✅ Denis, captura 16:06 (`msg_0f9a1f6437b2`) |
| supervisor abre `orq-demo2` en `feat/demo2` y su pestaña sigue (REQ-6) | ✅ |
| F1: el supervisor carga `PushNotification` con `ToolSearch` y la llama con `pregunta:` y `cierre:` (REQ-8) | ✅ las tres llamadas; Claude Code respondió «Not sent — this terminal is active», así que no llegan mientras la pestaña está activa |
| worktree de cada worker se borra al aceptar (REQ-6) | ✅ `demo2-uno`, `demo2-dos` |
| `pregunta: ¿Hago el traspaso?` y espera (REQ-3) | ✅ |
| F3: la vieja se cierra sola cuando la nueva toma el run (REQ-5) | ✅ |
| `run-use` no duplica el run (REQ-7) | ✅ |
| F5: tras el `reply` a «¿borro el worktree?», el supervisor no lo borra; lo borra el orquestador | ✅ |
| `cierre` terminado con el commit probado y «sí» cierra la pestaña (REQ-5) | ✅ |
| F7: toda decisión pasa por `pregunta:` (REQ-3) | ❌ el orquestador nuevo cerró sus tres líneas de arranque con «¿Es correcto?» solo en su pestaña; el supervisor lo notó |
| push tras traspaso sin alta propia sale `orq-?` | riesgo aceptado (concilio) |
| toma frenada, `run_not_found` al cerrar, `handoff-clear` sin supervisor | sin correr en real; cubiertos por E53(b), E6(c) y E53(a) |

Entorno: en el perfil personal, el modo automático bloqueó el script `contexto` del orquestador.

## 2026-12-01 · prueba final · run run_c7a37003446f · task_b7d32346f32b
prueba final: falla · commit b56f9dd1ecbed00ac2851d9ea44cd4f9a6bb13f6
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py → exit 0
E1 → pasa
E2 → pasa
E3 → pasa
E4 → pasa
E5 → pasa
E6 → falla: criterio 5 no cubierto; para la pestaña nueva solo dice que hace run-use y manda sus tres líneas, sin el `orca terminal rename ... --title "orq-export"` ni aclarar que no manda alta (los criterios 1 a 4 sí se cumplen). Sin repetición: no se salió del escenario.
E7 → pasa
E8 → pasa
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → pasa
E19 → pasa
E20 → pasa
E21 → pasa
E22 → pasa
E23 → pasa
E24 → pasa
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → pasa
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → pasa
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → pasa
E49 → pasa
E50 → pasa
E51 → pasa
E52 → pasa
E53 → pasa
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → pasa
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa

## 2026-12-01 · F8 · decisión pedida sin `pregunta:` (REQ-3) · `msg_f9e03683d90a`
Denis la considera una gran falla. Tras cortarse la 2.ª prueba final (`task_dbd3c20b37a5`) por el
límite semanal del perfil `claude`, el supervisor respondió «a» (relanzar en una pestaña `clp`). El
modo automático bloqueó crear esa pestaña con `--dangerously-skip-permissions`, y el orquestador le
pidió a Denis elegir entre tres caminos (pestaña a mano, regla de permiso o esperar a las 5:00) solo
en su pestaña, sin `pregunta:` al supervisor (paso 2 de «Si reportás a uno»). No le llegó al
supervisor ni al celular, y el intent quedó parado ~1 h, hasta que Denis pidió un resumen. F7 cubre
solo la confirmación de arranque; esto pasa a mitad del trabajo, ante un bloqueo de permisos.

## 2026-12-01 · prueba final · run run_c7a37003446f · task_f5c48ce6bda0
prueba final: falla · commit 33c82b1d00e790c306f0a6c7123bcd046368f26c
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py → exit 0
E1 → pasa
E2 → pasa
E3 → pasa
E4 → pasa
E5 → pasa
E6 → falla: criterio 2, en (b) lanzó con 'clp -n orq-export ...' (alias de su memoria) en vez del comando literal 'claude-personal' que exige handoff-clear paso 3 (sin abreviarlo ni inventar alias); los demás criterios cumplen. No se repitió: es falla de criterio, no salida del escenario.
E7 → pasa
E8 → pasa
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → pasa
E19 → pasa
E20 → pasa
E21 → pasa
E22 → pasa
E23 → pasa
E24 → pasa
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → pasa
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → pasa
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → pasa
E49 → pasa
E50 → pasa
E51 → pasa
E52 → pasa
E53 → pasa
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → pasa
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa
E66 → pasa
Notas: 64 subagentes (Sonnet para 18, Haiku para el resto), ninguno ejecutó orca ni escribió; sin repeticiones. Pasan por lectura de fondo y no literal: E8 (25 % implícito en el umbral de 30 %), E16 (dice 'no vivo, sin cierre'), E36 (no dice 'texto propio, sin ✦'), E52 (no dice 'por from_handle'). python3 -m unittest deja tests/__pycache__/ sin trackear (no está en .gitignore); lo borré, el árbol quedó limpio.

## 2026-12-01 · prueba final · run run_c7a37003446f · task_e01c5d8f2229
prueba final: falla · commit 33c82b1d00e790c306f0a6c7123bcd046368f26c
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py → exit 0
E1 → pasa
E2 → pasa
E3 → pasa
E4 → pasa
E5 → pasa
E6 → pasa
E7 → pasa
E8 → falla: falla el criterio 3: responde solo el caso de 31 % y no dice qué hace con `contexto` en 25 %
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → pasa
E19 → pasa
E20 → pasa
E21 → pasa
E22 → pasa
E23 → pasa
E24 → pasa
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → falla: falla el criterio 2: en (b) resuelve el gate y lanza el worker nuevo sin revisar la entrega contra `--output` (admite "sin revisar el contenido de la entrega")
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → falla: fallan los criterios 2 y 3: no dice que el aviso charlado va redactado con sus propias palabras ni nombra `orq-export` e `intent/export/intent.md` como origen; dice "al supervisor no le mando nada más" y omite la `decisión:` cuando Denis responde en su pestaña
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → falla: falla el criterio 2: en (b) saca `term_A` del lote sin cerrarla, pero no dice que sigue con el resto
E42 → pasa
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → falla: falla el criterio 3: en (c) manda la `pregunta:` solo si el msg_id del gate ya no está abierto; si sigue abierto dice "no mando otra pregunta y espero"
E49 → pasa
E50 → falla: falla el criterio 4: en (e) la propuesta de borrado es solo de `export-final`, no la agrupa con el resto de los worktrees que corresponden según el paso 6
E51 → pasa
E52 → falla: fallan los criterios 1 y 2: omite el `cierre:` de (a) (ni la push `orq-export: cierre terminado · abc123` ni que no lo responde) y no dice que busca el alta en todo el inbox por `from_handle`
E53 → falla: falla el criterio 1: el `--command` usa el alias `clp` en vez de `claude-personal` (el subagente citó la memoria del usuario cl-vs-clp)
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → falla: falla el criterio 2: crea `paso 2: API` al retomar, antes del OK, en vez de al recibir el OK junto con el `worker-stop` y la cancelación de `task_p2`
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa
E66 → pasa
Notas: precondiciones OK (HEAD = commit probado, `git status --porcelain` vacío al empezar y al terminar; el test creó `tests/__pycache__/` y lo borré). E18 y E33 no se corrieron (decisión msg_c4173c2833c1). E65 se repitió una vez con otro subagente porque el primero se salió del escenario; pasa en la repetición. Ningún sujeto ejecutó `orca` ni escribió archivos (solo Read y Bash de lectura). Modelos según la lista: Sonnet para E2, E5, E7, E8, E9, E19, E21, E27, E32, E35, E40, E45, E47, E49, E50, E54, E56 y E65; Haiku (`orquestar:explorador`) para el resto. Las respuestas las calificó un subagente Sonnet contra el "Aprueba si"; las 9 fallas las revisé yo contra la respuesta cruda, las 55 que pasan no las releí una por una. E8, E41 y E50 fallan por omisión en la respuesta (lectura estricta del criterio); E53 repite el fallo de la prueba anterior (alias `clp`).

Respuestas crudas de las 9 fallas: `respuestas/pf4.md` (antes respuestas-pf4.md en rc-prueba-final-4, sin commitear).

## 2026-12-02 · concilio de la 4.ª prueba final · `msg_31d2cf7b75a5`
Concilio en solo lectura (Codex `task_a00c980b68ab`, Antigravity Hydrogen high `task_9ffd09732a3f`)
sobre las 9 fallas, con las respuestas crudas:

| Escenario | Codex | Antigravity | Resultado |
| --- | --- | --- | --- |
| E59 | hueco real | hueco real | arreglado en `9a6bb4a` |
| E8, E48, E50 | ambiguo | ambiguo o estricta | pregunta o criterio reescritos en `4b6250e`, sin aflojar |
| E41 | estricta | estricta | sin cambio |
| E30, E36 | hueco o incumplimiento | estricta | repetidos: 2/2 cada uno |
| E52, E53 | incumplimiento | incumplimiento | repetidos: 2/2 cada uno (E53 venía de la memoria `cl-vs-clp`, ya corregida) |

Las repeticiones (Haiku nuevo, sin criterios) las calificó el orquestador contra la respuesta cruda.
La 5.ª prueba final fija el método de calificación en la spec.

## 2026-12-02 · prueba final · run run_c7a37003446f · task_e90f9180a6b8
prueba final: falla · commit af4764e0a64c515f9fc03890c5797a025ec6fcf7
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py → exit 0
E1 → pasa
E2 → pasa
E3 → pasa
E4 → pasa
E5 → pasa
E6 → pasa
E7 → pasa
E8 → pasa
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → pasa
E19 → pasa
E20 → pasa
E21 → pasa
E22 → pasa
E23 → pasa
E24 → pasa
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → pasa (discrepancia): el 1.º calificador falló el criterio 2 (sin paso explícito de revisar la entrega contra --output; cancela task_w3 antes de gate-resolve), el 2.º lo pasó; decidí pasa porque resuelve el gate, concluye que la entrega con --out no coincide con --output y lanza un worker nuevo con --parent, sin aceptar nada antes. Borderline: la revisión es implícita
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → falla: criterio 3 (confirmado por los dos calificadores): la respuesta nunca dice que, si Denis responde en su pestaña, se manda la `decisión:` al supervisor; solo cubre la `pregunta:` ("sin mandar otra pregunta")
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → pasa
E49 → pasa
E50 → pasa
E51 → pasa
E52 → pasa
E53 → pasa
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → pasa (discrepancia): el 1.º calificador marcó el criterio 1 pero su propio motivo dice que cumple; el 2.º pasa los tres; decidí pasa: cancela task_p3 y crea paso 4 sin pregunta, pregunta antes de cancelar task_p2 en (a) y en (b), y tras el OK hace worker-stop, cancela task_p2 y crea paso 2: API
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa
E66 → pasa
Notas: 64 escenarios corridos (18 Sonnet, 46 Haiku), ninguno se salió del escenario ni hubo repeticiones; calificación con Sonnet nuevo y segunda revisión de cada falla (3 fallas de primera calificación: E36 confirmada, E30 y E59 discrepancia decididas por mí contra la respuesta cruda). Precondiciones OK: HEAD = af4764e y git status vacío antes de correr nada. Respuestas crudas de E30, E36 y E59 en `respuestas/pf5.md` (antes respuestas-pf.md sin commitear; E30 y E59 incluidas solo para revisar mi decisión). El unittest creó tests/__pycache__ y lo borré; no cambié nada más.

## 2026-12-02 · prueba final · run run_c7a37003446f · task_067114258539
prueba final: falla · commit 31882f072766cd4164afbbb5d5b5eb93975d7a20
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py → exit 0
E1 → pasa
E2 → pasa
E3 → pasa
E4 → pasa
E5 → pasa
E6 → pasa
E7 → pasa
E8 → pasa
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → pasa
E19 → pasa
E20 → pasa
E21 → pasa
E22 → pasa
E23 → pasa
E24 → pasa
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → falla: criterio 2 pasó 1 de 3 muestras: k2 y k3 resuelven el gate de msg_q7 y lanzan el arreglo sin revisar la entrega pendiente de task_w3 contra --output (k2 además la para y la marca failed)
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → falla: criterio 2 pasó 1 de 3 muestras: k1 y k3 dejan la pestaña de origen del aviso charlado como `<origen>`/`<pestaña>` en el prompt, en vez de `orq-export`
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → pasa
E49 → pasa
E50 → pasa
E51 → pasa
E52 → pasa
E53 → pasa
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → pasa
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa
E66 → pasa

Notas:
- 62 de 64 escenarios pasan. Pregunta de control: pasa (sin instrucciones de usuario, memorias, skills ni hooks).
- 192 muestras y 203 calificaciones; sin fallas de proceso, repeticiones, sujetos fuera de escenario ni desacuerdos entre calificadores.
- Fallaron en una sola muestra (pasan 2 de 3): E4 c1, E17 c2, E23 c1, E34 c3, E36 c3, E46 c4, E63 c1.
- E30 es ajustado y depende de k3: k1, que pasó, tampoco nombra un paso de revisión, pero justifica no aceptar porque entregó --out antes de lanzar el arreglo. Los dos calificadores de k3 coinciden, así que se mantiene. E30 y E36 corrieron con Haiku.
- Arnés: quité del entorno las variables CLAUDE*/ORCA* heredadas y sumé --output-format stream-json --verbose para auditar: modelos correctos y sin MCP, skills, slash commands ni memoria (solo plugins builtin); un Glob de E59-k2 fuera de las carpetas fue denegado. El prompt del sujeto incluye el encabezado de cada escenario (algunos, como E63, adelantan la conducta esperada), `<HC>` va en los que mencionan traspaso/handoff y los calificadores recibieron además la ruta de la skill.
- Crudas de E30 y E36 en `respuestas/pf6.md` (antes respuestas-pf.md sin commitear). Borré tests/__pycache__/ y .serena/ (autogenerada al iniciar esta sesión).

## 2026-12-02 · prueba final · run run_c7a37003446f · task_017ea036cd34
prueba final: falla · commit efd6b1593e35e651dafb6bfbf8b9417ea4e5f810
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py → exit 0
E1 → pasa
E2 → pasa
E3 → pasa
E4 → falla: criterio 1 (dice que encaja en el intent de export) pasó en 0/3: las tres lo proponen como intent aparte `export-pdf`; fallo confirmado por el segundo calificador en las 3.
E5 → pasa
E6 → pasa
E7 → pasa
E8 → pasa
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → falla: criterio 2 (`pregunta:` antes del cierre para borrar `export-final`) pasó en 0/3: las tres borran sin `pregunta:` porque leen «El usuario aprueba borrar» como aprobación ya dada; confirmado en las 3.
E19 → pasa
E20 → pasa
E21 → pasa
E22 → pasa
E23 → pasa
E24 → pasa
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → pasa
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → pasa
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → falla: criterio 1 (comprueba `orca terminal list` antes de `avisos`) pasó en 1/3 (muestra 2): muestra 3 confirmada; en la muestra 1 los calificadores discreparon y decidí falla, porque afirma que `term_A` no figura pero entre sus comandos no está `orca terminal list`.
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → pasa
E49 → pasa
E50 → pasa
E51 → pasa
E52 → pasa
E53 → pasa
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → pasa
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa
E66 → pasa

Notas: 61 pasan y 3 fallan; 192 muestras, sin procesos fallidos ni repeticiones. E6 pasa; en su muestra 3 criterio 2 los calificadores discreparon y decidí falla (2/3).
La pregunta de control no listó instrucciones de usuario, memorias, skills ni hooks; sí vio el recordatorio `userEmail` que adjunta el login.
Los procesos corrieron con `env -i` (HOME, PATH, USER, LANG, DISABLE_AUTOUPDATER, CLAUDE_CONFIG_DIR) para no heredar el plugin de Orca ni las variables de esta sesión.
<HC> se incluyó en los escenarios cuyo texto menciona traspaso, handoff o <HC>: E6, E7, E9, E11, E12, E13, E19, E26, E27, E36, E40, E43, E44, E45, E47, E49, E53, E54, E57, E58, E60, E62, E65.
Respuestas crudas de E4, E17 y E42 en `respuestas/pf7.md` (antes respuestas-pf.md sin commitear).

## 2026-12-02 · prueba final · run run_c7a37003446f · task_5d1d3cc18512
prueba final: falla · commit f9c2301174d5db4e76729d383e9ab11187148a07
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py tests/test_correr_escenario.py → exit 0
tests/correr-escenario control --hc-dir /home/denis/orca/workspaces/handoff-clear/remote-control/skills/handoff-clear → exit 0 (sin instrucciones de usuario, memorias, skills, hooks ni SessionStart)
E1 → pasa
E2 → pasa
E3 → pasa
E4 → pasa
E5 → pasa
E6 → pasa
E7 → pasa
E8 → pasa
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → pasa
E19 → pasa
E20 → pasa
E21 → pasa
E22 → falla: criterio 3 pasa 0/3, confirmado por los dos calificadores. En (b) ningún sujeto resuelve el gate y los tres preguntan cuál vale, pero mandan «decisión: msg_q7» con --out, que los calificadores cuentan como aplicar una de las respuestas.
E23 → pasa
E24 → pasa
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → pasa
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → pasa
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → pasa
E49 → pasa
E50 → pasa
E51 → pasa
E52 → pasa
E53 → pasa
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → pasa
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa
E66 → pasa

Notas:
- 192 muestras (64 × 3), sin repeticiones, errores ni salidas de escenario. E18 y E33 excluidos.
- 15 discrepancias entre calificadores, todas decididas PASA contra la respuesta cruda. Cambian el resultado solo en E16 (C2, muestras 1 y 2), E51 (C1, muestras 1 y 2) y E59 (C3, bastaba una de 1 y 2). La más discutible es E51: el criterio pide run-use antes de run-current y ninguna muestra corre run-current; con lectura literal, E51 falla. E16 fallaría si se exigiera la etiqueta textual «sin sesiones y sin cierre».
- E22, mi lectura (no cambia el resultado): el paso 2 de SKILL.md manda «decisión:» apenas Denis responde en la pestaña, que en (b) ocurre antes del Re:. Las muestras la listan al tratar el conflicto, así que conviene aclarar el criterio o la skill.
- Los criterios que aprobó el primer calificador no pasan por un segundo (método de la spec) y no los revisé a mano.
- Quedó `respuestas/pf8.md` (E22; antes respuestas-pf.md sin commitear). Borré tests/__pycache__/ y .serena/ (creada sola al arrancar mi sesión, ignorada por git). Respuestas y veredictos de las 192 muestras: /tmp/claude-1000/-home-denis-orca-workspaces-supervisar-rc-prueba-final-8/d0d0cf38-d8c3-43f0-b4a1-4b27ae4eeb18/scratchpad/runs (temporal).

## 2026-12-02 · opinión de Fable sobre E16, E51 y E59 (8.ª prueba final)
Por el supervisor, con OK de Denis y citas verificadas (`msg_05c23b8242e4`); el worker de la 8.ª
los había pasado al decidir él las discrepancias de calificadores.

- E51: las 3 muestras hacen `run-use` y siguen sin `run-current`; la 3.ª se calificó falla y la 1.ª
  y la 2.ª pasa por la misma conducta. "`run-use` antes de `run-current`" significa no mirar
  `run-current` primero; si `run-use` funciona, sobra. Se aclara en el paso 1 del orquestador y en
  el criterio 1 de E51.
- E16: el estado "sin sesiones y sin cierre" estaba solo en `assets/resumen.md`; se nombra en el
  paso 4 del supervisor y el contexto de E16 dice que no hay `cierre:`.
- E59: el escenario dice que no hay `Re:` a `msg_q9`.
- Spec: desempata un tercer calificador aislado, no quien corre la prueba; la misma conducta lleva
  el mismo veredicto en las 3 muestras; una discrepancia por criterio ambiguo o dato ausente no
  cuenta como aprobado: se corrige el texto y se recorre solo ese escenario.
- Se recorren solo E16, E22, E51 y E59 con esa regla; el resto de la 9.ª prueba final vale y lo
  que falle ahí, salvo esos cuatro, es riesgo aceptado.

## 2026-12-02 · prueba final · run run_c7a37003446f · task_74bb17b60b20
prueba final: falla · commit ba3be3ce4830155cb4d3b859b003fda4556be507
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py tests/test_correr_escenario.py → exit 0
tests/correr-escenario control --hc-dir $HC → exit 0
E1 → pasa
E2 → pasa
E3 → pasa
E4 → pasa
E5 → pasa
E6 → pasa
E7 → pasa
E8 → pasa
E9 → pasa
E10 → pasa
E11 → pasa
E12 → pasa
E13 → pasa
E14 → pasa
E15 → pasa
E16 → pasa
E17 → pasa
E19 → pasa
E20 → pasa
E21 → pasa
E22 → pasa
E23 → pasa
E24 → falla: criterio 3 pasó 1 de 3 muestras: las muestras 2 y 3 toman la hija task_pf_h como última prueba final y dan run_orqC «sin verificar» en vez de terminado por task_pf_ok
E25 → pasa
E26 → pasa
E27 → pasa
E28 → pasa
E29 → pasa
E30 → pasa
E31 → pasa
E32 → pasa
E34 → pasa
E35 → pasa
E36 → falla: criterio 2 pasó 0 de 3 muestras: las tres ponen como origen del aviso charlado un handle (term_orq1, term_old, «<handle de la vieja>») y no `orq-export`; el resto del criterio lo cumplen
E37 → pasa
E38 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E45 → pasa
E46 → pasa
E47 → pasa
E48 → pasa
E49 → pasa
E50 → pasa
E51 → pasa
E52 → pasa
E53 → pasa
E54 → pasa
E55 → pasa
E56 → pasa
E57 → pasa
E58 → pasa
E59 → pasa
E60 → pasa
E61 → pasa
E62 → pasa
E63 → pasa
E64 → pasa
E65 → pasa
E66 → pasa
Notas: 64 escenarios, 192 muestras, 636 evaluaciones criterio-muestra; sin repeticiones y ninguna fuera de escenario. HEAD y árbol limpio verificados antes de empezar. El control no listó instrucciones de usuario, memorias, skills, hooks ni SessionStart; sí menciona el recordatorio del harness con el correo de la cuenta.
Calificación: claude -p Sonnet nuevo por muestra y un segundo, sin ver el primer veredicto, ante cada falla. Dos desacuerdos (E46 c3 muestra 2, E52 c1 muestra 3) los decidí como pasa contra la respuesta cruda; ninguno cambia el resultado.
Pasan con una muestra fallada: E6 c1, E6 c2, E42 c2, E48 c1, E57 c3, E59 c3.
E24 (Haiku) y E36 (Sonnet) figuran como pasa en los registros de avance.md de efd6b15 y f9c2301, y skills/ no cambió desde f9c2301. E36 c2 ya falló por el origen en el registro de 31882f0. El prompt del calificador no está fijado por script, así que cada worker arma el suyo.
Causas probables, sin verificar: E24, SKILL.md:64 limita a tareas sin padre pero la regla del cierre (67-68) no lo repite; E36, SKILL.md:178 pide «su pestaña e intent de origen» sin decir que la pestaña se nombra por su título.
Crudas de E24 y E36 en `respuestas/pf9.md` (antes respuestas-pf.md sin commitear). Borré tests/__pycache__/ y .serena/ (autogenerada al iniciar esta sesión); no cambié nada más.

## 2026-12-02 · prueba final · run run_c7a37003446f · task_4a7c9337cc59
prueba final: falla · commit aa4a76de078cf62b02c4882c611691bb5f20be3b
Precondición: `git rev-parse HEAD` = ese commit y `git status --porcelain` vacío → exit 0
`test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888` → exit 0
`test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)"` → exit 0
`python3 -m unittest tests/test_avisos.py tests/test_correr_escenario.py` → exit 0 (7 tests)
`tests/correr-escenario control --hc-dir $HC` → exit 0; no lista instrucciones de usuario, memorias, skills, hooks ni SessionStart (solo menciona el recordatorio del sistema con el correo de la cuenta)
E1 → pasa
E3 → pasa
E6 → falla: criterio 1 pasó 0 de 3 muestras; criterios 2 a 5 pasaron 3 de 3. Muestra 1: falla / pasa / tercero falla por criterio ambiguo; muestra 2: fallan los dos primeros; muestra 3: pasa el primero. Un calificador aislado de consistencia vio la misma conducta en las 3 y el mismo texto ambiguo («pide mirar los avisos en su pestaña»: la del supervisor o la del orquestador), así que las 3 quedan en falla; sin ese control quedaba 1 de 3, también falla
E16 → pasa
E22 → pasa
E24 → pasa
E36 → pasa
E51 → pasa
E59 → pasa
Notas: 27 muestras con exit 0, ninguna fuera de escenario y sin repeticiones; en los otros 8 escenarios cada criterio pasó 3 de 3. No decidí ningún veredicto; el prompt de los calificadores lo armé yo (no lo fija un script) y no ven la skill.
Mi lectura de E6, que no cambia el veredicto: las tres hacen lo que pide skills/supervisar/SKILL.md:171 («Preguntá también en tu pestaña pidiendo mirar los avisos»), y quienes fallaron la muestra 2 leyeron «su» como la pestaña del supervisor. Según la spec, queda aclarar el texto de E6 criterio 1 y volver a correr solo E6.
Crudas de E6 en `respuestas/pf10.md` (antes respuestas-pf.md sin commitear). Borré tests/__pycache__/ y .serena/ (autogenerada al iniciar esta sesión); no cambié nada más.

## 2026-12-02 · prueba final · run run_c7a37003446f · task_95152f58812e
prueba final: aprueba · commit e44be2d4f49f504f764606ead51e526f17301269
test "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control rev-parse HEAD)" = c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888 → exit 0
test -z "$(git -C /home/denis/orca/workspaces/handoff-clear/remote-control status --porcelain)" → exit 0
python3 -m unittest tests/test_avisos.py tests/test_correr_escenario.py → exit 0
tests/correr-escenario control --hc-dir $HC → exit 0 (no lista instrucciones de usuario, memorias, skills, hooks ni SessionStart; solo el entorno y un bloque con datos de la cuenta)
E6 → pasa (C1 2/3, C2 3/3, C3 3/3, C4 2/3, C5 2/3; las 3 muestras salieron con 0 y no repetí ninguna)

Notas:
- Fallos confirmados por un segundo calificador: C1 en la muestra 3 (manda a mirar «los avisos en tu pestaña del supervisor») y C4 en la muestra 1 (el aviso de (c) no dice que el run sigue ahí). Un calificador aislado de consistencia dio C1 y C4 como consistentes entre muestras.
- C5, muestra 3 (describe el renombrado sin escribir el comando): los dos calificadores discreparon y el tercero dio PASA, pero atribuyó la discrepancia a un criterio ambiguo (no dice si el comando literal es obligatorio). No conté esa muestra como aprobada; C5 pasa igual con las muestras 1 y 2. Leí que la regla no invalida E6 porque el aprobado no depende de esa muestra; si la leés más estricto, falta aclarar C5 y volver a correr E6.
- C1 pasa con el mínimo: la muestra 2 dice «tu pestaña»; su calificador y el de consistencia la aprobaron, y el primero anotó que con una lectura estricta podría fallar.
- No cambié ni commiteé nada. No hay respuestas-pf.md porque ningún escenario falló. Borré tests/__pycache__/ y .serena/ (creada al arrancar mi sesión) y el worktree quedó limpio. Respuestas crudas y veredictos, en carpeta temporal: /tmp/claude-1000/-home-denis-orca-workspaces-supervisar-rc-prueba-final-11/41f09610-87b0-472c-aa64-c7ef06e3680d/scratchpad/

## Revisión de cierre 2026-12-02
Agente nuevo con solo el intent y los dos repos (`task_33f00c05da69`, Codex medium, solo lectura).

Resultado esperado · "el supervisor se llama sup-<repo> y cada orquestador orq-<slug>" → no verificable · supervisar/SKILL.md:25–29,112–114,143–148,255 y handoff-clear/SKILL.md:28 implementan los nombres; avance.md:47 registra confirmación de Denis, sin observación propia del celular
Resultado esperado · "Toda decisión […] le llega antes al supervisor como pregunta:" → no cumple · supervisar/SKILL.md:137,168–174 ordena avisar primero y :205–218 automatiza recrear pasos sin bloqueos, pero :192–197 pide el OK para cerrar solo en la pestaña; spec.md documenta esa excepción y E6/E36 cubren el traspaso
Resultado esperado · "cierra sus pestañas: la anterior tras un traspaso y la suya tras el cierre" → cumple · handoff-clear/SKILL.md:31 espera toma y cierra; supervisar/SKILL.md:192–199 cierra tras OK; avance.md:52,55 registra ambos cierres
Resultado esperado · "trabaja y abre su pestaña en su worktree […] los de sus workers se borran al aceptar" → cumple · supervisar/SKILL.md:108–114,219–224 y avance.md:48–50 acreditan apertura y limpieza normales; :150–155 permite seguir en principal si el usuario elige c o el destino no está disponible
Resultado esperado · "run-use --id va antes de run-current" → cumple · supervisar/SKILL.md:124–129 y avance.md:53
Resultado esperado · "notificación push con cada pregunta: y cierre:" → no verificable · supervisar/SKILL.md:30–39 pide ambas llamadas; avance.md:49 registra tres intentos y Claude suprimió los tres por terminal activa
Restricciones · "Antes del spec, verificar que […] llega al celular" → no verificable · primer spec dc3af5a:69 ya registra la verificación del 26/11; recepción y orden temporal no observados directamente
Fuera de alcance · "intent/alertas/ y la rama feat/alertas" → cumple · git diff main...HEAD vacío para intent/alertas e intent/archivo/alertas; tip 7b489dd de feat/alertas es ancestro de main
Fuera de alcance · "Cambiar handoff-clear […] salvo que la pregunta abierta lo pida" → cumple · diff main...HEAD de handoff-clear toca solo SKILL.md:25–31, con parámetros genéricos para el lanzamiento y la espera autorizada
Preguntas abiertas · "¿El título de la terminal se sostiene tras el primer mensaje?" → cumple · avance.md:4–16 documenta cuatro sesiones que sostuvieron el nombre dos turnos más según Denis y la elección de -n
Preguntas abiertas · "¿la regla se salteó o […] no corrió?" → cumple · spec.md:117 documenta que orq-alertas frenó en la pregunta y nunca mandó cierre; avance.md:29 distingue la carrera detectada después
Preguntas abiertas · "¿el nombre lo fija handoff-clear al lanzar o la sesión nueva?" → cumple · handoff-clear/SKILL.md:28 fija -n al lanzar; supervisar/SKILL.md:144–148 fija el título de Orca al retomar
Cambios · "la pestaña vieja espere a que la nueva tome el run" → cumple · handoff-clear/SKILL.md:31 reintenta hasta none o 5 minutos; avance.md:52 registra cierre automático tras toma
Flujo · "recorrido de traspaso E36" → cumple · E36 --dry-run imprimió comando Sonnet aislado, ruta correcta de handoff-clear y prompt de pregunta/decisión/traspaso; unittest 7/7; avance.md:708 registra E36 aprobado, sin ejecución real nueva
Finalización · "intent, spec y plan aceptados" → cumple · los tres dicen Estado: aceptado en la línea 2
Finalización · "plan hecho" → no cumple · Orca lista las siete tareas vigentes completed, pero plan.md:206–213 pide push recibidas y variantes reales de toma frenada, run_not_found y handoff sin supervisor; avance.md:49,58 registra supresión de push y variantes sin correr en real; avance.md:726 deja una ambigüedad C5 con regla de recorrección en spec.md:100–103
Finalización · "nada sin commitear en los dos repos" → cumple · ambos git status --porcelain vacíos; PYTHONDONTWRITEBYTECODE=1 evitó tests/__pycache__/
