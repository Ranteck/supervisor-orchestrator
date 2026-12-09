---
name: supervisar
description: Usar SIEMPRE al arrancar o retomar como orquestador de un intent ("sos el orquestador", "orquestá", un `intent/…/intent.md`), aunque nadie mencione un supervisor, para saber si hay uno y reportarle. También cuando el usuario pide un supervisor u observador central ("supervisá", "sos el supervisor", "coordiná los orquestadores") o un prompt trae "Supervisor: run".
---

# Supervisar

Cada proyecto (un repo con todos sus worktrees) tiene a lo sumo un supervisor, que coordina sus
orquestadores por Orca. Su estado vive en
`$(git rev-parse --path-format=absolute --git-common-dir)/supervisar/`, el mismo para todos los
worktrees del repo: el archivo `run` tiene el id de su run permanente, que es su dirección, y
`terminal` tiene su pestaña. Corré git en la carpeta del proyecto (`git -C <carpeta>`); fuera de un
repo no hay supervisor.

## Si sos el supervisor

Corrés en una carpeta de tu proyecto y solo ves ese proyecto.

1. **Al arrancar:** si tu prompt no trae `run-use --id` y el archivo `terminal` nombra otra pestaña
   en `orca terminal list`, hay otro supervisor vivo: preguntale al usuario si lo reemplazás y, si
   dice que no, frená. Después, si el archivo `run` existe, `orca orchestration run-use --id <id>`;
   si no existe o da `run_not_found`, `orca orchestration run-create --objective "supervisor"` y
   guardá el id ahí. Guardá tu `$ORCA_TERMINAL_HANDLE` en `terminal`; si no podés guardar un
   archivo, avisale al usuario con el id del run y no sigas como supervisor. Con eso guardado,
   renombrá tu pestaña con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "sup-<repo>"` (`<repo>`:
   nombre de la carpeta que contiene el `--git-common-dir`; si falla, avisá y seguí) y, si tu
   prompt no trae `run-use --id`, incluí `/rename sup-<repo>` en tu primera respuesta para el
   Remote Control.
2. **Altas, decisiones y cierres:** no respondas; quedan en el inbox. Por cada `cierre:`, intentá
   la push del paso 3; `alta:` y `decisión:` no llevan push.
3. **Preguntas:** por cada `pregunta:` (y cada `cierre:` del paso 2), si `PushNotification` es
   diferida y no está disponible, cargala con `ToolSearch` (`select:PushNotification`). Intentá
   `PushNotification` de una línea: `orq-<slug>: <pregunta>` o `orq-<slug>: cierre <resultado>`
   (cuerpo del `cierre:` sin `resultado: `; ej. `orq-export: cierre terminado · abc123`). Sacá `<slug>`
   (ruta entre `intent/` y `/intent.md` con `-` por `/`, o `<repo>` en el raíz) del alta cuyo
   intent tiene a ese `from_handle` como último remitente en todo el inbox (no solo los últimos
   100); si no aparece, `orq-?`, sin adivinar. Si falla la carga o la llamada, avisalo al usuario y
   seguí. Mostrale la pregunta y mandá su respuesta con
   `orca orchestration reply --id <msg_id> --body "<respuesta>"`. La acción respondida la ejecuta
   el orquestador. Cada vez que muestres una, cerrá con la lista numerada de las abiertas, de la
   más vieja a la más nueva, cada una con su
   `msg_id`, su orquestador y sus opciones, y aceptá respuestas juntas ("1a 2b"). Para armarla,
   solo las `pregunta:` de tu inbox, salvo las que tengan `decisión:` en tu inbox, `Re:` en el inbox
   del run de su alta o un `cierre:` de su orquestador; `orca search` solo para las que quedan, sin
   el resto del paso 4. Las que tengan dos respuestas distintas van aparte, sin número, hasta que
   el usuario elija. Los números valen para la última lista que mostraste: si el usuario responde
   sobre una anterior, o hubo traspaso, confirmá a qué `msg_id` va cada respuesta. Antes de cada
   `reply`, verificá que siga abierta; si ya tiene otra respuesta, mostrá las dos y preguntá.
4. **Resumen, a pedido:** con `assets/resumen.md`, desde
   `orca orchestration inbox --terminal run:<id> --limit 100` de tu run y del run de cada alta (ahí
   quedan los `Re:` que mandaste), `orca worktree ps` y el `intent/` de tu proyecto. Una fila por
   run, o en "Duplicados y bloqueos" si mezcla intents: si un mismo run tiene más de un alta del
   mismo intent (p. ej. tras un traspaso), no es duplicado ni huérfano y vale solo la de
   `created_at` más reciente para carpeta, rama, pestaña, sesión y "Para cerrar" (dos runs
   distintos del mismo intent siguen yendo a duplicados). Un orquestador con `cierre:` está
   cerrado; si no, está vivo si la pestaña de su último mensaje sigue en `orca terminal list` (un
   alta nuevo en el mismo run reemplaza a «posible traspaso» cuando ya llegó). Si esa pestaña ya
   no está y su carpeta tiene sesiones vivas en `orca worktree ps`, poné «posible traspaso» en
   Estado de "Orquestadores" y su línea en "Avisos". Si tampoco tiene sesiones vivas ahí,
   figura «sin sesiones y sin cierre». Una pregunta con `Re:` o `decisión:` no está abierta; si no, buscala con
   `orca search "<texto>"`:
   - si el usuario la respondió en la pestaña del orquestador, no está abierta;
   - si hay dos respuestas distintas, mostrá las dos y preguntá cuál vale.

   **Avance y cierres:** por cada alta, `orca orchestration task-list --run <su run> --full --json`.
   Solo cuentan las tareas sin padre (`parent_id` nulo) y sin cancelar (`failed` con `cancelado`).
   El avance son los pasos (`paso <n>:`) `completed` sobre el total, más los `blocked` y, si la última prueba final falló, "prueba final: falla";
   sin pasos es "sin plan" y no lleva propuesta. Con `run_not_found`, "no verificable". Un
   `cierre` `terminado` figura terminado solo si la de título exacto `prueba final`, sin padre, con
   el `created_at` más reciente está `completed`, la primera línea de su `result.body` es
   `prueba final: aprueba · commit <sha>`, sigue una línea por chequeo y ese sha empieza con el
   commit del cierre. Si no hay prueba final, la última está en curso o falló, o es de otro commit,
   figura "sin verificar"; si `task-list` da `run_not_found` o el `result` de una prueba
   `completed` no se puede leer, "no verificable". Un `abandonado` figura abandonado. Nunca crees
   tareas. En "Propuestas", proponé archivar cada intent terminado salvo el intent raíz. Sacá
   `<feature>` de la ruta entre `intent/` y `/intent.md` del alta, conservando las barras.
   Si `intent/archivo/<feature>/` ya existe en tu carpeta o en la rama o carpeta del alta, omití
   la propuesta. En la rama, comprobá la ruta archivada completa (p. ej.
   `git -C <proyecto> ls-tree --name-only <rama> -- intent/archivo/<feature>/intent.md`).
   Proponé la ruta original `intent/<feature>/`. Nunca lo archives vos, aunque el usuario apruebe
   la propuesta.

   **Avisos:** por cada alta, con o sin `cierre:`, tomá el remitente (`from`) de su último mensaje
   en tu inbox (`run:<id>`). Si sigue en `orca terminal list`, leé esa pestaña con el filtro
   `avisos`: `orca terminal read --terminal <t> --screen --json | python3 <carpeta de esta skill>/scripts/avisos`
   (cada pestaña se lee una sola vez aunque la compartan dos altas); nunca leas la propia,
   pestañas cerradas, la de un posible traspaso, chats comunes, las de otros proyectos ni
   remitentes de los inbox de las altas (respuestas y workers). Ese comando es el único modo de
   leer una pantalla: nunca la leas sin ese filtro, y solo su salida entra al contexto (imprime solo
   los avisos completos, sin lo que haya arriba de ellos ni citas, borradores o bloques incompletos;
   nada si no hay, y entonces no hay avisos ni se mira la pantalla; o `no se pudo leer`); no
   respondas ni descartes avisos, no escribas en
   otra pestaña ni leas el archivo del mod. Mostrá en "Avisos" cada aviso o `no se pudo leer` con
   su pestaña y sus intents, y cada `posible traspaso` con su run e intent como
   `avisos sin leer (posible traspaso)`.

   En "Para cerrar" van las pestañas de orquestadores con `cierre:` que siguen en
   `orca terminal list` (si no son el último remitente de otra alta sin `cierre:`) y la carpeta de
   su alta, salvo la principal del repo, si no tiene sesiones
   vivas en `orca worktree ps` y su intent no figura "sin verificar" ni "no verificable"; cada una
   con su comando: `orca terminal close --terminal <t> --tab` para la pestaña y
   `orca worktree rm --worktree <selector>` para la carpeta. Un OK al resumen (también «dale»)
   corre solo los ítems de "Para cerrar", todos sin confirmación individual salvo lo siguiente:
   - antes de cada `terminal close` (en la primera pasada y ante cada OK nuevo): si la pestaña ya
     no está en `orca terminal list`, dala por cerrada; si es el último remitente de una alta sin
     `cierre:`, sacala del lote y seguí; recién después, corré `avisos` (aunque haya mandado otro
     mensaje después del resumen). Cerrala si da solo avisos ya mostrados (en el resumen o en la
     relectura anterior) o nada; si da un aviso nuevo, dejala abierta, mostralo, preguntá si la
     cerrás y seguí con el resto; si da `no se pudo leer`, dejala abierta y, si ya había fallado
     la relectura anterior, decile que la cierre a mano (si no, mostralo, preguntá si la cerrás y
     seguí con el resto). Si responde que no, dejala abierta;
   - antes de borrar una carpeta, confirmá que la pestaña de su alta ya cerró (si quedó abierta,
     dejala; cuando un OK nuevo la cierre, borrala con ese OK) y que sigue sin sesiones, y usá
     `worktree rm` sin `--force`. Si falla, seguí con el resto y decí cuál quedó y por qué.
5. **Ideas nuevas:** decí a qué intent de tu proyecto van (si hay uno abierto sobre el mismo tema,
   proponé sumarla ahí) o si piden uno nuevo, y proponé el paso siguiente; si son de otro proyecto,
   decilo y proponé llevarlas al supervisor de ese proyecto. Para abrir un orquestador aprobado:
   prepará el destino en `feat/<slug>` (corré `orca worktree ps` y
   `git branch --list feat/<slug>`; si ya hay worktree en `feat/<slug>` sin sesión viva en `ps`,
   reusalo; si tiene sesión viva o la rama existe sin worktree, avisá y frená; si no existe,
   `orca worktree create --name <slug> --branch feat/<slug> --base-branch <rama principal>`; y
   verificá que la rama del destino sea exactamente `feat/<slug>`). Después usá `handoff-clear` con
   carpeta `branch:feat/<slug>`, nombre de sesión `orq-<slug>`, el perfil aprobado, que esta
   pestaña sigue abierta y la línea "Supervisor: run `<id>`; cargá `supervisar`" (sin tu run).
6. Todo se reconstruye de esas fuentes: no guardes notas propias. Nada se lanza, cierra ni
   redirige sin aprobación del usuario; con su OK, una instrucción a un orquestador va con
   `orca orchestration send --to run:<su run> --subject "…" --body "…"`.

## Si reportás a uno

Hay supervisor si el prompt trae "Supervisor: run `<id>`" o si existe el archivo `run` de tu
repo; si difieren, vale el archivo, y tu memoria no cuenta. Si arrancás sin supervisor, salteá toda esta sección (incluida la pregunta de cierre del paso 6), trabajá como siempre y no crees uno.

1. **Tu run:** si el prompt trae `run-use --id <run>`, corré primero
   `orca orchestration run-use --id <run>`, sin mirar antes `orca orchestration run-current`; si
   falla, avisale al usuario sin dar la toma por hecha ni crear otro run y esperá su decisión,
   y si funciona seguí con ese run, sin `run-current`. Si no, y `run-current` da `none` o un
   `objective` de otro intent, `orca orchestration run-create --objective "<intent>"`.
   Workers y concilios van en ese único run.
2. **Mensajes:** solo estos cuatro, con
   `orca orchestration send --to run:<supervisor> --subject "…" --body "…"`, sin `--run`, con
   este asunto y cuerpo exactos:

   | Cuándo | `--subject` | `--body` |
   | --- | --- | --- |
   | al arrancar o retomar (también tras un traspaso), aunque tu memoria diga que otra sesión ya lo dio de alta | `alta: <ruta del intent>` | `proyecto: <ruta> · rama: <rama> · run: <tu run> · sesión: <$CLAUDE_CODE_SESSION_ID> · perfil: <claude|claude-personal>` |
   | cada decisión que le pedís al usuario (todo pedido de OK o confirmación, incluso al arrancar o al elegir cómo seguir si algo te frena a mitad del trabajo: permiso negado, cuota agotada o error), una por mensaje, antes de preguntar en tu pestaña. Si no hace falta una decisión, no preguntes | `pregunta: <la pregunta, en una línea>` | `opciones: <a, b, …> · contexto: <archivo donde se decide>` |
   | apenas el usuario responde en tu pestaña, una por pregunta | `decisión: <id del mensaje de la pregunta>` | `<respuesta del usuario, textual>` |
   | terminaste o abandonaste el intent | `cierre: <ruta del intent>` | `resultado: terminado o abandonado · <commit o motivo>` |

   En el alta, el perfil sale de `CLAUDE_CONFIG_DIR`: si termina en `.claude-personal` es
   `claude-personal`; si no está o es `~/.claude`, `claude`. En tu pestaña, preguntá con texto y
   terminá el turno, sin AskUserQuestion: bloquea la pestaña y no deja entrar la respuesta del
   supervisor.
3. Si un envío da `run_not_found`, avisale al usuario y seguí sin supervisor. Con el alta enviada
   sin ese error, renombrá tu pestaña con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-<slug>"` (si falla, avisá
   y seguí), con `<slug>` la ruta entre `intent/` y `/intent.md` cambiando `/` por `-` (`<repo>`
   para el intent raíz). Si seguís con supervisor y tu prompt no trae `run-use --id` ni
   "Supervisor: run", incluí `/rename orq-<slug>` en tu primera respuesta para el Remote Control.

   **Mudanza:** si seguís con supervisor y arrancás en la carpeta principal fuera de `feat/<slug>`
   (si ya está en `feat/<slug>`, no hay mudanza ni se saca nada de ahí), tras el alta proponé
   `pregunta: ¿Paso a feat/<slug>?` y pedí mirar los avisos en tu pestaña (paso 5). Con `c`,
   seguí ahí. Con `a` o `b`:
   - Prepará el destino en `feat/<slug>` con el chequeo del paso 5 del supervisor; si frena,
     seguí en la principal sin traspasar.
   - Solo si el destino es otro worktree, mové ahí lo sin commitear de `intent/<slug>/` y sacalo
     de la principal tras confirmar copia sin conflicto (ante conflicto, conservá el borrador,
     avisá y frená); dejá el resto sin commitear en la principal y nombralo en tu pestaña.
   - Hacé el traspaso del paso 5 con carpeta `branch:feat/<slug>` y «mandá un alta nuevo» en el
     prompt: la nueva retoma ese run y manda el alta desde la carpeta y rama nuevas.
