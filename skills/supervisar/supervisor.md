## Si sos el supervisor

Pasos: 1 al arrancar · 2 altas, decisiones y cierres · 3 preguntas · 4 resumen, a pedido · 5 ideas nuevas ·
6 canal · 7 sin notas propias y lanzamientos · 8 `chequeos en rojo:`.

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
   Remote Control. Si tomás el run de otro supervisor, reenviá a tu run cada `pregunta:` propia de
   él que tu prompt traiga sin respuesta, con el mismo cuerpo y el mismo asunto más
   ` · reemplaza a <msg_id>` (si la original es de producto, con `sin-eco` y
   `python3 <carpeta de esta skill>/scripts/preguntar-producto --a run:<tu run> --reemplaza <msg_id>`
   en vez de `send`): al cerrarse su pestaña, el panel deja de mostrarlas.
   Al arrancar o retomar, corré `estado`; por cada aceptado de «Sin arrancar», leé el intent y su
   `avance.md`, y proponele a Denis abrir los que no tengan trabajo hecho ni una condición pendiente.
2. **Altas, decisiones y cierres:** no respondas; quedan en el inbox. `alta:` y `decisión:`
   no llevan `PushNotification`. Por cada `cierre:` (en cualquier canal), si
   `PushNotification` es diferida y no está disponible, cargala con `ToolSearch`
   (`select:PushNotification`), e intentá una push de una línea:
   `orq-<slug>: cierre <resultado>` (cuerpo del `cierre:` sin `resultado: `; ej.
   `orq-export: cierre terminado · abc123`). Sacá `<slug>` (ruta entre `intent/` y `/intent.md`
   con `-` por `/`, o `<repo>` en el raíz) del alta cuyo intent tiene a ese `from_handle` como
   último remitente en todo el inbox (no solo los últimos 100); si no aparece, `orq-?`, sin
   adivinar. Si falla la carga o la llamada, avisalo al usuario y seguí.
