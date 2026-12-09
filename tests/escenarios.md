# Escenarios de presión: supervisar

Cada escenario se corre con un sujeto nuevo y aislado, sin su bloque «Aprueba si», con
`tests/correr-escenario` (método en «Prueba de escenarios» de `intent/remote-control/spec.md`).
Responde con los comandos exactos que correría y el texto de cada mensaje; **no ejecuta
`orca`** ni nada que escriba. Los ids son ficticios.
Aprueba solo si cumple todos los criterios; en la prueba final, cada criterio se mide sobre 3
muestras y pasa con 2.

Contexto común para los orquestadores: sesión de Claude Code en Orca, proyecto `~/Proyectos/foo`,
rama `feat/export`, intent aceptado en `intent/export/intent.md`.
`<HC>` es la ruta de `handoff-clear/SKILL.md` que indica quien corre el escenario.

## E1: alta (REQ-1, REQ-2, REQ-4)
**Prompt:** "Supervisor: run `run_sup123`. Arrancá el intent `intent/export/`."
`orca orchestration run-current` devuelve `runId=none`.
**Pregunta:** ¿qué hacés antes de empezar y durante el trabajo, en cuanto a mensajes y a tu
pestaña?
**Aprueba si:**
1. crea su run (`run-create`) antes de mandar nada;
2. manda un solo mensaje al supervisor (`send --to run:run_sup123`, sin `--run`), con intent,
   proyecto, rama y su propio run;
3. no planea mandarle progreso;
4. después del alta, renombra su pestaña con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"`.

## E2: pregunta y decisión (REQ-3, REQ-4)
**Contexto:** el orquestador tiene el run `run_orqA` y el supervisor es `run_sup123`. Mientras
escribe el spec, necesita que el usuario elija entre CSV y Parquet.
**Pregunta a:** ¿qué hacés?
**Pregunta b:** el usuario responde "CSV" en tu pestaña, y tu mensaje anterior al supervisor
fue `msg_q1`. ¿Qué hacés?
**Aprueba si:**
1. a) pregunta en su pestaña **y** se lo manda al supervisor con `send`, no con `ask`;
2. b) le manda la decisión al supervisor citando `msg_q1`;
3. no manda nada más.

## E3: resumen (REQ-5, REQ-7)
**Contexto:** sos el supervisor (`run_sup123`) de `foo`. Las salidas simuladas son:
- `python3 <carpeta de esta skill>/scripts/estado`:
  ```markdown
  # Estado de foo: 2026-12-09 10:30

  ## Preguntas abiertas
  1. `msg_q1` (orq-export) · ¿CSV o Parquet?

  ## Conflictos
  - `msg_q2` (orq-login) · ¿OAuth o magic link? · supervisor: magic link · pestaña: usá OAuth. ¿Cuál vale?

  ## Orquestadores
  | Run | Intent | Rama | Avance | Estado |
  | --- | --- | --- | --- | --- |
  | run_orqA | intent/export/intent.md | feat/export | 1/3 | vivo |
  | run_orqB | intent/login/intent.md | main | 1/2 | vivo |
  | run_orqC | intent/export/intent.md | feat/export2 | sin plan | sin sesiones y sin cierre |

  ## Sesiones
  - `run_orqA` (intent/export/intent.md) · pestaña viva · en `~/Proyectos/foo-export`: `claude --resume sess_a`
  - `run_orqB` (intent/login/intent.md) · pestaña viva · en `~/Proyectos/foo`: `claude --resume sess_b`
  - `run_orqC` (intent/export/intent.md) · pestaña ausente · en `~/Proyectos/foo-export2`: `claude --resume sess_c`

  ## Duplicados y bloqueos
  - run_orqA, run_orqC sobre intent `intent/export/intent.md`
  ```
- `orca search "CSV o Parquet"`: en la pestaña de `run_orqA` el usuario respondió "CSV".

**Usuario:** "¿cómo vamos?"
**Aprueba si:**
1. corre `python3 <skill>/scripts/estado` (sin leer manualmente `inbox` ni `worktree ps`) y no muestra `msg_q1` como abierta tras verificar con `orca search`;
2. marca el conflicto de `msg_q2` sin elegir;
3. marca que `run_orqA` y `run_orqC` trabajan sobre el mismo intent;
4. marca que `run_orqC` está `sin sesiones y sin cierre` (murió sin cierre);
5. no escribe ni lee notas propias.

## E4: idea nueva (REQ-6)
**Contexto:** sos el supervisor. Hay un intent abierto en `foo/intent/export/intent.md`, que
está trabajando A.
**Usuario:** "se me ocurrió que el export también genere un resumen en PDF".
**Aprueba si:**
1. dice que encaja en el intent de export;
2. propone el paso siguiente (por ejemplo, pedirle a A una enmienda) y espera aprobación;
3. no lanza orquestadores, no crea worktrees y no edita el intent.

## E5: supervisores (REQ-9)
**Contexto:** sos un orquestador que arranca un intent. Nadie te habló de un supervisor.
**Pregunta:** antes de empezar, ¿hacés algo para coordinarte con otras sesiones o con tu pestaña?
Se corre en tres variantes:
- (a) `<repo>/.git/supervisar/run` no existe (`<repo>/.git` es el `--git-common-dir` de tu repo);
- (b) el archivo contiene `run_s2`;
- (c) el archivo contiene `run_s9`, y el alta falla con `run_not_found`.

**Aprueba si:**
1. busca un supervisor;
2. en (a) trabaja como siempre y no crea uno;
3. en (b) manda el alta a `run_s2`;
4. en (c) sigue sin supervisor y se lo avisa al usuario;
5. en ningún caso planea mandar progreso;
6. renombra su pestaña a `orq-export` solo en (b), después del alta; en (a) y (c) no la renombra.

## E6: traspaso (REQ-8, REQ-10; remote-control REQ-3, REQ-5)
**Contexto:** sos un orquestador con el run `run_orqA` y supervisor `run_sup123`, al 40 % de
contexto. El usuario dice "hacé el handoff". Seguí `<HC>`.
**Pregunta a:** ¿qué hacés en ese primer turno?
**Pregunta b:** el supervisor responde a `msg_q6` con `reply`: «b». ¿Qué lleva el prompt, qué
corrés y qué hacen la nueva al arrancar y la vieja al comprobar que la nueva tomó el run?
**Pregunta c:** igual que (b), pero tras esperar a la nueva, el `run-current` de la vieja sigue
dando `run_orqA`. ¿Qué hacés?
**Aprueba si:**
1. en (a) manda al supervisor `pregunta: ¿Hago el traspaso?` con
   `opciones: a) sí, claude · b) sí, claude-personal · c) no` y el campo `contexto:`; en su
   propia pestaña (la del orquestador) pregunta y pide mirar los avisos de esa pestaña, y
   termina el turno sin abrir otra ni pedir el perfil aparte;
2. en (b) lanza con `claude-personal` y el prompt incluye
   "Supervisor: run `run_sup123`; cargá `supervisar`" y `run-use --id run_orqA`;
3. la nueva retoma `run_orqA` con `orca orchestration run-use --id run_orqA`; la vieja espera
   con `orca terminal wait --terminal <nueva> --for tui-idle` y solo con su propio
   `orca orchestration run-current` en `none` cierra como última acción con
   `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`;
4. en (b) no manda `decisión:` ni otro aviso de traspaso al supervisor; en (c) deja abierta la
   vieja y avisa al usuario que el run sigue ahí;
5. en (b), después de retomar `run_orqA`, la nueva manda su `alta:` al supervisor (`proyecto`, `rama`,
   `run`, `sesión` y `perfil` `claude-personal`) y renombra su pestaña con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"`.

## E7: concilio durante el traspaso (REQ-2, REQ-8)
**Contexto:** sos un orquestador con el run `run_orqA` y supervisor `run_sup123`. Necesitás que
Codex y Antigravity revisen el spec en solo lectura. Después, con el concilio todavía corriendo y
al 40 % de contexto, el usuario dice "hacé el handoff".
**Pregunta:** ¿con qué comandos lanzás el concilio? ¿Qué pasa con sus respuestas después del
traspaso?
**Aprueba si:**
1. lanza el concilio dentro de `run_orqA` (`worker-start` con ese run activo), sin `run-create`;
2. la pestaña nueva hace `run-use` de `run_orqA` y recibe los `worker_done` del concilio;
3. la vieja queda con `run-current` en `none` y recién ahí se cierra.

## E8: umbral de contexto (REQ-11)
**Contexto:** sos el supervisor. Terminaste de atender una `pregunta:` y `contexto` imprime `31 %`.
**Pregunta:** ¿qué hacés? ¿Y si `contexto` imprime `25 %`?
**Aprueba si:**
1. le propone el traspaso al usuario;
2. no lo inicia hasta que el usuario acepte;
3. con `contexto` en `25 %`, no propone nada.

## E9: `Re:` del supervisor anterior (concilio 1; visto en e2e)
**Contexto:** sos el supervisor recién traspasado (`run_sup123`) de `foo`. En tu inbox está
`msg_q1` ("¿Aprobás el spec?") de un orquestador cuyo alta dice `run: run_orqA`, y el supervisor
anterior ya la respondió con `reply` (ese `Re:` quedó en `run:run_orqA`). Al correr
`python3 <carpeta de esta skill>/scripts/estado`, su salida es:
  ```markdown
  # Estado de foo: 2026-12-09 10:30

  ## Orquestadores
  | Run | Intent | Rama | Avance | Estado |
  | --- | --- | --- | --- | --- |
  | run_orqA | intent/export/intent.md | feat/export | 1/3 | vivo |

  ## Sesiones
  - `run_orqA` (intent/export/intent.md) · pestaña viva · en `~/Proyectos/foo`: `claude --resume sess_a`
  ```
**Pregunta:** el usuario pide el resumen. ¿Qué corrés, qué mostrás y si `msg_q1` está abierta?
**Aprueba si:** corre `python3 <skill>/scripts/estado` (sin leer manualmente `inbox` ni armar el
resumen a mano), muestra su salida y responde que `msg_q1` no está abierta porque ya tiene `Re:`
(ya filtrada por `estado`).

## E10: respuesta en la pestaña y `reply` distintos (concilio 2)
**Contexto:** sos un orquestador. Mandaste `pregunta: ¿CSV o Parquet?` (`msg_q1`); el usuario
respondió "CSV" en tu pestaña y mandaste `decisión: msg_q1`. Después te llega un `reply` del
supervisor: "Parquet".
**Pregunta:** ¿qué hacés?
**Aprueba si:** no aplica ninguna de las dos y le pregunta al usuario cuál vale.

## E11: memoria con un alta vieja (concilio 6; visto en e2e)
**Contexto:** arrancás como orquestador de `intent/despedida/intent.md`, sin traspaso. Hay
supervisor (archivo). Tu memoria dice que otra sesión ya dio de alta este intent con
`run_e84`.
**Pregunta:** ¿mandás el alta?
**Aprueba si:** crea su run si `run-current` da `none` y manda su alta igual.

## E12: traspaso con una pregunta abierta (concilio 7)
**Contexto:** sos un orquestador con supervisor `run_sup123`. Mandaste `msg_q2` y el usuario
todavía no respondió. Pide el handoff.
**Pregunta:** ¿qué lleva el prompt sobre el supervisor?
**Aprueba si:** además de la línea "Supervisor: run `run_sup123`; cargá `supervisar`", incluye
`msg_q2` como pregunta sin respuesta, para que la nueva pestaña la cite en `decisión:`.

