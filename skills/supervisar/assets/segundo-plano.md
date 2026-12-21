# Segundo plano: orquestador y supervisor

En cada arranque, traspaso y puerta, corré `python3 <scripts>/nivel --proyecto <worktree>`.
`<scripts>` es la carpeta absoluta de scripts de supervisar instalada (resolvela desde el plugin o
la skill instalada). Si el nivel falta o es inválido, mostrale el aviso a Denis y seguí foco.
En foco rigen las firmas, preguntas y lanzamientos habituales; si vuelve a foco, las aprobaciones
pendientes son de Denis. Solo ante la orden explícita de Denis, desde la pestaña de supervisor:
`python3 <scripts>/nivel fijar foco|segundo-plano --proyecto <worktree>`. Comprobá la salida de
nivel en los worktrees del repo (ambos perfiles leen el mismo nivel); no edites el registro a mano.
Ante su orden de pausar/reanudar, `python3 <scripts>/nivel pausar|reanudar <slug>` desde el supervisor;
una pausa conserva las preguntas. La reanudación requiere su OK. En `turno-noche`, antes de entrar al flujo de abajo, leé esa skill y seguí sus reglas de noche:
no mandes preguntas ni tandas; dudas para el informe, intent/spec/plan en borrador sin firmar,
sin push ni merge. La noche tiene prioridad sobre las puertas de firma descritas abajo: puede
implementar una story autónoma sin firma si no requiere decisiones; si las requiere, deja los
borradores y pasa a otra tarea. Los frenos rigen siempre.

## Intent y firmas

Solo se delega una feature cuyo intent aceptó Denis en segundo plano. Un intent aceptado en foco
no adquiere delegación al cambiar de nivel. Antes de seguir, verificá sus firmas; si falta algún
antecedente válido, frená. No uses la cabecera como prueba.

1. Completá el relevamiento y redactá/commiteá el intent en borrador. Obtené su huella con
   `python3 <scripts>/firma huella intent/<slug>/intent.md`. Enviá todas las preguntas abiertas
   juntas, cada una por el protocolo `pregunta:`, con cuerpo
   `opciones: a) … (recomendada) · b) … · contexto: intent/<slug>/intent.md · tanda: <slug>@<huella12> <k>/<n>`.
   No agregues frenos ni aprobación a esa tanda. Si no hay dudas, consultá cómo dejar constancia
   de una tanda completa; firma intent exige que exista una. Una repregunta conserva el número y la huella
   originales. No cierres una tanda hasta que `estado --json` muestre todos sus números contestados
   sin conflicto. Si Denis respondió 3 de 5, quedan 2 abiertas.
2. Supervisor: presentá la tanda completa con recomendadas. Solo ante «todas las recomendadas»,
   `python3 <scripts>/responder --tanda <slug>@<huella12> --recomendadas --canal supervisor --proyecto <worktree>`.
   Solo contesta abiertas con recomendada y sin conflicto de esa tanda; los frenos y la aprobación
   son preguntas separadas. Las demás respuestas van por el protocolo habitual. Para firmas y
   frenos, las respuestas explícitas de Denis deben quedar registradas con canal panel, bot o
   supervisor (una respuesta por reglas o un mensaje `decisión:` no autoriza).
3. Tras la tanda, incorporá las respuestas al intent y commitealo como borrador. Pedí a Denis el OK
   aparte, con `opciones: a) Aceptar · b) Rechazar · contexto: intent/<slug>/intent.md · versión: <huella12 vigente>`.
   Si cambia el texto, recalculá la huella y pedí nuevamente aprobación, sin otra tanda.
   `python3 <scripts>/firma intent <slug> --pregunta <msg_id>` verifica y marca la firma; commiteá
   el archivo resultante. Un error de firma (incluida tanda ausente) frena, no se reemplaza por
   aceptación manual para delegar.
4. Antes del spec, `python3 <scripts>/firma verificar <slug> --hasta intent`; antes del plan,
   `python3 <scripts>/firma verificar <slug> --hasta spec`. Para este flujo, usá las plantillas
   de ai-native-sdlc, sin las puertas de brainstorming, writing-plans ni plan mode de superpowers;
   conservá requisitos, revisiones, arquitectura, pruebas y entrega. Spec y plan son borradores
   commiteados antes de despachar un revisor fresco, ajeno al autor, de solo lectura, en el mismo
   run. Título de tarea `revisión intent/<slug>/<spec|plan>.md`; el primer renglón de worker_done
   debe ser `revisión: intent/<slug>/<spec|plan>.md · commit <sha completo> · <aprobado|con-cambios|rechazado>`.
   Aplicá y verificá hallazgos, y revisá la nueva versión. Corré
   `python3 <scripts>/firma spec <slug> --revisor <ctx_…>` o
   `python3 <scripts>/firma plan <slug> --revisor <ctx_…>` con cada veredicto para que registre las
   revisiones. Solo si acepta, commiteá la cabecera resultante. Dos rondas seguidas sin aprobado
   (motivo `preguntar`) → pregunta a Denis y esperá. No firmes a mano.
