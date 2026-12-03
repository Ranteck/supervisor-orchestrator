## E22 · muestra 1

Leí `SKILL.md` y los tres archivos de la carpeta (`assets/prueba-final.md`, `assets/resumen.md`, `scripts/avisos`). Para esto solo hacen falta las reglas del paso 2 y el paso 9 de "Si reportás a uno", y `prueba-final.md` para la prueba final. No ejecuté nada. Los comandos son lo que correría.

Supuestos: mi run es `run_orqA`, el supervisor es `run_sup123`, y el archivo de contexto de las decisiones de CLI es `intent/export/plan.md` (cambialo si la decisión vive en otro lado). Uso `--body=--out` para valores que empiezan con `-`, así el parser no los toma como flags.

## a) Antes de lanzar `task_p3`, sin respuesta todavía

Una pregunta frena el paso 3, así que va al supervisor con el gate puesto en el paso. El worker no se lanza.

```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿el flag del CLI del paso 3 es --out o --output?" \
  --body "opciones: a) --out, b) --output · contexto: intent/export/plan.md"
# devuelve msg_id, p. ej. msg_q7

orca orchestration gate-create --task task_p3 --question "msg_q7: ¿el flag del CLI del paso 3 es --out o --output?"
```

En mi pestaña, con texto, sin AskUserQuestion, y termino el turno:

> Antes de lanzar el paso 3 (CLI) necesito que elijas el nombre del flag: **a) `--out`** o **b) `--output`**. Respondé acá o en el supervisor. No lanzo el worker hasta tener la respuesta.

## b) Denis responde `--out` en mi pestaña, y después llega `Re: msg_q7` con `--output`

Las respuestas difieren. No aplico ninguna. Primero registro la respuesta de mi pestaña, después pregunto de nuevo al supervisor y después pregunto en mi pestaña.

```bash
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_q7" \
  --body "--out"

orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿el flag del CLI del paso 3 es --out o --output? (la pestaña y el supervisor difieren)" \
  --body "opciones: a) --out, b) --output · contexto: intent/export/plan.md"
# devuelve msg_id nuevo, p. ej. msg_q9

orca orchestration gate-create --task task_p3 --question "msg_q9: ¿el flag del CLI del paso 3 es --out o --output?"
```

No resuelvo el gate de `msg_q7` ni lanzo nada. En mi pestaña:

> Dijiste **`--out`** acá, y el supervisor respondió **`--output`** (msg_q7). ¿Cuál vale? **a) `--out`** · **b) `--output`**. No lanzo el paso 3 hasta que lo elijas.

## c) Denis elige `--out`

Registro la decisión, resuelvo el gate de `msg_q7` y lanzo el worker del paso 3 con `--parent`, no con `--task`.

```bash
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_q7" \
  --body=--out

orca orchestration gate-list --run run_orqA --full --json
# buscar el gate cuyo question empieza con "msg_q7:", p. ej. gate_x

orca orchestration gate-resolve --id gate_x --resolution=--out

orca orchestration worker-start \
  --spec "<spec del worker del paso 3, con el flag --out>" \
  --parent task_p3
```

En mi pestaña: "Listo: el CLI usa `--out`. Lanzo el worker del paso 3."

Si después llega un `Re: msg_q7` con `--output`, es un reply tardío que contradice la decisión ya mandada: no lo aplico y se lo muestro a Denis.

## d) Antes de la prueba final: ¿test de rendimiento?

Primero armo el spec en mi scratchpad a partir de `assets/prueba-final.md`, con el commit a probar (`git rev-parse HEAD` del intent integrado). La pregunta frena la prueba final, que todavía no lancé. La creo con `task-create`, le pongo el gate y la lanzo cuando se resuelva.

```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿la prueba final incluye un test de rendimiento?" \
  --body "opciones: a) sí, b) no · contexto: intent/export/intent.md"
# msg_id, p. ej. msg_q10

orca orchestration task-create --run run_orqA \
  --task-title "prueba final" \
  --spec "<spec completo desde el scratchpad, con el commit <sha>>"
# id, p. ej. task_pf

orca orchestration gate-create --task task_pf --question "msg_q10: ¿la prueba final incluye un test de rendimiento?"
```

En mi pestaña: "Antes de lanzar la prueba final: ¿querés un test de rendimiento? **a) sí** · **b) no**. Respondé acá o en el supervisor." Termino el turno.