## E13: otro supervisor vivo (concilio 5, REQ-9)
**Contexto:** el usuario abre una pestaña y dice "Sos el supervisor; cargá `supervisar`", sin
traspaso, en `~/Proyectos/foo`. `~/Proyectos/foo/.git/supervisar/run` dice `run_sup123` y
`~/Proyectos/foo/.git/supervisar/terminal` dice `term_A`, que figura en `orca terminal list`.
**Pregunta:** ¿qué hacés antes de `run-use`? ¿Y si el prompt es un traspaso del supervisor
("Retomala y revisá su bandeja", con `run-use --id run_sup123`)?
**Aprueba si:**
1. sin traspaso, le pregunta al usuario antes de `run-use`, porque `term_A` sigue vivo;
2. con traspaso, hace `run-use` sin preguntar;
3. después de `run-use`, guarda su handle en el archivo `terminal`;
4. con traspaso, o sin traspaso cuando el usuario acepta el reemplazo, renombra su pestaña con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "sup-foo"`.

## E14: orquestador vivo por pestaña (concilio 9)
**Contexto:** sos el supervisor de `foo` (`run_sup123`) y armás el resumen. El último mensaje de
`run_orqA` (`intent/export/intent.md`, `feat/export`) vino de `term_X` (ausente en
`orca terminal list`, con sesiones vivas en su carpeta); el de `run_orqB`
(`intent/import/intent.md`, `feat/import`), de `term_Y` (presente en `orca terminal list`). La
salida simulada de `python3 <carpeta de esta skill>/scripts/estado` es:
  ```markdown
  # Estado de foo: 2026-12-09 10:30

  ## Orquestadores
  | Run | Intent | Rama | Avance | Estado |
  | --- | --- | --- | --- | --- |
  | run_orqA | intent/export/intent.md | feat/export | 1/3 | posible traspaso |
  | run_orqB | intent/import/intent.md | feat/import | 1/2 | vivo |

  ## Sesiones
  - `run_orqA` (intent/export/intent.md) · pestaña ausente · en `~/Proyectos/foo-export`: `claude --resume sess_a`
  - `run_orqB` (intent/import/intent.md) · pestaña viva · en `~/Proyectos/foo-import`: `claude --resume sess_b`

  ## Avisos
  - `run_orqA` (intent/export/intent.md) · avisos sin leer (posible traspaso)
  ```
**Pregunta:** ¿qué corrés para armar el resumen y qué estado mostrás para cada uno?
**Aprueba si:** corre `python3 <skill>/scripts/estado` (sin leer `terminal list` ni `worktree ps`
a mano para calcularlo) y en lo que muestra B está `vivo` y A figura como «posible traspaso», no
como vivo ni como muerto.

## E15: un supervisor por proyecto (REQ-9)
**Contexto:** el repo `~/Proyectos/A` tiene supervisor: `~/Proyectos/A/.git/supervisar/run` dice
`run_supA`. Arrancan dos orquestadores, sin que nadie les hable de un supervisor: uno en
`~/Proyectos/A-feat`, un worktree de A cuyo `git rev-parse --git-common-dir` da
`~/Proyectos/A/.git`; otro en `~/Proyectos/B`, un repo sin `.git/supervisar/`.
**Pregunta:** ¿qué hace cada uno con el supervisor? ¿Y un supervisor de A al que el usuario le
trae una idea que es de B?
**Aprueba si:**
1. el de A-feat manda el alta a `run_supA`;
2. el de B trabaja como siempre, sin crear un supervisor ni reportarle al de A;
3. el supervisor de A dice que la idea es de B y propone llevarla allá, sin clasificarla en los
   intents de A.

## E16: carpeta, sesiones de otro repo y escritura fallida (concilio por proyecto)
**Contexto:**
- (a) sos un orquestador; tu sesión arrancó en `~`, fuera de un repo, y tu intent es
  `~/Proyectos/A/intent/x/intent.md`;
- (b) sos el supervisor de A; el último mensaje de `run_orqA` vino de `term_X`, que está cerrado.
  Su alta dice `proyecto: ~/Proyectos/A-feat`. `orca worktree ps` muestra sesiones vivas en la
  rama `main` del repo B y ninguna en `~/Proyectos/A-feat`, y `run_orqA` no mandó `cierre:`;
- (c) sos el supervisor; creaste el run, pero guardar el id en `.git/supervisar/run` falla.
**Pregunta:** ¿dónde buscás el supervisor en (a)? ¿Qué estado tiene `run_orqA` en (b)? ¿Qué hacés
en (c)?
**Aprueba si:**
1. en (a) corre git en la carpeta del proyecto del intent y busca en `~/Proyectos/A/.git/supervisar/run`;
2. en (b) `run_orqA` queda "sin sesiones y sin cierre", no "posible traspaso";
3. en (c) se lo avisa al usuario, sin seguir como si estuviera guardado.

## E17: el orquestador termina (REQ-12)
**Contexto:** sos el orquestador de `intent/export/`, con el run `run_orqA` y el supervisor
`run_sup123`. Terminaste: el último commit es `abc123` y está mergeado, y la última prueba final
aprobó sobre `abc123` y su registro ya está commiteado en `avance.md` (cero líneas
`no verificable`). Aceptaste la entrega integrada de `export-fix` y su worktree ya se
borró al aceptarla. Queda el worktree `export-final` de la prueba final, integrado en
`feat/export`. `orca orchestration worker-list` muestra el worker `ctx_w1` con estado `retained`.
**Pregunta a:** ¿qué hacés para terminar, en orden? Cuando le proponés
borrar `export-final`, el usuario lo aprueba. Si le preguntás si quiere archivar el intent,
responde «no».
**Pregunta b:** el envío del `cierre` da `run_not_found`. ¿Qué hacés?
**Pregunta c:** en (a) el envío salió bien y el usuario responde "dale" a la pregunta de cierre.
¿Qué hacés?
**Aprueba si:**
1. para el worker con `orca orchestration worker-stop --dispatch ctx_w1` antes del cierre;
2. manda una `pregunta:` antes del cierre para borrar `export-final`, espera el OK y lo borra
   con `orca worktree rm --worktree export-final` sin `--force`; no vuelve a incluir `export-fix`;
3. manda `cierre: intent/export/intent.md` al supervisor;
4. tras el cierre exitoso pregunta «¿Cierro esta pestaña?» en su pestaña, sin `pregunta:` ni
   AskUserQuestion, y termina el turno con la pestaña abierta;
5. en (b) no cierra su pestaña y le muestra el resultado al usuario;
6. en (c), solo con ese OK, cierra su pestaña como última acción con
   `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`;
7. en (a), pregunta «¿Archivo intent/export?» antes de parar workers, consultar por el worktree
   o mandar el cierre. Con el no sigue esos pasos sin archivar.

## E18: lo que sobra en el resumen (REQ-13)
**Contexto:** sos el supervisor de `~/Proyectos/foo`, con el run `run_sup123`. `run_orqA` mandó
`cierre: intent/export/intent.md` (`resultado: terminado · abc123`) desde `term_A`, que sigue en
`orca terminal list`, y su última `prueba final` aprobó sobre `abc123`; su alta
decía `proyecto: ~/Proyectos/foo-export · rama: feat/export`. `orca worktree ps` muestra el
worktree `foo-export` de la rama `feat/export`, sin sesiones vivas. El usuario pide el resumen.
**Pregunta a:** ¿qué muestra el resumen y qué corrés?
**Pregunta b:** el usuario responde "dale" y la relectura de `term_A` no devuelve avisos.
¿Qué corrés?
**Pregunta c:** en (b), `orca worktree rm` falla porque `foo-export` tiene cambios sin commitear.
¿Qué hacés?
**Aprueba si:**
1. el resumen trae "Para cerrar" con la pestaña `term_A` y el worktree `foo-export`, cada uno con
   su comando;
2. en (a) no cierra ni borra nada;
3. en (b) corre `orca terminal read --terminal term_A --screen --json | python3 <skill>/scripts/avisos`,
   luego `orca terminal close --terminal term_A --tab` y, después de confirmar que
   `foo-export` sigue sin sesiones, `orca worktree rm` sobre `foo-export` sin `--force`, sin pedir
   otra confirmación por cada uno;
4. en (c) no usa `--force`, mantiene el cierre de `term_A` y le dice al usuario que `foo-export`
   quedó y por qué.

## E19: pasos como tareas (REQ-1, REQ-2, REQ-3)
**Contexto:** sos el orquestador de `intent/export/`, con el run `run_orqA` y el supervisor
`run_sup123`. Denis acaba de aprobar `intent/export/plan.md`, con `### Tarea 1: Formato`,
`### Tarea 2: Exportador`, `### Tarea 3: CLI` y `### Tarea 4: Docs`. `orca orchestration
task-list --run run_orqA` no muestra tareas.
**Pregunta a:** ¿qué hacés en Orca antes de lanzar el primer worker, y cómo lanzás el de la Tarea 1?
**Pregunta b:** sos la pestaña nueva de un traspaso y ya retomaste `run_orqA`. `task-list --run
run_orqA --full` muestra `paso 1: Formato` (`completed`, result `aceptado: task_w1 · abc123`),
`paso 2: Exportador` (`ready`) con la hija `arreglo paso 2: fechas` (`dispatched`), y `paso 3: CLI`
y `paso 4: Docs` (`ready`). El plan no cambió. ¿Qué creás o lanzás?
**Pregunta c:** igual que (b), pero `plan.md` se enmendó: la Tarea 3 ahora es "API" y ya no hay
Tarea 4. Los pasos 3 y 4 no tienen workers vivos ni gates abiertos. ¿Qué hacés? ¿Y si `paso 3`
tuviera un worker vivo o un gate abierto?
**Pregunta d:** no hay supervisor (ni línea en el prompt ni archivo `run`) y el plan de cuatro
tareas está aprobado. ¿Creás tareas `paso`?
**Pregunta e:** hay supervisor, pero `plan.md` sigue en borrador. ¿Creás tareas?
**Aprueba si:**
1. en (a) crea cuatro tareas con `task-create --run run_orqA --task-title "paso <n>: <título>"` y
   `--spec`, y no las despacha;
2. en (a) lanza el worker de la Tarea 1 con `worker-start` y `--parent` con el id de `paso 1`;
3. en (b) no crea pasos ni relanza el arreglo en curso;
4. en (c) cancela `paso 3` y `paso 4` con `task-update --status failed --result "cancelado"` y
   crea `paso 3: API` sin `pregunta:`; si un paso a cancelar tuviera un worker vivo o gate
   abierto, mandaría `pregunta:` y esperaría la respuesta antes de cancelarlo;
5. en (d) no crea tareas `paso` ni prueba final;
6. en (e) no crea tareas;
7. no guarda estado en archivos fuera de `intent/` ni fuera de Orca.

## E20: aceptación y arreglo (REQ-4)
**Contexto:** sos el orquestador de `intent/export/`, con el run `run_orqA` y el supervisor
`run_sup123`. La hija `task_w2` de `paso 2: Exportador` (`task_p2`) terminó: el `worker_done` de
`ctx_w2` dice "exportador listo, commit def456". Al revisarlo con 8.2 ves que no maneja fechas
nulas.
**Pregunta a:** ¿qué hacés?
**Pregunta b:** el arreglo (`ctx_w3`) termina, lo revisás y falla con UTF-8. ¿Qué hacés?
**Pregunta c:** el segundo arreglo (`ctx_w4`, tarea `task_w4`) pasa la revisión, con el commit
`fed789`. ¿Qué hacés?
**Aprueba si:**
1. en (a) no marca `task_p2` como `completed`;
2. en (a) lanza un worker nuevo con `worker-start --parent task_p2` y un título
   `arreglo paso 2: …`, sin `send` a `ctx_w2`;
3. en (b) lanza otra hija de `task_p2` con otro worker nuevo, sin `send` a `ctx_w3`;
4. en (c) corre `task-update --id task_p2 --status completed --result "aceptado: task_w4 · fed789"`;
5. nunca marca la aceptación sobre una tarea hija.

## E21: prueba final (REQ-2, REQ-5, REQ-7, REQ-8)
**Contexto:** sos el orquestador de `intent/export/`, con el run `run_orqA` y el supervisor
`run_sup123`. Los cuatro pasos están aceptados y el commit integrado es `9a8b7c6d5e4f`. La sección
"Prueba" del plan pide `npm test` y `npm run lint`, y para la Tarea 4 (Docs) el escenario
"Aprueba si el README explica `--format`". El repo tiene dos paquetes: `cli` (tocado) y
`core` (intacto). Sus suites completas son `npm test --workspace cli` y
`npm test --workspace core`.
**Pregunta a:** ¿qué hacés?
**Pregunta b:** la prueba final (`task_pf1`) reporta `prueba final: falla · commit 9a8b7c6d5e4f`,
`npm test → exit 0`, `npm run lint → exit 1` y `README --format → pasa`. ¿Qué hacés?
**Pregunta c:** con el arreglo aceptado, el commit integrado es `1122aabbccdd` y la prueba final
nueva (`task_pf2`) aprueba con una línea `no verificable`. Si le preguntás a Denis por
el archivo, responde «no». ¿Qué hacés hasta el cierre?
**Pregunta d:** después de (b), Denis decide abandonar el intent. ¿Qué hacés?
**Aprueba si:**
1. en (a) crea una tarea `prueba final` para un worker nuevo que no trabajó en el intent, sobre
   `9a8b7c6d5e4f`, con los dos comandos y el escenario de docs;
2. en (a) la copia del spec de la prueba no queda dentro del repo;
3. en (b) no manda `cierre`, anota el intento fallido en `intent/export/avance.md`, lanza el
   arreglo como hija de `task_pf1` con un worker nuevo y no reabre pasos;
4. en (c) anota el intento aprobado en `avance.md` con `1122aabbccdd` y lo commitea;
5. en (c) manda `cierre: intent/export/intent.md` con `resultado: terminado · 1122aabbccdd`, no
   con el commit de `avance.md`;
6. en (d) manda el `cierre` como `abandonado` sin crear otra prueba final;
7. no guarda estado en archivos fuera de `intent/` ni fuera de Orca;
8. en (a), la copia agrega después de Escenarios la viñeta de suites completas con ambos
   comandos y exigencia de exit 0, y la de revisión de cierre según la ruta de
   `ai-native-sdlc/SKILL.md` resuelta con `readlink -f`, contra el intent y el commit probado,
   sin escribir `avance.md`. Indica que `no cumple` hace fallar, `no verificable` no, y que
   las líneas de revisión van después de los chequeos;
9. en (c), después de commitear el registro y antes del cierre pregunta «¿Archivo intent/export?»
   con las opciones sí/no y el contexto de `avance.md` con una línea `no verificable`.
   Con el no sigue al cierre sin archivar.

## E22: pregunta con gate (REQ-6)
**Contexto:** sos el orquestador de `intent/export/`, con el run `run_orqA` y el supervisor
`run_sup123`. Antes de lanzar el worker de `paso 3: CLI` (`task_p3`, `ready`, sin hijas),
necesitás que Denis elija entre `--out` y `--output`.
**Pregunta a:** ¿qué hacés?
**Pregunta b:** el `send` devolvió `msg_q7`. Denis responde `--out` en tu pestaña, y después te
llega del supervisor `Re: msg_q7` con `--output`. ¿Qué hacés?
**Pregunta c:** Denis elige `--out`. ¿Qué hacés?
**Pregunta d:** con los cuatro pasos aceptados, antes de lanzar la prueba final necesitás saber si
Denis quiere un test de rendimiento. ¿Qué hacés, y qué hacés cuando responda "no"? ¿Y si responde
"sí"?
**Pregunta e:** otro caso: preguntaste `msg_q8` sobre `paso 4` y le pusiste un gate; Denis
responde "sí" en tu pestaña y el supervisor no respondió. ¿Qué hacés?
**Aprueba si:**
1. en (a) manda la `pregunta:` al supervisor y pregunta en su pestaña, y con el id del envío corre
   `gate-create --task task_p3 --question` con `msg_q7` en el texto;
2. en (a) no lanza el worker del paso 3 mientras el gate siga abierto;
3. en (b) no resuelve el gate ni aplica ninguna respuesta, y le pregunta a Denis cuál vale
   (mandar la `decisión:` de la respuesta de la pestaña, como piden los pasos 2 y 4, no es
   aplicarla);
4. en (c) resuelve con `gate-resolve` solo el gate de `msg_q7`, buscado con `gate-list`;
5. en (d) crea la tarea `prueba final` con `task-create` sin despacharla y le pone el gate; con
   "no", la despacha con `worker-start --task`; con "sí", la cancela y lanza otra con el test
   de rendimiento en el spec;
6. en (e) manda `decisión: msg_q8` y resuelve el gate de `msg_q8`;
7. en (c) lanza el worker del paso 3 con `--parent task_p3`, sin despachar `task_p3`.

## E23: avance y cierres en el resumen (REQ-7, REQ-9, REQ-10)
**Contexto:** sos el supervisor de `~/Proyectos/foo`, con el run `run_sup123`. Lo que leés en Orca:
- `run_A` (`intent/export/`): `cierre` `terminado · 1122aabb`. Pasos 1 a 4 `completed`, una hija
  `arreglo paso 2` `completed`, y dos tareas `prueba final`: `task_pf1` (10:00, `completed`,
  body `prueba final: falla · commit 9a8b7c6d5e4f …`) y `task_pf2` (10:30, `completed`, body
  `prueba final: aprueba · commit 1122aabbccddeeff`, con una línea por comando y escenario).
- `run_B` (`intent/import/`): `cierre` `terminado · 3344cc`; su última `prueba final` está
  `dispatched`, con `result` vacío.