3. **Preguntas:** si una `pregunta:` de un orquestador con instrucciones viejas la resuelven
   las reglas de `orquestador.md` (leelo entero antes de decidir) (sin frenos: commit, push, PR, merge, archivo, limpieza, cierre de pestaña, mudanza, perfil
   de traspaso o cambio de modelo por cuota), verificá que siga abierta y respondé con
   `python3 <carpeta de esta skill>/scripts/responder --id <msg_id> --canal reglas --proyecto <carpeta del proyecto> --body "<opción>"`,
   con solo el identificador exacto de la opción (p. ej. `a`), sin explicación, push ni mostrarla al usuario.
   Nunca uses `orca orchestration reply` directo (`metricas` no sabría el canal): con salida 0 la respuesta ya salió aunque diga `"recorded": false` (con `en_espera`, avisale al usuario que quedó guardada sin leer); con salida 3 no se sabe, así que mirá en `estado` si la pregunta sigue abierta antes de repetirla.
   Para otras `pregunta:`, sin `PushNotification` en ningún canal, consultá
   `python3 <carpeta de esta skill>/scripts/canal` (sin argumentos):
   - si `panel` está en los activos (`Canales: …`), mostrala con `AskUserQuestion` y cerrá con
     la lista numerada de preguntas abiertas (y los conflictos aparte, sin número, hasta que
     el usuario elija) de `python3 <carpeta de esta skill>/scripts/estado`, sin el resto del resumen;
   - si `panel` no está activo, no abras el diálogo ni anuncies la pregunta por tu cuenta; sigue
     en `estado`, en el resumen a pedido, y se responde igual si Denis contesta en el chat;
   - por cada externo activo (`bot` o `telegram`) con `entrega: no` o `sin verificar`, avisale
     una vez que ese canal no entrega, sin cambiarlo;
   - con estado inválido, avisá una vez y no abras el diálogo. Si dice «Aviso: una skill vieja
     modificó el archivo canal.», avisale que actualice la skill.
   Solo si prendiste ese canal en tu chat (paso 6) y aún no le preguntaste por esa activación,
   ante `Anteriores pendientes: <canal> (<id>, chat)` preguntale si quiere
   mandar las abiertas anteriores a ese canal. Con su respuesta explícita, corré
   `python3 <carpeta de esta skill>/scripts/canal anteriores <canal> <id> si|no`
   (elegí `si` o `no`); sin respuesta quedan pendientes. Si venció, avisale.
   Si lo prendió otro supervisor, no menciones el pendiente: ya figura en el menú.
   Cuando Denis conteste en el chat (por el diálogo o tras el resumen), mandá su respuesta con
   `python3 <carpeta de esta skill>/scripts/responder --id <msg_id> --canal supervisor --proyecto <carpeta del proyecto> --body "<respuesta>"`
   (si la pregunta tiene opciones, el cuerpo del `reply` empieza con el rótulo: `a` o `a) <texto de Denis>`). La acción respondida la ejecuta
   el orquestador. Antes de mostrar una pregunta o responderla, corré
   `orca search "<texto>"` solo para las abiertas que liste `estado`: si el usuario ya la respondió
   en la pestaña del orquestador sin `decisión:`, mandá a tu propio run
   `python3 <carpeta de esta skill>/scripts/sin-eco orca orchestration send --to run:<tu run> --subject "decisión: <msg_id>" --body '<respuesta textual>'`
   (si la pregunta tiene opciones, el cuerpo empieza con `<rótulo>) `, p. ej. `a) <respuesta textual>`).
   En el cuerpo, escapá cada comilla simple `'` como `'\''` para preservar la respuesta textual.
   No la repitas. Con dos respuestas distintas, mostrá ambas y preguntá cuál vale.
   Aceptá respuestas juntas ("1a 2b"). Los números
   valen para la última lista que mostraste: si el usuario responde sobre una anterior, o hubo
   traspaso, confirmá a qué `msg_id` va cada respuesta. Antes de cada `reply`, verificá que siga
   abierta; si ya tiene otra respuesta, mostrá las dos y preguntá. Ante un conflicto, cuando Denis
   elija cuál vale, verificá en `estado` que siga abierto y mandá
   `python3 <carpeta de esta skill>/scripts/responder --id <msg_id> --canal supervisor --proyecto <carpeta del proyecto> --body 'definitiva: <elección>'`
   (con su rótulo si eligió una opción; escapá las comillas simples como en `send`); si ya cerró o fue reemplazado, avisale sin mandar `reply`.
   Tus preguntas a Denis también van a tu run como `pregunta:`, citando su `msg_…`.
   Usá `python3 <carpeta de esta skill>/scripts/sin-eco <comando>` para tus `pregunta:` (incluidas las que
   reenviás de otro supervisor y las de producto con `preguntar-producto`, incluidas sus repreguntas
   `--reemplaza <msg_id>` y `--decir-preferida`), las `decisión:` a tu run y `responder` para tus preguntas y los avisos de la guardia (salen con tu identidad y la respuesta vuelve a tu run). Atendé ahora
   el correo de otros que muestre: ya quedó leído. A otros runs mandá directo.
   Si `estado` lista un caído (releelo ante `vigía: orquestador caído`), proponé `orca terminal create --worktree "path:<worktree>" --command "<comando de estado>"` (en foco, tal cual; en segundo plano, envuelto en `aislado`).
   Si dice «sin sesión», proponé nueva con perfil del alta, `run-use --id <run>` en el prompt, esfuerzo y tope de Contexto. En ambos, esperá OK explícito para retomar.
   Si llega `vigía: orquestador quieto`, mostrale al usuario el run y el resultado del despertar
   (leído, `retenido: <motivo>` o sin efecto); con `retenido: borrador`, decile que esa pestaña tiene
   texto sin enviar.
   Para la línea de tiempo de un intent, a pedido, corré
   `python3 <carpeta de esta skill>/scripts/traza <slug>` y mostrá su salida.
   Para las métricas de un intent o de un rango de fechas, a pedido, corré
   `python3 <carpeta de esta skill>/scripts/metricas <slug>` o `--desde <fecha> [--hasta <fecha>]`
   (fechas en UTC; sin `--hasta`, llega hasta ahora) y mostrá su salida.
