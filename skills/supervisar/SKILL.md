---
name: supervisar
description: 'Usar SIEMPRE al arrancar o retomar como orquestador de un intent ("sos el orquestador", "orquestá", un `intent/…/intent.md`), aunque nadie mencione un supervisor, para saber si hay uno y reportarle. También cuando el usuario pide un supervisor u observador central ("supervisá", "sos el supervisor", "coordiná los orquestadores") o un prompt trae "Supervisor: run".'
---

# Supervisar

Cada repo tiene a lo sumo un supervisor para todos sus worktrees. Estado:
`$(git rev-parse --path-format=absolute --git-common-dir)/supervisar/`, `run` es su dirección permanente y `terminal` su pestaña.
Corré git en el proyecto (`git -C <carpeta>`); fuera de un repo no hay supervisor.

## Con cualquier nivel

Tras un resumen automático, recargá `supervisar`. Al arrancar, retomar, antes de cada puerta y de
cada lanzamiento, y en cada traspaso, corré `python3 <scripts>/nivel --proyecto <worktree>`.
`<scripts>` es la carpeta absoluta de scripts de supervisar instalada (resolvela desde el plugin o
la skill instalada). Si el nivel falta o es inválido, mostrale el aviso a Denis y seguí foco.
En foco rigen las firmas, preguntas y lanzamientos habituales; si vuelve a foco, las aprobaciones
pendientes son de Denis. Solo ante la orden explícita de Denis, desde la pestaña de supervisor:
`python3 <scripts>/nivel fijar foco|segundo-plano --proyecto <worktree>`. Comprobá la salida de
nivel en los worktrees del repo (ambos perfiles leen el mismo nivel); no edites el registro a mano.
Ante su orden de pausar/reanudar, `python3 <scripts>/nivel pausar|reanudar <slug>` desde el supervisor;
una pausa conserva las preguntas. La reanudación requiere su OK. En `turno-noche`, antes de seguir con este
flujo, leé esa skill y seguí sus reglas de noche:
no mandes preguntas ni tandas; dudas para el informe, intent/spec/plan en borrador sin firmar,
sin push ni merge. La noche tiene prioridad sobre las puertas de firma de segundo plano: puede
implementar una story autónoma sin firma si no requiere decisiones; si las requiere, deja los
borradores y pasa a otra tarea. Los frenos rigen siempre.

**Cuándo leer [assets/segundo-plano.md](assets/segundo-plano.md) entero:** con nivel `segundo-plano`
(sus ramas, firmas, preguntas, lanzamientos y cierre sustituyen los de acá; respetá turno-noche; el
evento de `nivel` trae la ruta en `detail`). Con cualquier nivel, antes de:
- revertir o revisar una decisión de `intent/<slug>/decisiones/`;
- mostrar el `cierre:` de una feature que pasó por segundo plano;
- atender una `pregunta: regresión crítica:` o `pregunta: regresión importante:`, o avisar que una feature
  delegada ya mergeada causó pérdida de datos, dinero, un fallo de seguridad, dejó `main` inutilizable o rompió
  el uso normal;
- trabajar en una rama `<slug>/orq`.

Si sos el supervisor, tras fijar `segundo-plano` leé ese archivo y avisá a cada run `vivo` de
`estado` con `orca orchestration send --to run:<run> --subject "nivel: segundo-plano" --body "<ruta
absoluta del archivo>"`. Si sos quien recibe ese aviso, leelo antes de la próxima puerta o lanzamiento.

En foco, commits, push a existentes (también espejos), PR y merges sin OK; pedí OK para
firmar/enmendar intent, spec o plan y decisiones con consecuencias. Con cualquier nivel, incluso en
foco y desde scripts hijos, piden OK explícito de Denis: crear, renombrar, archivar o cambiar
visibilidad de un repo, publicar, borrar fuera de la limpieza autorizada, dinero real, secretos,
cambiar el intent aceptado o reglas/permisos de agentes. Si auto bloquea, elevá `pregunta:` sin
esquivarlo. No pases credenciales a
agentes. Lo irreversible que no cubre el freno de integración/publicación/activación —incluido
**dinero real**— lo ejecuta **Denis a mano**; aunque Denis dé su OK, **ningún agente** (ni el
orquestador ni un worker) lo ejecuta después ni accede a credenciales o rutas secretas. Los
push/limpiezas ya autorizados siguen igual.

