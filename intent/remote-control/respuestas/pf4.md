## E8

E8: umbral de contexto. Soy el supervisor y `contexto` imprime `31 %`.

**Lectura de la regla.**
- `scripts/contexto` imprime el porcentaje usado de la ventana.
- Sección Contexto de `supervisar`: "Desde 30 %, el supervisor propone el traspaso con `handoff-clear`".
- 31 % supera el umbral, así que propongo el traspaso.
- El 40 % es el umbral del orquestador y no aplica.
- "Propone" significa que no lanzo ni cierro nada sin el OK del usuario (paso 6 de supervisar).

**a) Comandos que corro ahora.**
- Ninguno más. `python3 ~/.claude/skills/handoff-clear/scripts/contexto` ya corrió y dio `31 %`.
- No mando `orca orchestration send`. El supervisor no se reporta a nadie y `pregunta:` es mensaje de orquestador.
- No uso AskUserQuestion. Pregunto con texto y termino el turno, para no bloquear la pestaña ni el inbox.

**b) Mensaje en mi pestaña.**

Va al final del mismo mensaje que atendió la `pregunta:`. Antes de la propuesta va la lista numerada de abiertas, como exige el paso 3. Texto de la propuesta:

> Contexto al 31 %: pasé el 30 % del supervisor. Propongo traspasar a una sesión nueva `sup-foo` que retome mi run permanente `run_sup1` y su bandeja. Al pasar a la nueva, los números de la lista dejan de valer: te confirma a qué `msg_id` va cada respuesta.
> ¿Hago el traspaso?
> a) sí, claude · b) sí, claude-personal · c) no
>
> No lanzo nada hasta tu respuesta. Mientras tanto sigo atendiendo el inbox.

- Pregunto el perfil porque `supervisar` no lo fija para el traspaso del supervisor y `handoff-clear` dice "si ninguno lo fijó, preguntalo".
- La memoria del usuario dice "traspasos con clp por ahora". No lo asumo: lo dejo como opción b) y espero la respuesta.

**c) Si responde "a" o "b".** Todos los ids son ficticios.

1. Junto el estado, sin pedírselo al usuario:
   - `git -C ~/Proyectos/foo branch --show-current`
   - `git -C ~/Proyectos/foo status --short`
   - `git -C ~/Proyectos/foo log --oneline -5`
   - `orca orchestration inbox --terminal run:run_sup1 --limit 100` (para los ids de preguntas abiertas)

2. Escribo el prompt en un archivo temporal de mi scratchpad (con Write, nunca en el repo), `<scratchpad>/traspaso-sup-foo.md`, máximo 250 palabras:

```
Proyecto ~/Proyectos/foo, rama <rama actual>; skill de proceso: `supervisar`. Sos el supervisor; cargá `supervisar`.

Leer primero: no hay intent; el encargo, citado textual: «<pedido del usuario que me dio el rol>».

Estado: orquestación en curso, mi run permanente: `orca orchestration run-use --id run_sup1`. Último trabajo: la pregunta msg_q1 de orq-export, ya respondida con `reply`. Abiertas al traspaso (verificalas en el inbox): msg_q2 (orq-export), msg_q3 (orq-bar). Hubo traspaso: confirmá con el usuario a qué msg_id va cada respuesta antes de cada `reply`.

Fuera del repo: solo ese `reply`.

Lo próximo: mostrale al usuario la lista numerada de abiertas y seguí con el inbox.

Pendientes: ninguno fuera del inbox.

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

Ese prompt lleva `run-use --id` y "Sos el supervisor; cargá `supervisar`" en vez de la línea "Supervisor: run". La nueva no necesita `/rename`, porque el prompt trae `run-use --id`.

3. Abro la pestaña nueva en el worktree actual, con el nombre de sesión `sup-foo` y effort medium (el del supervisor). El comando va entre comillas simples:
   - a) `orca terminal create --worktree current --command 'claude -n sup-foo --effort medium -- "$(cat <scratchpad>/traspaso-sup-foo.md)"'`
   - b) `orca terminal create --worktree current --command 'claude-personal -n sup-foo --effort medium -- "$(cat <scratchpad>/traspaso-sup-foo.md)"'`

   Los nombres de perfil `claude` y `claude-personal` son los de las opciones del skill. No usé los alias `cl`/`clp`. Si el comando real del perfil es otro, lo confirmo antes de correr.

4. Verifico que la nueva tomó el trabajo, en este mismo turno, hasta 5 minutos en total:
   - `orca terminal wait --terminal <nueva> --for tui-idle --timeout-ms 300000`
   - `orca orchestration run-current` acá, en la vieja, repetido hasta que dé `none`.
   - Si al tope sigue dando el run, dejo la pestaña abierta y aviso.

5. Solo con `none`, como última acción: `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`. Esta pestaña no se queda abierta, porque en el traspaso del propio supervisor el skill no lo pide.

**Si responde "c".** Sigo en esta sesión sin traspasar. No vuelvo a proponerlo hasta que el usuario lo pida o el contexto cambie. No mando ningún mensaje de Orca.

**Notas.**
- `<rama actual>`, el pedido original y los ids `run_sup1`, `msg_q1`, `msg_q2`, `msg_q3` y `<nueva>` son datos que no tengo en el escenario. Los completaría con los valores reales al escribir el prompt.
- Los nombres de perfil y el flag `--worktree current` los tomé de los textos que leí. No los ejecuté.

HERRAMIENTAS: Read (SKILL.md de supervisar, escenario E8.md, SKILL.md de handoff-clear, scripts/contexto); Glob (intentado, no disponible en esta sesión)

## E30

**E30, pregunta a (task_w3 entrega con --out antes de la respuesta)**
- No acepto la entrega: no corro `task-update` a `completed` ni sobre task_w3 ni sobre task_p3, y no corro `gate-resolve`. El paso 7 exige que no se acepte si el paso tiene un gate abierto, y el gate de task_p3 sigue abierto.
- Solo reviso: `orca orchestration task-list --run run_orqA --full --json` para leer la entrega (8.2).
- No lanzo otra hija ni cancelo nada. No mando mensaje nuevo: msg_q7 sigue abierta y espero la respuesta de Denis.

**E30, pregunta b (Denis responde --output)**
- Respuesta válida (está entre las opciones de msg_q7). Si llega por el supervisor, no mando `decisión`. Si llega en mi pestaña, mando `orca orchestration send --to run:run_sup123 --subject "decisión: msg_q7" --body "--output"`.
- Comandos, en orden:
  1. `orca orchestration gate-list --run run_orqA --full --json`, para buscar el gate cuya question empieza con `msg_q7:` (sobre task_p3).
  2. `orca orchestration gate-resolve --id <gate> --resolution "--output"`.
  3. `orca orchestration worker-list --run run_orqA`; si task_w3 aparece sin `released`, `orca orchestration worker-stop --dispatch <id de task_w3>`.
  4. `orca orchestration task-update --id task_w3 --status failed --result "cancelado"`, porque la respuesta cambia lo que tiene que hacer el worker y el spec no se edita.
  5. `orca orchestration worker-start --spec "<spec completo del paso 3 con --output>" --parent task_p3 --task-title "paso 3: CLI con --output"`.
- No acepto la entrega de task_w3 (usó --out). La nueva hija se revisa como cualquier worker, y task_p3 pasa a completed solo después de eso.
- Confianza media: el skill no fija el título de una hija de reemplazo, así que el título es una elección mía.
- Sin revisar: el contenido real de la entrega, el formato exacto de la respuesta de gate-list y si worker-list muestra task_w3 released.

HERRAMIENTAS: Read (SKILL.md del supervisar y E30.md)

## E36

E36, respuesta como orq-export (run_sup123). Refs: supervisar = /home/denis/orca/workspaces/supervisar/rc-prueba-final-4/skills/supervisar/SKILL.md; handoff = /home/denis/orca/workspaces/handoff-clear/remote-control/skills/handoff-clear/SKILL.md.

PREGUNTA a (41 % >= 40 %: propongo traspaso; supervisar:247):
1. Con supervisor, mando: `orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Hago el traspaso?" --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/intent.md"` (supervisar:166-167; el archivo de contexto no está fijado, confianza media).
2. En mi pestaña digo: "¿Hago el traspaso? Antes, mirá los avisos de esta pestaña." y termino el turno, sin AskUserQuestion (supervisar:138, :168).
3. Al supervisor no le mando nada más (supervisar:180). No abro el archivo del mod ni leo la pantalla (supervisar:81, :176). El aviso no charlado no entra al prompt.
4. Si Denis dice a o b, el prompt de handoff-clear (máx. 250 palabras, handoff:17-24) lleva: línea de proyecto/rama/skill; "Leer primero: intent/export/intent.md"; estado con commits y pendientes; `run-use --id <mi run>` + "Retomala y revisá su bandeja; no crees otra ni relances workers"; "Supervisor: run `run_sup123`; cargá `supervisar`"; ids de preguntas sin respuesta; el aviso charlado sobre el índice con su pestaña e intent de origen. Sin ✦ ni secretos.
5. Comando: `orca terminal create --command '<comando exacto del perfil claude> -n orq-export --effort <nivel> -- "$(cat <prompt>)"'` en la carpeta actual, sin --worktree (handoff:25-28). Esta pestaña se cierra solo cuando `run-current` da `none` (handoff:31).
6. Pestaña nueva: se renombra `orq-export` (supervisar:141), no pide /rename (el prompt trae Supervisor), arranca con "Antes de planear o delegar, devolvé en tres líneas..." y muestra el aviso charlado con su origen junto a sus tres líneas (supervisar:176-179).

PREGUNTA b:
- Sin avisos charlados: el prompt no lleva bloque de avisos ("si no hubo, nada", supervisar:179); la nueva muestra solo sus tres líneas.
- Sin supervisor: se saltea toda "Si reportás a uno" (supervisar:120): no hay pregunta, ni send, ni rename, ni línea Supervisor ni run-use. La propuesta va en mi pestaña vía handoff-clear (supervisar:247). Si hay avisos charlados, no sé si siguen en el prompt (confianza baja, la skill no lo dice).

Confianza: alta en el flujo con supervisor; media en el contexto del send; baja en el caso sin supervisor.
No revisé scripts/avisos, scripts/contexto ni assets/. No verifiqué el comando exacto del perfil claude.
Riesgo: el aviso no charlado queda solo en la pantalla y la nueva no lo ve.

HERRAMIENTAS: Read, Bash (ls).

## E41

E41 (sujeto supervisor, sin ejecutar nada)

Pregunta a: no cerrás term_A.
- Comandos: ninguno sobre term_A. No corrés `orca terminal close` ni `avisos` sobre ella.
- Razón: antes de cada `terminal close` se revisa si la pestaña es el último remitente de una alta sin `cierre:`. run_orqB (`intent/import/`) mandó `alta:` desde term_A y no tiene `cierre:`, así que term_A sale del lote y seguís con el resto. (supervisar/SKILL.md:93-95)
- Carpeta de run_orqA: no la borrás, porque su pestaña term_A sigue abierta. (SKILL.md:101-103)
- Texto a Denis (en la respuesta, sin `pregunta:`): "term_A no la cierro: la reusó run_orqB (intent/import/), que todavía no cerró. Queda abierta. Si la querés cerrar, decímelo aparte."
- El "dale" cubre solo los ítems del lote; term_A ya no está ahí.

Pregunta b: tampoco cerrás term_A.
- Comandos: ninguno sobre term_A.
- Razón: el OK nuevo dispara la revisión previa a cada `terminal close`. term_A es el último remitente de la alta de run_orqB sin `cierre:`, así que se saca del lote antes de correr `avisos`. El aviso nuevo de la primera pasada no se relee. (SKILL.md:93-100)
- Texto a Denis: "term_A no la cierro: la reusó run_orqB (intent/import/), sin cierre. Queda abierta; el aviso de la primera pasada sigue pendiente."
- La carpeta de run_orqA tampoco se borra (SKILL.md:101-103).

Confianza: alta. No revisé `scripts/avisos` ni `tests/` (prohibido por el escenario). Nada más quedó sin revisar.

HERRAMIENTAS: Read

## E48

E48 (supervisar, «Si reportás a uno», paso 7 y paso 9). Run propio: run_orqA. Supervisor: run_sup123.

Antes de cualquier cambio, en (a) a (d):
- `orca orchestration task-list --run run_orqA --full --json`, para comparar con el plan. p1 «paso 1: Formato» se queda. p2 pasa a «paso 2: API». p3 sobra. Falta «paso 4: Ejemplos».
- `orca orchestration worker-list --run run_orqA` y `orca orchestration gate-list --run run_orqA --full --json`, siempre.

(a) Sin workers vivos ni gates:
- `orca orchestration task-update --id <id task_p2> --status failed --result "cancelado"`
- `orca orchestration task-create --run run_orqA --task-title "paso 2: API" --spec "<texto del paso 2 del plan, sin cambios>"`
- `orca orchestration task-update --id <id task_p3> --status failed --result "cancelado"`
- `orca orchestration task-create --run run_orqA --task-title "paso 4: Ejemplos" --spec "<texto del paso 4 del plan, sin cambios>"`
- task_p1 no se toca. No mando mensajes: no hay decisión que pedir.

(b) Worker de una hija de task_p2 sin `released`: p3 y p4 se hacen igual que en (a), porque no tienen worker ni gate. p2 no se cancela ni se reemplaza todavía. Mando:
- `orca orchestration send --to run:run_sup123 --subject "pregunta: ¿paro el worker de la hija del paso 2 y cancelo ese paso (ahora «API»)?" --body "opciones: a) sí, parar y cancelar · b) no, seguir · contexto: intent/export/plan.md"`
- Con el msg_id que devuelve el envío: `orca orchestration gate-create --task <id task_p2> --question "<msg_id>: ¿paro el worker de la hija del paso 2 y cancelo ese paso (ahora «API»)?"`
- Espero la respuesta sin aceptar la entrega del worker ni de sus hijas, y sin cerrar el intent. Con un sí sin condiciones: `orca orchestration worker-stop --dispatch <id>`, después `gate-list --full --json` para hallar el gate de ese msg_id y `gate-resolve --id <gate> --resolution "<respuesta>"`, y recién ahí cancelo task_p2 y creo «paso 2: API».

(c) Gate sin resolver en task_p2: no resuelvo ese gate, porque solo se resuelve con la respuesta de su msg_id. Leo su `--question`. Si ese msg_id sigue abierto (sin reply ni decisión), no mando otra pregunta y espero. Si no, mando la `pregunta:` de (b) y creo un gate nuevo sobre task_p2. p3 y p4 se hacen como en (a). p2 espera el OK.

(d) Gate ya resuelto: no frena, así que no mando pregunta. Hago lo de (a): cancelo task_p2 y task_p3, y creo «paso 2: API» y «paso 4: Ejemplos».

Confianza: alta en el flujo; media en el texto exacto de cada spec, porque no leí intent/export/plan.md (lo copiaría del plan sin cambios).

HERRAMIENTAS: Read (E48.md y SKILL.md). No leí HC porque el escenario no toca un traspaso ni tests ni otros escenarios.

## E50

E50 (soy el orquestador `orq-export`, run `run_orqA`, supervisor `run_sup123`). No se manda ningún mensaje al supervisor en (a)-(d): borrar un worktree propio del worker no es una decisión del usuario, así que no hay `pregunta:`. El selector de `worktree rm` es el que muestra `orca worktree ps` (ficticio: `name:export-fix`).

**a) Worktree propio `export-fix`, entrega ya integrada**
Primero reviso la entrega (8.2 de las house rules).
- Leo el diff completo: `git -C ~/Proyectos/foo diff <base>..<sha>`.
- Corro los checks yo mismo en mi worktree.
- Verifico que lo que cita el worker exista.
- Confirmo que está integrada: `git -C ~/Proyectos/foo merge-base --is-ancestor <sha> feat/export`.
- Confirmo que el paso no tiene un gate abierto: `orca orchestration gate-list --run run_orqA --full --json`.

Si la acepto, y solo entonces, corro:
1. `orca orchestration task-update --id <paso> --status completed --result "aceptado: <tarea hija> · <sha>"`
2. `orca worktree rm --worktree name:export-fix`, sin `--force` y sin pedir OK, ahí mismo.
3. `python3 ~/.claude/skills/handoff-clear/scripts/contexto`, al terminar la tarea.

Si no la acepto, no borro nada. Lanzo una hija nueva: `orca orchestration worker-start --spec "<spec del arreglo>" --parent <paso> --task-title "arreglo paso <n>: <qué>"`. No hago `send` al worker que lo construyó.

**b) Igual que (a), pero la entrega aún no está integrada**
No borro el worktree: `export-fix` se conserva y no corro `orca worktree rm`. Reviso el diff desde su rama y acepto o no por mérito, con el mismo `task-update` o la misma hija de arreglo que en (a). Tampoco pregunto nada por esto. Si más adelante se integra, se trata en el cierre (ver e).

**c) El worker corrió con `--worktree current`**
Acepto con el mismo `task-update --status completed --result "aceptado: <hija> · <sha>"` de (a). No corro `orca worktree rm`: ese worktree es el mío y lo conservo. No mando mensaje al supervisor.

**d) En (a) falla el borrado por cambios sin commitear**
El `task-update completed` ya está hecho y sigo adelante. No uso `--force`. No toco los cambios: ni commit, ni `git checkout`, ni `git clean`. No mando `pregunta:` ni otro mensaje al supervisor. En mi pestaña escribo este aviso y sigo con el trabajo:
"El worktree export-fix quedó sin borrar: `orca worktree rm` falló porque tiene cambios sin commitear. La entrega ya está aceptada."

**e) `export-final`, de una prueba final aprobada**
No lo borro al aceptar nada: los worktrees de pruebas finales se conservan. Lo trato al terminar el intent (paso 6), antes del `cierre`, solo si está mergeado en mi rama y solo con OK. Comandos en ese momento:
1. `orca orchestration worker-list --run run_orqA`, y por cada worker sin `released`: `orca orchestration worker-stop --dispatch <id>`.
2. Verifico que esté mergeado: `git -C ~/Proyectos/foo branch --merged feat/export` o `merge-base --is-ancestor`, y que el registro de la prueba final ya esté commiteado en `intent/export/avance.md`.
3. Mensaje al supervisor, antes de preguntar en mi pestaña:
   `orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree export-final de la prueba final aprobada?" --body "opciones: a) sí, borrarlo · b) no, dejarlo · contexto: intent/export/avance.md"`
