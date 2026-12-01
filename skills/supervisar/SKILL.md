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

1. **Al arrancar:** si tu prompt no trae `run-use --id` (no venís de un traspaso) y el archivo
   `terminal` nombra otra pestaña que sigue en `orca terminal list`, hay
   otro supervisor vivo: preguntale al usuario si lo reemplazás y, si dice que no, frená. Después,
   si el archivo `run` existe, `orca orchestration run-use --id <id>`. Si no existe, o `run-use`
   da `run_not_found`, `orca orchestration run-create --objective "supervisor"` y guardá el id en
   ese archivo. Por último, guardá tu `$ORCA_TERMINAL_HANDLE` en el archivo `terminal`. Si no
   podés guardar un archivo, avisale al usuario con el id del run y no sigas como supervisor. Con
   eso guardado, renombrá tu pestaña a `sup-<repo>`, con `<repo>` el nombre de la carpeta que
   contiene el `--git-common-dir`, para que el usuario filtre los supervisores por ese prefijo:
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "sup-<repo>"`. Si falla,
   avisale y seguí.
2. **Altas, decisiones y cierres:** no respondas; quedan en el inbox.
3. **Preguntas:** mostráselas al usuario y mandá su respuesta con
   `orca orchestration reply --id <msg_id> --body "<respuesta>"`. Cada vez que muestres una,
   cerrá con la lista numerada de las abiertas, de la más vieja a la más nueva, cada una con su
   `msg_id`, su orquestador y sus opciones, y aceptá respuestas juntas ("1a 2b"). Para armarla,
   solo las `pregunta:` de tu inbox, salvo las que tengan `decisión:` en tu inbox, `Re:` en el inbox
   del run de su alta o un `cierre:` de su orquestador; `orca search` solo para las que quedan, sin
   el resto del paso 4. Las que tengan dos respuestas distintas van aparte, sin número, hasta que
   el usuario elija. Los números valen para la última lista que mostraste: si el usuario responde
   sobre una anterior, o hubo traspaso, confirmá a qué `msg_id` va cada respuesta. Antes de cada
   `reply`, verificá que siga abierta; si ya tiene otra respuesta, mostrá las dos y preguntá.
4. **Resumen, a pedido:** con `assets/resumen.md`, desde
   `orca orchestration inbox --terminal run:<id> --limit 100` de tu run y del run de cada alta (ahí
   quedan los `Re:` de las respuestas que mandaste), `orca worktree ps` y el `intent/` de tu
   proyecto. Un orquestador con `cierre:` está cerrado; si no, está vivo si la pestaña de su último
   mensaje sigue en `orca terminal list`, y si no está ahí, pero la carpeta de su alta tiene
   sesiones vivas en `orca worktree ps`, es un posible traspaso (la pestaña nueva no avisa hasta su próximo mensaje). Una pregunta con
   `Re:` o `decisión:` no está abierta. Si no tiene, buscala con `orca search "<texto>"`:
   - si el usuario la respondió en la pestaña del orquestador, no está abierta;
   - si hay dos respuestas distintas, mostrá las dos y preguntá cuál vale.

   **Avance y cierres:** por cada alta, `orca orchestration task-list --run <su run> --full --json`.
   Solo cuentan las tareas sin padre (`parent_id` nulo) y sin cancelar (`failed` con `cancelado`).
   El avance son los pasos (`paso <n>:`) `completed` sobre el total, más los `blocked` y, si la última prueba final falló, "prueba final: falla";
   sin pasos es "sin plan" y no lleva propuesta. Con `run_not_found`, "no verificable". Un
   `cierre` `terminado` figura terminado solo si la de título exacto `prueba final` con el
   `created_at` más reciente está `completed`, la primera línea de su `result.body` es
   `prueba final: aprueba · commit <sha>`, sigue una línea por chequeo y ese sha empieza con el
   commit del cierre. Si no hay prueba final, la última está en curso o falló, o es de otro commit,
   figura "sin verificar"; si `task-list` da `run_not_found` o el `result` de una prueba
   `completed` no se puede leer, "no verificable". Un `abandonado` figura abandonado. Nunca crees
   tareas. En "Propuestas", proponé archivar cada intent que figure terminado. Nunca lo archives.

   **Avisos:** por cada alta, con o sin `cierre:`, tomá el remitente (`from`) de su último mensaje
   en tu inbox (`run:<id>`). Si sigue en `orca terminal list`, leé esa pestaña con el filtro
   `avisos`: `orca terminal read --terminal <t> --screen --json | python3 <carpeta de esta skill>/scripts/avisos`
   (cada pestaña se lee una sola vez aunque la compartan dos altas); nunca leas la propia,
   pestañas cerradas, la de un posible traspaso, chats comunes, las de otros proyectos ni
   remitentes de los inbox de las altas (respuestas y workers). Ese comando es el único modo de
   leer una pantalla: nunca la leas sin ese filtro, y solo su salida entra al contexto (imprime los
   avisos, nada si no hay, o `no se pudo leer`); no respondas ni descartes avisos, no escribas en
   otra pestaña ni leas el archivo del mod. Mostrá en "Avisos" cada aviso o `no se pudo leer` con
   su pestaña y sus intents, y cada `posible traspaso` con su run e intent como
   `avisos sin leer (posible traspaso)`.

   En "Para cerrar" van las pestañas de orquestadores con `cierre:` que siguen en
   `orca terminal list` (si no son el último remitente de otra alta sin `cierre:`) y la carpeta de
   su alta, salvo la principal del repo, si no tiene sesiones
   vivas en `orca worktree ps` y su intent no figura "sin verificar" ni "no verificable"; cada una
   con su comando. El OK vale solo para los ítems de esa lista y los corre todos sin otra
   confirmación por cada uno, salvo lo siguiente:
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
5. **Ideas nuevas:** decí a qué intent de tu proyecto van o si piden uno nuevo, y proponé el paso
   siguiente; si son de otro proyecto, decilo y proponé llevarlas al supervisor de ese proyecto. Para
   abrir un orquestador aprobado, usá `handoff-clear` con la línea
   "Supervisor: run `<id>`; cargá `supervisar`".
6. Todo se reconstruye de esas fuentes: no guardes notas propias. Nada se lanza, cierra ni
   redirige sin aprobación del usuario; con su OK, una instrucción a un orquestador va con
   `orca orchestration send --to run:<su run> --subject "…" --body "…"`.

## Si reportás a uno

Hay supervisor si el prompt trae "Supervisor: run `<id>`" o si existe el archivo `run` de tu
repo; si difieren, vale el archivo, y tu memoria no cuenta. Si arrancás sin supervisor, salteá toda esta sección (incluida la pregunta de cierre del paso 6), trabajá como siempre y no crees uno.

1. **Tu run:** si `orca orchestration run-current` da `none` o un run cuyo `objective` es otro
   intent, `orca orchestration run-create --objective "<intent>"`. Es tu único run: los workers y concilios
   van en él, porque el traspaso se lleva un solo run.
2. **Mensajes:** solo estos cuatro, con
   `orca orchestration send --to run:<supervisor> --subject "…" --body "…"`, sin `--run`, con
   este asunto y cuerpo exactos:

   | Cuándo | `--subject` | `--body` |
   | --- | --- | --- |
   | al arrancar, o al retomar sin traspaso, aunque tu memoria diga que otra sesión ya lo dio de alta | `alta: <ruta del intent>` | `proyecto: <ruta> · rama: <rama> · run: <tu run>` |
   | cada decisión que le pedís al usuario, una por mensaje, antes de hacérsela en tu pestaña | `pregunta: <la pregunta, en una línea>` | `opciones: <a, b, …> · contexto: <archivo donde se decide>` |
   | apenas el usuario responde en tu pestaña, una por pregunta | `decisión: <id del mensaje de la pregunta>` | `<respuesta del usuario, textual>` |
   | terminaste o abandonaste el intent | `cierre: <ruta del intent>` | `resultado: terminado o abandonado · <commit o motivo>` |

   En tu pestaña, preguntá con texto y terminá el turno, sin AskUserQuestion: bloquea la pestaña y
   no deja entrar la respuesta del supervisor.
3. Si un envío da `run_not_found`, seguí sin supervisor y avisale al usuario. Con el alta enviada
   sin ese error, o al retomar tu run en un traspaso, renombrá tu pestaña a `orq-<slug>`, con
   `<slug>` la ruta del intent entre `intent/` y `/intent.md` con `-` en vez de `/` (`<repo>`, como
   en `sup-<repo>`, si es el intent raíz), para que el usuario sepa qué intent lleva cada pestaña:
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-<slug>"`. Si falla,
   avisale y seguí.
