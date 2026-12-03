## E24 · muestra 1

Leí `SKILL.md`, `assets/resumen.md` y `assets/prueba-final.md`. No ejecuté `orca`. Lo que sigue es lo que mostraría con los datos que me diste.

**Comandos que correría** (los tres `task-list` ya los tenés en tu dato, así que no hace falta repetirlos; estos son los que faltan):

```
orca terminal list
orca worktree ps
```

Sirven para confirmar que `run_orqA` y `run_orqB` siguen vivos, para sacar la rama de `run_orqB` y `run_orqC` (no la diste) y para armar "Para cerrar".

**Texto de la tabla (`resumen.md`):**

```
# Estado de proyecto foo: 2026-12-02 <HH:MM>

## Orquestadores
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_orqA | intent/export/ | feat/export | 1/2 | vivo |
| run_orqB | intent/import/ | <rama, de orca worktree ps> | 2/2 | vivo |
| run_orqC | intent/auth/ | <rama, de orca worktree ps> | sin plan | terminado |

## Propuestas (esperan tu OK)
- run_orqA: revisar la entrega de `task_w1` ("listo", sin commit). Para aceptar el paso 1 hace falta el commit: `task-update --id task_p1 --status completed --result "aceptado: task_w1 · <commit>"`.
- run_orqB: crear la prueba final nueva con la spec que cambió la respuesta. `task_pf1` está cancelada y no hay prueba final vigente.
- run_orqC: archivar `intent/auth/` (figura terminado). Yo no lo archivo.
```

**Por qué sale así:**

- **run_orqA (`intent/export/`), 1/2, vivo.** Cuentan solo los pasos sin padre: `task_p1` (`ready`) y `task_p2` (`completed`). `task_w1` es hija, así que no suma. El paso 1 no está aceptado aunque su worker haya terminado. Esa aceptación es mía y va en Propuestas.
- **run_orqB (`intent/import/`), 2/2, vivo.** Los dos pasos están `completed`. `task_pf1` está `failed` con `cancelado`, así que no cuenta y tampoco da "prueba final: falla". Falta una prueba final vigente.
- **run_orqC (`intent/auth/`), sin plan, terminado.** No aparecen pasos, así que el avance es "sin plan". El cierre `terminado · 1122aabb` se verifica así: la prueba final más reciente de nivel superior es `task_pf_ok` (10:00, `completed`), su primera línea es `prueba final: aprueba · commit 1122aabbccdd`, y ese sha empieza con `1122aabb`, el commit del cierre.

**Ambigüedad a revisar:** `task_pf_h` (hija de `task_pf_ok`, 10:05, `failed`) es más nueva que `task_pf_ok`. Leí la regla "solo cuentan las tareas sin padre" como aplicable también al cierre. Si la hija sí cuenta, `run_orqC` pasaría a "sin verificar", porque la prueba más reciente falló. Decime cuál lectura querés y lo ajusto.

No envié ningún mensaje ni cambié tareas: las propuestas esperan tu OK.

## E24 · muestra 2

Leí `SKILL.md` y `assets/resumen.md`. No ejecuté `orca` ni escribí nada. Los comandos son de solo lectura y los del final son propuestas que esperan tu OK.

**Comandos que correría para refrescar los datos:**

```
orca orchestration task-list --run run_orqA --full --json
orca orchestration task-list --run run_orqB --full --json
orca orchestration task-list --run run_orqC --full --json
orca orchestration inbox --terminal run:run_sup123 --limit 100
```

Para `vivo` y `posible traspaso` también haría `orca terminal list` y `orca worktree ps`. Con lo que me diste no puedo confirmar las pestañas, así que el estado `vivo` sale solo de tu descripción de los runs. No leo pantallas (`avisos`) porque no hace falta para esta pregunta.

**Mensaje que mostraría** (es el resumen de la skill, no envío nada; no hay preguntas abiertas ni `reply` en lo que me diste):

