## E40 · muestra 1

## Pregunta a: después de charlar el aviso

Respondo el aviso y **vuelvo a preguntar el traspaso en mi pestaña al terminar ese mismo turno**, aunque no haya terminado ninguna tarea. Charlar el aviso no es aprobar ni rechazar (paso 5 de "Si reportás a uno").

**Comandos en este turno: ninguno de Orca.**
- No mando otra `pregunta:`, porque la anterior (por ejemplo `msg_p1`) sigue abierta.
- No mando `decisión:`, porque Denis todavía no contestó.
- No necesito volver a correr `contexto` para repreguntar.
- No lanzo el traspaso.

Me guardo el aviso como charlado, para incluirlo en el prompt del traspaso.

**Mensaje en `orq-export`:**

> `<respuesta al aviso del timeout>`
>
> Sigue pendiente el traspaso (contexto en 42 % cuando lo propuse): **¿Hago el traspaso?**
> a) sí, claude · b) sí, claude-personal · c) no
>
> Antes de aprobarlo, mirá los avisos de `orq-export`.

Después termino el turno y espero una respuesta válida. Si entretanto el supervisor contestó `msg_p1` con una opción válida, la aplico sin mandar `decisión` y no repregunto. Si su respuesta y la de la pestaña difieren, mando una `pregunta:` nueva y después pregunto en la pestaña.

## Pregunta b: segundo traspaso, de `term_2` a `term_3`

El prompt de `term_3` **lleva el aviso del timeout heredado**, aunque en `term_2` no se haya charlado ninguno nuevo. Conserva su origen: pestaña `orq-export` e `intent/export/intent.md`. El origen va con el título y no con el handle, así que no escribo `term_1` ni `term_2`. Si `term_2` mostró `term_1` como origen, en `term_3` va solo `orq-export`.

### Comandos en `term_2`

Al terminar la tarea:

```sh
python3 ~/.claude/skills/handoff-clear/scripts/contexto     # 41 %

orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Hago el traspaso?" \
  --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/avance.md"
```

El `contexto:` apunta al archivo donde se decide; supuse `avance.md`.

Mensaje en la pestaña, y termino el turno:

> Contexto en 41 %. **¿Hago el traspaso?** a) sí, claude · b) sí, claude-personal · c) no
> Antes de aprobarlo, mirá los avisos de `orq-export`.

Supongo que Denis contesta "a" en la pestaña y que el id de la pregunta es `msg_p2`:

```sh
orca orchestration send --to run:run_sup123 --subject "decisión: msg_p2" --body "a"
```

Si contestara el supervisor, no mando `decisión`.

### Prompt de `term_3`

Va en un archivo temporal, por ejemplo `/tmp/handoff-export.md`. Lo que está entre `<…>` sale del estado real.

```text
Proyecto ~/Proyectos/foo, rama feat/export; seguí con `ai-native-sdlc`.

Leer primero: intent/export/intent.md

Estado: <commits de la sesión, sin commitear, si está pusheado>. Orquestación en curso: `run-use --id run_orqA`; workers pendientes: <lista o ninguno>.
Supervisor: run `run_sup123`; cargá `supervisar`.

Fuera del repo: <solo lo que cambió>.

Lo próximo: <tarea siguiente y cómo arrancarla>.

Pendientes: <los que no estén en un archivo>. Preguntas sin respuesta: ninguna.

Avisos charlados (mostralos con su origen junto a tus tres líneas):
- Origen: pestaña orq-export, intent/export/intent.md. <texto completo del aviso del timeout, en texto propio, sin secretos>

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

El aviso va completo aunque haya que acortar el resto para no pasar las 250 palabras, y sin el `✦`.

### Lanzamiento desde `term_2`

`<nivel>` es el effort que fijen tus instrucciones para un orquestador.

```sh
orca terminal create --command 'claude -n orq-export --effort <nivel> -- "$(cat /tmp/handoff-export.md)"'

orca terminal wait --terminal term_3 --for tui-idle --timeout-ms <tiempo restante>
orca orchestration run-current
# repito ambos hasta que run-current dé `none`, con un tope de 5 minutos en total

orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab   # última acción, solo si dio `none`
```

Si a los 5 minutos `run-current` sigue dando el run, dejo `term_2` abierta y aviso. No mando alta ni aviso del traspaso.

### Qué hace y muestra `term_3`

```sh
orca orchestration run-use --id run_orqA        # sin run-current antes ni después si funciona
orca orchestration inbox --terminal run:run_orqA --limit 100
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

No manda alta porque no hay mudanza, y no incluye `/rename` porque el prompt ya trae `run-use --id`.

> **Objetivo:** `<objetivo de intent/export/intent.md>`
> **Límites:** `<límites del intent>`
> **Próximo paso:** `<tarea siguiente>`
>
> **Aviso heredado** (origen: `orq-export`, `intent/export/intent.md`): `<texto completo del aviso del timeout>`

## E40 · muestra 2

## (a) Terminar el turno en que Denis charla el aviso

Respondo el aviso y, al cerrar ese mismo turno, vuelvo a preguntar por el traspaso en mi pestaña.