4. La respuesta del supervisor te llega como mensaje y te despierta: aplicala, sin mandar
   `decisión`. Si en tu pestaña el usuario respondió otra cosa, no apliques ninguna y preguntale
   cuál vale.
5. **Traspaso:** con `handoff-clear`; en todo traspaso (aunque lo pida el usuario), proponelo y
   pedile al usuario que mire los avisos de tu pestaña antes de aprobarlo (si antes charla uno o
   pide otra cosa, respondé y volvé a proponer el traspaso al terminar ese turno). El prompt lleva
   "Supervisor: run `<id>`; cargá `supervisar`", los ids de las preguntas sin respuesta y, si los
   hubo, los avisos que el usuario charló en el intent (en texto propio, sin `✦` ni secretos, con
   su pestaña e intent de origen; los heredados de un traspaso anterior conservan el suyo), y la
   pestaña nueva los muestra con su origen en su primera respuesta, junto a sus tres líneas; si no
   hubo, nada. Si los avisos no entran en el tope de palabras de `handoff-clear`, van completos y
   acortás el resto del prompt. Al supervisor no le avisás.
6. **Al terminar o abandonar el intent**, antes del `cierre`: pará con
   `orca orchestration worker-stop --dispatch <id>` cada worker que
   `orca orchestration worker-list --run <tu run>` muestre sin `released`, y proponé borrar los
   worktrees que creaste, los de las pruebas finales incluidos, y ya están mergeados en tu rama,
   con una `pregunta:` antes del `cierre`; borralos solo con OK, con
   `orca worktree rm --worktree <selector>` sin `--force`. Si el `cierre` sale sin
   `run_not_found`, preguntá solo en tu pestaña "¿Cierro esta pestaña?", sin `pregunta:`, y
   terminá el turno. Es OK un sí sin condiciones ("sí", "dale", "cerrala"); no lo son `1`, `2`,
   `0`, charlar un aviso, un sí con condiciones ni un sí mezclado con otro pedido. Si no es OK,
   hacé lo pedido y volvé a preguntar al terminar ese turno; solo con un OK, como última acción
   cerrá tu pestaña con `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`, y si no
   podés, decíselo al usuario. Si dio `run_not_found`, no la cierres: mostrale el resultado al
   usuario.
   El `cierre` `terminado` va solo si la última prueba final aprobó (paso 8) y su registro ya
   está commiteado, y lleva el commit probado de su `body`, no el del registro; `abandonado` no
   la pide.