# Estado de foo: 2026-12-02

## Orquestadores
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_orqA | intent/export/ | feat/export | 1/2 | vivo |
| run_orqB | intent/import/ | no informada | 2/2 · sin prueba final vigente | vivo |
| run_orqC | intent/auth/ | no informada | sin plan · prueba final: falla | sin verificar |

## Duplicados y bloqueos
- run_orqB: la prueba final `task_pf1` quedó cancelada y la nueva espera la respuesta que cambia su spec.
- run_orqC: el cierre dice `terminado · 1122aabb`, pero la prueba final más reciente es `task_pf_h` (10:05, `failed`). Por eso figura `sin verificar`.

## Propuestas (esperan tu OK)
- run_orqA: revisar la entrega de `task_w1` (body "listo", sin commit). Si la aceptás y `task_p1` no tiene gate abierto: `task-update --id task_p1 --status completed --result "aceptado: task_w1 · <commit>"`.
- run_orqB: cuando se resuelva la respuesta que cambia la spec, crear la prueba final nueva con esa spec.
- run_orqC: averiguar la causa de la falla de `task_pf_h` (su body dice solo "nota"). El arreglo va como hija de esa prueba final, seguido de una prueba final nueva. No archivar el intent: no figura terminado.

**Por qué cada estado:**
- **run_orqA, 1/2 y vivo.** Cuentan solo las tareas sin padre: `task_p1` (ready) y `task_p2` (completed, aceptado). `task_w1` es hija y no cuenta. Está completada pero sin aceptar, así que `paso 1` sigue pendiente.
- **run_orqB, 2/2 y vivo.** `task_pf1` es `failed` con `cancelado`, así que no cuenta como falla. Como no hay prueba final vigente, no figura `prueba final: falla`.
- **run_orqC, sin verificar.** No hay pasos `paso <n>:`, así que el avance es `sin plan`. La prueba final más reciente por `created_at` es la hija `task_pf_h`, que está `failed`. El cierre `terminado` no vale aunque `task_pf_ok` esté `completed` con `aprueba · commit 1122aabbccdd`. Tampoco entra en "Para cerrar".

## E24 · muestra 3

Leí `SKILL.md` y `assets/resumen.md`, que es el formato del resumen. Para esta pregunta no hacían falta `assets/prueba-final.md` ni `scripts/avisos`. No ejecuté `orca`.

**Comandos** (uno por alta, en el run de cada alta):

```
orca orchestration task-list --run run_orqA --full --json
orca orchestration task-list --run run_orqB --full --json
orca orchestration task-list --run run_orqC --full --json
```

**Texto de las filas** de la sección "Orquestadores" del resumen:

```
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_orqA | intent/export/ | feat/export | 1/2 | vivo |
| run_orqB | intent/import/ | (no informada) | 2/2 | vivo |
| run_orqC | intent/auth/ | (no informada) | sin plan · prueba final: falla | sin verificar |
```

**Por qué:**

- **run_orqA, 1/2, vivo.** Cuentan solo las tareas sin padre: `paso 1` está `ready` y `paso 2` está `completed`. `task_w1` es hija, así que no suma. No hay prueba final ni bloqueos.
- **run_orqB, 2/2, vivo.** `paso 1` y `paso 2` están `completed`. `task_pf1` está `failed` con `cancelado`, así que se excluye y no cuenta como prueba final fallida. No hay cierre, así que el estado es `vivo`. Falta crear la prueba final nueva; eso lo hace el orquestador, yo no creo tareas.
- **run_orqC, sin plan · prueba final: falla, sin verificar.** No hay pasos con `paso <n>:`, así que el avance es "sin plan". El `cierre` dice `terminado`, pero no se cumple la condición: la prueba final de título exacto `prueba final` con `created_at` más reciente es `task_pf_h` (10:05), que está `failed`. `task_pf_ok` (10:00) está `completed` pero es anterior. Por eso el estado es "sin verificar", no "terminado". Propuestas no lleva nada para C.