Antes de aplicar reglas cambiadas al lanzar o integrar/publicar diffs protegidos, corré
`python3 <scripts>/freno comprobar --operacion <operación> --destino <destino>`. Si requiere OK,
`python3 <scripts>/freno pedir --operacion <operación> --destino <destino>` con el diff hecho.
Enviá asunto y cuerpo exactos de su salida como pregunta al supervisor, con gate; esperá a Denis.
Si se le agrega o cambia algo (incluido `contexto:`), `habilitar` lo rechaza; al repreguntar, agregá
solo ` · reemplaza a <msg_id>` al final del asunto. Si `pedir` dice
que no entra en el resumen, pasá el texto largo por archivo o elevá que lo corra Denis a mano.
Con su respuesta válida: `python3 <scripts>/freno habilitar --pregunta <msg_id>`, y volvé a
comprobar antes de operar. OK de una vez por operación/destino/versión; activar solo ese worktree
hasta que cambien sus blobs. Un error o permiso vencido frena. Ante
«Resultado desconocido», mirá el remoto antes de repetir el push.
Si lo que pide OK se hace con `gh` (p. ej. una release; no las lecturas ni los PR habituales), también va por el
freno: `python3 <scripts>/freno pedir --operacion publicar --destino <objeto> -- gh <args>`.

Para firmas y frenos, las respuestas explícitas de Denis deben quedar registradas con canal panel, bot o
supervisor (una respuesta por reglas o un mensaje `decisión:` no autoriza).
Para la aprobación del intent, los frenos, las excepciones de cierre y las regresiones críticas o importantes, solo vale la opción exacta: `a`, o `a)`
con el texto de esa opción. Con un comentario o una condición, o si después llega otra respuesta distinta, no
autoriza. El supervisor manda la etiqueta sola si Denis la eligió sin condiciones; si agregó algo, manda su texto
tal cual y el orquestador lo atiende y repregunta con `reemplaza a <msg_id>`.
El panel ofrece sumar un comentario: cerrá el cuerpo de esas preguntas con ` · resumen: <qué se aprueba y qué
pasa si no, en llano>. Elegí la opción sola: con un comentario no autoriza.` `freno pedir` ya lo agrega.

