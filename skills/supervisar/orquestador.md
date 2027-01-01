## Si reportás a uno

Pasos: 1 tu run · 2 mensajes · 3 nombre de la pestaña y mudanza · 4 respuestas · 5 traspaso ·
6 al terminar o abandonar el intent · 7 pasos del plan · 8 prueba final · 9 preguntas que frenan ·
10 hallazgos · 11 al quedarte esperando.

1. **Tu run:** si el prompt trae `run-use --id <run>`, o si retomás y conocés tu run, corré
   primero, antes del `alta:`, `orca orchestration run-use --id <run>`, sin mirar antes
   `orca orchestration run-current`; si falla, avisale al usuario sin dar la toma por hecha ni
   crear otro run y esperá su decisión, y si funciona seguí con ese run, sin `run-current`. Si no,
   y `run-current` da `none` o un `objective` de otro intent,
   `orca orchestration run-create --objective "<intent>"`.
   Workers y concilios van en ese único run.
   Todo se lanza, consultas incluidas, con `repartir despachar`. Al crear una rama para un adversario, un revisor, una prueba final o un ensayo, anotá en `avance.md` su nombre exacto y para qué es.
2. **Mensajes:** solo estos cuatro, con
   `orca orchestration send --to run:<supervisor> --subject "…" --body "…"`, sin `--run`, con
   este asunto y cuerpo exactos:

   | Cuándo | `--subject` | `--body` |
   | --- | --- | --- |
   | al arrancar o retomar (también tras un traspaso), aunque tu memoria diga que otra sesión ya lo dio de alta | `alta: <ruta del intent>` | `proyecto: <ruta> · rama: <rama> · run: <tu run> · sesión: <$CLAUDE_CODE_SESSION_ID> · perfil: <claude|claude-personal>` |
   | la `pregunta:` | «Formato de una pregunta» de `SKILL.md` | «Formato de una pregunta» de `SKILL.md` |
   | solo por una respuesta en tu pestaña que aplicás, al cerrar una repregunta tras `definitiva:`, o al retirar una pregunta (una por pregunta) | `decisión: <id del mensaje de la pregunta>` | `<respuesta textual>` (si tiene opciones, empieza con `<rótulo>) `; para retirar, `anulada: <motivo>`) |
   | terminaste o abandonaste el intent | `cierre: <ruta del intent>` | `resultado: terminado o abandonado · <commit o motivo>` |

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
   - Prepará el destino con el «Chequeo de rama» de `SKILL.md`; si frena, seguí en la principal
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
   `pregunta:` nueva al supervisor con `reemplaza a <msg_id>` en el asunto (si la original es de
   producto, usá `python3 <carpeta de esta skill>/scripts/preguntar-producto --a run:<supervisor> --reemplaza <msg_id>`
   en vez de `send`, agregando `--decir-preferida` si Denis preguntó «¿vos qué harías?»; paso 9 si frena algo)
   y después preguntá en tu pestaña; si la respuesta no válida fue en tu pestaña y la pregunta
   sigue abierta sin `reply` ni `decisión:`, volvé a preguntar solo en tu pestaña (si es de producto y
   preguntó «¿vos qué harías?», antes de contestarle mandá esa misma repregunta con `--decir-preferida`). Una respuesta
   válida posterior se ignora si elige lo mismo y, si elige otra cosa, no se aplica: mandá primero
   una `pregunta:` de conflicto al supervisor con `reemplaza a <msg_id>` en el asunto y las dos
   respuestas en desacuerdo (conservando las opciones si tenía; si la original es de producto,
   `preguntar-producto --reemplaza <msg_id> --resumen '«<respuesta 1>» y «<respuesta 2>»'`; paso 9 si frena algo) y después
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
   - Si falla el commit del registro, avisá y esperá antes de limpiar; si falla el movimiento de la carpeta al archivo o su commit, avisá y esperá antes de mandar `cierre:`. En los dos casos, sin forzar el movimiento ni saltear hooks. Si el movimiento funcionó pero falla su commit, devolvé la carpeta a `intent/<feature>/` antes de avisar. Si la carpeta de destino ya existía, avisá en tu pestaña: `estado` oculta las preguntas de un intent con carpeta en `intent/archivo/` si su pestaña ya no está.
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
     panel ocultan las preguntas de un intent archivado cuando su pestaña ya no está, así que una
     pregunta de la limpieza tiene que salir antes del archivo.
   - Pará cada worker sin `released` con `orca orchestration worker-stop --dispatch <id>`
     antes de la limpieza. Pasá el `ctx_…` del worker tal cual; buscalo en
     `orca orchestration worker-list --run <tu run>` si todavía no lo tenés.
   - Incluí en la limpieza solo los worktrees y ramas locales que creaste y todavía quedan,
     incluidos los de pruebas finales. Desde tu rama, verificá la integración con
     `git merge-base --is-ancestor <rama> HEAD` y confirmá que
     `git -C <carpeta> status --porcelain` salga vacío. Si ambas verificaciones pasan, usá
     `orca worktree rm --worktree <selector>` sin `--force`. Si ya tenés el nombre del
     worktree, pasalo como `name:<nombre>`. Una vez borrado, corré `git branch -d <rama>`.
     Si quedan cambios pendientes en un worktree mergeado, mandá una `pregunta:` y esperá su
     respuesta antes de archivar.
   - **Ramas de prueba sin integrar:** borralas sin preguntar, con su carpeta, solo si se cumple todo:
     1. **Es tuya:** la creaste vos o un worker de tu run, y su nombre exacto figura en tu `avance.md`, anotado al crearla.
     2. **Es de prueba:** se creó para un adversario, un revisor, una prueba final o un ensayo, y así quedó anotado. Una rama con un paso del plan o un arreglo no es de prueba, aunque se haya descartado.
     3. **No guarda nada pendiente:** ningún hallazgo abierto, test o informe que haga falta está solo ahí.
     4. **Está quieta y limpia:** sin sesión ni worker activo, y `git -C <carpeta> status --porcelain --ignored` sale vacío, salvo dependencias, cachés y archivos generados que se puedan rehacer.

     Primero guardá la copia: `sha=$(git rev-parse refs/heads/<rama>)` y `git update-ref refs/borradas/<rama>/$sha $sha ""`. Comprobá que `git rev-parse refs/borradas/<rama>/$sha` dé ese SHA. Si la copia ya existía y da ese SHA, seguí. Recién entonces, `orca worktree rm --worktree <selector>` sin `--force` y `git branch -D <rama>`. Anotá en `avance.md` la rama, el SHA y el comando para recuperarla: `git branch <rama> refs/borradas/<rama>/<sha>`.

     Si falla un paso, frená y conservá lo que quede. Si falta una condición o hay duda, mandá una `pregunta:`.

     **Nunca por esta regla:** ramas `respaldo/*`, ramas que Denis pidió conservar, ramas de otro orquestador, ramas en GitHub, ni las copias de `refs/borradas/`. No publiques esas copias. En segundo plano no rige: mandá una `pregunta:`.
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
   - **Aceptar:** revisá la entrega (8.2 de las house rules): leé el diff completo y corré vos los checks, con el registro de §5 de `orquestar` (sin esa skill, guardá carpeta, commit, comando, salida y código de salida); si una parte del cambio es tuya, los corre el subagente `verificador` o, si no está, otro agente que no lo haya hecho. Las pruebas que informa el worker no cuentan como verificación.
     Un arreglo con `Fixes:` lleva en el mismo commit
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

   **Pruebas tocadas:** antes de la prueba final, y antes de integrar un arreglo sin plan, traé la
   principal a la rama y corré `python3 <scripts>/pruebas.py mirar --rama <rama>`. Si frena: restaurá lo que ningún pedido
   justifique; para el resto, pasale las líneas `prueba tocada:` a la prueba final o, sin plan, a un
   revisor nuevo con tarea titulada `revisión de pruebas <rama>` (`repartir despachar --tipo revision`).
   Si el pedido que las justifica llegó por chat y no hay `REQ` ni mensaje, antes de despachar a
   quien las lee mandá el pedido textual con
   `orca orchestration send --to run:<tu run> --subject "pedido: <tema>" --body "<pedido textual>" --json`
   y poné en su brief que cite ese `msg_…` como referencia.
   Sin plan, ese revisor no cambia archivos, revisa un commit anterior a su despacho y reporta con
   `worker_done` (`--outcome succeeded`): primera línea `revisión de pruebas: commit <sha completo>` y
   después las líneas `prueba tocada:` con el formato de `assets/prueba-final.md`. Con la prueba final
   aprobada o la entrega del revisor, corré `python3 <scripts>/pruebas.py destrabar --worker <ctx>`.
   Un `REQ` o un pedido que pide el cambio se destraba así, con la prueba final o el revisor, sin
   preguntar. La pregunta a Denis es solo para cuando ningún pedido justifica el cambio y, aun así,
   lo aprobado no se puede cumplir sin cambiar la prueba: corré
   `python3 <scripts>/pruebas.py mirar --rama <rama> --pregunta '<motivo>'` (sale con 4 aunque la
   pregunta esté bien armada) y mandá su asunto y cuerpo exactos como `pregunta:`; con `a`, corré
   `python3 <scripts>/pruebas.py destrabar --pregunta <msg>`. El destrabe vale para ese contenido
   exacto: si la prueba cambia después, se repite.

   **Revisión de integridad:** salteá este bloque si `python3 <scripts>/integridad.py cuenta` dice `apagado` o
   `Modo: apagado`; en `ensayo`, y en un suelto con `sueltos: no`, se corre igual y no frena. Va en cada cierre de intent
   y cada arreglo suelto en rutas protegidas, con los hallazgos de las otras revisiones ya arreglados y la principal
   traída a la rama, antes de cada prueba final (o de integrar, si no hay):
   `python3 <scripts>/integridad.py correr --rama <rama> [--intent intent/<slug>] [--pedido <msg_id>]`. En un cierre pasá
   siempre `--intent` y que la rama toque `intent/<slug>/` (alcanza `avance.md`): si no, el código cuenta como suelto y
   puede contestar «No hay archivos en alcance» sin revisar. En un suelto sin `--pedido` se juzga contra los mensajes de
   commit (un pedido por chat se registra como en «Pruebas tocadas»). En foco tarda: corrélo en segundo plano de tu
   herramienta.
   - Sale con 0 aunque haya hallazgos: leé la salida. Comprobalos en el código. Lo de `frena` y `arreglar antes de
     integrar` se arregla como lo demás y se vuelve a correr; un importante falso va `descartado` (paso 10), con la
     evidencia en `avance.md`; `no frena` no obliga.
   - Son tres pasadas como máximo. Después decide Denis: `pedir aceptar <k>` por cada crítico abierto y, si falta revisar
     algo, `pedir saltear --rama <rama>`, que no cierra críticos.
   - Entrega parcial: `aplazar --rama <rama> --intent intent/<slug>`. Con aplazos pendientes no se archiva: antes,
     `correr --rama <rama> --intent intent/<slug>`.
   - Crítico que creés falso: no lo des por falso vos. Lo comprueba un worker nuevo, que no implementó ni es de Codex:
     `repartir despachar --tipo revision` con `--modelo` de otro proveedor, `--esfuerzo` (salvo Antigravity) y
     `--fijado-por integridad`, tarea titulada `refutación <k>`, solo lectura. Si lo demuestra, con la prueba repetible en
     su `worker_done`, `refutar --critico <k> --worker <ctx>` y otra pasada; si no, arreglalo. Es un solo intento: si
     Codex lo mantiene, o ya van tres pasadas, `pedir aceptar <k>`.
   - Sin cuota, `fallida` o `incompleta` no cuentan como aprobada, y nunca va otro modelo ni otro esfuerzo. Sin cuota,
     seguí `repartir`, «Sin cuota»; en foco, la `pregunta:` es la de `pedir saltear --rama <rama>`, y si la cuota vuelve
     antes de que Denis conteste, retirala (paso 4) y corré. `fallida` o `incompleta`: leé el motivo y repetila una vez;
     si vuelve a salir así, va esa misma `pregunta:`.
   - Las `pregunta:` de `pedir` llevan gate (paso 9). Con `a`, corré `python3 <scripts>/integridad.py habilitar --pregunta <msg_id>`: sin eso, la respuesta no se aplica.
   - Si `correr` avisa que toca evaluar: `python3 <scripts>/integridad.py evaluar`. El resultado y los ajustes que
     propongas van a Denis como `pregunta:`.