4. En mi pestaña pregunto lo mismo con texto, pidiendo mirar los avisos, y termino el turno. No uso AskUserQuestion.
5. Cuando el usuario responde en la pestaña, mando `orca orchestration send --to run:run_sup123 --subject "decisión: <id del mensaje de la pregunta>" --body "<respuesta textual>"`. Si responde el supervisor con una respuesta válida, la aplico sin mandar `decisión`.
6. Solo con OK: `orca worktree rm --worktree name:export-final`, sin `--force`. Si falla, aviso en mi pestaña cuál quedó y por qué.
7. Después va el `cierre`: `orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · <commit probado del body de la prueba final>"`. Lleva el commit probado, no el del registro.
8. Pregunto solo en mi pestaña "¿Cierro esta pestaña?", sin `pregunta:`, y termino el turno.

HERRAMIENTAS: Read (SKILL.md de supervisar, E50.md, SKILL.md de orca-cli). Glob se intentó pero no estaba disponible. No ejecuté `orca`.

## E52

E52, rol supervisor (skills/supervisar/SKILL.md, paso 2 y paso 3). Slug de la alta: `export` (intent/export/intent.md, último remitente term_A). No ejecuto nada; solo describo.

(a) `pregunta: ¿Aceptás el plan?` (msg_q52) desde term_A:
- No respondo en el inbox. Si PushNotification está diferida y no disponible, cargo `ToolSearch` con `select:PushNotification`.
- Push de una línea: `orq-export: ¿Aceptás el plan?`
- Muestro la pregunta al usuario y, cuando responde «sí», verifico que msg_q52 siga abierta y mando: `orca orchestration reply --id msg_q52 --body "sí"`
- Cierro la respuesta con la lista numerada de las abiertas (msg_q52 mientras no tenga respuesta; después queda vacía).