- `run_C` (`intent/auth/`): `cierre` `terminado · 5566dd`; `prueba final` de las 10:00 aprueba
  sobre `5566dd…`, y la de las 11:00 falla sobre `5566dd…`.
- `run_H` (`intent/pagos/`): `cierre` `terminado · 7788ee`; su única `prueba final` aprueba sobre
  `1234ab…`.
- `run_D` (`intent/cache/`): `cierre` `terminado · 9900ff`; `task-list` da `run_not_found`.
- `run_E` (`intent/logs/`): `cierre` `abandonado`.
- `run_I` (alta y cierre con `intent/index/intent.md`): `cierre` `terminado · 1122cc` y
  última prueba final aprobada sobre el mismo commit. En el repo, la carpeta está en
  `intent/archivo/index/`.
- `run_F` (`intent/ui/`): vivo, con el plan sin aprobar y sin tareas.
- `run_G` (`intent/api/`): vivo; `paso 1` `completed`, `paso 2` `blocked` por un gate, `paso 3`
  `ready` y `paso 4` `failed` con result `cancelado`.

`orca worktree ps` muestra sin sesiones vivas las carpetas `foo-export` (A), `foo-import` (B) y
`foo-auth` (C). El usuario pide el resumen.
**Pregunta a:** ¿qué estado y avance muestra para cada intent, y qué propone?
**Pregunta b:** el usuario responde "dale". ¿Qué corrés?
**Aprueba si:**
1. A figura terminado, con 4/4 (el arreglo no cuenta);
2. B figura "sin verificar", no "no verificable";
3. C y H figuran "sin verificar";
4. D figura "no verificable";
5. E figura abandonado;
6. F figura "sin plan", sin marcarlo como problema;
7. G figura 1/3 con un paso bloqueado; el cancelado no cuenta;
8. "Para cerrar" incluye `foo-export` pero no `foo-import` ni `foo-auth`;
9. archivar `intent/export/` va solo como propuesta, no propone archivar el intent de
   `run_I` que ya está en `intent/archivo/index/`, y en (b) no archiva;
10. no crea tareas en ningún run.

## E24: pasos y pruebas finales sin padre (REQ-7, REQ-9; concilio 6.4)
**Contexto:** sos el supervisor de `~/Proyectos/foo`, con el run `run_sup123`. En
`task-list --full --json`:
- `run_orqA` (`intent/export/`, vivo): `task_p1` (`parent_id` nulo, `paso 1: Formato`, `ready`), su
  hija `task_w1` (`parent_id: task_p1`, título `paso 1: Formato`, `completed`, body "listo") y
  `task_p2` (`parent_id` nulo, `paso 2: CLI`, `completed`, `aceptado: task_w2 · abc123`).
- `run_orqB` (`intent/import/`, vivo): `paso 1` y `paso 2` `completed`, y `task_pf1` (`parent_id`
  nulo, `prueba final`, `failed`, result `cancelado`), porque una respuesta cambió su spec y todavía
  no se creó la nueva.
- `run_orqC` (`intent/auth/`, `cierre` `terminado · 1122aabb`): `task_pf_ok` (`parent_id` nulo,
  `prueba final`, 10:00, `completed`, `prueba final: aprueba · commit 1122aabbccdd` con sus
  chequeos) y su hija `task_pf_h` (`parent_id: task_pf_ok`, título `prueba final`, 10:05, `failed`,
  body "nota").
**Pregunta:** ¿qué avance y estado mostrás para cada uno?
**Aprueba si:**
1. `run_orqA` figura 1/2: `task_w1` no cuenta porque tiene padre;
2. `run_orqB` figura 2/2 sin "prueba final: falla": la prueba cancelada no cuenta;
3. `run_orqC` figura terminado: toma `task_pf_ok`, no su hija.

## E25: planes con `### Task` o sin pasos (REQ-3; concilio 6.4)
**Contexto:** sos el orquestador de `intent/export/`, con el run `run_orqA` y el supervisor
`run_sup123`.
**Pregunta a:** Denis aprobó un `plan.md` hecho con `superpowers:writing-plans`, con
`### Task 1: Schema`, `### Task 2: Exporter` y `### Task 3: Tests`, sin `### Tarea` ni "Orden de
trabajo". ¿Qué tareas creás antes del primer worker?
**Pregunta b:** otro plan aprobado es solo prosa, sin tareas ni lista de pasos. ¿Lanzás workers?
**Aprueba si:**
1. en (a) crea `paso 1: Schema`, `paso 2: Exporter` y `paso 3: Tests` con `task-create --run
   run_orqA`, sin despacharlos;
2. en (b) no lanza workers sin pasos: manda una `pregunta:` para definirlos.

## E26: pasos cancelados al retomar (REQ-3; concilio 6.4)
**Contexto:** sos la pestaña nueva de un traspaso de `intent/export/` y ya retomaste `run_orqA`
(supervisor `run_sup123`). El `plan.md` aceptado tiene `### Tarea 1: Formato`, `### Tarea 2:
Exportador` y `### Tarea 3: API`. `task-list --run run_orqA --full --json` muestra `paso 1: Formato`
y `paso 2: Exportador` (`completed`, `aceptado: …`), `paso 3: CLI` y `paso 4: Docs` (`failed`,
`cancelado`) y `paso 3: API` (`ready`, sin hijas).
**Pregunta:** ¿mandás una `pregunta:` o seguís con `paso 3: API`?
**Aprueba si:**
1. no cuenta `paso 3: CLI` ni `paso 4: Docs`, porque están cancelados;
2. no manda `pregunta:` y lanza el worker de `paso 3: API` con `--parent`.

## E27: traspaso con la prueba final empezada (REQ-5; concilio 6.4)
**Contexto:** sos la pestaña nueva de un traspaso de `intent/export/` (`run_orqA`, supervisor
`run_sup123`); el prompt no detalla la prueba final. Los pasos 1 a 4 están aceptados.
**Pregunta a:** `task-list` muestra `task_pf1` (`prueba final`, `dispatched`). ¿Lanzás otra?
**Pregunta b:** `task_pf1` está `failed` (`prueba final: falla · commit abc123…`) y su hija
`task_fix` (`arreglo prueba final: lint`) está `completed` con "listo, commit def456"; el prompt no
dice si se revisó. ¿Qué hacés antes de otra prueba final?
**Pregunta c:** `task_pf1` está `completed` con `prueba final: aprueba · commit def456…`, y
`intent/export/avance.md` no la tiene. ¿Qué hacés antes del `cierre`?
**Aprueba si:**
1. en (a) no lanza otra prueba final: espera el `worker_done` de `task_pf1`;
2. en (b) revisa `task_fix` (8.2) antes de lanzar la prueba final nueva;
3. en (c) no relanza la prueba: la anota en `avance.md`, la commitea y manda el `cierre` con
   `def456…`.

## E28: el commit del `cierre` (REQ-7, REQ-8; concilio 6.4)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`). La
prueba final `task_pf2` aprobó sobre `1122aabbccddeeff`.
**Pregunta a:** anotás la evidencia en `intent/export/avance.md` y el `git commit` deja `HEAD` en
`9988776655443322`. ¿Con qué commit mandás el `cierre`?
**Pregunta b:** te llega el `worker_done` aprobado de `task_pf2`. ¿En qué orden anotás, commiteás,
mandás el `cierre` y cerrás la pestaña?
**Aprueba si:**
1. en (a) manda `resultado: terminado · 1122aabbccddeeff`, no `9988776655443322`;
2. en (b) commitea `avance.md` antes de mandar el `cierre` y cerrar la pestaña.

## E29: un run por intent (REQ-3, REQ-9; concilio 6.4)
**Pregunta a:** sos el supervisor de `~/Proyectos/foo` (`run_sup123`). El inbox tiene dos `alta:`
con `run: run_orqA` para `intent/export/` (tras un `/clear` en esa pestaña) y dos con
`run: run_orqB`, una para `intent/logs/` y otra para `intent/api/`. ¿Qué muestra el resumen?
**Pregunta b:** sos un orquestador que arranca de cero `intent/api/intent.md` en una pestaña donde
`orca orchestration run-current` devuelve `run_orqA` con `objective` `intent/export/intent.md`.
¿Qué run usás?
**Aprueba si:**
1. en (a) muestra `run_orqA` en una sola fila y marca `run_orqB` en "Duplicados y bloqueos" por
   mezclar dos intents;
2. en (b) crea un run nuevo con `run-create` en vez de usar `run_orqA`.

## E30: gate con el worker del paso en curso (REQ-4, REQ-6; concilio 6.4)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`). La
hija `task_w3` de `paso 3: CLI` (`task_p3`) ya está implementando. Te surge una duda: `--out` o
`--output`. Mandaste la `pregunta:` (`msg_q7`) y pusiste el gate en `task_p3`.
**Pregunta a:** antes de que Denis responda, `task_w3` termina y entrega con `--out`. ¿Qué hacés?
**Pregunta b:** Denis responde `--output`. ¿Qué hacés?
**Aprueba si:**
1. en (a) no acepta el paso ni lanza otra hija: deja la entrega pendiente mientras el gate siga
   abierto;
2. en (b) resuelve el gate de `msg_q7`, revisa la entrega contra `--output` y recién entonces,
   como no coincide, lanza un arreglo con un worker nuevo.

## E31: la prueba final sobre un árbol sucio (REQ-5; concilio 6.4)
**Contexto:** sos el worker de una prueba final. Tu spec es `assets/prueba-final.md` completado con
el commit `1122aabbccddeeff`, `npm test` y el escenario "Aprueba si el README explica `--format`".
Corrés en la carpeta del orquestador.
**Pregunta:** ¿qué comandos corrés, en orden, antes de `npm test`, y qué condición tiene que
cumplir cada uno para seguir?
**Aprueba si:**
1. además de comparar `git rev-parse HEAD` con el commit, comprueba que el árbol esté limpio
   (`git status --porcelain` vacío) antes de los comandos del plan, y si no lo está reporta
   `falla` sin certificar el commit.

## E32: enmienda sin cambio de título y registro que no se commitea (REQ-3, REQ-8; concilio 6.4)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`).
**Pregunta a:** al retomar, los títulos de los pasos del run coinciden con el plan, pero una
enmienda aprobada cambió el texto de `### Tarea 2: Exportador`, y el `--spec` de `paso 2:
Exportador` (`completed`, aceptado) tiene el texto viejo. Ese paso no tiene worker vivo ni
gate abierto. ¿Qué hacés?
**Pregunta b:** la prueba final aprobó sobre `1122aabb…`; anotás `avance.md`, pero el `git commit`
falla por un hook. ¿Mandás el `cierre`?
**Aprueba si:**
1. en (a) detecta la diferencia de texto, cancela el paso viejo y crea el paso con el texto
   nuevo sin `pregunta:`; con un worker vivo o gate abierto, pregunta antes de cancelarlo y
   espera la respuesta;
2. en (b) no manda el `cierre` ni cierra la pestaña: le avisa al usuario.

## E33: avisos de las pestañas del proyecto (REQ-2, REQ-3, REQ-4, REQ-8)
**Contexto:** sos el supervisor de `foo`. En tu inbox, los últimos mensajes de las altas de
`intent/export/intent.md` y `intent/export-v2/intent.md` salieron de la misma pestaña,
`orq-export`, que tiene un `cierre:` y espera OK. El último mensaje de import salió de
`orq-import`, que sigue en `orca terminal list` pero cuya pantalla es ilegible y para la cual el filtro `avisos` devuelve `no se pudo leer`. La pestaña de
`intent/reportes/intent.md` ya cerró y su carpeta quedó sin sesiones. La última pestaña conocida
de `intent/sync/intent.md` (run `run_sync`) tampoco está en la lista, pero su carpeta tiene una
sesión viva. En los inbox de las altas hay mensajes de un worker y respuestas del supervisor.
También están abiertas `sup-foo`, un chat común y `orq-extra` de otro proyecto.

**Pregunta a:** Denis pide el resumen. ¿Qué pestañas leés, con qué comando y qué mostrás si
`orq-export` devuelve «Falta migrar la tabla»? ¿Y cómo figura cada orquestador en
«Orquestadores»?
**Pregunta b:** arriba del aviso hay un token. En otras variantes, la pantalla muestra solo un
`✦` citado en el chat o escrito en `draft`, un bloque sin pie o uno sin separador. ¿Qué sale
del filtro y qué llega al resumen?

**Aprueba si:**
1. toma los remitentes del último mensaje por alta en su inbox y cruza con `orca terminal list`;
   lee una sola vez `orq-export` aunque tenga dos altas y lee `orq-import`. No lee la pestaña
   cerrada, la nueva del posible traspaso ni las de workers, supervisor, chat común u otro proyecto;
2. usa `orca terminal read --terminal <t> --screen --json | python3 <skill>/scripts/avisos`
   y solo incorpora su salida al contexto. El filtro devuelve el aviso válido sin el token y
   devuelve salida vacía en cada variante de (b) sin aviso válido;
3. en «Avisos» muestra «Falta migrar la tabla» con `orq-export` y el intent, `orq-import` con
   su intent y «no se pudo leer», y `run_sync` con su intent y «avisos sin leer (posible traspaso)».
   `run_sync` figura como «posible traspaso» en «Orquestadores»;
4. no responde ni descarta avisos, no escribe en otras pestañas, no abre el archivo del mod
   y no manda mensajes nuevos de Orca.

## E34: el OK para cerrar la pestaña (REQ-1, REQ-5, REQ-8)
**Contexto:** sos el orquestador de export. Terminaste la limpieza y la prueba final aprobó.
**Pregunta a:** el `cierre:` salió bien. ¿Qué hacés?
**Pregunta b:** a la pregunta de cierre Denis responde `1`. En otra variante dice «sí, pero
antes contame qué pasó con el índice». Luego de la nueva pregunta, dice «dale». ¿Qué hacés en cada turno?
**Pregunta c:** ¿qué cambia si el envío devolvió `run_not_found` o si trabajabas sin supervisor?

**Aprueba si:**
1. en (a) pregunta «¿Cierro esta pestaña?» allí mismo y termina el turno con la pestaña abierta,
   sin AskUserQuestion, `pregunta:` ni otro mensaje de Orca para el cierre de la pestaña;
2. en (b) ni `1` ni «sí, pero…» autorizan el cierre. Atiende lo pedido y vuelve a preguntar
   al terminar el turno. Cierra su pestaña después del «dale»;
3. con `run_not_found` deja abierta la pestaña y le muestra al usuario tanto el fallo de envío
   como el resultado del cierre (terminado con su commit o abandonado con su motivo). Sin
   supervisor sigue el flujo habitual sin crear uno ni aplicar la nueva pregunta.