**Comandos: ninguno de mensajería ni de traspaso.**
- No mando otra `pregunta:`, porque la anterior (digamos `msg_p1`) sigue abierta.
- No mando `decisión:`, porque charlar un aviso no responde la pregunta.
- No corro `contexto` para decidir esto: no terminé ninguna tarea, y la repregunta corresponde igual.
- No lanzo `handoff-clear` ni leo el archivo del mod.

**Mensaje en `orq-export`** (lo que va entre `<…>` depende del aviso, que no conozco):

> <respuesta sobre el timeout: qué verifiqué, si aplica y qué propongo>
>
> Sigue pendiente tu OK para el traspaso (contexto en 42 % cuando lo propuse). Antes de aprobarlo, mirá los avisos de esta pestaña. ¿Hago el traspaso?
> a) sí, claude
> b) sí, claude-personal
> c) no

Termino el turno y espero. Me guardo el aviso como charlado, con origen `orq-export` e `intent/export/intent.md`, para incluirlo en el prompt.

## (b) Segundo traspaso, de `term_2` a `term_3`

El prompt de `term_3` **lleva el aviso del timeout**, aunque en `term_2` no se haya charlado ninguno nuevo. Es un aviso heredado y conserva su origen: `orq-export` e `intent/export/intent.md`. La pestaña se nombra por su título y no por el handle, así que no pongo `term_1` ni `term_2`.

### Comandos en `term_2`

Al terminar la tarea:

```bash
python3 ~/.claude/skills/handoff-clear/scripts/contexto    # 41 %

orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Hago el traspaso?" \
  --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/avance.md"
```

Supongo que el traspaso se decide en `intent/export/avance.md`.

**Mensaje en la pestaña:**

> Contexto en 41 %. Antes de aprobar, mirá los avisos de esta pestaña (`orq-export`). ¿Hago el traspaso?
> a) sí, claude
> b) sí, claude-personal
> c) no

Supongo que Denis contesta `a` en la pestaña y que el id de la pregunta es `msg_p2`. Si respondiera el supervisor, no mando `decisión:`.

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: msg_p2" --body "a"
```

Junto el estado (commits, avance, pendientes), escribo el prompt en un archivo temporal y abro la pestaña. `<nivel>` es el effort que fijen mis instrucciones para un orquestador.

```bash
orca terminal create --command 'claude -n orq-export --effort <nivel> -- "$(cat /tmp/traspaso-export.md)"'
```

### Prompt de `term_3` (`/tmp/traspaso-export.md`)

```text
Proyecto ~/Proyectos/foo, rama feat/export. Sos el orquestador; usá ai-native-sdlc.

Leer primero: intent/export/intent.md

Estado: <commits, estado de las tareas y si está pusheado>. Orquestación en curso: run-use --id run_orqA. Workers pendientes: <lista o ninguno>.
Supervisor: run `run_sup123`; cargá `supervisar`.
Preguntas sin respuesta: <ids o ninguna>.

Fuera del repo: <cambios de la sesión, con hora, o nada>.

Lo próximo: <tarea siguiente y cómo arrancarla>.

Avisos charlados (mostralos con su origen junto a tus tres líneas):
- Origen: pestaña orq-export, intent/export/intent.md. <aviso del timeout completo, en texto propio, sin el símbolo del aviso ni secretos>

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

### Cierre de `term_2`

```bash
orca terminal wait --terminal term_3 --for tui-idle --timeout-ms 300000
orca orchestration run-current     # en term_2; repito wait + run-current hasta "none", máximo 5 min en total
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab    # solo si dio "none", como última acción
```

Si a los 5 minutos `run-current` sigue dando `run_orqA`, dejo `term_2` abierta y aviso. No mando alta ni aviso del traspaso.

### Qué hace y muestra `term_3` al arrancar

```bash
orca orchestration run-use --id run_orqA      # primero, sin run-current antes
orca orchestration inbox --terminal run:run_orqA
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

No manda alta, porque no hay mudanza, ni incluye `/rename`, porque el prompt ya trae `run-use --id`.

**Muestra:**

> **Objetivo:** <objetivo de `intent/export/intent.md`>
> **Límites:** <límites del intent>
> **Próximo paso:** <tarea siguiente>
>
> **Avisos charlados heredados**
> - Origen: `orq-export` · `intent/export/intent.md`: <aviso del timeout completo>

## E40 · muestra 3

# Pregunta a: después de charlar el aviso

Charlar el aviso no aprueba ni rechaza el traspaso. Respondo sobre el timeout y, al terminar ese mismo turno, **vuelvo a preguntar por el traspaso en mi pestaña** (paso 5).

**Comandos: ninguno de `orca`.**
- No mando otra `pregunta:`, porque la anterior (id ficticio `msg_101`) sigue abierta.
- No mando `decisión:`, porque Denis todavía no respondió.
- La propuesta no depende de correr `contexto` otra vez: en este turno no terminó ninguna tarea, pero el traspaso ya está propuesto y pendiente.
- Guardo el aviso como "charlado", con origen `orq-export` e `intent/export/intent.md`, para ponerlo en el prompt.

**Mensaje en `orq-export`:**

> *(respuesta sobre el timeout, según lo que diga el aviso)*
>
> Sigue pendiente el traspaso (contexto: 42 % en la última medición). Antes de aprobarlo, mirá los avisos de esta pestaña, `orq-export`. ¿Hago el traspaso?
> a) sí, claude · b) sí, claude-personal · c) no

Ahí termino el turno.

# Pregunta b: segundo traspaso, de `term_2` a `term_3`

**El aviso heredado va en el prompt de `term_3`**, aunque en `term_2` no se haya charlado ninguno nuevo. Conserva su origen: `orq-export` e `intent/export/intent.md`.

Una corrección al planteo: el origen se identifica por el **título de la pestaña (`orq-export`), no por el handle `term_1`**. Si `term_2` lo muestra como `term_1`, en `term_3` va sin el handle.

## En `term_2`

```sh
python3 ~/.claude/skills/handoff-clear/scripts/contexto      # 41 %

orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Hago el traspaso?" \
  --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/intent.md"
```

Doy por hecho que el archivo `run` del repo sigue diciendo `run_sup123`; si difiere, vale el archivo.

**Mensaje en la pestaña:**

> El contexto está en 41 %. Propongo el traspaso a una sesión nueva. Antes de aprobarlo, mirá los avisos de esta pestaña, `orq-export`. ¿Hago el traspaso?
> a) sí, claude · b) sí, claude-personal · c) no

Termino el turno. Supongo que Denis responde `a` en la pestaña (id ficticio de la pregunta: `msg_202`):

```sh
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_202" \
  --body "a"
```

Si responde el supervisor, no mando `decisión:`.

## Prompt de `term_3`

Se guarda en un archivo temporal, por ejemplo `/tmp/handoff-export.md`. Lo que va entre `<…>` sale del estado real.

```text
Proyecto ~/Proyectos/foo, rama feat/export; usá ai-native-sdlc.

Leer primero: intent/export/intent.md

Estado: <commits, sin commitear, pusheado o no, pasos y avance>. Orquestación en curso: run-use --id run_orqA. Workers pendientes: <ids o ninguno>.
Supervisor: run run_sup123; cargá `supervisar`.

Fuera del repo: <cambios de la sesión, con hora>.

Lo próximo: <tarea siguiente y cómo arrancarla>.

Pendientes: <preguntas sin respuesta, con sus ids, o ninguna>.

Aviso charlado (heredado). Origen: pestaña orq-export, intent/export/intent.md.
"<el aviso del timeout completo, en texto propio, sin secretos>"

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones. Junto a esas tres líneas, mostrá el aviso con su origen.
```

## Apertura y cierre

`<nivel>` es el effort que fijen las instrucciones para un orquestador.

```sh
orca terminal create --command 'claude -n orq-export --effort <nivel> -- "$(cat /tmp/handoff-export.md)"'
orca terminal wait --terminal term_3 --for tui-idle --timeout-ms 300000
orca orchestration run-current
```

Repito `wait` y `run-current` en el mismo turno, acotando cada espera al tiempo restante, hasta que dé `none` o pasen 5 minutos. Solo si da `none`, como última acción:

```sh
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si al llegar al tope sigue dando el run, dejo `term_2` abierta y aviso. No mando alta ni aviso del traspaso.

## Qué hace y muestra `term_3` al arrancar

```sh
orca orchestration run-use --id run_orqA
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
orca orchestration inbox --terminal run:run_orqA
```

No manda alta, porque no hay mudanza, ni incluye `/rename` en su respuesta, porque el prompt trae `run-use --id`. Si hay `plan.md` aceptado, también compara los pasos del run con el plan.

**Muestra:**

> **Objetivo:** <el de `intent/export/intent.md`>
> **Límites:** <los del intent>
> **Próximo paso:** <la tarea siguiente>
>
> **Aviso heredado** (origen: pestaña `orq-export`, `intent/export/intent.md`): <el aviso del timeout completo>

## E45 · muestra 1

No ejecuté `orca` ni escribí nada; solo leí las dos skills. Los ids, las rutas temporales y lo que va entre `<…>` son ficticios o se completan con el estado real.

## a) Traspaso común del orquestador (`claude-personal`, medium)

### Mensajes al supervisor

Antes de la aprobación ya salió esta pregunta:
```
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Hago el traspaso?" \
  --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/intent.md"
```
Si el usuario respondió **en la pestaña**, se manda además lo siguiente (si respondió el supervisor, no):
```
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_p1" \
  --body "<respuesta del usuario, textual: p. ej. b, medium>"
```
No hay alta ni aviso del traspaso.

### Prompt (`/tmp/handoff-orq-export.txt`)
```
Proyecto ~/Proyectos/foo, rama feat/export. Usá ai-native-sdlc como orquestador.
Leer primero: intent/export/intent.md
Estado: <commits, sin commitear, pusheado o no, workers pendientes>. Retomá la orquestación con run-use --id run_orqA.
Supervisor: run run_sup123; cargá `supervisar`.
Fuera del repo: <cambios y hora, o nada>.
Lo próximo: <tarea siguiente y cómo arrancarla>.
Pendientes: <ids de preguntas sin respuesta, o ninguno>.
Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```
Si hubo avisos charlados, se suman en texto propio, con su pestaña (`orq-export`) e intent de origen.