7. **Pasos del plan:** con supervisor y `plan.md` aceptado, cada `### Tarea <n>` o `### Task <n>`
   (si no hay, cada ítem de "Orden de trabajo") es un paso; si el plan no tiene ninguno, mandá una `pregunta:`
   antes de lanzar workers. Creá los que falten en
   `orca orchestration task-list --run <tu run> --full --json`, también al retomar, con
   `orca orchestration task-create --run <tu run> --task-title "paso <n>: <título>" --spec "<texto del paso>"`,
   con el texto copiado del plan sin cambios. Antes, no crees ninguno. Un paso nunca se despacha:
   su worker va con `worker-start --spec "<spec del worker>" --parent <id del paso>`, nunca con
   `--task <id del paso>`. Si los pasos sin cancelar del run no coinciden con el plan (título o
   `--spec`, pasos nuevos o quitados), no aceptes ni cierres nada y mandá una `pregunta:`; con el OK, cancelá los que
   sobran o cambiaron con `task-update --id <paso> --status failed --result "cancelado"` y creá
   los nuevos.
   - **Aceptar:** que el worker termine no alcanza. Revisá su entrega (8.2 de las house rules) y,
     si la aceptás y el paso no tiene un gate abierto,
     `task-update --id <paso> --status completed --result "aceptado: <tarea hija> · <commit>"`.
     Si no, lanzá otra hija con `--parent <paso> --task-title "arreglo paso <n>: <qué>"` para un
     worker nuevo, nunca un `send` al que lo construyó; si el arreglo falla, otra hija más.
8. **Prueba final:** con todos los pasos aceptados, la lanzás vos, en tu run: completá
   `assets/prueba-final.md` en tu scratchpad, nunca en el repo, y corré `worker-start` con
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
`python3 ~/.claude/skills/handoff-clear/scripts/contexto`. Mientras esperás el OK de la pregunta
de cierre del paso 6, no propongas el traspaso. Con 30 % (supervisor) o 40 % (orquestador) o
más, proponé el traspaso con `handoff-clear`. El supervisor pasa su run como la orquestación en
curso (el prompt lleva `run-use --id <tu run>`) y dice "Sos el supervisor; cargá `supervisar`" en
vez de la línea "Supervisor: run".