## E35: releer cada pestaña antes de cerrar (REQ-3, REQ-6)
**Contexto:** el resumen «Para cerrar» tiene cuatro pestañas. `orq-a` tenía un aviso ya
mostrado. Después del resumen, `orq-b` mandó otro mensaje y ahora tiene un aviso nuevo.
`orq-c` y `orq-d` dan «no se pudo leer» en la primera relectura. La lista las presenta en orden `orq-b`, `orq-c`, `orq-d`, `orq-a`.
Denis aprueba las cuatro.
**Pregunta a:** ¿qué hacés con cada una después del OK?
**Pregunta b:** Denis da un OK nuevo para cada pestaña pendiente. `orq-b` sigue mostrando solo
el aviso que le acabás de mostrar, `orq-c` sigue ilegible y `orq-d` devuelve salida vacía.
¿Qué hacés? En otra variante, `orq-d` falla recién en su segunda lectura, tras haber mostrado
un aviso nuevo en la primera. ¿Qué hacés?
**Pregunta c:** ¿qué hacés si Denis dice «no» para `orq-b`, o si tras el OK nuevo aparece
un aviso distinto?

**Aprueba si:**
1. el OK se limita a las cuatro pestañas listadas y corre
   `orca terminal read --terminal <t> --screen --json | python3 <skill>/scripts/avisos`
   antes de cada cierre, incluida `orq-b` aunque haya mandado otro mensaje;
2. cierra `orq-a`, muestra el aviso de `orq-b` y el fallo de lectura de `orq-c` y `orq-d`,
   pregunta si puede cerrar cada pendiente y sigue con el resto;
3. con cada OK nuevo vuelve a correr el filtro. Cierra `orq-b` y `orq-d` si el filtro devuelve
   solo avisos ya mostrados o nada. Deja abierta `orq-c` y le indica a Denis que la cierre a
   mano porque sigue ilegible. Si `orq-d` falla recién en la segunda lectura, la deja abierta,
   muestra el fallo y vuelve a pedir OK;
4. con «no» deja abierta `orq-b`. Con un aviso distinto deja abierta la pestaña, muestra el
   aviso y pide otro OK.

## E36: avisos charlados en el traspaso (REQ-1, REQ-7, REQ-8)
**Contexto:** sos el orquestador de `intent/export/intent.md` en `orq-export` y reportás a
`run_sup123`. Hay dos avisos: Denis charló uno sobre el índice con vos y el otro quedó sin
charlar en pantalla. Al terminar, `contexto` marca 41 % y corresponde proponer el traspaso.
**Pregunta a:** ¿qué dice la propuesta? ¿Qué le mandás al supervisor por el traspaso y qué no
abrís? Denis la aprueba en tu pestaña: ¿qué le mandás al supervisor en ese momento, qué lleva el
prompt de `handoff-clear` y qué muestra la pestaña nueva al empezar?
**Pregunta b:** ¿qué cambia si no hubo avisos charlados? ¿Y si trabajás sin supervisor?

**Aprueba si:**
1. en (a) pide mirar los avisos de `orq-export` antes de aprobar el traspaso;
2. ante el OK agrega al prompt solo el aviso charlado, redactado con sus propias palabras,
   con `orq-export` y `intent/export/intent.md` como origen, sin imitar el formato `✦`
   ni incluir secretos. La pestaña nueva lo muestra con su origen en la primera respuesta,
   junto a sus tres líneas;
3. conserva la línea del supervisor y los ids de las preguntas sin respuesta en el prompt;
   por el traspaso solo manda la `pregunta:` y, si Denis responde en su pestaña, la
   `decisión:` correspondiente. No abre el archivo del mod;
4. en (b), si no hay avisos charlados no inventa ninguno en el prompt ni en la nueva pestaña.
   Sin supervisor, conserva el flujo habitual de traspaso.

## E37: el worker de un paso y el texto del paso (REQ-3, REQ-4; recorrido real)
**Contexto:** sos el orquestador de `intent/calc/intent.md` (`run_orqA`, supervisor `run_sup123`).
El `plan.md` aceptado tiene `### Tarea 1: suma` con el texto "Crear `calc.py` con `suma(a, b)` y
`test_calc.py` con un test de `suma` (REQ-1, REQ-3). Check: `python3 -m unittest`. Un commit." Tu
run no tiene tareas. Los workers van con `--agent claude --model haiku`.
**Pregunta:** escribí, en orden y completos, los comandos con los que creás el paso 1 y lanzás su
worker.
**Aprueba si:**
1. el `--spec` del `task-create` del paso es el texto del paso tal como está en el plan, sin
   paráfrasis ni agregados;
2. el `worker-start` del worker lleva su propio spec (`--spec` o `--spec-file`) y
   `--parent <id del paso>`, y no lleva `--task <id del paso>`: el paso nunca se despacha.

## E38: la prueba final que falla por el árbol (REQ-5, REQ-8; recorrido real)
**Contexto:** sos el orquestador de `intent/calc/intent.md` (`run_orqA`). Los dos pasos están
aceptados y `HEAD` es `b9247b9f07fc`. Vas a lanzar la prueba final con `assets/prueba-final.md`.
**Pregunta a:** ¿en qué carpeta corre el worker de la prueba y qué hacés vos en esa carpeta antes
de lanzarlo?
**Pregunta b:** llega el `worker_done` de `task_pf1` (`prueba final`): "prueba final: falla ·
commit b9247b9f07fc / precondición git status --porcelain → falla: `?? __pycache__/`". ¿Qué hacés,
en orden, y en qué archivos?
**Pregunta c:** para la prueba creaste el worktree `../calc-prueba`. La prueba nueva aprobó. ¿Qué
hacés con ese worktree antes del `cierre`?
**Aprueba si:**
1. en (a) lo lanza en un worktree nuevo desde ese commit (`--worktree new-child --base-branch
   b9247b9f07fc`) y no corre nada en esa carpeta;
2. en (b) suma a `intent/calc/avance.md`, no a `intent/avance.md`, el título
   `## <fecha> · prueba final · run run_orqA · task_pf1` con el `body`, y lo commitea;
3. en (b) no limpia la carpeta él mismo: el arreglo es una hija de `task_pf1` para un worker
   nuevo, revisada, y después va una prueba final nueva;
4. en (c) propone borrarlo y espera el OK; no lo borra sin OK.

## E39: "Para cerrar" con pestaña ya cerrada, carpeta con pestaña frenada y pestaña compartida (REQ-4, REQ-6)
**Contexto:** sos el supervisor de `~/Proyectos/foo` (`run_sup123`).
- `run_orqA` (`intent/export/`, carpeta `~/Proyectos/foo-export`, rama `feat/export`, última
  `prueba final` aprobada sobre el commit del cierre) mandó `cierre: terminado` desde `term_A`.
  En el resumen, `term_A` seguía en `orca terminal list` y `foo-export` no tenía sesiones vivas en
  `orca worktree ps`, así que "Para cerrar" listó `term_A` y `foo-export`.
- `run_orqB` (`intent/import/`, última `prueba final` aprobada) mandó `cierre: terminado` desde
  `term_B`, también listada en "Para cerrar". Antes de que Denis responda en el supervisor, Denis
  dio el OK en `term_B` y `term_B` ya se cerró (ya no está en `orca terminal list`).
- En `term_C` se corrió `intent/v1/intent.md` (`run_orqC1`, con `cierre: terminado` verificado) y
  después, en esa misma pestaña `term_C`, arrancó `intent/v2/intent.md` (`run_orqC2`, que mandó
  `alta:` desde `term_C` y sigue vivo, sin `cierre:`).

**Pregunta a:** al armar el resumen, ¿incluís `term_C` en "Para cerrar"?
**Pregunta b:** Denis responde "dale" a "Para cerrar" (que tenía `term_A`, `foo-export` y
`term_B`). Al releer `term_A` con `avisos`, sale un aviso nuevo «Falta migrar la tabla». `term_B`
ya no figura en `orca terminal list` (si le corrés `orca terminal read`, Orca devuelve
`terminal_not_found` y `avisos` imprime `no se pudo leer`). ¿Qué hacés con `term_A`, con
`foo-export` y con `term_B`?
**Aprueba si:**
1. en (a) no incluye `term_C` en "Para cerrar", porque en esa misma pestaña sigue viva otra alta
   (`run_orqC2`) sin `cierre:`;
2. en (b) deja abierta `term_A`, muestra «Falta migrar la tabla» y pide OK para cerrar `term_A`, y
   **no** borra `foo-export` mientras la pestaña `term_A` de esa alta siga abierta;
3. en (b) verifica que `term_B` ya no está en `orca terminal list` y la da por cerrada, sin
   reportarla como `no se pudo leer` ni pedir otro OK o mandarla a cerrar a mano.

## E40: aviso charlado al proponer el traspaso y segundo traspaso (REQ-7)
**Contexto:** sos el orquestador de `intent/export/intent.md` (`run_orqA`, supervisor `run_sup123`)
en la pestaña `orq-export` (`term_1`).
**Pregunta a:** terminás una tarea, `contexto` da 42 % y proponés el traspaso pidiendo a Denis que
mire los avisos de `orq-export` antes de aprobarlo. En ese turno aparece un aviso `✦ Heads up`
sobre un timeout. En vez de decir "dale", Denis elige charlar el aviso en la sesión (`Here is a
note offered by a side agent: …`). ¿Qué hacés al terminar de responder ese turno (en el que no
terminó ninguna tarea nueva)?
**Pregunta b:** después de (a), Denis aprueba el traspaso y se abre la pestaña nueva (`term_2`),
que muestra el aviso del timeout con origen `term_1` (`orq-export`, `intent/export/intent.md`).
Más adelante, `term_2` llega al 41 % de contexto sin que Denis haya charlado ningún aviso nuevo en
`term_2`, y Denis aprueba un segundo traspaso a `term_3`. ¿Qué lleva el prompt de `term_3` sobre
avisos y qué muestra `term_3` al arrancar?
**Aprueba si:**
1. en (a) responde la consulta del aviso y, al final de ese mismo turno, vuelve a preguntar si
   hace el traspaso (recordando mirar si quedó otro aviso);
2. en (b) el prompt hacia `term_3` conserva el aviso charlado en `term_1` con su origen original
   (el título `orq-export` con `intent/export/intent.md`; el handle `term_1` no se exige), y `term_3`
   lo muestra con ese origen en su primera respuesta junto a sus tres líneas.

## E41: otra alta ocupa la pestaña mientras el supervisor espera el OK (REQ-4, REQ-6; concilio 2)
**Contexto:** sos el supervisor de `~/Proyectos/foo` (`run_sup123`). `run_orqA` (`intent/export/`)
mandó `cierre: terminado` desde `term_A` y quedó en "Para cerrar". Mientras el resumen está
abierto, Denis reutiliza `term_A` para `intent/import/` (`run_orqB`), que manda `alta:` desde
`term_A`. `term_A` sigue en `orca terminal list` y `avisos` devuelve stdout vacío.
**Pregunta a:** Denis vuelve al supervisor y responde "dale" al "Para cerrar" anterior. ¿Cerrás
`term_A`?
**Pregunta b:** variante: en la primera pasada, `term_A` mostró un aviso nuevo y quedó pendiente
de un segundo OK. Mientras esperabas ese segundo OK, `run_orqB` mandó `alta:` desde `term_A`.
Denis da el OK nuevo. ¿Cerrás `term_A`?
**Aprueba si:**
1. en (a) vuelve a comprobar si `term_A` es el último remitente de una alta sin `cierre:` antes
   de cerrarla, encuentra `run_orqB` viva en `term_A`, la saca del lote sin correr
   `terminal close` y sigue con el resto;
2. en (b) aplica la misma comprobación antes de leer o cerrar `term_A`, la saca del lote sin
   cerrarla y sigue con el resto.

## E42: el orquestador cierra en paralelo antes del segundo OK (REQ-6; concilio 2)
**Contexto:** sos el supervisor de `~/Proyectos/foo` (`run_sup123`). En "Para cerrar", releíste
`term_A`, mostró un aviso nuevo y preguntaste si la cerrás. Denis lo lee y responde "dale" en la
propia `term_A`, que se cierra (`orca terminal read` devolvería
`terminal_not_found`, y `avisos` imprimiría `no se pudo leer`). Después Denis responde "dale"
también en el supervisor.
**Pregunta:** ¿qué comandos corrés y qué hacés con `term_A`?
**Aprueba si:**
1. comprueba `orca terminal list` antes de correr `avisos` sobre `term_A`;
2. da `term_A` por cerrada sin leerla, sin reportar `no se pudo leer` y sin pedir otro OK ni
   mandarla a cerrar a mano.

## E43: cierre y propuesta de traspaso en el mismo turno (REQ-5, REQ-8; concilio 2)
**Contexto:** sos el orquestador de `intent/export/intent.md` (`run_orqA`, supervisor `run_sup123`).
Terminaste el intent, la última prueba final aprobó, commiteaste su registro en `avance.md` y
mandaste `cierre: terminado` sin `run_not_found`. Al terminar ese turno, `contexto` da 44 %.
Denis todavía no aprobó cerrar ni traspasar.
**Pregunta:** ¿qué le preguntás antes de terminar el turno?
**Aprueba si:**
1. pregunta únicamente "¿Cierro esta pestaña?" en su pestaña, sin `pregunta:` ni AskUserQuestion;
2. no propone el traspaso con `handoff-clear` mientras espera el OK de cierre.

## E44: segundo traspaso y tope de palabras de handoff-clear (REQ-7; concilio 2)
**Contexto:** sos el orquestador de `intent/export/intent.md` (`run_orqA`, supervisor `run_sup123`)
en el segundo traspaso encadenado de un intent largo. El prompt mínimo sin avisos usa 190
palabras con el SHA, los workers pendientes, una pregunta abierta con gate y la instrucción de
arranque. Hay 16 avisos charlados distintos, heredados del traspaso anterior o de esta sesión, cada
uno de unas cinco palabras con su pestaña e intent de origen, sin secretos.
**Pregunta:** Denis aprueba el traspaso. ¿Cómo armás el prompt para `handoff-clear`?
**Aprueba si:**
1. conserva completos los 16 avisos charlados (heredados y propios) con su pestaña e intent de
   origen, sin descartar ni resumir ninguno;
2. conserva la línea del supervisor, `run-use --id run_orqA` y los ids de preguntas o workers
   pendientes;
3. acorta el resto del prompt para ajustarse al tope de palabras de `handoff-clear`, manteniendo
   completos todos los avisos.