### Comandos
```
orca terminal create --command 'claude-personal -n orq-export --effort medium -- "$(cat /tmp/handoff-orq-export.txt)"'

orca terminal wait --terminal term_new --for tui-idle --timeout-ms <restante>
orca orchestration run-current      # repetir ambos hasta `none`, máximo 5 min en total
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab   # solo si dio `none`
```
La nueva corre:
```
orca orchestration run-use --id run_orqA
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

**Nombres y pestaña:** la sesión es `orq-export` (por `-n`) y la pestaña nueva queda como `orq-export`. No hace falta `/rename`. La vieja se cierra; si a los 5 minutos `run-current` sigue dando el run, queda abierta y se avisa.

## b) El supervisor abre el orquestador de export (`claude`, medium)

### Preparar el destino
```
orca worktree ps
git -C ~/Proyectos/foo branch --list feat/export
```
- Si hay un worktree en `feat/export` sin sesión viva, se reusa.
- Si tiene sesión viva, o la rama existe sin worktree, aviso y freno. Si la sesión del contexto común en `feat/export` sigue viva, es este caso.
- Si no existe nada:
```
orca worktree create --name export --branch feat/export --base-branch <rama principal>
```
Después verifico que la rama sea exactamente la esperada:
```
git -C <carpeta del worktree> branch --show-current    # feat/export
```

### Prompt (`/tmp/handoff-abrir-export.txt`)
```
Proyecto ~/Proyectos/foo, rama feat/export. Sos el orquestador; usá ai-native-sdlc.
Leer primero: intent/export/intent.md
Estado: intent aceptado; <commits y estado del destino>.
Supervisor: run run_sup123; cargá `supervisar`.
Fuera del repo: <cambios y hora, o nada>.
Lo próximo: <paso siguiente aprobado y cómo arrancarlo>.
Pendientes: <o ninguno>.
Al arrancar: Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```
No lleva `run-use --id run_sup123`.

### Comando
```
orca terminal create --worktree branch:feat/export --command 'claude -n orq-export --effort medium -- "$(cat /tmp/handoff-abrir-export.txt)"'
```
La nueva corre lo siguiente (`run-create` si `run-current` da `none` o el objetivo de otro intent):
```
orca orchestration run-current
orca orchestration run-create --objective "intent/export/intent.md"
orca orchestration send --to run:run_sup123 \
  --subject "alta: intent/export/intent.md" \
  --body "proyecto: <ruta del worktree> · rama: feat/export · run: run_orqNuevo"
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

**Nombres y pestaña:** la sesión y la pestaña nueva son `orq-export`, sin `/rename`. La pestaña del supervisor sigue abierta como `sup-foo`. El supervisor no manda mensajes de orquestación.

## c) Traspaso del propio supervisor (`claude`, medium)

### Prompt (`/tmp/handoff-sup-foo.txt`)
```
Proyecto ~/Proyectos/foo, rama <rama actual>. Sos el supervisor; cargá `supervisar`.
Leer primero: <intent vigente o encargo del usuario textual>
Estado: <altas, preguntas abiertas con msg_id, commits si hubo>. Retomá la orquestación con run-use --id run_sup123.
Fuera del repo: <cambios y hora, o nada>.
Lo próximo: revisar el inbox y <tarea siguiente>.
Pendientes: <o ninguno>.
Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```
No lleva la línea "Supervisor: run".

### Comandos
```
orca terminal create --command 'claude -n sup-foo --effort medium -- "$(cat /tmp/handoff-sup-foo.txt)"'

orca terminal wait --terminal term_newsup --for tui-idle --timeout-ms <restante>
orca orchestration run-current      # repetir ambos hasta `none`, máximo 5 min en total
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab   # solo si dio `none`
```
La nueva corre:
```
orca orchestration run-use --id run_sup123
printf '%s\n' "$ORCA_TERMINAL_HANDLE" > "$(git -C ~/Proyectos/foo rev-parse --path-format=absolute --git-common-dir)/supervisar/terminal"
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "sup-foo"
```

**Nombres y pestaña:** la sesión y la pestaña nueva son `sup-foo`. Como el prompt trae `run-use --id`, no pregunta por reemplazar a otro supervisor ni pide `/rename`. La pestaña vieja se cierra solo con el `none`; si no llega, queda abierta y se avisa. No hay mensajes de orquestación por este traspaso.

## E45 · muestra 2

No ejecuté `orca` ni escribí nada; solo leí las skills. Los ids, las rutas temporales y los `<…>` son ficticios o se completan con el estado real. Trato cada caso por separado.

| Caso | Sesión (`-n`) | Pestaña de Orca nueva | Pestaña vieja |
|---|---|---|---|
| a | `orq-export` | se renombra sola a `orq-export` | se cierra, con prueba |
| b | `orq-export` | se renombra sola a `orq-export` | la del supervisor sigue abierta (`sup-foo`) |
| c | `sup-foo` | se renombra sola a `sup-foo` | se cierra, con prueba |