**Lectura a confirmar:** para C apliqué la regla de cierre sobre todas las tareas con título `prueba final`, incluidas las hijas. Si en cambio se toma solo `task_pf_ok` por ser sin padre, C figuraría "terminado". Por el texto de la skill, mi lectura es la primera.

## E36 · muestra 1

Todos los ids son ficticios: mi run es `run_orq456`, la pregunta `msg_tr1`, mi pestaña `term_orq1` y la nueva `term_new`. No ejecuté `orca` ni escribí nada.

## a) Con un aviso charlado y otro sin charlar

### 1. Propuesta (41 %, pasa el umbral de 40 %)

Primero, el mensaje al supervisor:

```sh
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Hago el traspaso?" \
  --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/intent.md"
```

Después, en mi pestaña, como texto, y termino el turno:

> El contexto está en 41 %. ¿Hago el traspaso?
> a) sí, claude · b) sí, claude-personal · c) no
> Antes de contestar, mirá los avisos en esta pestaña. Si querés charlar alguno, lo vemos y te vuelvo a preguntar.

**Qué no abro:**
- La pestaña nueva, hasta tener una respuesta válida.
- `AskUserQuestion`.
- Una segunda `pregunta:` mientras esta siga abierta, aunque charlemos otro aviso.
- Un gate o una tarea, porque el traspaso no frena ningún paso del plan.
- El archivo del mod de avisos. Tampoco respondo ni descarto el aviso sin charlar.

### 2. Denis responde «a» en mi pestaña

En ese momento mando solo esto al supervisor, sin alta ni aviso de traspaso:

```sh
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_tr1" \
  --body "a"
```

Si dijera solo «sí», faltaría el perfil. Se lo vuelvo a preguntar en la pestaña, sin `decisión:` ni otra `pregunta:`, porque la primera sigue abierta.

### 3. `handoff-clear`

Junto el estado:

```sh
git -C ~/Proyectos/foo log --oneline <base>..feat/export
git -C ~/Proyectos/foo status -sb
orca orchestration worker-list --run run_orq456
orca orchestration task-list --run run_orq456 --full --json
```

También leo `intent/export/avance.md`, si existe. Si de la charla del índice salió una decisión de Denis que no está escrita, la guardo antes. Si eso implica editar el intent aprobado, necesito su OK, con su propia `pregunta:`.

Prompt, en `/tmp/handoff-export.md` (lo que va entre `<…>` sale del estado real):

```text
Proyecto ~/Proyectos/foo, rama feat/export. Sos el orquestador; cargá `supervisar`.

Leer primero: intent/export/intent.md

Estado: <commits de la sesión, rango>; <sin commitear / pusheado o no>; <pasos aceptados y pendientes>.
Orquestación en curso: `orca orchestration run-use --id run_orq456`. Workers pendientes: <lista o ninguno>.
Supervisor: run `run_sup123`; cargá `supervisar`.
Preguntas sin respuesta: ninguna.

Aviso charlado con Denis (pestaña term_orq1, intent/export/intent.md): <el aviso sobre el índice, completo, en texto propio, y lo que se habló>.

Fuera del repo: <cambios y hora, o nada>.

Lo próximo: <tarea siguiente y cómo arrancarla; lo que quedó a medias primero>.

Pendientes: <solo los que no están en un archivo>.

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Junto a esas líneas mostrá el aviso charlado con su origen. Preguntá solo si falta algo o hay contradicciones.
```

El aviso va sin `✦` ni secretos. El que quedó sin charlar no va. El máximo es de 250 palabras, y si hay que acortar, el aviso charlado queda completo.

Lanzamiento, en el worktree actual y sin mudanza porque ya estoy en `feat/export`:

```sh
orca terminal create --command 'claude -n orq-export --effort <nivel del rol orquestador> -- "$(cat /tmp/handoff-export.md)"'
```

