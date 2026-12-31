---
name: supervisar
description: 'Usar SIEMPRE al arrancar o retomar como orquestador de un intent ("sos el orquestador", "orquestá", un `intent/…/intent.md`), aunque nadie mencione un supervisor, para saber si hay uno y reportarle. También cuando el usuario pide un supervisor u observador central ("supervisá", "sos el supervisor", "coordiná los orquestadores") o un prompt trae "Supervisor: run".'
---

# Supervisar

Cada repo tiene a lo sumo un supervisor para todos sus worktrees. Estado:
`$(git rev-parse --path-format=absolute --git-common-dir)/supervisar/`, `run` es su dirección permanente y `terminal` su pestaña.
Corré git en el proyecto (`git -C <carpeta>`); fuera de un repo no hay supervisor.

## Tu rol

Leé el archivo de tu rol entero, con Read y sin `offset` ni `limit`, antes de cambiar algo (runs, archivos,
pestañas), de mandar o contestar un mensaje y de lanzar o cerrar algo.
- Sos el supervisor, aunque todavía no exista su archivo `run`: [supervisor.md](supervisor.md). El otro, solo antes
  de decidir si una pregunta la contestan las reglas del orquestador o va a Denis.
- Sos orquestador y hay supervisor: [orquestador.md](orquestador.md). El otro, nunca.
- Sos orquestador y no hay supervisor, o tenés otro papel: ninguno, alcanza con este archivo. No abras ninguno de los dos, tampoco para un traspaso: va con `handoff-clear`.

Tras un resumen automático ya no tenés ese archivo, aunque el resumen lo cuente: volvé a cargar esta skill y a
leerlo antes de seguir.

Hay supervisor si el prompt trae "Supervisor: run `<id>`" o si existe el archivo `run` de tu
repo; si difieren, vale el archivo, y tu memoria no cuenta. Si arrancás sin supervisor, salteá
`orquestador.md` y seguí `ai-native-sdlc`, incluido su flujo de revisión de cierre y archivo,
sin crear un supervisor.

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
(sus ramas, firmas, preguntas, lanzamientos y cierre sustituyen los de esta skill, también los del archivo de tu rol; respetá turno-noche;
el evento de `nivel` trae la ruta en `detail`). Con cualquier nivel, antes de:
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

Si `freno` frena por «Revisión de integridad pendiente», seguí su mensaje; lo que imprima `pedir` de `integridad.py` va como
`pregunta:` exacta y, con `a`, se aplica con `integridad.py habilitar --pregunta <msg_id>`. El modo de cada repo cambia solo
si Denis lo pide: `python3 <scripts>/integridad.py pedir modo apagado|ensayo` o `pedir modo freno [--sueltos]`.

Para firmas y frenos, las respuestas explícitas de Denis deben quedar registradas con canal panel, bot o
supervisor (una respuesta por reglas o un mensaje `decisión:` no autoriza).
Para la aprobación del intent, los frenos, las excepciones de cierre y las regresiones críticas o importantes, solo vale la opción exacta: `a`, o `a)`
con el texto de esa opción. Con un comentario o una condición, o si después llega otra respuesta distinta, no
autoriza. El supervisor manda la etiqueta sola si Denis la eligió sin condiciones; si agregó algo, manda su texto
tal cual y el orquestador lo atiende y repregunta con `reemplaza a <msg_id>`.
El panel ofrece sumar un comentario: cerrá el cuerpo de esas preguntas con ` · resumen: <qué se aprueba y qué
pasa si no, en llano>. Elegí la opción sola: con un comentario no autoriza.` `freno pedir` ya lo agrega.

La guardia de usuario avisa en la PC aun sin Orca (y por Orca si responde), una vez por episodio;
mostrá los avisos sin entregar de estado. Si `estado` dice «guardia desactualizada», nadie está
vigilando caídas: avisale a Denis (se revisa con `systemctl --user status supervisar-guardia.timer`). No retomes un caído sin OK de Denis ni avises por un
intent explícitamente pausado; conserva sus preguntas.

### Formato de una pregunta

Rige si sos el supervisor o si hay uno; si no, salteá este formato.

| Cuándo | `--subject` | `--body` |
| --- | --- | --- |
| cada decisión que estas reglas no resuelven, una por mensaje, antes de preguntar en tu pestaña. Si se agota la cuota, seguí `repartir` | `pregunta: <la pregunta, en una línea>` | `opciones: a) <texto> · b) <texto> · … · contexto: <archivo donde se decide> · resumen: <opcional y al final, una línea de hasta 500 caracteres, sin " · ", sin secretos>` |

Si Denis tiene que abrir un link o correr un comando, mandalo como `pregunta:`: en el asunto,
qué hacer (con el link o comando); en el cuerpo, como en toda `pregunta:`, las opciones y el contexto:
`opciones: a) Hecho · b) No pude · contexto: <archivo donde se decide>`. Sin secretos (si lleva uno, decí de dónde sacarlo, sin copiarlo). Poné el `--subject` entre comillas simples (una `'` va
como `'\''`) para que tu shell no ejecute nada. Con `b)` no lo des por hecho: resolvé el
impedimento o mandá otra `pregunta:` con el paso corregido.

**Preguntas de producto** (prueba de 20 en foco y segundo plano; orquestadores y supervisor). Una
pregunta es de producto solo si cumple las dos:
1. Sus opciones son formas distintas de que el producto se comporte o se vea, o de a quién sirve:
   algo que quien lo usa notaría.
2. Ningún dato, medición o costo que el agente pueda conseguir la decide: depende de lo que Denis
   prefiere.