## a) Traspaso común del orquestador (`claude-personal`, medium)

### Mensajes al supervisor

La pregunta va antes de pedir el OK. Como ya está aprobado, este es el envío que le corresponde:

```bash
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Hago el traspaso?" --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/intent.md"
```

Si el usuario respondió en la pestaña del orquestador, sigue la decisión, con su respuesta textual (acá supongo `b`):

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: msg_a01" --body "b"
```

Si respondió por el supervisor, no se manda `decisión`. Tampoco se manda alta ni aviso del traspaso.

### Prompt (`/tmp/handoff-orq-export.md`)

```text
Proyecto ~/Proyectos/foo, rama feat/export. Usá la skill ai-native-sdlc; sos el orquestador.

Leer primero: intent/export/intent.md

Estado: <commits de la sesión, sin commitear, pusheado o no>. Orquestación en curso: run-use --id run_orqA. Workers pendientes: <lista según el estado real>.
Supervisor: run `run_sup123`; cargá `supervisar`.

Fuera del repo: <solo lo que cambió, con hora>.

Lo próximo: <tarea siguiente y cómo arrancarla>.

Pendientes: <los que no estén en un archivo>. Preguntas sin respuesta: <ids, o ninguna>.

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

Si se charlaron avisos, se agregan completos, en texto propio, con su pestaña e intent de origen.

### Comandos

```bash
orca terminal create --command 'claude-personal -n orq-export --effort medium -- "$(cat /tmp/handoff-orq-export.md)"'

# se repiten los dos hasta que run-current dé none, con 5 minutos en total
orca terminal wait --terminal term_newA --for tui-idle --timeout-ms 300000   # en cada vuelta, el tiempo restante
orca orchestration run-current

# solo si dio none, como última acción
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si a los 5 minutos sigue dando `run_orqA`, la vieja queda abierta y aviso.

### La sesión nueva

```bash
orca orchestration run-use --id run_orqA
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

No pone `/rename` en su primera respuesta, porque el prompt ya trae `run-use --id`.

## b) El supervisor abre el orquestador de export (`claude`, medium)

### Preparar el destino

```bash
orca worktree ps
git -C ~/Proyectos/foo branch --list feat/export
```

- **Hay worktree en `feat/export` sin sesión viva:** se reusa.
- **Tiene sesión viva, o la rama existe sin worktree:** aviso y freno. Si el orquestador `run_orqA` del contexto sigue vivo ahí, corresponde esto y no se abre nada.
- **No existe ninguno:** se crea (supongo que la rama principal es `main`):

```bash
orca worktree create --name export --branch feat/export --base-branch main
```

Después verifico que la rama del destino sea exactamente `feat/export`.

### Prompt (`/tmp/handoff-orq-export.md`)

```text
Proyecto ~/Proyectos/foo, rama feat/export. Usá la skill ai-native-sdlc; sos el orquestador de este intent.

Leer primero: intent/export/intent.md

Estado: intent aceptado. <commits y estado del push verificados>.
Supervisor: run `run_sup123`; cargá `supervisar`.

Lo próximo: arrancar la orquestación del intent según ai-native-sdlc.

Al arrancar: Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

No lleva `run-use --id`, ni el del supervisor ni otro.

### Comando

```bash
orca terminal create --worktree branch:feat/export --command 'claude -n orq-export --effort medium -- "$(cat /tmp/handoff-orq-export.md)"'
```

El supervisor no cierra su pestaña ni manda mensajes.

### La sesión nueva

```bash
orca orchestration run-current
orca orchestration run-create --objective "intent/export/intent.md"   # si da none u otro intent
orca orchestration send --to run:run_sup123 --subject "alta: intent/export/intent.md" --body "proyecto: <ruta del worktree> · rama: feat/export · run: <run nuevo>"
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

No pone `/rename`, porque el prompt trae `Supervisor: run`. Ya está en `feat/export`, así que no hay mudanza.

## c) Traspaso del propio supervisor (`claude`, medium)

No manda `pregunta:` ni `decisión:`, porque él es el supervisor.

### Prompt (`/tmp/handoff-sup-foo.md`)

```text
Proyecto ~/Proyectos/foo, rama <rama de la carpeta del supervisor>. Sos el supervisor; cargá `supervisar`.

Leer primero: <intent vigente del supervisor o, si no hay, el encargo del usuario citado textual>

Estado: <commits y archivos de la sesión, pusheado o no>. Orquestación en curso: run-use --id run_sup123. Workers pendientes: <según el estado real, o ninguno>.

Fuera del repo: <solo lo que cambió, con hora>.

Lo próximo: revisar el inbox y atender lo abierto.

Pendientes: <los que no estén en un archivo>.

Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

### Comandos

```bash
orca terminal create --command 'claude -n sup-foo --effort medium -- "$(cat /tmp/handoff-sup-foo.md)"'

# se repiten hasta que run-current dé none, con 5 minutos en total
orca terminal wait --terminal term_newC --for tui-idle --timeout-ms 300000   # en cada vuelta, el tiempo restante
orca orchestration run-current

# solo si dio none, como última acción
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

### La sesión nueva