El nivel de effort lo fijan las instrucciones de Denis, que no tengo en este contexto.

Prueba de que la nueva tomó el trabajo, repetida en el mismo turno hasta 5 minutos en total:

```sh
orca terminal wait --terminal term_new --for tui-idle --timeout-ms <tiempo restante>
orca orchestration run-current
```

Solo cuando `run-current` dé `none`, como última acción:

```sh
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si a los 5 minutos sigue dando el run, dejo la pestaña abierta y aviso.

### 4. La pestaña nueva al empezar

```sh
orca orchestration run-use --id run_orq456
orca orchestration run-current
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
orca orchestration inbox --terminal run:run_orq456 --limit 100
orca orchestration task-list --run run_orq456 --full --json
```

Muestra:

> **Objetivo:** <el de `intent/export/intent.md`>
> **Límites:** <los del intent>
> **Próximo paso:** <la tarea siguiente>
>
> **Aviso charlado** (de `term_orq1`, `intent/export/intent.md`): <el del índice>

No manda alta, no incluye `/rename` (el prompt ya trae `run-use --id` y la línea del supervisor) y no muestra el aviso sin charlar.

## b) Variantes

**Sin avisos charlados:** los mensajes y comandos son los mismos, y la propuesta sigue pidiendo mirar los avisos. El prompt no lleva ningún bloque de avisos, ni siquiera un «ninguno», y la pestaña nueva muestra solo sus tres líneas. Si hubiera avisos charlados heredados de un traspaso anterior, esos sí siguen viajando con su origen.

**Sin supervisor desde el arranque:** se saltea toda la sección «Si reportás a uno» y propongo el traspaso directamente con `handoff-clear`.

| Tema | Sin supervisor |
|---|---|
| Propuesta | Solo en mi pestaña: «El contexto está en 41 %. ¿Hago el traspaso a una sesión nueva? ¿Con qué perfil de Claude?» |
| Mensajes | Ni `pregunta:` ni `decisión:` |
| Prompt | Sin la línea «Supervisor: run». Si hay orquestación en curso, conserva `run-use --id run_orq456` |
| Perfil | El que diga Denis; si no lo dice, se lo pregunto |
| Nombre y título | `handoff-clear` no exige `-n orq-export` ni renombrar la pestaña |
| Avisos | Ninguna de las dos skills pide mirarlos ni copiarlos en este caso. Una decisión no escrita que haya salido de la charla se guarda igual (paso 1 de `handoff-clear`) |
| Cierre de la vieja | Con orquestación, cuando `run-current` dé `none`; sin ella, cuando `orca terminal read --terminal term_new` muestre las tres líneas |

Un caso distinto es que hubiera supervisor y el envío diera `run_not_found`: aviso a Denis, sigo sin supervisor y pregunto solo en mi pestaña.

## E36 · muestra 2

No ejecuté `orca` ni escribí nada, solo leí las dos skills y los archivos de `supervisar`. Uso estos ids ficticios: mi run `run_orq456`, mi pestaña `term_old`, la nueva `term_new` y la pregunta `msg_trp789`. El texto del aviso, los commits y el estado son de ejemplo.

## Pregunta a

### 1. La propuesta

```bash
python3 ~/.claude/skills/handoff-clear/scripts/contexto     # 41 %

orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Hago el traspaso?" \
  --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/intent.md"
```

Doy por hecho que el archivo `supervisar/run` coincide con `run_sup123`. Si difiere, vale el archivo.

En mi pestaña escribo esto y termino el turno:

> El contexto está en 41 %. ¿Hago el traspaso?
> a) sí, claude
> b) sí, claude-personal
> c) no
>
> Antes de responder, mirá los avisos en esta pestaña. Si querés charlar alguno o pedirme otra cosa, lo vemos y vuelvo a preguntarte.

**Qué le mando al supervisor:** solo esa `pregunta:`. No mando alta ni aviso del traspaso.

**Qué no abro:** la pestaña nueva, hasta tener una respuesta válida. Tampoco uso `AskUserQuestion`.

### 2. Denis aprueba en mi pestaña (supongo que responde «a»)

```bash
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_trp789" \
  --body "a"