9. **Preguntas que frenan:** si una `pregunta:` frena algo, poné el gate sobre una tarea sin
   despachar. Si frena un paso, va en el paso, y su worker sigue yendo con `--parent`. Si frena
   algo que todavía no lanzaste (prueba final o arreglo), creá esa tarea con `task-create`, con la
   `frase_pruebas` de `repartir` (`assets/reparto.json`) al final de su `--spec`, porque con `--task`
   no se agrega; ponele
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
    (concilio, adversario, revisión, consulta a Fable, prueba final, integridad), hacé UNA sola llamada
    `python3 <carpeta de esta skill>/scripts/hallazgo revision --run <tu run> --paso <paso> --sobre <texto corto> --rango <base>..<commit> --revisor <nombre>=<clave>[,modelo=<m>][,effort=<e>] …`
    con todos los hallazgos por stdin (`severidad | desenlace | revisores | ubicación | título`) y el
    desenlace ya decidido, también si no encontró nada (stdin vacío). Si dos revisores encontraron el
    mismo defecto, va una sola línea con los dos nombres. El título de una tarea de arreglo incluye
    el `h_…` o `r_…` que la motiva. Un defecto que pasó de largo se anota cuando aparece con
    `hallazgo escape (--de r_… | --run <run> --paso <paso>) --donde paso|manual|otro-intent <título>`.
    Un cambio posterior va con `hallazgo cambio --id h_… (--desenlace <d> | --tambien r_…/<revisor>)`
    (hace falta uno de los dos; la revisión y el revisor deben existir en el registro).
    Valores: `--paso` `concilio|adversario|revision|fable|prueba-final|integridad`; severidad
    `critico|importante|menor` (sin tilde; de integridad no cargues `enfoque` ni sospechas sin confirmar); desenlace `aplicado|riesgo|descartado`. `<clave>` es
    `dispatch:ctx_…` (worker), `terminal:term_…` (consulta, p. ej. Fable), `agente:<agentId>`
    (subagente), `workflow:<id>` o `integridad:<i_…>` (revisión de integridad).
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