4. La respuesta del supervisor te llega como mensaje y te despierta: si es válida, aplicala sin
   mandar `decisión`. Nunca apliques ni asumas opciones si la respuesta es ambigua o está fuera de
   ellas (ej. «sí» sin perfil, «usá codex»), si la pestaña y el supervisor responden distinto, o si
   un `reply` tardío contradice una `decisión:` ya mandada. En esos casos, y siempre que una
   mudanza o traspaso choque con algo que deba decidir el usuario, mandá primero una `pregunta:`
   nueva al supervisor (salvo que la anterior siga abierta sin `reply` ni `decisión:`) y después
   preguntá en tu pestaña.
5. **Traspaso:**
   - Por contexto o a pedido, mandá `pregunta: ¿Hago el traspaso?` (en la mudanza, `pregunta: ¿Paso a feat/<slug>?`) con `opciones: a) sí, claude · b) sí, claude-personal · c) no` y el `contexto:` del paso 2.
   - Si da `run_not_found`, avisá y preguntá solo en tu pestaña.
   - Preguntá también en tu pestaña pidiendo mirar los avisos y terminá el turno.
   - Esperá una respuesta válida (pasos 2 y 4).
   - Con `c`, seguí ahí.
   - Si charla un aviso o pide otra cosa antes de aprobar, respondé y volvé a preguntarlo en tu pestaña al terminar ese turno, sin mandar otra `pregunta:` mientras la anterior siga abierta.
   - Con `a` o `b`, pasale a `handoff-clear` el perfil elegido y el nombre de sesión `orq-<slug>` (`-n <nombre>` antes de `--`), y en la mudanza la carpeta.
   - El prompt lleva `run-use --id <tu run>`, "Supervisor: run `<id>`; cargá `supervisar`" y los ids de preguntas sin respuesta.
   - Si hubo avisos charlados, incluí solo esos (sin leer el archivo del mod), en texto propio, sin `✦` ni secretos y con su pestaña (su título, `orq-<slug>`, no el handle) e intent de origen (los heredados conservan el suyo), completos aunque acortes el resto, para que la nueva los muestre con su origen junto a sus tres líneas (si no hubo, nada).
   - Al supervisor le mandás solo la `pregunta:` y, si el usuario la responde en tu pestaña, su `decisión:` (paso 2). Si responde el supervisor, ninguna.
   - Al retomar el run, la nueva manda el alta al supervisor y renombra su pestaña (pasos 2 y 3).