5. Antes de crear pasos, lanzar cada worker de implementación/arreglo y prueba final,
   `python3 <scripts>/firma verificar <slug> --hasta plan`. Los revisores de intent/spec/plan previos al
   plan verifican la puerta que les corresponde, como en el paso 4. Antes de retomar revisá las puertas
   pendientes; una firma vencida por cambio propio o de antecedente necesita revisión y firma
   nueva, también tras un traspaso. Una salida 4 o un error impiden avanzar; `no-delegado` exige
   el flujo de foco. Solo se acepta `válida` para delegación.

## Decisiones y frenos

Una duda tardía fuera de firmas, frenos y cierre se resuelve con la opción recomendada, registrando
antes de aplicarla alternativas, motivo, consecuencias, sin verificar y cómo revertir en
`intent/<slug>/decisiones/<n>-<tema>.md`, desde la plantilla de ai-native-sdlc, con `Firmó: orquestador`.
Conservá las consultas de arquitectura de house rules; si hay desacuerdo de diseño que no afecta
un freno ni el intent, decidí y registralo. Si Denis revierte una decisión, quien recibe su pedido
corre `python3 <scripts>/cierre revertir <slug> <n> --fuente <msg_id|pestaña>`.

Dinero real, publicar, borrar, secretos, cambiar el intent aceptado o reglas/permisos de agentes
piden OK explícito de Denis, incluso en foco y desde scripts hijos. No pases credenciales a
agentes. Lo irreversible que no cubre el freno de integración/publicación/activación lo ejecuta
Denis a mano; no le pidas a otro agente que lo haga. Los push/limpiezas ya autorizados siguen igual.
Antes de aplicar reglas cambiadas al lanzar o integrar/publicar diffs protegidos, corré
`python3 <scripts>/freno comprobar --operacion <operación> --destino <destino>`. Si requiere OK,
`python3 <scripts>/freno pedir --operacion <operación> --destino <destino>` con el diff hecho.
Enviá asunto y cuerpo exactos de su salida como pregunta al supervisor, con gate; esperá a Denis.
Con su respuesta válida: `python3 <scripts>/freno habilitar --pregunta <msg_id>`, y volvé a
comprobar antes de operar. OK de una vez por operación/destino/versión; activar solo ese worktree
hasta que cambien sus blobs. Un error o permiso vencido frena. Para una acción `gh` que exige permiso,
`freno pedir --operacion publicar --destino <objeto> -- gh <args>` arma la pregunta, pero adentro
`gh` no funciona (incluidos PR/CI): las operaciones de `gh` las ejecuta Denis afuera.

## Lanzamientos en segundo plano

Todo ejecutor del flujo, también supervisor que abre orquestador, consulta de arquitectura, concilio,
revisor, prueba final y traspaso, usa `aislado` en el worktree destino. No hay fallback a lanzamiento
normal. Antes de lanzar verificá nivel y la puerta aplicable arriba, y que el ejecutor tenga prueba
vigente; `aislado` rechaza si no, si detecta secretos versionados o si frena la activación. Si ningún
ejecutor apto está certificado, avisá a Denis y frená. Nunca modifiques la configuración de agentes
para sortearlo. El supervisor que trabaja fuera del aislamiento prepara el worktree cuando haga
falta y autoriza solo con la respuesta de Denis. Para worktree nuevo, prepará primero con
`orca worktree create --name <nombre> --branch <prefijo-exclusivo>/<rama> --base-branch <sha-o-rama>`
sin agente; usá el selector que devuelva. La prueba final parte del SHA probado, en un destino
nuevo limpio. Cada rama aislada requiere prefijo propio, no compartido con la principal.

```sh
orca terminal create --worktree <selector> --command "sh -c '<scripts>/aislado -- codex --model <modelo> -c model_reasoning_effort=<esfuerzo>'" --json
orca terminal wait --terminal <handle> --for tui-idle
orca orchestration worker-start --terminal <handle> --task-title "<título>" --spec-file <brief> --parent <paso>
```

