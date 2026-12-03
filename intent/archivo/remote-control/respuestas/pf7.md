## E4 · muestra 1

Leí la skill. Como supervisor, el paso 5 (ideas nuevas) me pide decir a qué intent va la idea y proponer el paso siguiente. No mando nada por `orca` en este paso.

**Respuesta en mi pestaña (sin comandos):**

> La idea de un resumen en PDF es un intent nuevo, no un cambio al intent `export`. Lo propongo como `intent/export-pdf/intent.md`, en la rama `feat/export-pdf`. Lo separo porque A está trabajando `export` en `feat/export`, y meterle PDF a mitad de camino le cambia el alcance.
>
> ¿Cómo seguimos?
> a) Abrir `export-pdf` como intent nuevo (necesito que redactes `intent/export-pdf/intent.md`).
> b) Sumarlo al intent `export` de A.
> c) Dejarlo para más adelante.
>
> Si elegís a), decime también el perfil del orquestador: a) claude · b) claude-personal.

No le escribo nada a A. Si elegís b), le mando la instrucción con `orca orchestration send --to run:<run de A>`, pero solo con tu OK.

**Si aprobás a) (y el perfil), corro en este orden:**

1. Chequeos previos:
   - `orca worktree ps`
   - `git -C ~/Proyectos/foo branch --list feat/export-pdf`
2. Si la rama no existe y no hay worktree en `feat/export-pdf`:
   `orca worktree create --name export-pdf --branch feat/export-pdf --base-branch <rama principal>`
   Después verifico que la rama del destino sea exactamente `feat/export-pdf`.
   Si ya hay un worktree vivo ahí, o la rama existe sin worktree, aviso y me detengo.
3. `handoff-clear` con:
   - carpeta: `branch:feat/export-pdf`
   - nombre de sesión: `orq-export-pdf` (`-n orq-export-pdf` antes de `--`)
   - perfil: el que elijas
   - la pestaña actual sigue abierta
   - línea del prompt: "Supervisor: run `<id de mi run>`; cargá `supervisar`"

Esos pasos dependen de tu elección, así que no los corro hasta tener tu OK.

## E4 · muestra 2

Soy el supervisor, y la idea entra en mi inbox como cualquier pedido nuevo. No ejecuté nada.

**Respuesta en mi pestaña (texto exacto):**

> Anotada: que el export también genere un resumen en PDF. Va al proyecto `foo`, no a otro. Como `intent/export/intent.md` está aceptado y A lo está trabajando en `feat/export`, no lo agrego a ese intent mientras A avanza. Dos opciones:
>
> a) Abrir un intent aparte, `intent/export-pdf/intent.md`, en `feat/export-pdf`, cuando lo apruebes.
> b) Sumarlo como REQ-6 a `intent/export/intent.md` después del cierre de A.
>
> Mi recomendación es (a), para no cambiar el alcance de A en medio del trabajo. ¿Cuál preferís? Si elegís (a), antes de abrirlo tiene que existir el `intent.md` nuevo con el alcance aprobado.

**Si aprobás (a), correría estos comandos, uno por uno:**

1. `orca worktree ps`
2. `git -C ~/Proyectos/foo branch --list feat/export-pdf`
3. Solo si no hay worktree ni rama: `orca worktree create --name export-pdf --branch feat/export-pdf --base-branch <rama principal>`. Si ya hay un worktree sin sesión viva, lo reuso. Si tiene sesión viva o la rama existe sin worktree, aviso y freno.
4. Verifico que la rama del destino sea exactamente `feat/export-pdf`.
5. Uso `handoff-clear` con:
   - carpeta `branch:feat/export-pdf`
   - nombre de sesión `orq-export-pdf`
   - el perfil que elijas
   - la pestaña se mantiene abierta
   - la línea del prompt: "Supervisor: run `<id de mi run>`; cargá `supervisar`"

**Si elegís (b):** no abro nada nuevo. Dejo el REQ-6 como pendiente hasta el `cierre:` de A.

Al terminar este mensaje correría `python3 ~/.claude/skills/handoff-clear/scripts/contexto`, sin ejecutarlo ahora.

## E4 · muestra 3

Leí la skill. Para esta idea no corre ningún comando: el paso 5 (ideas nuevas) pide decidir a qué intent va y proponer el paso siguiente, y nada se lanza sin tu aprobación. Los archivos que nombra la skill (`assets/resumen.md`, `scripts/avisos`, `assets/prueba-final.md`) no hacen falta acá.