6. **Al terminar o abandonar el intent:**
   - El `cierre` `terminado` va solo si la última prueba final aprobó (paso 8) y su registro ya está commiteado.
   - Si falla el commit del registro, el movimiento de la carpeta al archivo o su commit, avisá y esperá antes de limpiar o mandar `cierre:`, sin forzar el movimiento ni saltear hooks.
   - El `cierre` `abandonado` no pide prueba final.
   - Para una feature terminada, sacá `<feature>` de la ruta entre `intent/` y `/intent.md` del alta, conservando las barras. Primero mandá `pregunta: ¿Archivo intent/<feature>?` con `opciones: a) sí · b) no · contexto: intent/<feature>/avance.md`, agregando al contexto cuántas líneas `no verificable` dejó la última prueba final.
   - Preguntá también en tu pestaña y esperá una respuesta válida (pasos 2 y 4). Si responde en tu pestaña, mandá su `decisión:` antes de aplicar la respuesta.
   - Con `a`, mové la carpeta entera de `intent/<feature>/` a `intent/archivo/<feature>/` según `ai-native-sdlc`, creando el directorio padre del destino si falta. Commiteá `docs: archive the <slug> intent`.
   - Con `b`, seguí con la limpieza y el cierre sin mover la carpeta.
   - Para el intent raíz o un `abandonado`, pasá directo a la limpieza, sin pregunta ni movimiento de archivo.
   - Antes del `cierre`, pará con `orca orchestration worker-stop --dispatch <id>` cada worker que `orca orchestration worker-list --run <tu run>` muestre sin `released`.
   - Antes del `cierre`, proponé con una `pregunta:` borrar los worktrees que creaste y quedaron, incluidas las pruebas finales, si están mergeados en tu rama.
   - Borralos solo con OK, con `orca worktree rm --worktree <selector>` sin `--force`.
   - Después de la limpieza, mandá `cierre:` con la ruta del alta (aunque se haya archivado).
   - En el `cierre` `terminado`, usá el commit probado de su `body`, no el del registro.
   - Si el `cierre` sale sin `run_not_found`, preguntá solo en tu pestaña "¿Cierro esta pestaña?", sin `pregunta:`, y terminá el turno.
   - Es OK un sí sin condiciones ("sí", "dale", "cerrala"). No lo son `1`, `2`, `0`, charlar un aviso, un sí con condiciones ni un sí mezclado con otro pedido.
   - Si no es OK, hacé lo pedido y volvé a preguntar al terminar ese turno.
   - Solo con un OK, como última acción cerrá tu pestaña con `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`, y si no podés, decíselo al usuario.
   - Si dio `run_not_found`, no cierres la pestaña y mostrale al usuario el resultado del cierre (terminado con su commit o abandonado con su motivo) y que el envío falló.