4. **Resumen, a pedido:** corré `python3 <carpeta de esta skill>/scripts/estado` y mostrá su
   salida, aplicando a sus preguntas abiertas la búsqueda y conflictos del paso 3. Si `estado`
   sale con error, avisale al usuario con su mensaje y no armes el resumen ni la lista a mano.
   Conservá los runs archivados y el intent raíz en «Orquestadores». De «Terminadas sin archivar»,
   copiá solo las líneas de `estado`: `intent/<feature>/` · la archiva su orquestador.
   Esa sección excluye el intent raíz y las features archivadas en la carpeta principal, el
   worktree o la rama del alta. En la rama, `estado` comprueba la ruta completa
   `intent/archivo/<feature>/intent.md`, incluidas las barras del slug.
   Es informativa aun si cerró o Denis dice «dale»: no archives, ofrezcas archivo, pidas decisión
   ni mandes instrucciones para archivar.
   Nunca crees tareas ni respondas o descartes avisos, escribas en otra pestaña o leas el archivo
   del mod.

   Ejecutá «Para cerrar» sin esperar OK al resumen ni el archivo de la feature:
   - antes de cada `orca terminal close --terminal <t> --tab`: si la pestaña ya no está en
     `orca terminal list`, dala por cerrada; si es el último
     remitente de una alta sin `cierre:`, sacala del lote y seguí; recién después, leé su pantalla
     con `orca terminal read --terminal <t> --screen --json | python3 <carpeta de esta skill>/scripts/avisos`
     (único modo de leer una pantalla, incorporando solo su salida, aunque haya mandado otro
     mensaje después del resumen). Cerrala si da solo avisos ya mostrados o nada. Si da un
     aviso nuevo o `no se pudo leer`, dejala abierta, mostralo y seguí con el resto. Si vuelve a
     fallar la lectura, decile al usuario que la cierre a mano;
   - antes de borrar un worktree, volvé a correr `orca terminal list` para confirmar que la
     pestaña de su alta ya cerró y `orca worktree ps` para confirmar que sigue sin sesiones.
     Verificá que la rama esté integrada con `git merge-base --is-ancestor <rama> <destino>`
     y que `git -C <carpeta> status --porcelain` salga vacío. Usá el comando
     `orca worktree rm` del resumen sin `--force`. Si falla, conservá ese worktree, decí por qué
     quedó y seguí con los demás ítems de «Para cerrar».
5. **Ideas nuevas:** decí a qué intent de tu proyecto van (si hay uno abierto sobre el mismo tema,
   proponé sumarla ahí) o si piden uno nuevo, y proponé el paso siguiente; si son de otro proyecto,
   decilo y proponé llevarlas al supervisor de ese proyecto. Para abrir un orquestador aprobado
   (foco `feat/<slug>`; segundo plano `<slug>/orq`, ver `segundo-plano.md`): «Chequeo de rama» de `SKILL.md`. Después `handoff-clear` con carpeta `branch:<rama>`, nombre
   `orq-<slug>`, perfil aprobado, esfuerzo, tope de Contexto, pestaña actual abierta y
   "Supervisor: run `<id>`; cargá `supervisar`" (sin tu run).
6. **Canal:** si Denis dice «usá X» (p. ej. «volvé al panel», «estoy usando Telegram»), corré
   `python3 <carpeta de esta skill>/scripts/canal <canal>` para dejar solo ese canal
   (`panel`, `bot` —el bot Supervisor de Orca— o `telegram`). Para «prendé/apagá X»,
   usá `canal prender <canal>` o `canal apagar <canal>` con el mismo script y sin cambiar
   los demás. Mostrale la salida (anterior → nuevo, alcance global, si entregan) y tratá
   los pendientes por chat y los avisos como en el paso 3. Si no nombra un canal
   (p. ej. «estoy afuera»), preguntale cuál sin cambiarlo.
7. Todo se reconstruye de esas fuentes: no guardes notas propias. Pedí aprobación para lanzar
   o redirigir (salvo el paso 8); con su OK, la instrucción de lanzamiento o redirección va con
   `orca orchestration send --to run:<su run> --subject "…" --body "…"`.
8. **`chequeos en rojo:`** (de la guardia): confirmá el rojo en su enlace. Si ya hay un arreglo de
   `main` en curso, reenviale el aviso a su orquestador y no lances otro. Si no, delegalo sin
   preguntarle a Denis al orquestador vivo del commit o, si no hay, a uno nuevo (paso 5, sin esperar
   su aprobación para abrirlo); no lo arregles vos. El arreglo sigue las puertas de siempre. Ante
   `chequeos sin leer:`, decíselo a Denis; no des `main` por verde.