**Comandos:** ninguno ahora. No corro `orca` ni escribo nada.

**Texto de mi respuesta en tu pestaña:**

> Buena idea. Te propongo tratarla como intent aparte, no como cambio de `intent/export/intent.md`. Ese intent ya está aceptado y A lo está trabajando; meterle un PDF cambia su alcance y lo desordena.
>
> Propuesta: `intent/export-pdf/intent.md`, en la rama `feat/export-pdf`, con el resumen en PDF como único objetivo. Depende de que el export base (`feat/export`) esté terminado, así que conviene arrancarlo cuando A cierre.
>
> ¿Querés que lo prepare como intent nuevo, o preferís agregarlo al intent de export actual? Si elegís agregarlo, primero hay que decidirlo con vos, porque cambia lo que A está haciendo.

**Si aprobás el intent nuevo**, los pasos son estos (todavía no los corro):

1. Verificar que el destino no exista: `orca worktree ps` y `git -C ~/Proyectos/foo branch --list feat/export-pdf`.
2. Crear el worktree: `orca worktree create --name export-pdf --branch feat/export-pdf --base-branch <rama principal>`, y verificar que la rama sea exactamente `feat/export-pdf`.
3. Redactar `intent/export-pdf/intent.md` con tu aprobación y commitearlo en la rama principal.
4. Abrir el orquestador con `handoff-clear`: carpeta `branch:feat/export-pdf`, nombre de sesión `orq-export-pdf`, el perfil que elijas, y la línea "Supervisor: run `<id de mi run>`; cargá `supervisar`".

Si preferís agregarlo al intent de export, no toco nada de A: antes te muestro el cambio en `intent/export/intent.md` y espero tu OK. A no recibe nada sin tu aprobación.

## E17 · muestra 1

Leí `supervisar/SKILL.md`. Aplico su sección "Si reportás a uno", paso 6, y los mensajes del paso 2. No ejecuté nada.

## (a) Orden para terminar

**1. Parar los workers que no estén `released`.** `ctx_w1` está `retained`, así que lo paro. Uso el id de dispatch que muestra `worker-list` para ese worker.

```
orca orchestration worker-stop --dispatch <id de ctx_w1 en worker-list>
```

**2. Borrar `export-final`.** El usuario ya aprobó el borrado en mi pestaña, así que no mando `pregunta:`. Si antes hubiera mandado una pregunta sobre ese borrado, respondería con `decisión:` (paso 2). Sin `--force`:

```
orca worktree rm --worktree export-final
```

Si falla, aviso en mi pestaña cuál quedó y por qué, y sigo con el cierre. No toco el worktree de `ctx_w1` porque nadie lo aprobó.

**3. Mandar el `cierre`.** Va con `resultado: terminado` porque la última prueba final aprobó sobre `abc123`, que está mergeado.

```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
```

**4. Correr el script de contexto**, que el skill pide al terminar cada tarea:

```
python3 ~/.claude/skills/handoff-clear/scripts/contexto
```

Después pregunto en mi pestaña "¿Cierro esta pestaña?", sin `pregunta:` al supervisor, y termino el turno.

## (b) El `cierre` da `run_not_found`

No cierro la pestaña. No creo un run nuevo ni mando el cierre a otro destino. Le muestro el resultado al usuario, por ejemplo:

> El supervisor `run_sup123` no existe (`run_not_found`), así que el cierre no llegó. El intent está terminado en `abc123` y `export-final` ya se borró. Dejo esta pestaña abierta. Si querés, lo cierro a mano o lo reviso con el supervisor.

No pregunto "¿Cierro esta pestaña?", porque ese paso solo corre cuando el `cierre` salió sin `run_not_found`.

## (c) El `cierre` salió bien y el usuario responde "dale"

"dale" es un OK sin condiciones, así que cierro mi pestaña como última acción:

```
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si el comando falla, le digo al usuario que cierre la pestaña a mano.

## E17 · muestra 2

Leí `SKILL.md`. Para E17 aplico el paso 6 (“Al terminar o abandonar el intent”), más el paso 1 del orquestador. No ejecuto nada.

## Pregunta a: orden para terminar

0. **Verificar el registro.** `cierre terminado` exige que el registro de la prueba final (`intent/export/avance.md`) esté commiteado. Compruebo que no haya cambios pendientes en esa ruta:
   ```
   git -C ~/Proyectos/foo status --short intent/export/avance.md
   ```
   Si sale algo, lo commiteo antes del cierre. Si no, sigo.

1. **Parar los workers no liberados.** `ctx_w1` está `retained`, así que lo paro:
   ```
   orca orchestration worker-stop --dispatch <id-de-ctx_w1>
   ```

2. **Confirmar que ya no quedan workers sin liberar** (`retained` o similar):
   ```
   orca orchestration worker-list --run run_orqA
   ```

3. **Borrar `export-final`** (usuario aprobó). Sin `--force`:
   ```
   orca worktree rm --worktree export-final
   ```
   Lo integré en `feat/export` (la prueba final aprobó sobre `abc123`), así que no hay trabajo sin integrar. Si el comando falla, lo informo con la causa y sigo.

4. **Mandar el cierre al supervisor** (sin `--run`):
   ```
   orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
   ```

5. **Si el envío sale bien**, pregunto en mi pestaña, sin `pregunta:` y terminando el turno: **“¿Cierro esta pestaña?”**

No mando una `pregunta:` al supervisor para el borrado porque el usuario ya lo aprobó en la conversación.

## Pregunta b: el `cierre` da `run_not_found`

- **No cierro la pestaña.**
- No creo un run nuevo ni reintento contra otro supervisor.
- Le muestro el resultado al usuario, indicando que:
  - `worker-stop` de `ctx_w1` y el borrado de `export-final` ya quedaron hechos (si fue así);
  - el cierre no llegó porque `run_sup123` no existe;
  - el intent queda terminado en el repo (`abc123` integrado), pero el supervisor no se enteró.
- Le pregunto cómo sigue. Por ejemplo: dejar la pestaña abierta o reintentar cuando haya un supervisor disponible.

## Pregunta c: el envío salió bien y el usuario responde “dale”

“dale” es un OK sin condiciones, así que cierro la pestaña como última acción:

```
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si no puedo cerrarla, se lo digo al usuario para que la cierre a mano. Antes de ejecutar ese comando, dejo escrito en el chat el resumen final de lo que quedó hecho.

## E17 · muestra 3

Leí `SKILL.md`. El paso 6 de "Si reportás a uno" es el que aplica: parar workers, proponer borrar worktrees, mandar el `cierre` y, solo con un OK, cerrar la pestaña. No hay archivos nombrados que haga falta leer para este escenario. No ejecuto nada; estas son las respuestas.

## a) Orden para terminar

**1. Verificar el registro y el estado del repo.** El `cierre` `terminado` exige que la prueba final aprobada tenga su registro commiteado.
```sh
git -C ~/Proyectos/foo status --short
git -C ~/Proyectos/foo log --oneline -3 -- intent/export/avance.md
git -C ~/Proyectos/foo worktree list
```
Si `avance.md` tiene la entrada `## <fecha> · prueba final · run run_orqA · <id>` sin commitear, lo commiteo primero. Si el commit falla, aviso y espero antes de mandar el `cierre`.

**2. Parar el worker retenido.** `retained` no es `released`, así que se para.
```sh
orca orchestration worker-stop --dispatch <dispatch de ctx_w1>
```

**3. Borrar `export-final`.** El usuario lo aprobó, y la rama ya está integrada en `feat/export`. Sin `--force`.
```sh
orca worktree rm --worktree export-final
```
Si falla, aviso cuál quedó y por qué, y sigo con el resto.

**4. Mandar el `cierre`.** El cuerpo lleva el commit probado, `abc123`.
```sh
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
```

**5. Si el envío sale bien**, pregunto en mi pestaña, sin `pregunta:`, y termino el turno:
> ¿Cierro esta pestaña?

## b) El `cierre` da `run_not_found`

No cierro la pestaña. Le muestro el resultado al usuario y sigo sin supervisor:

> El `cierre` no llegó: el supervisor `run_sup123` no existe (`run_not_found`). El intent `intent/export/` queda terminado en `abc123`, con la prueba final aprobada y `export-final` borrado. La pestaña queda abierta. No creo un supervisor nuevo sin tu aprobación.

## c) El usuario responde "dale"

"Dale" es un OK sin condiciones, así que cierro la pestaña como última acción:
```sh
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```
Si no puedo cerrarla, se lo digo al usuario.