- **Lo son** (sin marca aunque sea fácil de deshacer): qué trabajos muestra el panel; si ante la
  duda conviene avisar de más o que algo se escape.
- **No lo son:** aprobar o enmendar un artefacto; un freno; si los agentes hacen algo ahora,
  después o nunca; cómo se construye o se prueba; dejar o sacar una herramienta; cuota, limpieza o
  confirmar una prueba.
- **Ante la duda,** no lo es y sigue como hoy. Las demás siguen con su recomendada (marcada
  `(recomendada)` en `opciones:`), y no se pregunta nada que hoy decida el agente.

Las de producto no van con `orca orchestration send` sino con:
```
python3 <scripts>/preguntar-producto --a run:<supervisor> --pregunta '<una línea>' --opcion '<texto> — <argumento>' --opcion '<texto> — <argumento>' --prefiero <n> --motivo '<una línea>' --contexto <archivo> [--resumen '<texto>'] [--tanda '<slug>@<huella12> <k>/<n>']
```
De 2 a 8 opciones, cada una con su mejor argumento, sin rótulo (el programa pone las letras) y de hasta
147 caracteres (un emoji cuenta 2). `--prefiero` es el número de opción en el orden en que las pasás. El motivo va
solo en `--motivo`: no pongas ninguna frase que diga cuál preferís en la pregunta, las opciones, el contexto,
el resumen ni tu pestaña. El programa sortea el orden y muestra por stderr las opciones con sus letras: tu pestaña, la
respuesta de Denis y el `decisión:` usan esas letras. Para repreguntar o reenviar una de producto (lo es si su
`<msg_id>` figura en `producto.jsonl`, en la carpeta de `run`), usá:
```
python3 <scripts>/preguntar-producto --a run:<supervisor> --reemplaza <msg_id> [--decir-preferida] [--resumen '<texto>']
```
Ante «¿vos qué harías?», va `--reemplaza <msg_id> --decir-preferida`. Así conserva opciones, orden e `id` (y dice tu preferida y el motivo).
«todas las recomendadas» no contesta las de producto, y se le dice a Denis cuántas faltan.

### Chequeo de rama

Solo cuando lo pide un paso del archivo de tu rol.

prepará `<rama>` (`orca worktree ps` y `git branch --list <rama>`; si ya hay worktree ahí sin sesión viva en `ps`, reusalo; con sesión viva o rama sin worktree, avisá y frená; si no existe, `orca worktree create --name <slug> --branch <rama> --base-branch <rama principal>`, y verificá rama exacta `<rama>`)

## Contexto

Con el plugin `project-supervisor`, un hook mide y ordena: no corras `contexto`. Desde que ordena traspasar (30 %) no empieces pasos; el margen es para cerrar.
Si avisa que la sesión nació sobre el umbral o que no pudo medir, seguí trabajando y lanzando; traspasá solo si responden a) a ese aviso.
Sin ese plugin (instalación suelta) no hay hook: al terminar cada turno y antes de lanzar, corré `skills/handoff-clear/scripts/contexto` en `installPath` de `handoff-clear@supervisar` (`claude plugin list --json` del perfil) o, con symlinks, en la carpeta de la skill `handoff-clear` instalada, y desde el 30 % seguí las mismas reglas.
- Orquestador: no lances ni arreglos. Cerrá revisiones recibidas y registrá desenlaces; traspasá (sin supervisor, con `handoff-clear`; con supervisor, paso 5 de `orquestador.md`) pendientes/arreglos, jamás revisiones a medias; no esperes workers activos. Si solo falta cerrar tu pestaña, cerrala sin traspasar.
- Plan recién aceptado: con supervisor, primero creá todos los pasos del plan, con cualquier porcentaje de contexto, incluso desde 30 % (crear pasos no es lanzar workers). Sin supervisor, no crees pasos. Después traspasá enseguida con `--effort medium --autocompact 500k`, sea cual sea el contexto, antes de lanzar workers. Si además llegaste al 30 %, hacé un solo traspaso, también en medium.
- Orquestador, abrir/traspasar, `--command`: `--autocompact 500k`, `--effort medium` con pasos o sin supervisor con `plan.md` aceptado; si no, `--effort high`.
- Lectura (ambos): el brief manda al worker `python3 <ruta absoluta de scripts/grafos>` en la carpeta del worker; esperar fin. Docs: `graphify query "<pregunta>"`; código: `codegraph explore "<pregunta o símbolos>"`. Consultá los índices con cualquier `code` exitoso (`creado`, `al_dia`, `versionado`, `es_principal`). `versionado` omite crear o actualizar Graphify: si existe, consultalo. Con `es_principal`, `grafos` no prepara nada ni devuelve códigos por índice: comprobá si existen `graphify-out/graph.json` y `.codegraph/` y consultá cada índice presente, aunque no diga `creado` ni `al_dia`. El código global también puede ocultar un `sin_indice` individual: comprobá cada índice por separado. Leé directo solo si falta su índice (`sin_indice`), con `fallo` o `falta_comando`, o si falla la consulta. Orquestador: `grafos` al arrancar y siempre tras integrar (aun sin cambios).
- Supervisor: traspasá sin OK y avisalo en una línea; tu propio traspaso va directo, sin `aislado`, también en segundo plano: `handoff-clear` con `orca terminal create --command '<perfil> -n sup-<repo> --effort medium -- "$(cat <archivo>)"' --json`; prompt con `run-use --id <tu run>` y "Sos el supervisor; cargá `supervisar`" en vez de "Supervisor: run".