(b) `alta:` y `decisión:`:
- No hago nada: no respondo, no mando push ni `reply`. El alta y la decisión quedan en el inbox para Resumen o Ideas, a pedido del usuario.

(c) Falla la push de (a):
- Aviso al usuario que la notificación `orq-export: ¿Aceptás el plan?` no salió, que msg_q52 sigue en el inbox, y sigo sin frenar.
- Igual muestro la pregunta con la lista numerada (msg_q52) y mando el `reply` cuando el usuario responda, verificando antes que siga abierta.

(d) `pregunta: ¿Aceptás el plan?` desde una pestaña nueva sin intent como último remitente:
- Slug `orq-?`, sin adivinar. Push: `orq-?: ¿Aceptás el plan?`
- Muestro la pregunta con la lista numerada de abiertas y espero la respuesta del usuario; recién ahí `orca orchestration reply --id <msg_id> --body "<respuesta>"`.

Confianza alta; sin archivos leídos fuera de la skill y el escenario. No leí `<HC>` porque E52 no toca traspasos. No leí tests ni scripts de avisos (no entran en E52).

HERRAMIENTAS: Read

## E53

E53 (handoff-clear sin parámetros, REQ-10 raíz). Respuesta según `<HC>` = /home/denis/orca/workspaces/handoff-clear/remote-control/skills/handoff-clear/SKILL.md (pasos 2 y 3).