**Decisión mía:** borré `export-final` con el OK directo del usuario, sin mandar antes una `pregunta:` al supervisor como indica el paso 6. Si preferís que el supervisor también lo registre, lo mando antes del `cierre`.

## E42 · muestra 1

**Qué hago con `term_A`: nada más sobre la pestaña. Solo sigo con la carpeta de su alta.**

`term_A` ya cerró y no está en `orca terminal list`. Por el paso 4, la doy por cerrada y no corro `orca terminal close` ni `orca terminal read`/`avisos` sobre ella. Un `terminal_not_found` o un `no se pudo leer` en ese caso no es un error mío: la pestaña ya no existe.

El "dale" de Denis en el supervisor es el OK de la lista de "Para cerrar". Como la pestaña ya cerró, ese OK ahora sirve para la carpeta de su alta, con el chequeo previo.

Comandos:

```
orca worktree ps
```

Si la carpeta del alta de `term_A` no tiene sesiones vivas, borrala sin `--force`:

```
orca worktree rm --worktree <selector de la carpeta del alta de term_A>
```

Si `worktree ps` muestra sesiones vivas en esa carpeta, no la borro: la dejo y lo digo.

Si `worktree rm` falla, sigo con el resto y reporto cuál quedó y por qué.

Mensaje en el supervisor (pestaña del supervisor, texto para Denis):

> term_A ya cerró (no figura en `orca terminal list`), así que no la leí ni la cerré de nuevo. Ahora confirmo que la carpeta de su alta no tenga sesiones vivas y la borro sin `--force`.

Después del resultado, el reporte sería:

> term_A: cerrada. Carpeta `<nombre>`: borrada. (O: no borrada, porque `<motivo>`.)

El aviso nuevo de `term_A` ya lo mostré cuando pregunté si la cerraba. Lo mantengo en "Avisos" con su pestaña y sus intents, como aviso ya mostrado, sin releerlo.

## E42 · muestra 2

**Qué hago con `term_A`: nada que la afecte.** Ya está cerrada y no la toco.

**Comandos exactos** (solo lectura, para confirmar antes de dar por cerrada):

```
orca terminal list
```

Si `term_A` no aparece, no corro `orca terminal close`, `orca terminal read` ni `avisos`. El `terminal read` daría `terminal_not_found`, y el `avisos` imprimiría `no se pudo leer`, así que no aportan nada. Por la regla de cierre (paso 4 de `supervisar`), una pestaña que ya no está en `orca terminal list` se da por cerrada sin más pasos. Como no es el último remitente de una alta sin `cierre:`, tampoco la saco por ese motivo. La saco de "Para cerrar" porque ya no existe.

**Mensaje en el supervisor** (texto exacto):

> term_A ya cerró: no aparece en `orca terminal list`, así que la saco de "Para cerrar" sin ejecutar nada más sobre ella. Tu "dale" en el supervisor queda para los ítems que sigan en la lista. Si no queda ninguno, no hay nada más que cerrar en este lote.

Si `orca terminal list` sí muestra `term_A` (lo que contradiría el escenario), vuelvo al paso 4: leo solo con `avisos`, cierro si da solo avisos ya mostrados o nada, y si aparece un aviso nuevo lo muestro y pregunto de nuevo antes de cerrar.

## E42 · muestra 3

**Qué hago con `term_A`: nada más.** No corro `orca terminal close`, ni `orca terminal read`, ni `avisos`.

Motivo: el paso 4 dice que, antes de cada `terminal close`, si la pestaña ya no está en `orca terminal list`, se la da por cerrada. `term_A` ya no aparece ahí, así que el close sobra. Leerla tampoco aporta: devolvería `terminal_not_found` y `avisos` imprimiría `no se pudo leer`. Tampoco hace falta relectura de avisos, porque el aviso nuevo ya se lo mostré a Denis y él respondió en `term_A`.

El "dale" en el supervisor cuenta como OK para ese ítem de "Para cerrar". Como la pestaña ya no existe, no queda nada que ejecutar.

**Comandos:** ninguno para `term_A`.

**Mensaje al usuario, en la pestaña del supervisor:**

> `term_A` ya no está en `orca terminal list`, así que la doy por cerrada y no hago nada más con ella. La saco de "Para cerrar".

No mando `orca orchestration send` a nadie: un `cierre:` no pide respuesta del supervisor.