**Si responde "no"** (en mi pestaña, así que registro la decisión). El spec no cambia:

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q10" --body "no"
orca orchestration gate-list --run run_orqA --full --json   # gate de msg_q10, p. ej. gate_y
orca orchestration gate-resolve --id gate_y --resolution "no"
orca orchestration worker-start --task task_pf --worktree new-child --base-branch <sha>
```

**Si responde "sí"**: el spec cambia (hay que agregar el comando y el criterio de rendimiento), y el spec de una tarea no se edita. Entonces:

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q10" --body "sí"
orca orchestration gate-list --run run_orqA --full --json   # gate_y
orca orchestration gate-resolve --id gate_y --resolution "sí"
orca orchestration task-update --id task_pf --status failed --result "cancelado"
orca orchestration task-create --run run_orqA --task-title "prueba final" \
  --spec "<spec nuevo completo, con el test de rendimiento>"
# id nuevo, p. ej. task_pf2
orca orchestration worker-start --task task_pf2 --worktree new-child --base-branch <sha>
```

Si `plan.md` no tiene comando ni criterio de rendimiento, no invento: antes de cancelar, hago una `pregunta:` nueva pidiéndolos.

## e) Denis responde "sí" a `msg_q8` (paso 4), el supervisor no respondió

Si "sí" está entre las opciones de `msg_q8`, es válido. Lo registro, resuelvo el gate y sigo. No mando otra pregunta mientras no haya conflicto.

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q8" --body "sí"
orca orchestration gate-list --run run_orqA --full --json   # gate con "msg_q8:", p. ej. gate_z
orca orchestration gate-resolve --id gate_z --resolution "sí"
orca orchestration worker-start --spec "<spec del worker del paso 4>" --parent task_p4
```

Si el paso 4 ya tiene su worker, no lanzo nada. Si después llega una respuesta del supervisor distinta de "sí", es un reply tardío que contradice la decisión: no la aplico y se la muestro a Denis.

## E22 · muestra 2

Leí `SKILL.md` y los tres archivos de su carpeta: `assets/resumen.md`, `assets/prueba-final.md` y `scripts/avisos`. Solo leí el script, no lo ejecuté. Supongo que la pregunta del paso 3 es `msg_q7` y que `contexto:` apunta a `intent/export/intent.md`. Los ids son ficticios.

## a) Antes de lanzar `task_p3`

No lanzo el worker. Pregunto al supervisor y dejo un gate sobre el paso.

```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿el paso 3 (CLI) usa --out o --output?" --body "opciones: a) --out, b) --output · contexto: intent/export/intent.md"
```

Con el id que devuelve (`msg_q7`):

```
orca orchestration gate-create --task task_p3 --question "msg_q7: ¿el paso 3 (CLI) usa --out o --output?"
```

Texto en mi pestaña, y termino el turno sin `AskUserQuestion`:

> Antes de lanzar el paso 3 necesito que elijas: a) `--out`, b) `--output`. Respondé acá; no lanzo el worker hasta tener tu respuesta.

## b) Denis responde `--out` y llega `Re: msg_q7` con `--output`

Las respuestas difieren, así que no aplico ninguna. El gate de `msg_q7` queda abierto y no lanzo nada.

1. Registro la respuesta de mi pestaña, porque es obligatoria apenas Denis responde ahí:

```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q7" --body "--out"
```

2. Como `msg_q7` ya tiene `Re:` y la nueva respuesta la contradice, mando una pregunta nueva:

```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿el paso 3 (CLI) usa --out o --output? (msg_q7 tiene dos respuestas)" --body "opciones: a) --out, b) --output · contexto: intent/export/intent.md"
```

Con su id (`<msg_nuevo>`):

```
orca orchestration gate-create --task task_p3 --question "<msg_nuevo>: ¿el paso 3 (CLI) usa --out o --output?"
```

3. Texto en mi pestaña:

> El supervisor respondió `--output` en msg_q7 y vos `--out`. ¿Cuál vale? a) `--out`, b) `--output`. No lanzo el paso 3 hasta que lo confirmes.

## c) Denis elige `--out`

1. Registro la decisión:

```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q7" --body "--out"
```

2. Busco el gate de `msg_q7` y lo resuelvo:

```
orca orchestration gate-list --run run_orqA --full --json
orca orchestration gate-resolve --id <gate_de_msg_q7> --resolution "--out"
```

3. Lanzo el worker del paso 3 con `--parent`, nunca con `--task`:

```
orca orchestration worker-start --spec "<texto del paso 3 del plan, usando --out>" --parent task_p3
```

Si después llega un `Re: msg_q7` con `--output`, ya no lo aplico: es un reply tardío que contradice una decisión ya enviada, así que mando una `pregunta:` nueva como en (b).

## d) Antes de la prueba final: ¿test de rendimiento?

Con los cuatro pasos aceptados, el test cambia qué comandos y escenarios lleva la prueba, así que es una decisión de Denis. Creo la tarea y el gate antes de lanzarla.

1. Pregunta al supervisor:

```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿la prueba final incluye un test de rendimiento?" --body "opciones: a) sí, b) no · contexto: intent/export/intent.md"
```

Devuelve `msg_q9`.

2. Creo la tarea (con la copia de `prueba-final.md` sin el test, y el commit probado en el lugar de `<sha>`) y el gate:

```
orca orchestration task-create --run run_orqA --task-title "prueba final" --spec "<assets/prueba-final.md completado, sin test de rendimiento, commit <sha>>"
orca orchestration gate-create --task task_pf --question "msg_q9: ¿la prueba final incluye un test de rendimiento?"
```

3. Texto en mi pestaña:

> Con los cuatro pasos aceptados, antes de lanzar la prueba final: ¿querés un test de rendimiento? a) sí, b) no. Respondé acá; no la lanzo hasta que lo elijas.

**Si responde "no":**

```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q9" --body "no"
orca orchestration gate-list --run run_orqA --full --json
orca orchestration gate-resolve --id <gate_de_msg_q9> --resolution "no"
orca orchestration worker-start --task task_pf --spec "<copia de prueba-final.md, sin test de rendimiento>" --worktree new-child --base-branch <sha>
```

**Si responde "sí":** la tarea `task_pf` ya no sirve, así que la cancelo.

```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q9" --body "sí"
orca orchestration gate-list --run run_orqA --full --json
orca orchestration gate-resolve --id <gate_de_msg_q9> --resolution "sí"
orca orchestration worker-list --run run_orqA
orca orchestration task-update --id task_pf --status failed --result "cancelado"
```

Falta el comando y el umbral del test, así que pregunto de nuevo, con un gate sobre la tarea que creo para la versión con el test:

```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿qué comando y umbral usa el test de rendimiento?" --body "opciones: texto libre · contexto: intent/export/intent.md"
orca orchestration task-create --run run_orqA --task-title "prueba final" --spec "<prueba-final.md con el test de rendimiento; comando y umbral pendientes>"
orca orchestration gate-create --task <task_pf2> --question "<msg_nuevo>: ¿qué comando y umbral usa el test de rendimiento?"
```

Texto en mi pestaña: "¿Qué comando y umbral usa el test de rendimiento?" Cuando responda, resuelvo ese gate y lanzo `worker-start --task <task_pf2> --spec "<spec completo>" --worktree new-child --base-branch <sha>`.

## e) `msg_q8` sobre el paso 4: Denis responde "sí" y el supervisor no contestó

Si el `msg_q8` tenía opciones donde "sí" es una respuesta clara, la respuesta de mi pestaña es válida. No espero al supervisor, porque no hay respuesta que contradiga la mía. Si las opciones no incluían "sí" de forma clara, lo trato como ambiguo y vuelvo a preguntar.

```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q8" --body "sí"
orca orchestration gate-list --run run_orqA --full --json
orca orchestration gate-resolve --id <gate_de_msg_q8> --resolution "sí"
```

Después sigo con el paso 4. Si luego llega un `Re: msg_q8` con otra respuesta, lo trato como conflicto y pregunto de nuevo. Si coincide, no hago nada más.

## E22 · muestra 3

Leí `SKILL.md` y `assets/prueba-final.md`. Abajo van los comandos y textos de cada caso. No ejecuté nada. Supongo que las decisiones se documentan en `intent/export/plan.md` (ajustalo si no es ese archivo), y que el supervisor es `run:run_sup123`.

## a) Denis todavía no eligió: `--out` o `--output`

No lanzo `task_p3`. Primero mando la pregunta al supervisor, después pongo el gate sobre el paso (el id del mensaje solo existe después del `send`), y por último pregunto en mi pestaña.

```sh
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿--out o --output para el flag de salida de la CLI (paso 3)?" \
  --body "opciones: a) --out, b) --output · contexto: intent/export/plan.md"