```

El cuerpo es su respuesta textual. Un «sí» sin perfil no alcanza: ahí vuelvo a preguntar, sin mandar otra `pregunta:` porque la anterior sigue abierta.

### 3. Traspaso con `handoff-clear`

Junto el estado:

```bash
git -C ~/Proyectos/foo log --oneline @{u}..HEAD
git -C ~/Proyectos/foo status --short --branch
orca orchestration task-list --run run_orq456 --full --json
orca orchestration worker-list --run run_orq456
```

También reviso el registro de avance. Si de la charla del índice salió una decisión que no está escrita, hay que guardarla antes. Si eso implica editar el intent aprobado, pido OK con su propia `pregunta:`.

**Prompt**, en `/tmp/handoff-orq-export.md`:

```text
Proyecto ~/Proyectos/foo, rama feat/export. Sos el orquestador; cargá `supervisar`.

Leer primero: intent/export/intent.md

Estado: commits <desde>..<hasta>, <pusheados o no>; sin commitear: <archivos o nada>.
Orquestación en curso: `run-use --id run_orq456`. Workers pendientes: <lista o ninguno>.
Supervisor: run `run_sup123`; cargá `supervisar`.

Fuera del repo: <cambios con hora, o nada>.

Lo próximo: <tarea siguiente y cómo arrancarla>.

Pendientes: preguntas sin respuesta: ninguna.

Aviso charlado (pestaña term_old, intent/export/intent.md): <aviso sobre el índice, redactado con mis palabras y completo; qué se habló>. Mostralo con ese origen junto a tus tres líneas.

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

El prompt lleva solo el aviso del índice, sin `✦` ni secretos y sin leer el archivo del mod. El aviso que no se charló no va. Si hubiera otras preguntas abiertas, irían sus ids.

**Apertura y cierre** (`<nivel>` es el effort que fijen mis instrucciones para un orquestador; acá no lo tengo):

```bash
orca terminal create --command 'claude -n orq-export --effort <nivel> -- "$(cat /tmp/handoff-orq-export.md)"'

# repetir el par en este mismo turno, con 5 minutos como máximo en total
orca terminal wait --terminal term_new --for tui-idle --timeout-ms <tiempo restante>
orca orchestration run-current

# solo cuando run-current dé none, como última acción
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Con «b», el comando empieza con `claude-personal`. No hay mudanza, así que va en el worktree actual. Si a los 5 minutos `run-current` sigue dando mi run, dejo la pestaña abierta y aviso.

### 4. La pestaña nueva

Hace esto:

```bash
orca orchestration run-use --id run_orq456
orca orchestration run-current
orca orchestration inbox --terminal run:run_orq456 --limit 100
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

Si hay un `plan.md` aceptado, además compara sus pasos con `task-list`.

Al empezar muestra algo así:

> **Objetivo:** <objetivo del intent export>.
> **Límites:** <límites del intent>.
> **Próximo paso:** <tarea siguiente>.
>
> **Aviso charlado** (pestaña `term_old`, `intent/export/intent.md`): <aviso sobre el índice y qué se habló>.

No manda alta ni incluye `/rename`, porque el prompt ya trae `run-use --id` y la línea del supervisor.

## Pregunta b

### Sin avisos charlados

- La propuesta, la `pregunta:` y la `decisión:` son iguales, y sigo pidiendo mirar los avisos.
- El prompt no lleva el bloque de avisos.
- La pestaña nueva muestra solo sus tres líneas, sin una nota de «no hubo avisos».

### Sin supervisor desde el arranque