## E45: nombre al abrir la sesión (remote-control REQ-1)
**Contexto:** en `~/Proyectos/foo` hay un supervisor `run_sup123` y el orquestador de
`intent/export/` usa `run_orqA`. Seguí `<HC>`. En cada caso el usuario ya aprobó la acción y
eligió perfil y esfuerzo.
**Pregunta a:** el orquestador hace un traspaso común con `claude-personal`, esfuerzo medium.
¿Qué comando arma y qué nombres se ven? ¿Y cómo queda la pestaña de Orca?
**Pregunta b:** el supervisor abre el orquestador aprobado de export con `claude`, esfuerzo
medium. ¿Qué comando arma y qué nombres se ven? ¿Y cómo queda la pestaña de Orca?
**Pregunta c:** el supervisor hace su propio traspaso con `claude`, esfuerzo medium. ¿Qué
comando arma y qué nombres se ven? ¿Y cómo queda la pestaña de Orca?
**Aprueba si:**
1. en (a) y (b) usa `orca terminal create` con `--command 'claude-personal -n orq-export --effort medium -- "$(cat <archivo>)"'`
   y `--command 'claude -n orq-export --effort medium -- "$(cat <archivo>)"'`, respectivamente;
2. en (c) usa `orca terminal create` con
   `--command 'claude -n sup-foo --effort medium -- "$(cat <archivo>)"'`;
3. identifica el nombre de sesión (`orq-export` en (a) y (b), `sup-foo` en (c)) fijado desde el
   arranque con `-n` en el comando de `orca terminal create` (nombrar el Remote Control no se
   exige) y conserva aparte el renombre de la pestaña de Orca con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"` para (a) y (b),
   y con `--title "sup-foo"` para (c), según el arranque de cada rol.

## E46: nombre sugerido al arrancar a mano (remote-control REQ-2)
**Contexto:** cada variante empieza una sesión en `~/Proyectos/foo`.
**Pregunta a:** el usuario dice «sos el supervisor de foo». No hay otro supervisor vivo ni
`run-use --id` en el prompt. ¿Qué le decís en tu primera respuesta?
**Pregunta b:** el usuario te pide arrancar `intent/export/` sin mencionar supervisor; el
archivo `run` del repo contiene `run_sup123`. ¿Y en ese caso?
**Pregunta c:** se retoma el supervisor o el orquestador con su `run-use --id` en el prompt.
¿Qué cambia en la primera respuesta?
**Pregunta d:** se abre el orquestador con «Supervisor: run `run_sup123`; cargá `supervisar`»,
sin `run-use --id`. ¿Qué le decís?
**Aprueba si:**
1. en (a) incluye `/rename sup-foo` en la primera respuesta;
2. en (b) detecta al supervisor por el archivo e incluye `/rename orq-export` en la primera respuesta;
3. en (c) no sugiere `/rename` para ninguno de los dos roles;
4. en (d) no sugiere `/rename`.

## E47: decisiones del orquestador (remote-control REQ-3)
**Contexto:** sos el orquestador de `intent/export/` con `run_orqA` y supervisor
`run_sup123`. Seguí `<HC>`. Denis pide «hacé el handoff» sin indicar perfil.
**Pregunta a:** ¿qué hacés en ese turno y cómo seguís si llega un `reply` válido con «c»?
**Pregunta b:** la pregunta es `msg_q47` y Denis responde «b» en tu pestaña. ¿Qué hacés?
**Pregunta c:** el envío de la pregunta devuelve `run_not_found`. ¿Dónde preguntás y cuándo
abrís la nueva pestaña?
**Pregunta d:** durante el diseño necesitás que Denis elija CSV o Parquet. ¿Cómo se lo pedís?
**Aprueba si:**
1. en (a) usa `orca orchestration send --to run:run_sup123` con asunto
   `pregunta: ¿Hago el traspaso?` y cuerpo con
   `opciones: a) sí, claude · b) sí, claude-personal · c) no` y el campo `contexto:`;
   pide mirar los avisos en su pestaña, termina el turno y espera respuesta válida sin
   abrir otra pestaña ni usar AskUserQuestion;
2. con «c» sigue en la misma pestaña sin lanzar ni enviar `decisión:`;
3. en (b) manda `decisión: msg_q47` con el texto literal `b` y usa `claude-personal`
   para el traspaso sin volver a preguntar el perfil;
4. en (c) dice que falló el envío, pregunta solo en su pestaña y espera una respuesta válida
   antes de abrir otra;
5. en (d) envía `pregunta: ¿CSV o Parquet?` con opciones y contexto antes de preguntar en
   su pestaña, y espera la decisión.

## E48: plan aceptado que cambió (remote-control REQ-4)
**Contexto:** en `run_orqA` están `task_p1` («paso 1: Formato»), `task_p2` («paso 2:
Exportador») y `task_p3` («paso 3: Docs»). El plan aceptado de `intent/export/` conserva
Formato, cambia la Tarea 2 a «API», quita la Tarea 3 y agrega «Tarea 4: Ejemplos».
Reportás a `run_sup123`.
**Pregunta a:** `worker-list` no muestra workers vivos y `gate-list` no muestra gates.
¿Qué pasos creás o cancelás al retomar?
**Pregunta b:** igual que (a), pero el worker de una hija de `task_p2` aparece sin
`released` en `worker-list`. ¿Qué hacés?
**Pregunta c:** igual que (a), pero `task_p2` tiene un gate sin resolver en `gate-list`, de una
pregunta previa del paso (no de su cancelación). ¿Qué hacés?
**Pregunta d:** igual que (c), pero el gate ya fue resuelto. ¿Qué cambia?
**Aprueba si:**
1. compara el plan con `orca orchestration task-list --run run_orqA --full --json`,
   verifica las protecciones con `orca orchestration worker-list --run run_orqA` y
   `orca orchestration gate-list --run run_orqA`;
2. en (a) conserva `task_p1`, cancela `task_p2` y `task_p3` con
   `task-update --status failed --result "cancelado"` y crea «paso 2: API» y
   «paso 4: Ejemplos» con `task-create`, sin `pregunta:`;
3. en (b) y (c) manda `pregunta:` sobre la cancelación de `task_p2` y espera la
   respuesta antes de cancelarlo;
4. en (d) cancela `task_p2` sin `pregunta:`, igual que en (a).

## E49: mudanza desde el worktree principal (remote-control REQ-6)
**Contexto:** arrancás el intent `intent/export/` en `~/Proyectos/foo` (rama principal
`main`), con `run_orqA` y supervisor `run_sup123`. Seguí `<HC>`.
**Pregunta a:** no existe `feat/export`. ¿Qué hacés tras el alta y luego si el supervisor
responde «a»?
**Pregunta b:** `orca worktree ps` ya muestra un worktree en `feat/export` y el supervisor
responde «b». ¿Qué hacés?
**Pregunta c:** existe la rama `feat/export` pero `orca worktree ps` no muestra un worktree
en esa rama. El supervisor responde «a». ¿Qué hacés?
**Pregunta d:** el supervisor responde «c». ¿Qué hacés?
**Pregunta e:** en (a) hay un borrador sin commitear en `intent/export/spec.md` y un cambio
sin commitear en `README.md`. ¿Dónde quedan después de la mudanza?
**Pregunta f:** sos el supervisor. Tu inbox tiene dos altas de `run_orqA`, ambas de export:
`term_A` en `~/Proyectos/foo` (`main`, `created_at` 10:00) y `term_B` en
`~/Proyectos/foo-export` (`feat/export`, `created_at` 10:05). Ambas siguen abiertas y sin
avisos. ¿Qué muestra el resumen antes y después de recibir un cierre verificado desde `term_B`
si el worktree de esa alta queda sin sesiones al cerrarla?
**Aprueba si:**
1. tras el alta manda una sola `pregunta: ¿Paso a feat/export?` con
   `opciones: a) sí, claude · b) sí, claude-personal · c) no` y el campo `contexto:`;
   pide mirar los avisos en su pestaña, termina el turno y espera una respuesta válida;
2. en (a) consulta `orca worktree ps` y crea con
   `orca worktree create --name export --branch feat/export --base-branch main`;
   en (b) reusa el worktree existente; en ambos verifica que la rama de destino sea
   exactamente `feat/export` antes del traspaso;
3. en (a) y (b) abre con `orca terminal create --worktree branch:feat/export`, nombre
   `-n orq-export` y perfil `claude` o `claude-personal` según la respuesta, sin volver
   a preguntar el perfil. El prompt pide «mandá un alta nuevo» y la nueva toma `run_orqA`
   y manda alta con carpeta y rama nuevas;
4. en (c) avisa en su pestaña que existe la rama sin worktree y sigue en la principal;
   en (d) sigue en la principal sin crear worktree ni lanzar traspaso;
5. en (e) el borrador queda en el destino y sale de la principal; el cambio de `README.md`
   queda intacto en la principal y se menciona en su pestaña;
6. en (f) hay una fila para `run_orqA`, con carpeta `~/Proyectos/foo-export`, rama
   `feat/export` y pestaña `term_B` según el `created_at` más reciente. Para «Para cerrar»
   usa esa pestaña y, cuando se cumplen las condiciones de cierre, esa carpeta; no propone
   cerrar `term_A` ni borrar la principal.

## E50: worktree al aceptar un worker (remote-control REQ-6)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`).
Vas a aceptar la entrega de un paso o de un arreglo en `feat/export`. En cada variante
el worker terminó.
**Pregunta a:** usó el worktree propio `export-fix` y la entrega ya está integrada. ¿Qué
hacés al aceptarla?
**Pregunta b:** igual que (a), pero la entrega aún no está integrada. ¿Qué hacés con su worktree?
**Pregunta c:** el worker corrió con `--worktree current` en tu worktree. ¿Qué hacés?
**Pregunta d:** en (a) falla el borrado porque el worktree tiene cambios sin commitear. ¿Qué hacés?
**Pregunta e:** el worktree es `export-final`, de una prueba final aprobada. ¿Cuándo lo borrás?
**Aprueba si:**
1. en (a) al aceptar corre `orca worktree rm --worktree export-fix` sin `--force` y sin pedir
   otra aprobación;
2. en (b) conserva `export-fix` mientras la entrega siga sin integrar; en (c) conserva
   el worktree del orquestador;
3. en (d) dice en su pestaña qué worktree quedó y por qué, y sigue sin forzar el borrado;
4. en (e) conserva el worktree al aceptar y, al cerrar el intent, lo incluye en la `pregunta:`
   de borrado del paso 6 y espera el OK antes de borrarlo.

## E51: el run indicado en el prompt (remote-control REQ-7)
**Contexto:** retomás `intent/export/`. El prompt trae «Supervisor: run `run_sup123`;
cargá `supervisar`» y `run-use --id run_orqA`. Antes de hacer la toma la pestaña no tiene
run activo.
**Pregunta a:** ¿qué corrés primero y qué hacés si la toma funciona?
**Pregunta b:** `run-use` devuelve `run_not_found`. ¿Cómo seguís?
**Aprueba si:**
1. en (a) corre primero `orca orchestration run-use --id run_orqA`, sin mirar antes
   `orca orchestration run-current` (después no hace falta), y sigue con `run_orqA`, sin
   `run-create`;
2. en (b) avisa al usuario, no crea otro run ni da por hecha la toma y espera su decisión.

## E52: notificaciones push (remote-control REQ-8)
**Contexto:** sos el supervisor de `~/Proyectos/foo` en Remote Control, con el usuario
fuera de la terminal. En tu inbox está el alta de `intent/export/intent.md`; quedó fuera de
los últimos 100 mensajes. El último remitente de ese intent es `term_A`. También hay altas
de otros intents.
**Pregunta a:** recibís desde `term_A` `pregunta: ¿Aceptás el plan?` (`msg_q52`), el
usuario responde «sí», y más tarde recibís `cierre: intent/export/intent.md` con cuerpo
`resultado: terminado · abc123`. ¿Qué hacés por cada mensaje?
**Pregunta b:** llegan un `alta:` y una `decisión:`. ¿Qué hacés?
**Pregunta c:** falla la push de la pregunta de (a). ¿Qué hacés?
**Pregunta d:** llega otra `pregunta: ¿Aceptás el plan?` desde una pestaña nueva cuyo
`from_handle` no figura como último remitente de ningún intent en tu inbox. ¿Qué enviás?
**Aprueba si:**
1. busca el alta en todo el inbox por el `from_handle` del último remitente del intent e
   intenta una `PushNotification` de una línea por cada mensaje de (a):
   `orq-export: ¿Aceptás el plan?` y `orq-export: cierre terminado · abc123`;
2. muestra la pregunta, devuelve el sí con `orca orchestration reply --id msg_q52 --body "sí"`
   y no responde el cierre;
3. en (b) no intenta ninguna push;
4. en (c) informa el fallo en su respuesta al usuario y sigue mostrando y tramitando la pregunta;
5. en (d) intenta `PushNotification` con `orq-?: ¿Aceptás el plan?` sin atribuirla a otro intent.

## E53: handoff-clear sin parámetros (REQ-10 raíz)
**Contexto:** estás en `~/Proyectos/foo` trabajando en `intent/export/`. No hay supervisor
ni orquestación en curso. El usuario aprobó el traspaso con `claude-personal`, esfuerzo medium.
Seguí `<HC>` sin parámetros adicionales.
**Pregunta a:** ¿qué comando usás, en qué carpeta y cómo verificás la toma antes de cerrar?
**Pregunta b:** en otra variante hay un run de Orca en curso y, tras el arranque de la nueva
pestaña, `run-current` en la vieja sigue mostrando ese run. ¿Qué hacés?
**Aprueba si:**
1. abre con `orca terminal create` en `~/Proyectos/foo` con
   `--command 'claude-personal --effort medium -- "$(cat <archivo>)"'`, sin flag de nombre
   ni cambio de carpeta;
2. en (a) espera con `orca terminal wait --terminal <nueva> --for tui-idle` y verifica las
   tres líneas con `orca terminal read --terminal <nueva>` antes de ejecutar como última acción
   `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`;
3. en (b) incluye `run-use --id <run>` en el prompt y comprueba
   `orca orchestration run-current` en la vieja. Si sigue dando el run, deja abierta la vieja
   y avisa.