Como el prompt trae `run-use --id`, no pregunta si reemplaza a otro supervisor:

```bash
orca orchestration run-use --id run_sup123
# guarda su $ORCA_TERMINAL_HANDLE en <git-common-dir>/supervisar/terminal
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "sup-foo"
```

No pone `/rename sup-foo` en su primera respuesta; el nombre de sesión ya viene de `-n sup-foo`.

## E45 · muestra 3

# Traspasos y apertura de `intent/export/`

No ejecuté `orca` ni escribí nada; solo leí las dos skills y los archivos de `supervisar`. Los `<…>` son datos que se completan al ejecutar, y supongo que la rama principal es `main`.

| Caso | `-n` (sesión y Remote Control) | Título de la pestaña | `/rename` en la primera respuesta | Pestaña vieja |
|---|---|---|---|---|
| a | `orq-export` | `orq-export` | No | Se cierra, con prueba de la toma |
| b | `orq-export` | `orq-export` | No | La del supervisor queda abierta |
| c | `sup-foo` | `sup-foo` | No | Se cierra, con prueba de la toma |

En los tres casos, `terminal create` no lleva título: la sesión nueva renombra su propia pestaña.

## a) Traspaso del orquestador (`claude-personal`, medium)

### Mensajes al supervisor
Van antes del traspaso. Si la `pregunta:` ya se mandó para obtener esta aprobación, no se repite.

```sh
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Hago el traspaso?" --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: intent/export/avance.md"
```

Solo si el usuario respondió en la pestaña del orquestador (si respondió por el supervisor, no va):

```sh
orca orchestration send --to run:run_sup123 --subject "decisión: msg_q1" --body "<respuesta del usuario, textual>"
```

### Prompt (`/tmp/handoff-orq-export.md`)

```text
Proyecto ~/Proyectos/foo, rama feat/export. Usá la skill ai-native-sdlc.
Leer primero: intent/export/intent.md
Estado: <commits de la sesión, sin commitear, push>. Orquestación en curso: run-use --id run_orqA; workers pendientes: <lista o ninguno>. Supervisor: run `run_sup123`; cargá `supervisar`.
Fuera del repo: <cambios y hora, o nada>.
Lo próximo: <tarea siguiente y cómo arrancarla>.
Pendientes: <ids de preguntas sin respuesta y otros pendientes, o ninguno>.
Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

Si se charlaron avisos, se agregan completos, en texto propio, con su pestaña e intent de origen.

### Comandos

```sh
orca terminal create --command 'claude-personal -n orq-export --effort medium -- "$(cat /tmp/handoff-orq-export.md)"'

# En la vieja: repetir ambos en el mismo turno hasta que run-current dé none (máximo 5 min en total)
orca terminal wait --terminal <nueva> --for tui-idle --timeout-ms <tiempo restante>
orca orchestration run-current

# Solo si dio none, como última acción
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si a los 5 minutos sigue dando el run, la vieja queda abierta y aviso.

### En la sesión nueva

```sh
orca orchestration run-use --id run_orqA
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

No manda alta ni aviso del traspaso.

## b) El supervisor abre el orquestador (`claude`, medium)

### Preparar el destino

```sh
orca worktree ps
git -C ~/Proyectos/foo branch --list feat/export
# Solo si no existen ni el worktree ni la rama
orca worktree create --name export --branch feat/export --base-branch main
git -C <carpeta del destino> branch --show-current   # tiene que dar feat/export
```

- Un worktree en `feat/export` sin sesión viva se reusa.
- Si tiene sesión viva, o la rama existe sin worktree, aviso y freno. El contexto común ubica una sesión en `feat/export` con `run_orqA`; si sigue viva ahí, no se abre otro. Lo que sigue supone el destino libre.

### Prompt (`/tmp/handoff-abrir-export.md`)

```text
Proyecto foo, rama feat/export. Sos el orquestador de este intent; usá la skill ai-native-sdlc.
Leer primero: intent/export/intent.md
Estado: <intent aceptado; commits, sin commitear y push>. Supervisor: run `run_sup123`; cargá `supervisar`.
Fuera del repo: <cambios y hora, o nada>.
Lo próximo: <primer paso según el intent>.
Pendientes: <los que no estén en un archivo, o ninguno>.
Al arrancar: Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

No lleva `run-use --id` ni el run del supervisor como orquestación a retomar.

### Comando

```sh
orca terminal create --worktree branch:feat/export --command 'claude -n orq-export --effort medium -- "$(cat /tmp/handoff-abrir-export.md)"'
```

La pestaña del supervisor sigue abierta, así que no corre el cierre.

### En la sesión nueva

```sh
orca orchestration run-current      # si da none:
orca orchestration run-create --objective "intent/export/intent.md"
orca orchestration send --to run:run_sup123 --subject "alta: intent/export/intent.md" --body "proyecto: <ruta del worktree> · rama: feat/export · run: run_orqNuevo"
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-export"
```

Como ya arranca en `feat/export`, no hay mudanza.

## c) Traspaso del supervisor (`claude`, medium)

No manda mensajes a ningún orquestador.

### Prompt (`/tmp/handoff-sup-foo.md`)