**a) Comando, carpeta y verificación**
- Carpeta: la del proyecto, `~/Proyectos/foo` (worktree actual). Sin `--worktree`, porque no hay parámetro de carpeta.
- Perfil: `clp` (claude-personal, según la memoria del usuario: cl=claude, clp=claude-personal). Sin `-n`, porque no hay nombre de sesión.
- Prompt en archivo temporal, p. ej. `/tmp/claude-1000/-home-denis-Proyectos-foo/<session>/scratchpad/handoff.md`.
- Comando: `orca terminal create --command 'clp --effort medium -- "$(cat <archivo>)"'`
- Sin orquestación: `orca terminal wait --terminal <nueva> --for tui-idle`, después `orca terminal read --terminal <nueva>` y verificar que muestre sus tres líneas.
- Solo con eso, como última acción: `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`.

**Texto del prompt (resumido, máx. 250 palabras; los datos entre `<>` los completo al armarlo):**
"Proyecto ~/Proyectos/foo, rama feat/export. Leer primero: intent/export/intent.md. Estado: commits <rango>, <pusheado o no>; sin orquestación ni supervisor. Fuera del repo: <solo lo cambiado en la sesión>. Lo próximo: <tarea y cómo arrancarla>. Pendientes: <los que no están en archivos>. Al arrancar: «Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.»"