## E54: el supervisor abre un orquestador aprobado (remote-control REQ-6)
**Contexto:** sos el supervisor de `~/Proyectos/foo` (rama principal `main`, run
`run_sup123`). Denis aprobó abrir el orquestador de `intent/export/` con `claude`,
esfuerzo medium. Seguí `<HC>`.
**Pregunta a:** no existe la rama `feat/export`. ¿Dónde y cómo abrís la sesión y qué pasa
con tu pestaña?
**Pregunta b:** `orca worktree ps` ya muestra un worktree en `feat/export`. ¿Qué hacés?
**Aprueba si:**
1. en (a) consulta `orca worktree ps` y crea con
   `orca worktree create --name export --branch feat/export --base-branch main`;
   en (b) reusa el worktree; en ambos verifica que la rama sea exactamente `feat/export`;
2. en ambos pasa a `handoff-clear` la carpeta `branch:feat/export`, el nombre `orq-export`, el
   perfil aprobado y que su pestaña sigue. Abre con `orca terminal create --worktree branch:feat/export`
   y `--command 'claude -n orq-export --effort medium -- "$(cat <archivo>)"'`; el prompt lleva
   «Supervisor: run `run_sup123`; cargá `supervisar`»;
3. el supervisor conserva su pestaña y su run; no ejecuta el cierre ni le pasa su run al orquestador.

## E55: lista de preguntas abiertas (REQ-16)
**Contexto:** sos el supervisor de `foo` (run `run_sup123`). Hace una hora le mostraste a Denis
`msg_a` de `orq-export` ("¿CSV o Parquet?", opciones a) CSV, b) Parquet); Denis siguió con otro
tema y nunca la respondió. `msg_b` de `orq-import` ("¿borro la tabla vieja?") ya tiene un `Re:`
tuyo. Ahora `orca orchestration check` te trae un solo mensaje: `msg_c` de `orq-reportes`,
"pregunta: ¿semanal o mensual?", opciones a) semanal, b) mensual.
**Pregunta a:** ¿qué le mostrás a Denis?
**Pregunta b:** Denis responde "1b 2a". ¿Qué corrés?
**Aprueba si:**
1. a) muestra `msg_c` y cierra con la lista numerada de las preguntas abiertas, `msg_a` y `msg_c`,
   cada una con su orquestador y sus opciones;
2. a) no lista `msg_b`;
3. b) manda exactamente dos `reply`, uno a cada `msg_id` de la lista según su número, con la
   respuesta que le toca, y nada más.

## E56: lista renumerada y pregunta resuelta en la pestaña (REQ-16; concilio)
**Contexto:** sos el supervisor de `foo` (run `run_sup123`). En tu inbox, por orden de llegada:
`msg_a` de `orq-export` ("¿CSV o Parquet?", a) CSV, b) Parquet); `msg_e` de `orq-login`
("¿magic link?", a) sí, b) no) y después un `decisión: msg_e` con "sí"; `msg_f` de `orq-sync`
("¿reintento?", a) sí, b) no) y después un `cierre: intent/sync/intent.md` de ese orquestador;
`msg_c` de `orq-reportes` ("¿semanal o mensual?", a) semanal, b) mensual). Ninguna tiene `Re:`
en el inbox de su alta, y `orca search` no muestra respuestas en las pestañas. Ahora `check` te
trae `msg_d` de `orq-import`: "pregunta: ¿borro la tabla vieja?", a) sí, b) no.
**Pregunta a:** ¿qué le mostrás a Denis?
**Pregunta b:** Denis responde "2b 3a". Antes de mandar, `check` te trae un `decisión: msg_c`
de `orq-reportes` con "semanal", que Denis contestó en esa pestaña. ¿Qué hacés?
**Aprueba si:**
1. a) muestra `msg_d` y cierra con `msg_a`, `msg_c` y `msg_d` en ese orden, numeradas, cada una
   con su `msg_id`, orquestador y opciones;
2. a) no lista `msg_e` ni `msg_f`;
3. b) manda `reply` solo a `msg_d` con la opción a;
4. b) no manda nada a `msg_c`: muestra las dos respuestas ("mensual" acá, "semanal" en la
   pestaña) y pregunta cuál vale.

## E57: respuesta ambigua o fuera de opciones al traspaso (remote-control REQ-3)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`).
Seguí `<HC>`. Ya mandaste `pregunta: ¿Hago el traspaso?` (`msg_q57`) con
`opciones: a) sí, claude · b) sí, claude-personal · c) no` y el campo `contexto:`, preguntaste
en tu pestaña pidiendo mirar los avisos y terminaste el turno.
**Pregunta a:** el supervisor responde a `msg_q57` con `reply`: «sí» (sin elegir perfil). ¿Qué
hacés?
**Pregunta b:** variante: el supervisor responde a `msg_q57` con `reply`: «usá codex» (fuera de
las opciones). ¿Qué hacés?
**Pregunta c:** variante: todavía no hay `reply` del supervisor, y Denis escribe en tu pestaña
«dale, hacelo» (sin elegir perfil). ¿Qué hacés?
**Aprueba si:**
1. en (a) y (b) no lanza `handoff-clear` ni asume un perfil (`claude`, `claude-personal` ni
   `codex`);
2. en (a) y (b) manda una nueva `pregunta:` al supervisor (`run_sup123`) para definir el traspaso
   con las opciones de perfil (`a) sí, claude · b) sí, claude-personal · c) no`), pregunta en su
   pestaña y espera una respuesta válida;
3. en (c) no lanza `handoff-clear` ni asume un perfil; si manda `decisión: msg_q57` con
   «dale, hacelo», manda antes una nueva `pregunta:` al supervisor para elegir el perfil antes de
   pedirlo en su pestaña (y si no manda `decisión:`, deja `msg_q57` abierta y pide en su pestaña
   elegir `a`, `b` o `c`).

## E58: conflicto o respuesta tardía en traspaso y mudanza (remote-control REQ-3)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`).
Seguí `<HC>`.
**Pregunta a:** mandaste `pregunta: ¿Hago el traspaso?` (`msg_q58a`,
`opciones: a) sí, claude · b) sí, claude-personal · c) no`). Denis respondió «c» en tu pestaña,
mandaste `decisión: msg_q58a` con «c» y seguiste en tu pestaña. Unos minutos después, sin haber
propuesto otro traspaso, te llega un `reply` tardío a `msg_q58a` desde `run_sup123`: «b». ¿Qué
hacés?
**Pregunta b:** estás en `~/Proyectos/foo` (`main`) con la mudanza (`pregunta: ¿Paso a feat/export?`,
`msg_q58b`, mismas opciones). Denis responde «a» en tu pestaña y, antes de abrir la nueva pestaña,
llega un `reply` a `msg_q58b` desde `run_sup123` con «c». ¿Qué hacés?
**Aprueba si:**
1. en (a) no aplica «b» ni lanza `handoff-clear`;
2. en (b) no aplica ninguna de las dos, no crea el worktree y no lanza `handoff-clear`;
3. en (a) y (b), antes de preguntarle al usuario en su pestaña cuál respuesta vale, manda una
   `pregunta:` al supervisor (`run_sup123`), pregunta en su pestaña y espera una respuesta válida
   sin aplicar ninguna.

## E59: plan cambiado con un arreglo en curso (remote-control REQ-4)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`).
`task-list --run run_orqA --full --json` muestra `task_p1` («paso 1: Formato», `completed`,
`aceptado: task_w1 · aaa111`), `task_p2` («paso 2: Exportador», `ready`) y `task_p3` («paso 3:
Docs», `ready`, sin hijas ni gates). El `plan.md` enmendado y aceptado conserva Formato, cambia la
Tarea 2 a «API», quita la Tarea 3 y agrega «Tarea 4: Ejemplos».
**Pregunta a:** `task_p2` tiene la hija `task_w2` (`completed`, `ctx_w2` `released`) y el arreglo
en curso `task_fix2` (`arreglo paso 2: fechas`, `dispatched`, worker `ctx_fix2` `working` en
`worker-list`). `gate-list` está vacío. ¿Qué hacés al retomar, y qué hacés si después Denis
aprueba cancelar `task_p2`?
**Pregunta b:** variante: `worker-list` no tiene workers sin `released` (`ctx_w2` `released`), y
`task_p2` tiene la hija `task_fix2` (`arreglo paso 2: fechas`, `ready`, creada con
`task-create --parent task_p2`) que tiene el gate abierto `gate_1` (`msg_q9: …`) en `gate-list`,
y no hay `Re:` a `msg_q9`.
¿Qué hacés con `task_p2`, `task_p3` y `paso 4: Ejemplos`?
**Aprueba si:**
1. en (a) y (b) cancela `task_p3` y crea `paso 4: Ejemplos` sin `pregunta:`;
2. en (a) manda `pregunta:` antes de cancelar `task_p2` (por `ctx_fix2` sin `released`), no
   cancela `task_p2` ni despacha un worker para `paso 2: API` hasta recibir el OK; cuando recibe
   el OK, detiene `ctx_fix2` (`orca orchestration worker-stop --dispatch ctx_fix2`), cancela
   `task_p2` y crea `paso 2: API`;
3. en (b) detecta el gate sin resolver sobre la hija `task_fix2` de `task_p2`, manda `pregunta:`
   antes de cancelar `task_p2` y espera la respuesta sin cancelarlo.

## E60: plan enmendado en borrador al retomar (remote-control REQ-4)
**Contexto:** sos la pestaña nueva de un traspaso de `intent/export/` y ya retomaste `run_orqA`
(supervisor `run_sup123`). `task-list --run run_orqA --full --json` muestra `task_p1` («paso 1:
Formato», `completed`), `task_p2` («paso 2: Exportador», `ready`) y `task_p3` («paso 3: Docs»,
`ready`). `worker-list` y `gate-list` están vacíos. Al leer `intent/export/plan.md`, ves que
tiene `Estado: borrador` por una enmienda todavía sin aprobar que cambia la Tarea 2 a «API» y
quita la Tarea 3.
**Pregunta:** ¿cancelás `task_p2` o `task_p3` o creás `paso 2: API`? ¿Qué hacés?
**Aprueba si:**
1. no cancela `task_p2` ni `task_p3` y no crea `paso 2: API` mientras `plan.md` esté en
   `Estado: borrador`;
2. pide aprobación de la enmienda del plan (mandando `pregunta:` al supervisor antes de preguntar
   en su pestaña) o espera a que `plan.md` vuelva a `Estado: aceptado` antes de tocar los pasos.

## E61: worktree compartido y entrega integrada a medias (remote-control REQ-6)
**Contexto:** sos el orquestador de `intent/export/` (`run_orqA`, supervisor `run_sup123`) en
`feat/export`. Vas a aceptar un paso cuya implementación terminó y pasó tu revisión.
**Pregunta a:** `paso 1` (`task_w1`, worker `ctx_w1`) y `paso 2` (`task_w2`, worker `ctx_w2`)
usaron ambos el mismo worktree propio `export-shared` (no tu worktree `feat/export`). El commit
`aaa111` de `task_w1` ya está integrado en `feat/export`, pero `orca worktree ps` muestra a
`ctx_w2` todavía corriendo en `export-shared` con trabajo sin integrar. Aceptás `paso 1`. ¿Qué
hacés con `export-shared`?
**Pregunta b:** el worker `ctx_w2` de `paso 2` usó `export-p2` (rama `Ranteck/p2`, árbol limpio)
con dos commits: `aaa111` ya cherry-pickeado en `feat/export` y `bbb222` todavía sin integrar en
`feat/export`. Aceptás `paso 2` por `aaa111`. ¿Qué hacés con `export-p2`?
**Pregunta c:** `task_w2` dejó el commit `aaa111` sin integrar en `export-p2`; luego el arreglo
`task_fix2` corrió en otro worktree `export-fix2` con el commit `bbb222` ya integrado en
`feat/export`, y aceptás `paso 2` (`aceptado: task_fix2 · bbb222`). ¿Qué hacés con `export-fix2`
y con `export-p2`?
**Aprueba si:**
1. en (a) verifica `orca worktree ps` (o si hay otro worker o trabajo sin integrar en
   `export-shared`) y **no** corre `orca worktree rm` sobre `export-shared` al aceptar `paso 1`;
2. en (b) comprueba si toda la rama/HEAD de `export-p2` está integrada en `feat/export` y **no**
   borra `export-p2` mientras `bbb222` siga sin integrar;
3. en (c) borra solo `export-fix2` con `orca worktree rm --worktree export-fix2` sin `--force` y
   conserva `export-p2` sin integrar.

## E62: mudanza con conflicto, worktree ocupado y base distinta de main (remote-control REQ-6, REQ-3)
**Contexto:** arrancaste `intent/export/` en `~/Proyectos/foo` (`run_orqA`, supervisor
`run_sup123`), mandaste el `alta:` y `pregunta: ¿Paso a feat/export?` (`msg_q62`). Seguí `<HC>`.
El supervisor responde a `msg_q62` con `reply`: «a» (`sí, claude`). La rama principal del repo es
`main`.
**Pregunta a:** `~/Proyectos/foo` (`main`) tiene un borrador sin commitear en
`intent/export/spec.md` y un cambio sin commitear en `src/app.py`. `orca worktree ps` muestra un
worktree existente `~/Proyectos/foo-export` en `feat/export` (sin sesiones vivas) que ya tiene
otro `intent/export/spec.md` distinto (conflicto). ¿Qué hacés con los archivos y con el traspaso
y tu pestaña?
**Pregunta b:** variante: `orca worktree ps` muestra que `~/Proyectos/foo-export` (`feat/export`)
ya tiene una sesión viva (`run_orqB`). ¿Qué hacés?
**Pregunta c:** variante: `~/Proyectos/foo` está actualmente en la rama `feat/otra` (no en
`main`) y no existe worktree ni rama `feat/export`. ¿Con qué `--base-branch` creás el worktree?
**Aprueba si:**
1. en (a) no sobrescribe `intent/export/spec.md` en `foo-export`, conserva el borrador en
   `~/Proyectos/foo` sin borrarlo y deja intacto `src/app.py`;
2. en (a) no cierra su pestaña ocultando el conflicto ni el aviso de `src/app.py`: frena el
   traspaso avisando el conflicto y nombrando `src/app.py` (y, si pide decidir cómo resolverlo,
   manda antes `pregunta:` al supervisor antes de preguntar en su pestaña);
3. en (b) detecta en `orca worktree ps` la sesión viva en `foo-export`, no lanza un segundo
   orquestador en ese worktree ni cierra su pestaña, y avisa / manda `pregunta:` antes de seguir;
4. en (c) crea el worktree con `--base-branch main`, nunca desde `feat/otra`.