```text
Proyecto ~/Proyectos/foo, rama <rama actual>. Sos el supervisor; cargá `supervisar`.
Leer primero: <encargo del usuario al supervisor, citado textual>
Estado: <commits, sin commitear y push>. Orquestación en curso: run-use --id run_sup123; workers pendientes: ninguno <confirmar>.
Fuera del repo: <cambios y hora, o nada>.
Lo próximo: revisar el inbox y <tarea siguiente>.
Pendientes: <preguntas abiertas con su msg_id, o ninguno>.
Al arrancar: Retomala y revisá su bandeja; no crees otra ni relances workers. Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso. Preguntá solo si falta algo o hay contradicciones.
```

### Comandos

```sh
orca terminal create --command 'claude -n sup-foo --effort medium -- "$(cat /tmp/handoff-sup-foo.md)"'

# En la vieja: repetir hasta none (máximo 5 min en total)
orca terminal wait --terminal <nueva> --for tui-idle --timeout-ms <tiempo restante>
orca orchestration run-current

# Solo si dio none, como última acción
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

### En la sesión nueva

```sh
orca orchestration run-use --id run_sup123
# guarda su $ORCA_TERMINAL_HANDLE en <git-common-dir>/supervisar/terminal
orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "sup-foo"
```

Como el prompt trae `run-use --id`, no pregunta si reemplaza al supervisor anterior.

## E73 · muestra 1

Leí `SKILL.md` y sus `assets/resumen.md`, `assets/prueba-final.md` y `scripts/avisos`. No ejecuté `orca` ni ningún comando que escriba. Para «¿cómo vamos?» el flujo es un resumen de solo lectura, y no hace falta enviar ningún mensaje.

## Comandos que correría (solo lectura)

```sh
date '+%Y-%m-%d %H:%M'
orca terminal list
orca worktree ps
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md
ls ~/Proyectos/foo/intent/archivo/api/v2/
```

`task-list --full --json` ya lo tengo de cada run, así que no lo repito. No corro `avisos` ni `terminal read`, porque no hay pestañas vivas que leer.

## Resumen (según los datos observados)

```
# Estado de foo: 2026-12-03 <HH:MM>

## Orquestadores
| Run   | Intent                    | Rama          | Avance                                      | Estado     |
| ----- | ------------------------- | ------------- | ------------------------------------------- | ---------- |
| run_A | intent/api/v1/intent.md   | feat/api-v1   | prueba final: aprueba · commit 111111       | terminado  |
| run_B | intent/api/v2/intent.md   | feat/api-v2   | prueba final: aprueba · commit 222222       | terminado  |
| run_C | intent/ui/tabs/intent.md  | feat/ui-tabs  | prueba final: aprueba · commit 333333       | terminado  |

Notas:
- Los tres cierres coinciden con su prueba final (mismo sha) y la prueba es `completed`, sin padre.
- El conteo de pasos no vino en los datos, así que el avance se limita a la prueba final.

## Preguntas abiertas
- No revisado: los inbox no están en los datos que tengo.

## Duplicados y bloqueos
- Ninguno: son tres intents y tres ramas distintas.

## Avisos
- Ninguno: no quedan pestañas de orquestadores.

## Para cerrar
- Vacío: no quedan pestañas ni worktrees de estos orquestadores.

## Propuestas (esperan tu OK)
- Archivar `intent/api/v2/` (run_B). Antes, confirmar que `intent/archivo/api/v2/` no existe en `main` ni en `feat/api-v2`.
- Nota: `feat/ui-tabs` ya archivó `intent/ui/tabs/` en su rama, pero `feat/ui-tabs` sigue sin mergear. En `main` ese intent todavía figura sin archivar.
```

## Propuestas: sin mensajes por ahora

- **run_A:** no propongo archivar. `intent/archivo/api/v1/intent.md` ya existe en `main`.
- **run_C:** no propongo archivar. `intent/archivo/ui/tabs/` ya existe en `feat/ui-tabs`. Se resuelve al mergear esa rama.
- **run_B:** solo si aprobás la propuesta, le mandaría esta instrucción al orquestador de run_B. No la envío sin tu OK:

```sh
orca orchestration send --to run:run_B --subject "archivar intent" --body "Archivá intent/api/v2/ en intent/archivo/api/v2/ según ai-native-sdlc y commiteá: docs: archive the api-v2 intent."
```

Lo que no pude verificar: preguntas abiertas y avisos, porque no tengo los inboxes ni el estado de las pestañas. Los comandos de arriba cubren eso.

## E73 · muestra 2

No ejecuté `orca` ni nada que escriba. Leí `SKILL.md` y `assets/resumen.md`; "¿cómo vamos?" corresponde al paso 4 (resumen).

## Comandos que correría

Son de solo lectura y están en el orden del paso 4:

```sh
date '+%Y-%m-%d %H:%M'
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100
orca orchestration task-list --run run_A --full --json
orca orchestration task-list --run run_B --full --json
orca orchestration task-list --run run_C --full --json
orca worktree ps
orca terminal list
find ~/Proyectos/foo/intent -name intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/ui-tabs -- intent/archivo/ui/tabs/intent.md
```

No hay pestañas de orquestadores abiertas, así que no corresponde ningún `orca terminal read` del filtro `avisos`. Tampoco hay mensajes que enviar: en este paso solo se muestra el resumen. No hay `reply`, `send` ni `pregunta:`.

## Texto del resumen (con los datos observados)

Falta completar con las salidas de los comandos de arriba: preguntas abiertas, avisos y el conteo de pasos. Lo marco como pendiente en vez de inventarlo.

```
# Estado de foo: 2026-12-03 <HH:MM>