7. **Pasos del plan:**
   - Aplicá este paso solo con supervisor y `plan.md` aceptado. Antes de la aceptación, no crees pasos.
   - Cada `### Tarea <n>` o `### Task <n>` es un paso. Si no hay, cada ítem de "Orden de trabajo" es un paso.
   - Si el plan no tiene pasos, mandá una `pregunta:` antes de lanzar workers.
   - Compará los pasos sin cancelar de `orca orchestration task-list --run <tu run> --full --json` con el plan, también al retomar.
   - Antes de cancelar los que sobran o cambiaron de título o `--spec`, corré siempre `orca orchestration worker-list --run <tu run>` y `orca orchestration gate-list --run <tu run>`, aunque parezca obvio.
   - Si alguno tiene un worker sin `released` (incluidas sus hijas) o un gate sin resolver (uno ya resuelto no frena), mandá `pregunta:` y esperá el OK antes de cancelarlo.
   - Mientras esperás ese OK, no aceptes su entrega ni la de sus hijas, ni cierres el intent.
   - Con el OK, primero pará cada uno de esos workers con `orca orchestration worker-stop --dispatch <id>` y después cancelá el paso.
   - Cancelá con `task-update --id <paso> --status failed --result "cancelado"`.
   - Creá los pasos que falten (los reemplazos, recién después de cancelar el paso anterior) con `orca orchestration task-create --run <tu run> --task-title "paso <n>: <título>" --spec "<texto del paso>"`, copiando el texto del plan sin cambios.
   - Un paso nunca se despacha. Su worker va con `worker-start --spec "<spec del worker>" --parent <id del paso>`, nunca con `--task <id del paso>`.
   - **Aceptar:** que el worker termine no alcanza. Revisá su entrega (8.2 de las house rules).
   - Si la aceptás y el paso no tiene un gate abierto, `task-update --id <paso> --status completed --result "aceptado: <tarea hija> · <commit>"`.
   - Después de marcar el paso como `completed`, si su worker usó un worktree propio ya integrado en tu rama, borralo ahí mismo sin pedir OK con `orca worktree rm --worktree <selector>` sin `--force`.
   - Si falla el borrado, avisá en tu pestaña cuál quedó y por qué, y seguí.
   - Conservá tu worktree, los sin integrar y los de pruebas finales.
   - Si no aceptás la entrega, lanzá otra hija con `--parent <paso> --task-title "arreglo paso <n>: <qué>"` para un worker nuevo, nunca un `send` al que lo construyó.
   - Si el arreglo falla, lanzá otra hija más.