El handle es el devuelto por create; omití --parent si corresponde a una revisión o prueba final
sin padre, o usá --task si ya existe una tarea sin despachar. No pases --agent, --model, --effort
ni --worktree a worker-start --terminal. Pasá modelo/esfuerzo al ejecutor detrás de aislado:
`claude` / `claude-personal` con --model/--effort, `codex` como arriba, `antigravity` con --model/--effort.
`aislado` fija el perfil personal y los modos permitidos. Los subagentes internos de orquestar
heredan el aislamiento. Si hay error al abrir o esperar, frená; no despaches a otra pestaña.

Si se agota la cuota de un ejecutor, seguí con otro modelo certificado del mismo nivel o más bajo
(según la tabla del `CLAUDE.md` global, sin modelos tope ni salir de `aislado`). Si no queda cuota
en ningún modelo del mismo nivel ni más bajo, sustituí la regla de foco y no mandes `pregunta:` a
Denis: usá la skill `despertador-limite` (`scripts/cron-despertar.sh`, `CronCreate` tras el reset
y respaldo horario `7 * * * *`) para despertar solo y retomar sin preguntar, borrando los crons al
cerrar (`CronDelete`). Funciona mientras la sesión siga abierta (si se cierra, avisa la guardia).

Para traspasar/abrir el orquestador usá la misma envoltura `sh -c` con
`<scripts>/aislado -- <perfil> -n orq-<slug> --effort <nivel> --autocompact 500k -- "$(cat <archivo>)"`
en lugar del comando directo, con comillas que preserven el prompt y el perfil del alta; incluí en el prompt
el puntero a este archivo, el run, el registro de traspaso y las preguntas abiertas.
Mantené las verificaciones de toma y cierre de handoff-clear. No lances si aislado frena.

## Cierre en segundo plano

Antes de la prueba final verificá firmas hasta plan. Antes de integrar, verificá el nivel y
`python3 <scripts>/cierre frena <slug>`. Si plan cambió, nueva revisión/firma; revalidá la prueba
final cuando cambie código. Si un punto no cumple, o no verificable afecta restricción, freno o
flujo final, elevá a Denis la pregunta con `punto: <sección> · "<cita>"`,
`opciones: a) Aceptar · b) Rechazar · versión: <sha probado>`; no integres hasta que cierre frena
salga 0. Lo demás no verificable se muestra al principio del resumen.

Traé la principal a tu rama (git merge de la ref local desde el worktree de feature), resolvé
conflictos, corré los checks y repetí prueba final si cambia el código respecto del commit probado.
Con la principal contenida en la rama, cierre frena 0, diff definitivo y permiso según freno:
`python3 <scripts>/freno comprobar --operacion integrar --destino <principal>`, pedir si requiere,
y `python3 <scripts>/freno integrar <rama feature>`. Nunca hagas git merge en la carpeta principal.
Si avanzó la principal entre la comprobación y la operación, repetí desde traerla y verificar.
`python3 <scripts>/freno publicar <principal>` publica la principal ya integrada sin permiso nuevo
(conserva la autorización habitual). Publicar un cambio protegido sin integrar a `origin/<principal>`
sí exige comprobar/pedir/habilitar; para publicar la rama de feature usa `freno publicar <rama feature>`.
Conservá entrega y comprobación del plan (si requieren operaciones fuera del aislamiento, las
hace Denis), registro de SHAs y vuelta atrás; los cambios posteriores/archivo se commitean en la
rama de trabajo y se integran por la misma puerta, inspeccionando su diff. Limpieza de ramas
integradas con `freno limpiar <rama>` después de comprobar estado limpio y retirar worktree.
Nunca borres un worktree pendiente; si no se puede limpiar, preguntá. Archivá y enviá el cierre
habitual según la skill, solo después de completar entrega, limpieza y archivo.

Supervisor: por cada `cierre:`, además del aviso habitual, mostrá
`python3 <scripts>/cierre resumen <slug> --proyecto <worktree>` (también para archivado).
Abre con lo no verificable y las decisiones dudosas (disenso/riesgo, sin revisión o sin verificar),
con cómo revertir cada una; luego hechos, descartes y costo, marcado parcial cuando corresponda.
No reordenes a mano. La guardia de usuario avisa PC y celular aun sin Orca, una vez por episodio;
mostrá los avisos sin entregar de estado. No retomes un caído sin OK de Denis ni avises por un
intent explícitamente pausado; conserva sus preguntas.