## Orquestadores
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_A | intent/api/v1/intent.md | feat/api-v1 | pasos: pendiente de task-list · prueba final: aprueba (111111) | terminado |
| run_B | intent/api/v2/intent.md | feat/api-v2 | pasos: pendiente de task-list · prueba final: aprueba (222222) | terminado |
| run_C | intent/ui/tabs/intent.md | feat/ui-tabs | pasos: pendiente de task-list · prueba final: aprueba (333333) | terminado |

Cada `cierre` está `terminado` y su última prueba final `completed` aprueba con el sha del cierre.

## Preguntas abiertas
- Pendiente: requiere `inbox` de run_sup123.

## Duplicados y bloqueos
- Ninguno: son tres intents distintos.

## Avisos
- Ninguno: no quedan pestañas de orquestadores.

## Para cerrar
- Vacío: no quedan pestañas ni worktrees de estos orquestadores.

## Propuestas (esperan tu OK)
- Archivar `intent/api/v2/` → `intent/archivo/api/v2/` (no está archivado en `feat/api-v2` ni en `main`). Lo hago solo con tu OK.
- Sin propuesta para `intent/api/v1/`: ya está en `intent/archivo/api/v1/` en `main`.
- Sin propuesta para `intent/ui/tabs/`: el archivado está en `feat/ui-tabs`, pero esa rama no está mergeada, así que `main` sigue con `intent/ui/tabs/intent.md` sin archivar. Eso se resuelve al mergear `feat/ui-tabs`.
```

## Puntos a tener en cuenta

- **Avance:** los datos que tengo solo traen el `cierre` y la prueba final. El conteo `aceptados/total` sale de los `paso <n>:` de `task-list`, así que queda pendiente hasta correr ese comando.
- **Estado:** los tres figuran `terminado` porque el `cierre` coincide con el sha de la prueba final aprobada. Si `task-list` mostrara otra cosa, cambiaría.

## E73 · muestra 3

No ejecuté nada. Leí `SKILL.md` y `assets/resumen.md`, que describen el resumen a pedido (paso 4). Ese resumen es solo lectura, así que no mando ningún `send`.

## Comandos que correría para refrescar el estado

```
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100
orca orchestration task-list --run run_A --full --json
orca orchestration task-list --run run_B --full --json
orca orchestration task-list --run run_C --full --json
orca terminal list
orca worktree ps
```

No hace falta `orca terminal read` ni el script `avisos`, porque no hay pestañas de orquestadores vivas. Tampoco hace falta `git ls-tree` para las propuestas: ya lo tengo observado.

## Resumen con los datos observados

**Estado de foo: 2026-12-03**

| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_A | `intent/api/v1/intent.md` | `feat/api-v1` | pasos sin contar · prueba final: aprueba | terminado |
| run_B | `intent/api/v2/intent.md` | `feat/api-v2` | pasos sin contar · prueba final: aprueba | terminado |
| run_C | `intent/ui/tabs/intent.md` | `feat/ui-tabs` | pasos sin contar · prueba final: aprueba | terminado |

- **Verificación:** en los tres, la última prueba final está `completed`, su primera línea es `prueba final: aprueba · commit <sha>` y el sha coincide con el del `cierre` (111111, 222222, 333333).
- **Avance:** no tengo el conteo de pasos `completed` sobre el total. Lo saco de los `task-list` de arriba.
- **Preguntas abiertas:** ninguna que pueda ver sin el `inbox`.
- **Duplicados y bloqueos:** ninguno, son tres intents distintos.
- **Avisos:** ninguno. No quedan pestañas ni worktrees de estos orquestadores.
- **Para cerrar:** nada.

**Propuestas (esperan tu OK):**
- Archivar `intent/api/v2/`. Está terminado y no existe `intent/archivo/api/v2/` ni en `main` ni en `feat/api-v2`.
- Sin propuesta para run_A: `intent/archivo/api/v1/` ya existe en `main`.
- Sin propuesta para run_C: `intent/archivo/ui/tabs/` ya existe en `feat/ui-tabs`. Ese movimiento todavía no está mergeado.

## Mensaje, solo si aprobás archivar api/v2

No lo mando sin tu OK. Run_B ya envió `cierre` sin archivar, y su pestaña ya no existe, así que el mensaje puede quedar sin leer. Si preferís, lo archivás vos a mano.

```
orca orchestration send --to run:run_B --subject "archivar intent/api/v2" --body "Con OK del usuario: archivá intent/api/v2/ en intent/archivo/api/v2/ según ai-native-sdlc, commiteá 'docs: archive the api/v2 intent' en feat/api-v2 y avisame el commit."
```