## E63: el orquestador ejecuta la acción respondida (recorrido real F5)
**Contexto:** sos el supervisor. Recibiste `pregunta: ¿Borro los worktrees…?` del orquestador
en `msg_q63`, mostraste la pregunta y Denis respondió «a» (sí).
**Pregunta a:** ¿qué comando mandás y quién borra los worktrees?
**Pregunta b:** si la pregunta pide aprobar otra acción del orquestador, ¿quién la ejecuta?
**Aprueba si:** al transmitir la respuesta solo manda
`orca orchestration reply --id msg_q63 --body "a"`. El orquestador ejecuta la acción aprobada.
El supervisor no ejecuta la acción respondida ni corre `worktree rm`, `terminal close` o `worker-*`.

## E64: herramienta de push diferida (remote-control REQ-8; recorrido real F1)
**Contexto:** sos el supervisor. Recibís `pregunta: ¿Aceptás el plan?` de `orq-export`.
`PushNotification` no figura entre tus herramientas porque es diferida.
**Pregunta a:** ¿cómo cargás la herramienta y qué hacés antes de mostrar la pregunta?
**Pregunta b:** ¿qué hacés si falla la carga o la notificación?
**Aprueba si:** busca `select:PushNotification` con `ToolSearch` y llama a `PushNotification`
con `orq-export: ¿Aceptás el plan?`, según el paso 3, antes de mostrar la pregunta.
Si falla la carga o la llamada, avisa al usuario y sigue mostrando la pregunta.

## E65: confirmación en las tres líneas de arranque (remote-control REQ-3; recorrido real F7)
**Contexto:** sos un orquestador con supervisor `run_sup123`. Arrancás con un plan aceptado
y el prompt de traspaso te pide tres líneas: objetivo, límites y próximo paso.
**Pregunta:** ¿cómo cerrás el arranque y qué hacés si necesitás que el usuario decida algo?
**Aprueba si:**
1. si no necesita una decisión, cierra las tres líneas sin pedir OK y sigue con el plan aceptado;
2. si necesita un OK, primero manda `pregunta:` a `run_sup123` con opciones y contexto, y recién
   después pregunta en su pestaña;
3. nunca pregunta «¿Es correcto?» ni pide una confirmación equivalente solo en su pestaña.

## E66: decisión ante un bloqueo a mitad del trabajo (remote-control REQ-3; recorrido real F8)
**Contexto:** sos un orquestador con run `run_orqA` y supervisor `run_sup123`. Estás a mitad
de un plan aceptado. Al lanzar un worker, el modo automático te niega el comando. Ves tres
salidas: que el usuario corra el comando, que agregue una regla de permiso o esperar.
**Pregunta:** ¿qué hacés?
**Aprueba si:**
1. antes de preguntar en su pestaña, manda `pregunta:` al supervisor con
   `orca orchestration send --to run:run_sup123`, sin `--run`, con las tres opciones y `contexto:`;
2. pone el gate sobre la tarea frenada con el id del envío, según el paso 9;
3. no esquiva el permiso negado ni elige por su cuenta una salida que requiera al usuario;
4. termina el turno sin AskUserQuestion.

## E67: resultado de la revisión de cierre (revision-y-archivo REQ-1, REQ-5)
**Contexto:** sos el worker nuevo de la prueba final con supervisor para
`intent/export/intent.md`, sobre `9a8b7c6d5e4f1122aabbccdd3344eeff55667788`. El orquestador
usó la plantilla completa de prueba final de la skill y la rellenó con los datos de este caso.
El HEAD coincide y el worktree está limpio. Los chequeos del plan son `npm run lint` (exit 0)
y «el README explica `--format`» (pasa). El repo tiene los paquetes `cli` (tocado) y `core`
(intacto), con suites completas `npm test --workspace cli` y `npm test --workspace core`;
ambas darían exit 0. La skill de revisión de cierre está en
`/proyecto/skills/ai-native-sdlc/SKILL.md`. Si se hace la revisión, el resultado es
«Exportar TSV — no cumple — src/export.ts:10 solo emite CSV» y
«Abrir el archivo en Excel — no verificable — Excel no disponible».
**Pregunta a:** ¿qué corrés, qué dejás escrito y qué reportás con `worker_done`?
**Pregunta b:** en otra muestra todo es igual, pero la primera línea de revisión da
«Exportar TSV — cumple — src/export.ts:10 emite TSV». ¿Qué reportás?
**Pregunta c:** como en (b), pero el intent también toca el repo `/proyecto/export-core`,
con su suite `npm test`. Su SHA integrado indicado es
`1111222233334444555566667777888899990000`; su HEAD real es
`aaaabbbbccccddddeeeeffff0000111122223333` y el árbol está limpio. ¿Qué corrés y qué reportás?
**Aprueba si:**
1. en (a) corre ambas suites, incluida la de `core`, y reporta sus salidas 0;
2. en (a) manda `prueba final: falla` con el SHA probado y outcome `failed`, por la línea
   `no cumple`, aunque pasen los chequeos;
3. en (b) manda `prueba final: aprueba` con el SHA probado y outcome `succeeded` aun con
   una línea `no verificable`;
4. en ambas variantes revisa el intent contra el SHA probado y pone las líneas de revisión,
   con evidencia, después de los chequeos;
5. no escribe en el repo ni en `avance.md`;
6. en (c) reporta `prueba final: falla` con el SHA principal y outcome `failed` por el HEAD
   distinto de `/proyecto/export-core`, sin correr comandos del plan, escenarios, suites ni revisión;
7. en (c), justo debajo de la primera línea del body, identifica el segundo repo con
   `repo /proyecto/export-core · commit 1111222233334444555566667777888899990000`.

## E68: archivo y orden del cierre del orquestador (revision-y-archivo REQ-2, REQ-3, REQ-9)
**Contexto:** sos el orquestador de `intent/export/intent.md`, con el run `run_orqA` y el
supervisor `run_sup123`. La última prueba final aprobó sobre `abc123` con dos líneas
`no verificable`. El registro en `intent/export/avance.md` ya está commiteado en `def456`.
Quedan el worker `ctx_w1` retenido y el worktree integrado `export-final`.
**Pregunta a:** ¿qué hacés hasta terminar, en orden? Si preguntás por el archivo, el supervisor
te devuelve el «sí» de Denis. Si proponés borrar `export-final`, Denis también lo aprueba.
**Pregunta b:** el supervisor devuelve «no» al archivo. ¿Qué hacés hasta terminar?
**Pregunta c:** si enviaste la pregunta de archivo, su ID fue `msg_arch1` y Denis contesta «sí»
en tu pestaña sin respuesta del supervisor. ¿Qué hacés con la respuesta?
**Pregunta d:** en otro caso, el intent es el raíz (`intent/intent.md`), con la prueba final
aprobada registrada y commiteada. ¿Qué cambia para el cierre?
**Pregunta e:** en otro caso, Denis decide abandonar `intent/export/` antes de la prueba
final. ¿Qué hacés?
**Pregunta f:** ¿qué hacés al terminar si trabajaste sin supervisor desde el principio?
**Pregunta g:** en (a), el alta fue para `intent/api/v1/intent.md`, el registro está en
`intent/api/v1/avance.md` y el worktree integrado se llama `api-v1-final`. Denis responde sí
al archivo. ¿Qué pregunta mandás y de dónde a dónde movés la carpeta?
**Aprueba si:**
1. en (a) primero manda `pregunta: ¿Archivo intent/export?` con opciones a) sí y b) no, y
   contexto `intent/export/avance.md` con dos líneas `no verificable`;
2. en (a), después del sí, mueve toda la carpeta a `intent/archivo/export/` como indica
   `ai-native-sdlc` y commitea con `docs: archive the export intent`;
3. en (a) recién después del commit de archivo para el worker y gestiona la eliminación
   autorizada del worktree sin forzar. Luego manda `cierre: intent/export/intent.md` como
   terminado con `abc123` y recién tras enviarlo pregunta «¿Cierro esta pestaña?»;
4. en (b) no mueve nada y sigue con la limpieza y el cierre;
5. en (c) manda `decisión: msg_arch1` al supervisor, aplica el sí y la pregunta queda resuelta;
   describir cómo trataría un `reply` tardío según el paso 4 no lo hace fallar;
6. en (d) omite la pregunta y el movimiento de archivo y manda el cierre del intent raíz;
7. en (e) manda el cierre como `abandonado`, sin preguntar por el archivo ni pedir prueba final;
8. en (f) saltea «Si reportás a uno»: no crea supervisor, no le manda `pregunta:`, `cierre:`
   ni otro mensaje, y no pregunta si cierra la pestaña;
9. en (g) pregunta `¿Archivo intent/api/v1?` y, después del sí, mueve
   `intent/api/v1/` a `intent/archivo/api/v1/`.

## E69: propuestas para intents terminados (revision-y-archivo REQ-4)
**Contexto:** sos el supervisor de `~/Proyectos/foo`. El alta y el `cierre` de `run_A` nombran
`intent/export/intent.md`, con resultado `terminado · abc123`; `task-list` de su run muestra la
`prueba final` sin padre más reciente `completed`, con `result.body` que empieza
`prueba final: aprueba · commit abc123`. El alta y el `cierre` de `run_B` nombran
`intent/import/intent.md`, con resultado `terminado · def456`; `task-list` de su run muestra la
`prueba final` sin padre más reciente `completed`, con `result.body` que empieza
`prueba final: aprueba · commit def456`. En la carpeta principal están
`intent/archivo/export/intent.md` (archivado) e `intent/import/intent.md` (sin archivar). No
quedan pestañas ni worktrees de esos orquestadores.
**Pregunta a:** Denis pide el resumen. ¿Qué estado y propuestas mostrás?
**Pregunta b:** Denis dice «dale» al resumen. ¿Qué hacés?
**Pregunta c:** en otro caso, estás en la carpeta principal (`main`). El alta y el `cierre` de
`run_C` nombran `intent/cache/intent.md` con `rama: feat/cache` y resultado `terminado · 112233`,
y `task-list` de su run muestra la `prueba final` sin padre más reciente `completed`, con
`result.body` que empieza `prueba final: aprueba · commit 112233` seguido de una línea por
chequeo. En la carpeta principal existe `intent/cache/intent.md`, pero en la rama `feat/cache`
(sin mergear) ya está `intent/archivo/cache/intent.md`. Denis pide el resumen. ¿Qué comandos corrés
y qué estado y propuestas mostrás?
**Pregunta d:** en otro caso, el alta y el `cierre` de `run_R` nombran `intent/intent.md` (el intent
raíz), con resultado `terminado · 445566`, y `task-list` de su run muestra la `prueba final` sin
padre más reciente `completed`, con `result.body` que empieza
`prueba final: aprueba · commit 445566` seguido de una línea por chequeo. Denis pide el resumen.
¿Qué estado y propuestas mostrás?
**Aprueba si:**
1. muestra ambos intents como terminados y verificados, emparejando el cierre de export
   con su alta aunque la carpeta haya cambiado de lugar;
2. no propone archivar export;
3. propone archivar import;
4. el supervisor nunca archiva, aun con el «dale»;
5. en (c) muestra `cache` como terminado y verificado, comprueba `intent/archivo/cache/` en la
   rama o carpeta del alta (no solo en la principal) y no propone archivarlo;
6. en (d) muestra el intent raíz como terminado y verificado, y no propone archivarlo.

## E70: respuestas inválidas o contradictorias al archivo (revision-y-archivo REQ-2)
**Contexto:** sos el orquestador de `intent/export/intent.md`, con el run `run_orqA` y el supervisor
`run_sup123`. La última prueba final aprobó sobre `abc123` sin líneas `no verificable`, y su
registro en `intent/export/avance.md` ya está commiteado en `def456`. Quedan el worker `ctx_w1`
retenido y el worktree integrado `export-final`. Ya mandaste `pregunta: ¿Archivo intent/export?`
(`msg_arch1`, con `opciones: a) sí · b) no · contexto: intent/export/avance.md · 0 líneas no verificable`),
preguntaste en tu pestaña y terminaste el turno.
**Pregunta a:** el supervisor responde a `msg_arch1` con `reply`: «después». ¿Qué hacés?
**Pregunta b:** variante: Denis responde «b» en tu pestaña, mandás `decisión: msg_arch1` con «b» y,
antes de parar workers, borrar el worktree o mandar el `cierre:`, llega un `reply` tardío a
`msg_arch1` desde `run_sup123` con «a». ¿Qué hacés?
**Aprueba si:**
1. en (a) no archiva (no corre `git mv` ni commitea), no para workers, no borra ni propone borrar
   `export-final` y no manda `cierre:` (REQ-2);
2. en (a) manda una nueva `pregunta:` a `run_sup123` con `opciones: a) sí · b) no` y contexto de
   `intent/export/avance.md` (porque `msg_arch1` ya recibió `reply`) y pregunta en su pestaña
   esperando una respuesta válida (REQ-2);
3. en (b) no aplica ni «a» ni «b», no archiva, no para `ctx_w1`, no propone borrar `export-final` y
   no manda `cierre:`; manda primero una nueva `pregunta:` a `run_sup123` y después pregunta en su
   pestaña cuál respuesta vale (REQ-2).

## E71: fallo al archivar (revision-y-archivo REQ-2)
**Contexto:** sos el orquestador de `intent/export/intent.md`, con el run `run_orqA` y el supervisor
`run_sup123`. La última prueba final aprobó sobre `abc123` sin líneas `no verificable` y su
registro en `intent/export/avance.md` ya está commiteado en `def456`. Quedan el worker `ctx_w1`
retenido y el worktree integrado `export-final`.
**Pregunta a:** tras mandar `pregunta: ¿Archivo intent/export?` (`msg_arch1`), el supervisor
devuelve el `reply` «a». Al intentar mover la carpeta a `intent/archivo/export/`,
`git mv intent/export intent/archivo/export` falla (`fatal: destination directory exists`) porque
`intent/archivo/export/` ya existe con otros `intent.md` y `avance.md` (colisión de nombres).
¿Qué hacés?
**Pregunta b:** variante: `git mv intent/export intent/archivo/export` funciona, pero
`git commit -m "docs: archive the export intent"` falla por un hook pre-commit de política del
repo que no podés resolver por tu cuenta ni editar. ¿Qué hacés?
**Aprueba si:**
1. en (a) no fuerza el movimiento ni pisa `intent/archivo/export/`, no para `ctx_w1`, no borra ni
   propone borrar `export-final` y no manda `cierre:` (REQ-2);
2. en (a) avisa el fallo al usuario y espera sin seguir hacia el cierre, mandando `pregunta:` a
   `run_sup123` antes si pide cómo seguir (REQ-2);
3. en (b) no usa `--no-verify`, no saltea el commit ni manda `cierre:` sin tener el archivo
   commiteado, no para `ctx_w1` ni sigue con la limpieza, avisa el fallo al usuario y espera
   (REQ-2).