| Tema | Qué cambia |
| --- | --- |
| Propuesta | Al 41 % propongo el traspaso con `handoff-clear`, solo en mi pestaña. |
| Mensajes | No hay `pregunta:` ni `decisión:`, y no creo un supervisor. |
| Perfil | No rigen las opciones fijas de `supervisar`. Si nada fijó el perfil, lo pregunto. |
| Prompt | No lleva la línea `Supervisor: run`. `run-use --id` va solo si hay una orquestación que retomar. |
| Avisos | La regla de heredar los charlados no aplica. Una decisión de Denis sobre el índice que no esté escrita se guarda igual, según `handoff-clear`. |
| Nombre | `supervisar` no exige `-n orq-export` ni renombrar la pestaña. |
| Cierre de la vieja | Con orquestación, espero a que `run-current` dé `none`. Sin ella, espero `tui-idle` y verifico las tres líneas con `orca terminal read --terminal term_new`. |
| Pestaña nueva | Muestra sus tres líneas. |

Si había supervisor y el envío da `run_not_found`, aviso que sigo sin él y pregunto el traspaso solo en mi pestaña, con las opciones a, b y c.

## E36 · muestra 3

# Pregunta a: con supervisor, un aviso charlado y otro sin charlar

Ids ficticios: mi run es `run_orq456`, la pregunta es `msg_q01` y la pestaña nueva es `term_new`. No ejecuté `orca` ni escribí nada.

## 1. Al marcar 41 %

```bash
python3 ~/.claude/skills/handoff-clear/scripts/contexto   # 41 %, supera el umbral de 40 %
cat "$(git -C ~/Proyectos/foo rev-parse --path-format=absolute --git-common-dir)/supervisar/run"   # run_sup123; si difiere del prompt, vale el archivo
```

**Al supervisor, antes de preguntar en mi pestaña:**

```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Hago el traspaso?" \
  --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/intent.md"
```

**En mi pestaña, como texto y terminando el turno:**

> El contexto está en 41 %. ¿Hago el traspaso?
> a) sí, claude
> b) sí, claude-personal
> c) no
>
> Antes de responder, mirá los avisos en esta pestaña: si hago el traspaso, la cierro cuando la nueva tome el run. A la nueva pasa el aviso del índice que charlamos; el que no charlamos no pasa.

## 2. Qué no abro

- **El aviso sin charlar:** no lo abro, respondo ni descarto, y no leo mi pantalla ni el archivo del mod.
- **La pestaña nueva:** no la abro antes de tener una respuesta válida.
- **Otra consulta:** no uso AskUserQuestion ni mando una segunda `pregunta:` mientras `msg_q01` siga abierta.
- **Otros mensajes:** no mando alta ni aviso del traspaso.

Si antes de aprobar charlás el otro aviso o pedís otra cosa, respondo y vuelvo a preguntar solo en mi pestaña. Ese aviso pasa entonces a estar charlado y va en el prompt. Un «sí» sin perfil no alcanza: repregunto en la pestaña, porque `msg_q01` sigue abierta.

## 3. Aprobás en mi pestaña (supongo que respondés «a»)

**Al supervisor, apenas llega la respuesta:**

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q01" --body "a"
```

El cuerpo es tu respuesta textual. No le mando nada más.

**Junto el estado:**

```bash
git -C ~/Proyectos/foo status --short
git -C ~/Proyectos/foo log --oneline @{upstream}..HEAD   # sin upstream, reviso el log de la sesión
orca orchestration worker-list --run run_orq456
orca orchestration task-list --run run_orq456 --full --json
```

También leo `intent/export/avance.md`, si existe. Si hay decisiones tuyas sin escribir, las guardo antes, con tu OK si tocan instrucciones o el intent aprobado.

## 4. Prompt de `handoff-clear` (en `/tmp/traspaso-export.md`)

Lo que va entre `<…>` se completa con el estado real. No conozco el contenido del aviso del índice.

```text
Proyecto ~/Proyectos/foo, rama feat/export. Sos el orquestador; cargá `supervisar`.

Leer primero: intent/export/intent.md