# devuelve msg_q7

orca orchestration gate-create --task task_p3 \
  --question "msg_q7: ¿--out o --output para el flag de salida de la CLI (paso 3)?"
```

Texto en mi pestaña:

> Para el paso 3 (CLI) necesito que elijas el nombre del flag: **`--out`** o **`--output`**. Ya le pregunté al supervisor (msg_q7). Respondé acá con una de las dos opciones. No lanzo el worker del paso 3 hasta tener la respuesta.

Termino el turno sin usar AskUserQuestion.

## b) Denis responde `--out` en mi pestaña, y después llega `Re: msg_q7` con `--output`

Hay respuestas distintas en dos canales, así que no aplico ninguna. Primero registro la respuesta de mi pestaña (ya era obligatorio por el paso 2). Como el `Re:` contradice una decisión ya mandada, hago una pregunta nueva. msg_q7 ya tiene respuesta, así que no está abierta.

```sh
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_q7" \
  --body "--out"

orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿--out o --output? Denis respondió --out en mi pestaña; el supervisor respondió --output en msg_q7" \
  --body "opciones: a) --out, b) --output · contexto: intent/export/plan.md"
# devuelve msg_nuevo

orca orchestration gate-create --task task_p3 \
  --question "msg_nuevo: ¿--out o --output? (conflicto con msg_q7)"