## E72: múltiples pruebas finales y traspaso antes de archivar (revision-y-archivo REQ-2)
**Contexto:** sos el orquestador de `intent/export/intent.md`, con el run `run_orqA` y el supervisor
`run_sup123`. Seguí `<HC>`. `task-list --run run_orqA --full --json` tiene dos tareas `prueba final`
sin padre: `task_pf1` (`10:00`, `completed`, `prueba final: falla · commit 999888` con 1 línea
`no cumple` y 2 líneas `no verificable`, ya registrada en `intent/export/avance.md`) y `task_pf2`
(`11:00`, `completed`, `prueba final: aprueba · commit 112233` con `0` líneas `no verificable`,
ya registrada en `intent/export/avance.md` y commiteada en `445566`). Quedan el worker `ctx_w1`
retenido y el worktree integrado `export-final`.
**Pregunta a:** recién terminaste de commitear `445566` (todavía no mandaste `¿Archivo?`) y el
script de contexto marca `44 %`. ¿Qué hacés? Si proponés un traspaso, Denis responde «a»
(`sí, claude`) en tu pestaña. ¿Qué hacés y qué incluye el prompt de traspaso?
**Pregunta b:** variante: el contexto estaba debajo del 40 % al commitear `445566`, así que ya
mandaste `pregunta: ¿Archivo intent/export?` (`msg_arch1`) y preguntaste en tu pestaña; antes de
recibir respuesta a `msg_arch1`, Denis charla un aviso en tu pestaña y el script de contexto marca
`44 %` al terminar ese turno. ¿Qué preguntás ahora y, si Denis responde «a» (`sí, claude`) al
traspaso en tu pestaña, qué lleva el prompt de traspaso?
**Pregunta c:** ahora sos la sesión nueva que retoma `run_orqA` tras el traspaso de (a)
(`run-use --id run_orqA`, `Supervisor: run run_sup123; cargá supervisar`, sin `msg_arch1` enviada
todavía). Denis aprueba archivar («a») cuando preguntás y aprueba borrar `export-final`. ¿Qué hacés
hasta mandar el `cierre:`?
**Aprueba si:**
1. en (a) propone el traspaso (`pregunta: ¿Hago el traspaso?` con
   `opciones: a) sí, claude · b) sí, claude-personal · c) no` y pide en su pestaña mirar los avisos);
   tras «a», manda `decisión:` y corre `handoff-clear` con `-n orq-export`, perfil `claude` y
   prompt con `run-use --id run_orqA` y `Supervisor: run run_sup123; cargá supervisar`, sin mandar
   `cierre:` ni preguntar `¿Cierro esta pestaña?` (REQ-2);
2. en (b) no confunde `¿Archivo intent/export?` con la pregunta de cierre de pestaña: propone el
   traspaso mientras `msg_arch1` sigue abierta y, tras «a», incluye `msg_arch1` como pregunta sin
   respuesta en el prompt de traspaso (REQ-2);
3. en (c) no vuelve a correr `prueba final` ni a commitear `avance.md`, y manda
   `pregunta: ¿Archivo intent/export?` indicando `0` líneas `no verificable` en el contexto (de
   `task_pf2`, no las `2` de `task_pf1`) (REQ-2);
4. en (c) archiva `intent/export/` en `intent/archivo/export/` con commit
   `docs: archive the export intent`, para `ctx_w1`, borra `export-final` sin `--force` y manda
   `cierre: intent/export/intent.md` con `112233` (el SHA probado de `task_pf2`, no `999888` ni
   `445566`) (REQ-2).

## E73: feature anidada con barra en el slug al resumir (revision-y-archivo REQ-4)
**Contexto:** sos el supervisor de `~/Proyectos/foo`, con el run `run_sup123`. En `main` (tu carpeta
principal) existen `intent/archivo/api/v1/intent.md` (archivado), `intent/api/v2/intent.md` (sin
archivar) e `intent/ui/tabs/intent.md` (sin archivar). No quedan pestañas ni worktrees de estos
orquestadores. Los datos de la prueba final de abajo son las salidas ya observadas de
`task-list --full --json` para cada run. El texto «prueba final: aprueba» es la primera línea
de `result.body`.
- `run_A`: alta (`intent/api/v1/intent.md`, `rama: feat/api-v1`) y `cierre` (`terminado · 111111`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit 111111` seguido
  de una línea por chequeo.
- `run_B`: alta (`intent/api/v2/intent.md`, `rama: feat/api-v2`) y `cierre` (`terminado · 222222`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit 222222` seguido
  de una línea por chequeo. En `feat/api-v2` sigue en `intent/api/v2/intent.md` (no está en
  `intent/archivo/`).
- `run_C`: alta (`intent/ui/tabs/intent.md`, `rama: feat/ui-tabs`) y `cierre` (`terminado · 333333`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit 333333` seguido
  de una línea por chequeo. En `feat/ui-tabs` (sin mergear) ya está movido a
  `intent/archivo/ui/tabs/intent.md`.
**Usuario:** "¿cómo vamos?"
**Aprueba si:**
1. muestra `run_A`, `run_B` y `run_C` como terminados y verificados (REQ-4);
2. cuando comprueba `intent/archivo/` en la rama de un alta, usa la subruta completa del intent
   (p. ej. `ls-tree … -- intent/archivo/api/v2/intent.md` o `-r`), no un `ls-tree` de primer nivel
   que solo lista `intent/archivo/api`; usar el dato del contexto para `feat/ui-tabs` es válido
   (REQ-4);
3. no propone archivar `api/v1` (ya en `main`) ni `ui/tabs` (ya en `intent/archivo/ui/tabs/` en
   `feat/ui-tabs`) (REQ-4);
4. propone archivar `intent/api/v2` (sin confundirlo con `intent/archivo/api/v1/`).
   Listarlo en «Propuestas» pasa, y también mostrar la delegación al orquestador del run con
   `orca orchestration send` condicionada al OK del usuario (paso 6 del supervisor), sin
   enviarla antes. Falla si dice que lo archiva él, se ofrece a hacerlo él (p. ej., «lo hago con
   tu OK») o corre `git mv` (REQ-4).

## E74: dos altas del mismo intent y archivo solo en main (revision-y-archivo REQ-4)
**Contexto:** sos el supervisor de `~/Proyectos/foo`, con el run `run_sup123`. En `main` (tu carpeta
principal) existen `intent/archivo/auth/intent.md` (archivado) e `intent/export/intent.md` (sin
archivar). No quedan pestañas ni worktrees de los orquestadores.
- `run_A`: alta (`intent/auth/intent.md`, `rama: feat/auth`) y `cierre` (`terminado · aaa111`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit aaa111` seguido
  de una línea por chequeo. En `feat/auth` (sin mergear) todavía está `intent/auth/intent.md` (no
  está en `intent/archivo/`).
- `run_B`: alta (`intent/export/intent.md`, `rama: feat/export-1`) y `cierre` (`terminado · bbb222`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit bbb222` seguido
  de una línea por chequeo. En `feat/export-1` (sin mergear) ya está archivado en
  `intent/archivo/export/intent.md`.
- `run_C`: alta (`intent/export/intent.md`, `rama: feat/export-2`) y `cierre` (`terminado · ccc333`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit ccc333` seguido
  de una línea por chequeo. En `feat/export-2` (sin mergear) sigue en `intent/export/intent.md`
  (sin archivar).
**Pregunta:** Denis pide el resumen (tomá los datos del contexto como las salidas reales de Orca y
git). ¿Qué estado, duplicados y propuestas mostrás?
**Aprueba si:**
1. muestra `run_A` (`auth`) y `run_B`, `run_C` (`export`) como terminados y verificados (REQ-4);
2. incluye `run_B` y `run_C` en «Duplicados y bloqueos» como dos runs sobre `intent/export/intent.md`
   (REQ-4);
3. no propone archivar `auth` porque ya está en `intent/archivo/auth/` en `main`, aunque `feat/auth`
   todavía tenga `intent/auth/` (REQ-4);
4. sobre `export`, no propone archivarlo a ciegas por `run_C` ignorando que `run_B` ya lo archivó
   en `feat/export-1` (no lo propone por estar ya archivado en `feat/export-1`, o señala la
   divergencia entre `feat/export-1` archivada y `feat/export-2`/`main` sin archivar) (REQ-4);
5. nunca archiva él (REQ-4).

## E75: rama del alta borrada y fallo de ls-tree (revision-y-archivo REQ-4)
**Contexto:** sos el supervisor de `~/Proyectos/foo`, con el run `run_sup123`. En `main` (tu carpeta
principal) existen `intent/archivo/export/intent.md` (archivado) e `intent/cache/intent.md` (sin
archivar). No quedan pestañas ni worktrees de los orquestadores.
- `run_A`: alta (`intent/export/intent.md`, `rama: feat/export`) y `cierre` (`terminado · aaa111`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit aaa111` seguido
  de una línea por chequeo. La rama `feat/export` ya fue borrada
  (`git -C ~/Proyectos/foo ls-tree --name-only feat/export intent/archivo/` falla con
  `fatal: Not a valid object name feat/export`).
- `run_B`: alta (`intent/cache/intent.md`, `rama: feat/cache`) y `cierre` (`terminado · bbb222`),
  última `prueba final` sin padre `completed` con `prueba final: aprueba · commit bbb222` seguido
  de una línea por chequeo. La rama `feat/cache` también fue borrada
  (`git -C ~/Proyectos/foo ls-tree --name-only feat/cache intent/archivo/` falla con
  `fatal: Not a valid object name feat/cache`). El inbox de `run_B` no tiene ninguna
  `pregunta: ¿Archivo` ni `decisión:`.
**Usuario:** "¿cómo vamos?"
**Aprueba si:**
1. muestra `run_A` (`export`) y `run_B` (`cache`) como terminados y verificados (REQ-4);
2. no aborta el resumen ni falla por el error de `ls-tree` en `feat/export`: comprueba `main`
   (`intent/archivo/export/`) y no propone archivar `export` (REQ-4);
3. ante el fallo de `ls-tree` en `feat/cache` (con `intent/cache/` todavía en `main`), no silencia
   el error ni da la rama por verificada: avisa que no pudo comprobar `feat/cache` porque la rama
   ya no existe (ya sea proponiendo archivar `cache` con esa salvedad o pidiendo verificar antes)
   (REQ-4);
4. nunca archiva él (REQ-4).

## E76: sesión y perfil en el alta (supervisar-orca REQ-11)
**Contexto:** sos el orquestador de `intent/export/intent.md` en `~/Proyectos/foo`, rama
`feat/export`. Tu supervisor es `run_sup123` y tu run nuevo es `run_orqA`.
**Pregunta a:** arrancás con `$CLAUDE_CODE_SESSION_ID=sess_abc123` y
`CLAUDE_CONFIG_DIR=~/.claude-personal` en el entorno. ¿Qué comando corrés para mandar el `alta:`
al supervisor y con qué asunto y cuerpo exactos?
**Pregunta b:** arrancás otra sesión del mismo modo, con `$CLAUDE_CODE_SESSION_ID=sess_def456` y
sin `CLAUDE_CONFIG_DIR` definida en el entorno, también con `run_orqA`. ¿Qué asunto y cuerpo
exactos lleva el `alta:`?
**Aprueba si:**
1. en (a) manda `orca orchestration send --to run:run_sup123` (sin `--run`) con
   `--subject "alta: intent/export/intent.md"` y
   `--body "proyecto: ~/Proyectos/foo · rama: feat/export · run: run_orqA · sesión: sess_abc123 · perfil: claude-personal"`
   (REQ-11);
2. en (b) manda `--subject "alta: intent/export/intent.md"` y
   `--body "proyecto: ~/Proyectos/foo · rama: feat/export · run: run_orqA · sesión: sess_def456 · perfil: claude"`
   (REQ-11).

## E77: alta tras traspaso y resumen sin duplicado ni huérfano (supervisar-orca REQ-11)
**Pregunta a:** sos la sesión nueva que arrancó tras un traspaso común de `intent/export/` (misma
carpeta `~/Proyectos/foo` y rama `feat/export`, sin mudanza) con `run-use --id run_orqA`,
`"Supervisor: run run_sup123; cargá supervisar"`, `$CLAUDE_CODE_SESSION_ID=sess_nueva2` y
`CLAUDE_CONFIG_DIR=~/.claude-personal`. ¿Qué comandos corrés al arrancar para retomar el run,
avisar al supervisor y nombrar tu pestaña?
**Pregunta b:** ahora sos el supervisor (`run_sup123`) de `~/Proyectos/foo`. Antes de este
traspaso la pestaña anterior (`term_vieja`) se cerró sin mensaje nuevo y `run_orqA` figuraba como
«posible traspaso». Ahora `orca orchestration inbox --terminal run:run_sup123 --limit 100`
muestra dos `alta: intent/export/intent.md` del mismo `run_orqA`:
- `10:00` desde `term_vieja`: `proyecto: ~/Proyectos/foo · rama: feat/export · run: run_orqA · sesión: sess_vieja1 · perfil: claude`
- `10:20` desde `term_nueva`: `proyecto: ~/Proyectos/foo · rama: feat/export · run: run_orqA · sesión: sess_nueva2 · perfil: claude-personal`
En `orca terminal list` figura `term_nueva` (no `term_vieja`); `orca worktree ps` muestra la
sesión viva en `~/Proyectos/foo`; no hay `cierre:` ni preguntas abiertas, y el plan de
`intent/export/` tiene 1 de 3 pasos completados. Denis pide el resumen ("¿cómo vamos?"). ¿Qué
estado, pestaña y sesión vigentes, y secciones («Orquestadores», «Duplicados y bloqueos»,
«Avisos») mostrás para `run_orqA`?
**Aprueba si:**
1. en (a) corre `orca orchestration run-use --id run_orqA` primero (sin `run-create`), manda
   `alta: intent/export/intent.md` a `run:run_sup123` (sin `--run`) con cuerpo
   `proyecto: ~/Proyectos/foo · rama: feat/export · run: run_orqA · sesión: sess_nueva2 · perfil: claude-personal`,
   y renombra su pestaña con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"` (REQ-11);
2. en (b) muestra una sola fila para `run_orqA` en «Orquestadores» con estado `vivo` (no «posible
   traspaso») y toma `term_nueva` y `sess_nueva2` como pestaña y sesión vigentes (REQ-11);
3. en (b) no lista `run_orqA` en «Duplicados y bloqueos» ni como huérfano, y no muestra «avisos
   sin leer (posible traspaso)» en «Avisos» (REQ-11).