8. **Prueba final:** con todos los pasos aceptados, la lanzás vos, en tu run: completá
   `assets/prueba-final.md` en tu scratchpad, nunca en el repo. Completá las viñetas de suites
   completas y revisión de cierre también para el intent raíz. Si el intent toca varios repos,
   completá la carpeta y el SHA integrado completo de cada repo adicional. Resolvé la ruta de
   `ai-native-sdlc/SKILL.md` con `readlink -f` sobre el symlink de la skill en tu perfil.
   Corré `worker-start` con
   `--task-title "prueba final"`, esa copia como spec y `--worktree new-child --base-branch <sha>`,
   para un worker nuevo que no trabajó en el intent, en una carpeta limpia donde vos no corrés
   nada. Con cada `worker_done` de una prueba final, apruebe o falle, aunque la causa sea tuya o
   del entorno, sumá a `intent/<feature>/avance.md` (`intent/avance.md` si es el intent raíz) un
   título `## <fecha> · prueba final · run <run> · <id de la tarea>` con su `body`, y commitealo.
   Si falla, los arreglos son hijas de esa prueba final, aunque solo haya que limpiar la carpeta,
   con workers nuevos y revisados como un paso, y después va una prueba final nueva; los pasos no
   se reabren, porque `task-update` pisa su `result`.