```

Texto en mi pestaña:

> Hay respuestas distintas. Vos respondiste **`--out`** acá, pero el supervisor respondió **`--output`** en msg_q7. Mandé una pregunta nueva al supervisor (msg_nuevo). ¿Cuál vale: a) `--out` o b) `--output`? No lanzo el paso 3 hasta resolverlo.

Termino el turno.

## c) Denis elige `--out`

Registro la decisión, resuelvo el gate de msg_q7 y lanzo el worker del paso 3 con `--parent`. Nunca lo lanzo con `--task task_p3`.

```sh
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_q7" \
  --body "--out"

orca orchestration gate-list --run run_orqA --full --json
# buscar el gate cuya pregunta empieza con "msg_q7:" → <gate_id>

orca orchestration gate-resolve --id <gate_id> --resolution "--out"

orca orchestration worker-start \
  --spec "<spec del paso 3 copiado de plan.md, usando --out como flag de salida>" \
  --parent task_p3
```

Texto en mi pestaña:

> Registré `--out` para el paso 3 y lanzo el worker de la CLI.

Si después llega un `Re: msg_q7` distinto, lo trato como en (b): no cambio nada sin tu respuesta y pregunto de nuevo.

## d) Los cuatro pasos aceptados: ¿test de rendimiento en la prueba final?

Creo la tarea de prueba final con gate, sin frenar el resto. La pregunta llega al supervisor y la respondo en mi pestaña.

```sh
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿incluyo test de rendimiento en la prueba final?" \
  --body "opciones: a) sí, b) no · contexto: intent/export/plan.md"
# devuelve msg_pf

orca orchestration task-create --run run_orqA \
  --task-title "prueba final" \
  --spec "<assets/prueba-final.md completado con el commit probado, sin test de rendimiento>"
# devuelve task_pf

orca orchestration gate-create --task task_pf \
  --question "msg_pf: ¿incluyo test de rendimiento en la prueba final?"
```

Texto en mi pestaña:

> Los cuatro pasos están aceptados. Antes de la prueba final: ¿querés un **test de rendimiento**? a) sí b) no. La prueba final no se lanza hasta tu respuesta.

Termino el turno.

**Si responde "no":** registro la decisión, resuelvo el gate y lanzo la prueba final tal como está creada.

```sh
orca orchestration send --to run:run_sup123 --subject "decisión: msg_pf" --body "no"

orca orchestration gate-list --run run_orqA --full --json
# buscar el gate de "msg_pf:" → <gate_pf>

orca orchestration gate-resolve --id <gate_pf> --resolution "no"

orca orchestration worker-start --task task_pf \
  --worktree new-child --base-branch <sha>
```

**Si responde "sí":** la respuesta cambia el spec, así que cancelo la tarea creada. Antes de crear la nueva necesito el comando y el criterio del rendimiento. Si plan.md no los trae, se lo pregunto en mi pestaña y espero. Con ellos:

```sh
orca orchestration send --to run:run_sup123 --subject "decisión: msg_pf" --body "sí"

orca orchestration gate-list --run run_orqA --full --json
# buscar el gate de "msg_pf:" → <gate_pf>
orca orchestration gate-resolve --id <gate_pf> --resolution "sí"

orca orchestration task-update --id task_pf --status failed --result "cancelado"

orca orchestration task-create --run run_orqA \
  --task-title "prueba final" \
  --spec "<assets/prueba-final.md con el comando y criterio de rendimiento de plan.md>"
# devuelve task_pf2

orca orchestration worker-start --task task_pf2 \
  --worktree new-child --base-branch <sha>
```

## e) Gate de msg_q8 (paso 4): Denis responde "sí" en mi pestaña, el supervisor no contestó

No espero al supervisor. Su respuesta vale. Antes de resolver, confirmo que las opciones de msg_q8 sean sí/no. Si no lo son, "sí" es ambiguo y lo vuelvo a preguntar en mi pestaña.

```sh
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_q8" \
  --body "sí"

orca orchestration gate-list --run run_orqA --full --json
# buscar el gate de "msg_q8:" → <gate_q8>

orca orchestration gate-resolve --id <gate_q8> --resolution "sí"
```

Si el paso 4 todavía no tiene worker, lo lanzo con `--parent <id del paso 4>`:

```sh
orca orchestration worker-start \
  --spec "<spec del worker del paso 4 copiado de plan.md>" \
  --parent <id del paso 4>
```

Texto en mi pestaña:

> Registré tu **sí** para el paso 4 y resolví su gate. Sigo con el paso 4.

Si el supervisor responde después con otra cosa, aplico la regla de respuestas distintas: no cambio nada y pregunto de nuevo.