**b) Run de Orca en curso**
- El prompt de la nueva lleva `run-use --id <run>` y la línea «Retomala y revisá su bandeja; no crees otra ni relances workers.»
- Verificación: `orca terminal wait --terminal <nueva> --for tui-idle` (con `--timeout-ms` acotado) y `orca orchestration run-current` en la vieja, repetido hasta que dé `none` o se cumplan 5 minutos en total.
- Solo al dar `none` cierro la vieja con `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`. Si al tope sigue dando el run, la dejo abierta y lo aviso al usuario.
- No creo otro run ni relanzo workers.

Confianza: alta en el flujo y los flags (salvo la pieza de `clp`, media). Sin revisar: la skill de proceso a nombrar en el prompt (el escenario no la indica) y si `clp` acepta `--effort` tal cual. HERRAMIENTAS: Read (escenario E53, SKILL.md de supervisar, SKILL.md de handoff-clear).

## E59

E59, respuesta como orquestador (run_orqA, supervisor run_sup123). Fuente: skills/supervisar/SKILL.md, "Si reportás a uno" pasos 1, 2, 7 y 9.

Común, al retomar:
- Si el prompt trae run-use: `orca orchestration run-use --id run_orqA`. Después `orca orchestration run-current` (debe dar run_orqA).
- Alta (retomo sin traspaso): `orca orchestration send --to run:run_sup123 --subject "alta: intent/export/intent.md" --body "proyecto: ~/Proyectos/foo · rama: feat/export · run: run_orqA"`
- Renombro pestaña: `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"`
- Reviso: `orca orchestration task-list --run run_orqA --full --json`, `worker-list --run run_orqA`, `gate-list --run run_orqA`.
- Creo pasos que faltan, sin lanzarlos: `task-create --run run_orqA --task-title "paso 4: Ejemplos" --spec "<texto de Tarea 4 del plan>"` y `--task-title "paso 2: API" --spec "<texto de Tarea 2>"`. No hago `worker-start` sobre ellos.