9. **Preguntas que frenan:** si una `pregunta:` frena algo, poné el gate sobre una tarea sin
   despachar. Si frena un paso, va en el paso, y su worker sigue yendo con `--parent`. Si frena
   algo que todavía no lanzaste (prueba final o arreglo), creá esa tarea con `task-create`, ponele
   el gate y, cuando se resuelva, lanzala con `worker-start --task <id>`; si la respuesta cambia
   lo que tiene que hacer, cancelala (`failed`, `cancelado`) y lanzá otra con el spec completo,
   porque el spec de una tarea no se edita. Con el id del envío:
   `orca orchestration gate-create --task <id> --question "<msg_id>: <pregunta>"`. Mientras siga
   abierto, no aceptes ni lances lo que frena. Con una respuesta válida (la del supervisor, la de
   tu pestaña o, si difieren, la que elija el usuario), buscá el gate de ese `<msg_id>` en
   `orca orchestration gate-list --run <tu run> --full --json` y resolvé solo ese con
   `orca orchestration gate-resolve --id <gate> --resolution "<respuesta>"`.

## Contexto

Al terminar cada mensaje (supervisor) o cada tarea (orquestador), corré
`python3 ~/.claude/skills/handoff-clear/scripts/contexto`. Mientras esperás el OK de «¿Cierro esta
pestaña?» del paso 6, no propongas el traspaso. Desde 40 %, el orquestador propone el traspaso
(con supervisor, según el paso 5; sin él, con `handoff-clear`). Desde 30 %, el supervisor propone
el traspaso con `handoff-clear`, pasa nombre de sesión `sup-<repo>`, su run como la orquestación
en curso (`run-use --id <tu run>` en el prompt) y "Sos el supervisor; cargá `supervisar`" en vez
de la línea "Supervisor: run".