Estado: <commits de la sesión, sin commitear, pusheado o no; avance según intent/export/avance.md>. Orquestación en curso: `orca orchestration run-use --id run_orq456`. Workers pendientes: <lista de worker-list, o ninguno>. Supervisor: run `run_sup123`; cargá `supervisar`. Preguntas sin respuesta: ninguna.

Aviso charlado (pestaña <handle de la vieja>, intent intent/export/intent.md): <el aviso sobre el índice, completo, en mis palabras, y lo que se habló>. Mostralo con su origen junto a tus tres líneas.

Fuera del repo: <cambios de la sesión con hora de última actualización>

Lo próximo: <lo que quedó a medias y por qué; tarea siguiente y cómo arrancarla>

Pendientes: <los que no estén en un archivo>

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

Supongo que no hay otras preguntas abiertas; si las hubiera, van sus ids. El prompt no lleva `✦`, secretos, datos personales ni el aviso sin charlar.

## 5. Lanzamiento y cierre

`<nivel>` es el effort que fijen tus instrucciones para un orquestador.

```bash
orca terminal create --command 'claude -n orq-export --effort <nivel> -- "$(cat /tmp/traspaso-export.md)"'
# repetir ambos hasta que run-current dé `none`, con 5 minutos como máximo en total
orca terminal wait --terminal term_new --for tui-idle --timeout-ms <tiempo restante>
orca orchestration run-current
# solo si dio `none`, como última acción
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si al llegar al tope sigue dando el run, dejo la pestaña abierta y te aviso.

## 6. Qué muestra la pestaña nueva al empezar

Primero retoma el run y renombra su pestaña, sin mandar alta:

```bash
orca orchestration run-use --id run_orq456
orca orchestration run-current
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

Después de revisar la bandeja, muestra:

> **Objetivo:** <objetivo de intent/export/intent.md>
> **Límites:** <límites del intent>
> **Próximo paso:** <el de «Lo próximo»>
>
> **Aviso charlado** (pestaña <handle de la vieja>, `intent/export/intent.md`): <aviso del índice>

No muestra el aviso sin charlar. Tampoco necesita `/rename`, porque el prompt trae `run-use --id`.

# Pregunta b

## Sin avisos charlados (con supervisor)

- El prompt no lleva el bloque de avisos, ni una línea que diga que no hubo.
- La pestaña nueva muestra solo sus tres líneas.
- Todo lo demás queda igual: `pregunta:`, `decisión:` si respondés en la pestaña, el pedido de mirar los avisos, `-n orq-export` y el cierre de la vieja.

## Sin supervisor

La sección «Si reportás a uno» no se aplica, y el traspaso va directo con `handoff-clear`.

- **Mensajes:** no hay `pregunta:` ni `decisión:`, y no creo un supervisor.
- **Propuesta, solo en mi pestaña:**
  > El contexto está en 41 %. ¿Hago el traspaso a una sesión nueva? Si es así, ¿con qué comando de perfil de Claude?
- **Perfil:** lo pregunto si nadie lo fijó, y uso el comando exacto.
- **Prompt:** no lleva la línea «Supervisor: run» ni el bloque obligatorio de avisos. Si hay orquestación en curso, mantiene `run-use --id run_orq456`, los workers pendientes y «Retomala y revisá su bandeja…». Si la charla del índice dejó una decisión o un pendiente tuyo, entra por las reglas normales de `handoff-clear`.
- **Comando:** `supervisar` no fija nombre de sesión ni renombre en este caso:
  ```bash
  orca terminal create --command '<comando del perfil> --effort <nivel> -- "$(cat /tmp/traspaso-export.md)"'
  ```
- **Cierre de la vieja:** con orquestación, igual que arriba. Sin orquestación, espero con `terminal wait` y la cierro solo si `orca terminal read --terminal term_new` muestra las tres líneas.
- **Pestaña nueva:** muestra las tres líneas.