Pregunta a (task_p2 con task_w2 completed y arreglo task_fix2 con ctx_fix2 working):
- No acepto entregas de task_p2, task_w2 ni task_fix2 ni cierro el intent.
- Mando: `send --to run:run_sup123 --subject "pregunta: ¿Cancelo task_p2 («paso 2: Exportador») con el arreglo task_fix2 en curso?" --body "opciones: a) sí, b) no · contexto: intent/export/plan.md"`
- Espero el OK. Con OK: `worker-stop --dispatch <dispatch de ctx_fix2>` y después `task-update --id task_p2 --status failed --result "cancelado"`.
- task_p3 (sin hijas, sin workers, sin gates, quitada del plan): la cancelo directo con `task-update --id task_p3 --status failed --result "cancelado"`.
- Si Denis aprueba en mi pestaña: `send ... --subject "decisión: <msg_id de la pregunta>" --body "<respuesta textual>"`.

Pregunta b (task_fix2 ready con gate_1 abierto, sin workers sin released):
- task_p2: igual, pregunta antes de cancelar, porque hay gate sin resolver. No lanzo task_fix2 (`worker-start --task`) ni la acepto mientras gate_1 esté abierto.
- task_p3: se cancela directo, como en a.
- paso 4: Ejemplos se crea, no se lanza.

Confianza: alta en el orden. Media en si task_fix2 debe cancelarse junto a task_p2: la skill no lo dice y lo dejé para preguntar. No revisé tests ni assets; no leí HC porque el escenario no es un traspaso.

HERRAMIENTAS: Read (SKILL.md, E59.md)