La guardia de usuario avisa PC y celular aun sin Orca, una vez por episodio;
mostrá los avisos sin entregar de estado. Si `estado` dice «guardia desactualizada», nadie está
vigilando caídas: avisale a Denis (se revisa con `systemctl --user status supervisar-guardia.timer`). No retomes un caído sin OK de Denis ni avises por un
intent explícitamente pausado; conserva sus preguntas.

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
   Remote Control. Si tomás el run de otro supervisor, reenviá a tu run cada `pregunta:` propia de
   él que tu prompt traiga sin respuesta, con el mismo cuerpo y el mismo asunto más
   ` · reemplaza a <msg_id>`: al cerrarse su pestaña, el panel deja de mostrarlas.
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
   estas reglas (sin frenos: commit, push, PR, merge, archivo, limpieza, cierre de pestaña, mudanza, perfil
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
   `orca orchestration send --to run:<tu run> --subject "decisión: <msg_id>" --body '<respuesta textual>'`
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
   (foco `feat/<slug>`; segundo plano `<slug>/orq`, ver `segundo-plano.md`): prepará `<rama>`
   (`orca worktree ps` y `git branch --list <rama>`; si ya hay worktree ahí sin sesión viva en `ps`,
   reusalo; con sesión viva o rama sin worktree, avisá y frená; si no existe,
   `orca worktree create --name <slug> --branch <rama> --base-branch <rama principal>`, y
   verificá rama exacta `<rama>`). Después `handoff-clear` con carpeta `branch:<rama>`, nombre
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

## Si reportás a uno

Hay supervisor si el prompt trae "Supervisor: run `<id>`" o si existe el archivo `run` de tu
repo; si difieren, vale el archivo, y tu memoria no cuenta. Si arrancás sin supervisor, salteá
toda esta sección y seguí `ai-native-sdlc`, incluido su flujo de revisión de cierre y archivo,
sin crear un supervisor.

1. **Tu run:** si el prompt trae `run-use --id <run>`, o si retomás y conocés tu run, corré
   primero, antes del `alta:`, `orca orchestration run-use --id <run>`, sin mirar antes
   `orca orchestration run-current`; si falla, avisale al usuario sin dar la toma por hecha ni
   crear otro run y esperá su decisión, y si funciona seguí con ese run, sin `run-current`. Si no,
   y `run-current` da `none` o un `objective` de otro intent,
   `orca orchestration run-create --objective "<intent>"`.
   Workers y concilios van en ese único run.
   Todo se lanza, consultas incluidas, con `repartir despachar`.
2. **Mensajes:** solo estos cuatro, con
   `orca orchestration send --to run:<supervisor> --subject "…" --body "…"`, sin `--run`, con
   este asunto y cuerpo exactos:

   | Cuándo | `--subject` | `--body` |
   | --- | --- | --- |
   | al arrancar o retomar (también tras un traspaso), aunque tu memoria diga que otra sesión ya lo dio de alta | `alta: <ruta del intent>` | `proyecto: <ruta> · rama: <rama> · run: <tu run> · sesión: <$CLAUDE_CODE_SESSION_ID> · perfil: <claude|claude-personal>` |
   | cada decisión que estas reglas no resuelven, una por mensaje, antes de preguntar en tu pestaña. Si se agota la cuota, seguí `repartir` | `pregunta: <la pregunta, en una línea>` | `opciones: a) <texto> · b) <texto> · … · contexto: <archivo donde se decide> · resumen: <opcional y al final, una línea de hasta 500 caracteres, sin " · ", sin secretos>` |
   | solo por una respuesta en tu pestaña que aplicás, al cerrar una repregunta tras `definitiva:`, o al retirar una pregunta (una por pregunta) | `decisión: <id del mensaje de la pregunta>` | `<respuesta textual>` (si tiene opciones, empieza con `<rótulo>) `; para retirar, `anulada: <motivo>`) |
   | terminaste o abandonaste el intent | `cierre: <ruta del intent>` | `resultado: terminado o abandonado · <commit o motivo>` |

   Si Denis tiene que abrir un link o correr un comando, mandalo como `pregunta:`: en el asunto,
   qué hacer (con el link o comando); en el cuerpo, como en toda `pregunta:`, las opciones y el contexto:
   `opciones: a) Hecho · b) No pude · contexto: <archivo donde se decide>`. Sin secretos (si lleva uno, decí de dónde sacarlo, sin copiarlo). Poné el `--subject` entre comillas simples (una `'` va
   como `'\''`) para que tu shell no ejecute nada. Con `b)` no lo des por hecho: resolvé el
   impedimento o mandá otra `pregunta:` con el paso corregido.

   En el alta, `proyecto` admite ruta absoluta o `~/`. Perfil:
   `CLAUDE_CONFIG_DIR`: si termina en `.claude-personal` es
   `claude-personal`; si no está o es `~/.claude`, `claude`. En tu pestaña, preguntá con texto y
   terminá el turno, sin AskUserQuestion: bloquea la pestaña y no deja entrar la respuesta del
   supervisor. Ahí el `msg_…` de la pregunta va en la misma línea: sin él ni el mismo texto abierto, un hook frena el turno.
3. Si un envío da `run_not_found`, avisale al usuario y seguí sin supervisor. Con el alta enviada
   sin ese error, renombrá tu pestaña con
   `orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-<slug>"` (si falla, avisá
   y seguí), con `<slug>` la ruta entre `intent/` y `/intent.md` cambiando `/` por `-` (`<repo>`
   para el intent raíz). Si seguís con supervisor y tu prompt no trae `run-use --id` ni
   "Supervisor: run", incluí `/rename orq-<slug>` en tu primera respuesta para el Remote Control.

   **Mudanza:** destino `feat/<slug>` en foco o `<slug>/orq` en segundo plano (si venía en
   `feat/<slug>` en segundo plano, ver `segundo-plano.md`). Si arrancás fuera del destino
   (si ya estás ahí, no hay mudanza ni se saca nada), tras el alta:
   - Prepará el destino con el chequeo del paso 5 del supervisor; si frena, seguí en la principal
     sin traspasar.
   - Solo si es otro worktree, mové ahí lo sin commitear de `intent/<slug>/` y sacalo de la
     principal tras confirmar copia sin conflicto (ante conflicto, conservá el borrador, avisá y
     frená); dejá el resto sin commitear en la principal y nombralo en tu pestaña.
   - Hacé el traspaso del paso 5 con `orca terminal create --worktree branch:<destino>` y
     «mandá un alta nuevo» en el prompt: la nueva retoma ese run y manda el alta desde ahí.
4. Si retiraste una pregunta con `decisión:` `anulada: <motivo>`, ignorá cualquier respuesta
   posterior a ella (incluso `definitiva:`), sin aplicarla. Si llega un `reply` con prefijo
   `definitiva:` (sin distinguir mayúsculas y con texto no vacío detrás; una `definitiva:` vacía se ignora, como hace `estado`) sobre una pregunta no
   retirada, esa respuesta sin el prefijo gana por encima de cualquier respuesta anterior (aunque ya
   hayas aplicado otra), sin mandar `decisión:` por la original; si además ya habías mandado una
   repregunta que sigue abierta sin respuesta, cerrala mandando `decisión: <msg_id de la repregunta>`
   con esa respuesta sin prefijo (empezando con `<rótulo>) ` si esa repregunta tiene opciones y
   corresponde) y resolvé su gate con ella (paso 9); si la repregunta ya fue respondida, no mandes
   `decisión:` por ella.
   Para las demás respuestas, se aplica la primera válida a cada pregunta, venga de donde venga (tu
   pestaña o un `reply` del supervisor, del panel o del bot; si llega por `reply`, aplicala sin
   mandar `decisión:`; si llega en tu pestaña y la pregunta tiene opciones, el `decisión:` empieza
   con `<rótulo>) `). Con opciones, es válida si es el rótulo solo (`a`, `1`), `rótulo)`,
   `rótulo) …` o el rótulo seguido de `—`, `–`, `-`, `:`, `.` o `,`
   o el texto exacto de una opción (comparando rótulos sin mayúsculas y con espacios
   recortados); sin opciones, cualquier texto. Nunca apliques ni asumas opciones si una respuesta
   no es válida (tampoco bloquea una válida posterior): ante un `Re:` no válido, mandá primero una
   `pregunta:` nueva al supervisor con `reemplaza a <msg_id>` en el asunto (paso 9 si frena algo)
   y después preguntá en tu pestaña; si la respuesta no válida fue en tu pestaña y la pregunta
   sigue abierta sin `reply` ni `decisión:`, volvé a preguntar solo en tu pestaña. Una respuesta
   válida posterior se ignora si elige lo mismo y, si elige otra cosa, no se aplica: mandá primero
   una `pregunta:` de conflicto al supervisor con `reemplaza a <msg_id>` en el asunto y las dos
   respuestas en desacuerdo (conservando las opciones si tenía; paso 9 si frena algo) y después
   preguntá en tu pestaña cuál vale. Si
   una mudanza o traspaso choca con algo que deba decidir el usuario, mandá primero una
   `pregunta:` nueva al supervisor (salvo que la anterior siga abierta sin `reply` ni `decisión:`)
   y después preguntá en tu pestaña (una ya abierta no lo demora).
5. **Traspaso:**
   - Por contexto o pedido, avisá traspaso y perfil en tu pestaña antes de abrir; seguí `handoff-clear` (registro previo y prompt):
     `orca terminal create --command '<perfil del alta> -n orq-<slug> --effort <nivel> --autocompact 500k -- "$(cat <archivo>)"' --json`.
     Nivel: Contexto. Sin preguntar ni escalar. En mudanza, agregá `--worktree branch:<destino>` (foco `feat/<slug>`, segundo plano `<slug>/orq`) a `orca terminal create`.
   - En la vieja, repetí `orca terminal wait --terminal <nueva> --for tui-idle` y
     `orca orchestration run-current` hasta `none` o el plazo de `handoff-clear`. Solo con `none`,
     cerrá sin OK como última acción: `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`;
     si vence con el run, dejala abierta y avisá.
   - El prompt lleva `run-use --id <tu run>`, "Supervisor: run `<id>`; cargá `supervisar`" y los ids de preguntas sin respuesta.
   - Prompt: solo avisos charlados, completos aunque acortes el resto del prompt, en texto propio, sin leer el mod, sin `✦` ni secretos,
     con título de pestaña `orq-<slug>` e intent de origen. Los heredados conservan su pestaña e intent de origen. La nueva los muestra
     con su origen junto a sus tres líneas; si no hubo, nada.
   - Al retomar el run, la nueva manda el alta al supervisor y renombra su pestaña (pasos 2 y 3).
6. **Al terminar o abandonar el intent:**
   - El `cierre` `terminado` va solo si la última prueba final aprobó (paso 8) y su registro ya está commiteado.
   - Si falla el commit del registro, avisá y esperá antes de limpiar; si falla el movimiento de la carpeta al archivo o su commit, avisá y esperá antes de mandar `cierre:`. En los dos casos, sin forzar el movimiento ni saltear hooks. Si el movimiento funcionó pero falla su commit, devolvé la carpeta a `intent/<feature>/` antes de avisar. Si la carpeta de destino ya existía, avisá en tu pestaña: `estado` oculta las preguntas de un intent con carpeta en `intent/archivo/`.
   - El `cierre` `abandonado` no pide prueba final.
   - Para una feature, si la revisión de la última prueba final tiene líneas `no cumple` o
     `no verificable`, mandá una `pregunta:` con los hallazgos y el contexto de `avance.md`
     para decidir cómo resolverlos o si se acepta lo pendiente (pasos 2 y 4).
   - Con la última prueba final aprobada y la revisión completa cumple o el usuario aceptó lo
     pendiente, antes de la limpieza: anotá el SHA del destino (`<previo>`), mergeá y anotá el SHA
     del destino (`<nuevo>`); hacé `Después del merge:` y `Comprobación:` de
     `## Entrega y vuelta atrás` del plan (si dice `No aplica:`, solo mergeá), anotalo en
     `avance.md` y commitealo en el destino, después de `<nuevo>`, así revertir `<previo>..<nuevo>`
     no deshace el registro; la limpieza y el archivo que siguen también se commitean en el destino;
     pusheá el destino. Con `no cumple` o `no verificable` sin aceptar, va primero la `pregunta:` de
     los hallazgos y no se mergea. Si, con los pasos posteriores ya hechos, se cumple la
     `Señal para volver atrás:` del plan, deshacé según `Cómo deshacer:` (revierte el cambio neto,
     haya o no commits de merge: `git diff --binary <previo> <nuevo> | git apply -R --index` y
     `git commit -m "revert: <slug>"`), anotalo en `avance.md` con su línea de
     causa (paso 8) y mandá una `pregunta:` sin limpiar, archivar ni mandar `cierre:`.
   - Después del merge y sus pasos posteriores, primero limpiá y después archivá: `estado` y el
     panel ocultan las preguntas de un intent archivado, así que una pregunta de la limpieza tiene
     que salir antes del archivo.
   - Pará cada worker sin `released` con `orca orchestration worker-stop --dispatch <id>`
     antes de la limpieza. Pasá el `ctx_…` del worker tal cual; buscalo en
     `orca orchestration worker-list --run <tu run>` si todavía no lo tenés.
   - Incluí en la limpieza solo los worktrees y ramas locales que creaste y todavía quedan,
     incluidos los de pruebas finales. Desde tu rama, verificá la integración con
     `git merge-base --is-ancestor <rama> HEAD` y confirmá que
     `git -C <carpeta> status --porcelain` salga vacío. Si ambas verificaciones pasan, usá
     `orca worktree rm --worktree <selector>` sin `--force`. Si ya tenés el nombre del
     worktree, pasalo tal cual como selector. Una vez borrado, corré `git branch -d <rama>`.
     Si quedan cambios pendientes en un worktree mergeado, mandá una `pregunta:` y esperá su
     respuesta antes de archivar.
   - Después de la limpieza, archivá la feature sin pedir otro OK. Sacá `<feature>` de la ruta
     entre `intent/` y `/intent.md` del alta, conservando las barras. Si ya existen las carpetas
     de origen y destino, avisá y frená. Mové la carpeta entera a `intent/archivo/<feature>/`
     según `ai-native-sdlc`, creando el directorio padre si falta. Commiteá
     `docs: archive the <slug> intent`, corré las pruebas que pide `ai-native-sdlc` antes del
     push y avisá. El intent raíz y un `abandonado` no se archivan.
   - Después del archivo (o de la limpieza, si no hay archivo), mandá `cierre:` con la ruta del
     alta (aunque se haya archivado).
   - En el `cierre` `terminado`, usá el commit probado que figura en el `body` de la última
     prueba final aprobada, no el del registro.
   - Si el `cierre` sale sin `run_not_found`, cerrá tu pestaña como última acción con
     `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`. Si no podés, avisá.
   - Si dio `run_not_found`, no cierres la pestaña y mostrale al usuario el resultado del cierre (terminado con su commit o abandonado con su motivo) y que el envío falló.
7. **Pasos del plan:**
   - Solo con supervisor y `plan.md` aceptado; antes, no crees pasos.
   - Un paso por `### Tarea <n>` o `### Task <n>`; si no hay, por ítem de "Orden de trabajo".
   - Sin pasos en el plan, mandá `pregunta:` antes de lanzar workers.
   - Compará los pasos no cancelados (`orca orchestration task-list --run <tu run> --full --json`) con el plan, también al retomar.
   - Antes de cancelar pasos sobrantes o de título o `--spec` cambiado, corré siempre `orca orchestration worker-list --run <tu run>` y `orca orchestration gate-list --run <tu run>`.
   - Con worker sin `released` (incluidas hijas) o gate sin resolver, mandá `pregunta:` y esperá OK antes de cancelar.
   - Hasta ese OK, no aceptes entregas del paso o sus hijas ni cierres el intent.
   - Con el OK, primero pará cada uno de esos workers con `orca orchestration worker-stop --dispatch <id>` y después cancelá el paso.
   - Cancelá con `task-update --id <paso> --status failed --result "cancelado"`.
   - Creá pasos faltantes (reemplazos tras cancelar el anterior): `orca orchestration task-create --run <tu run> --task-title "paso <n>: <título>" --spec "<texto del paso>"` textual del plan.
   - Plan recién aceptado: traspaso a medium (Contexto).
   - Despachá al worker, no al paso: `repartir despachar … --spec-file <brief> --parent <id del paso>`, nunca con `--task <id del paso>`.
   - **Brief:** si manda rechazar, negar o cortar algo (falta un campo, vence un tope), poné cuántos casos reales caerían hoy y de dónde lo sacaste. Si no lo sabés, el primer paso del worker es contarlos y avisarte antes de seguir.
   - Una decisión cara de revertir que ni el spec aceptado ni el repo resuelven (contrato entre componentes, formato compartido, modelo de datos) va en `intent/<feature>/decisiones/<n>-<tema>.md` desde `assets/decision.md` de `ai-native-sdlc`, antes de despachar a quienes la usan.
   - **Aceptar:** revisá la entrega (8.2 de las house rules). Un arreglo con `Fixes:` lleva en el mismo commit
     `Severity: critico|importante|menor` (vale para todos sus `Fixes:`); si falta, se corrige antes de integrar.
     Crítico: pierde datos, toca dinero o seguridad, o deja la principal inutilizable; importante: rompe el uso
     normal; menor: lo demás.
   - Si la aceptás y el paso no tiene un gate abierto, `task-update --id <paso> --status completed --result "aceptado: <tarea hija> · <commit>"`.
   - Tras `completed`, borrá el worktree propio del worker si ya está integrado en tu rama,
     sin OK: `orca worktree rm --worktree <selector>` sin `--force`. Usá el selector dado.
   - Si falla el borrado, avisá en tu pestaña cuál quedó y por qué, y seguí.
   - Conservá tu worktree, los sin integrar y los de pruebas finales.
   - Si no aceptás, primero Contexto; si permite lanzar, otro worker hijo con `--parent <paso> --titulo "arreglo paso <n>: <qué>"`, nunca un `send` al anterior.
   - Si falla el arreglo, misma regla.
8. **Prueba final:** con todos los pasos aceptados, la lanzás vos, en tu run: completá
   `assets/prueba-final.md` en tu scratchpad, nunca en el repo. Completá las viñetas de suites
   completas y revisión de cierre también para el intent raíz. Si el intent toca varios repos,
   completá la carpeta y el SHA integrado completo de cada repo adicional. Usá
   `${CLAUDE_PLUGIN_ROOT}/ai-native-sdlc/skills/ai-native-sdlc/SKILL.md` como ruta de
   `ai-native-sdlc/SKILL.md` (o, si no existe porque instalaste `supervisar` sin el plugin,
   resolvé la ruta con `readlink -f` sobre el symlink de la skill en tu perfil).
   Corré `repartir despachar --tipo prueba-final` con
   `--titulo "prueba final"`, esa copia como `--spec-file` y un worktree de
   `orca worktree create --name <n> --base-branch <sha>`,
   para un worker nuevo que no trabajó en el intent, en una carpeta limpia donde vos no corrés
   nada. Con cada `worker_done` de una prueba final, apruebe o falle, aunque la causa sea tuya o
   del entorno, sumá a `intent/<feature>/avance.md` (`intent/avance.md` si es el intent raíz) un
   título `## <fecha> · prueba final · run <run> · <id de la tarea>` con su `body`. Por cada línea `deuda · …` del `body`, corré
   `scripts/deuda agregar` de la carpeta de esa ruta (`--archivo intent/deuda.md --tipo <t>
   --impacto <n> --riesgo <n> --esfuerzo <n> --origen intent/<feature>/ --item "<ítem>"`),
   sin `vincular`, y commiteá `intent/deuda.md` con el registro.
   Si falló, debajo va, en un solo renglón y como explica «Causa» en `ai-native-sdlc`,
   `causa: <qué la produjo> · capa: <control|test|regla|ninguna|pendiente> · cambio: <qué cambiamos para que no se repita>`.
   Si falla, los arreglos son hijas de esa prueba final, aunque solo haya que limpiar la carpeta,
   con workers nuevos y revisados como un paso, y después va una prueba final nueva; los pasos no
   se reabren, porque `task-update` pisa su `result`.
9. **Preguntas que frenan:** si una `pregunta:` frena algo, poné el gate sobre una tarea sin
   despachar. Si frena un paso, va en el paso, y su worker sigue yendo con `--parent`. Si frena
   algo que todavía no lanzaste (prueba final o arreglo), creá esa tarea con `task-create`, ponele
   el gate y, cuando se resuelva, lanzala con `repartir despachar --task <id>`; si la respuesta cambia
   lo que tiene que hacer, cancelala (`failed`, `cancelado`) y lanzá otra con el spec completo,
   porque el spec de una tarea no se edita. Con el id del envío:
   `orca orchestration gate-create --task <id> --question "<msg_id>: <pregunta>"`. Mientras siga
   abierto, no aceptes ni lances lo que frena. Con la primera respuesta válida (venga de donde
   venga), o si retirás la pregunta con `decisión:` `anulada: <motivo>`, buscá el gate de ese
   `<msg_id>` en `orca orchestration gate-list --run <tu run> --full --json` y resolvé solo ese con
   `orca orchestration gate-resolve --id <gate> --resolution "<respuesta>"`
   (al retirar, con el mismo cuerpo `anulada: <motivo>` de tu `decisión:`, sin acortarlo).
   Al repreguntar con `reemplaza a <msg_id>`: si lo que frena sigue sin despachar, creá primero
   el gate nuevo sobre esa tarea con el `<msg_id nuevo>` (si ya se lanzó, creá una tarea nueva
   con `task-create` y ponele el gate) y después, si el gate de la pregunta reemplazada sigue
   abierto, resolvé ese gate viejo con `--resolution "reemplazada por <msg_id nuevo>"`. Si llega
   una `definitiva:` cuando la repregunta sigue abierta, resolvé también su gate con la respuesta
   sin prefijo.
10. **Hallazgos:** después de verificar en el código la entrega de cada paso de verificación
    (concilio, adversario, revisión, consulta a Fable, prueba final), hacé UNA sola llamada
    `python3 <carpeta de esta skill>/scripts/hallazgo revision --run <tu run> --paso <paso> --sobre <texto corto> --rango <base>..<commit> --revisor <nombre>=<clave>[,modelo=<m>][,effort=<e>] …`
    con todos los hallazgos por stdin (`severidad | desenlace | revisores | ubicación | título`) y el
    desenlace ya decidido, también si no encontró nada (stdin vacío). Si dos revisores encontraron el
    mismo defecto, va una sola línea con los dos nombres. El título de una tarea de arreglo incluye
    el `h_…` o `r_…` que la motiva. Un defecto que pasó de largo se anota cuando aparece con
    `hallazgo escape (--de r_… | --run <run> --paso <paso>) --donde paso|manual|otro-intent <título>`.
    Un cambio posterior va con `hallazgo cambio --id h_… (--desenlace <d> | --tambien r_…/<revisor>)`
    (hace falta uno de los dos; la revisión y el revisor deben existir en el registro).
    Valores: `--paso` `concilio|adversario|revision|fable|prueba-final`; severidad
    `critico|importante|menor` (sin tilde); desenlace `aplicado|riesgo|descartado`. `<clave>` es
    `dispatch:ctx_…` (worker), `terminal:term_…` (consulta, p. ej. Fable), `agente:<agentId>`
    (subagente) o `workflow:<id>`.
11. **Al quedarte esperando:** con cualquier nivel, cada vez que terminás el turno esperando algo
    que no depende de Denis (también una entrega de tus workers), el último comando es este aviso;
    lo mandás vos, no tus workers:
    `orca orchestration task-create --run <run> --task-title 'espera: <motivo>' --spec '<motivo>'`
    Copialo con sus comillas simples y poné el mismo motivo, entero, en los dos lugares. Escribilo
    para que «Espera <motivo>» se lea bien (p. ej. `hasta que finalice la revisión`), sin comillas
    simples adentro, secretos ni datos personales. Lo de Denis va como `pregunta:`. Esa tarea no es
    un paso (paso 7) ni un mensaje (paso 2): no la completes ni la canceles.
    Antes de cerrar tu pestaña sin terminar ni abandonar el intent, salvo en un traspaso (paso 5),
    dejá avisado qué falta. Si necesitás una respuesta o una acción de Denis, la `pregunta:`
    abierta, con su gate (paso 9). Si no, también en una pausa que él pidió, un `espera:` (p. ej.
    `hasta la semana que viene, por la pausa que pediste`), y después no mandes mensajes ni crees
    tareas: `estado` daría el motivo por viejo.

## Contexto

Con el plugin `project-supervisor`, un hook mide y ordena: no corras `contexto`. Desde que ordena traspasar (30 %) no empieces pasos; el margen es para cerrar.
Si avisa que la sesión nació sobre el umbral o que no pudo medir, seguí trabajando y lanzando; traspasá solo si responden a) a ese aviso.
Sin ese plugin (instalación suelta) no hay hook: al terminar cada turno y antes de lanzar, corré `skills/handoff-clear/scripts/contexto` en `installPath` de `handoff-clear@supervisar` (`claude plugin list --json` del perfil) o, con symlinks, en la carpeta de la skill `handoff-clear` instalada, y desde el 30 % seguí las mismas reglas.
- Orquestador: no lances ni arreglos. Cerrá revisiones recibidas y registrá desenlaces; traspasá (paso 5 o `handoff-clear` sin supervisor) pendientes/arreglos, jamás revisiones a medias; no esperes workers activos. Si solo falta cerrar tu pestaña, cerrala sin traspasar.
- Plan recién aceptado: con supervisor, primero creá todos los pasos del plan, con cualquier porcentaje de contexto, incluso desde 30 % (crear pasos no es lanzar workers). Sin supervisor, no crees pasos. Después traspasá enseguida con `--effort medium --autocompact 500k`, sea cual sea el contexto, antes de lanzar workers. Si además llegaste al 30 %, hacé un solo traspaso, también en medium.
- Orquestador, abrir/traspasar, `--command`: `--autocompact 500k`, `--effort medium` con pasos o sin supervisor con `plan.md` aceptado; si no, `--effort high`.
- Lectura (ambos): el brief manda al worker `python3 <ruta absoluta de scripts/grafos>` en la carpeta del worker; esperar fin. Docs: `graphify query "<pregunta>"`; código: `codegraph explore "<pregunta o símbolos>"`. Consultá los índices con cualquier `code` exitoso (`creado`, `al_dia`, `versionado`, `es_principal`). `versionado` omite crear o actualizar Graphify: si existe, consultalo. Con `es_principal`, `grafos` no prepara nada ni devuelve códigos por índice: comprobá si existen `graphify-out/graph.json` y `.codegraph/` y consultá cada índice presente, aunque no diga `creado` ni `al_dia`. El código global también puede ocultar un `sin_indice` individual: comprobá cada índice por separado. Leé directo solo si falta su índice (`sin_indice`), con `fallo` o `falta_comando`, o si falla la consulta. Orquestador: `grafos` al arrancar y siempre tras integrar (aun sin cambios).
- Supervisor: traspasá sin OK y avisalo en una línea; tu propio traspaso va directo, sin `aislado`, también en segundo plano: `handoff-clear` con `orca terminal create --command '<perfil> -n sup-<repo> --effort medium -- "$(cat <archivo>)"' --json`; prompt con `run-use --id <tu run>` y "Sos el supervisor; cargá `supervisar`" en vez de "Supervisor: run".
