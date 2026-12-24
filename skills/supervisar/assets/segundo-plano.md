# Segundo plano: orquestador y supervisor

Nivel, frenos y `<scripts>`: `SKILL.md` de supervisar.

Índice: Intent y firmas · Regresión crítica o importante · Decisiones y frenos · Lanzamientos en segundo plano ·
Cierre en segundo plano.

## Intent y firmas

Solo se delega una feature cuyo intent aceptó Denis en segundo plano. Si un intent ya fue
aceptado por Denis en foco antes de pasar a segundo plano, separá dos cosas: su **régimen de
firmas** sigue entero por el flujo de foco (Denis firma spec y plan, con las puertas habituales,
sin `firma intent|spec|plan`, `firma verificar` ni `cierre frena`), mientras que su **nivel de
seguridad** sigue siendo el del proyecto (lanzamientos con `aislado`, ramas `<slug>/orq` y
`<slug>-p<n>/…` con prefijo exclusivo, y cierre con `freno comprobar`, `freno pedir`,
`freno integrar` y `freno publicar`). Para comprobar que la aceptación es anterior al cambio de
nivel en `niveles.jsonl` (nunca juzgado por la cabecera sola), corré
`python3 <scripts>/traza <slug>` y comprobá la respuesta de Denis (fecha de aceptación en `traza`
y su respuesta registrada) contra el historial en
`~/.local/state/supervisar-control/repos/<sha256 de git-common-dir>/niveles.jsonl` (o
`${SUPERVISAR_CONTROL_DIR}/repos/...`). Si no hay evidencia de Denis o la fecha queda en duda
(p. ej. por varios cambios de nivel), frená y preguntá a Denis con `pregunta:`.

1. Completá el relevamiento y redactá/commiteá el intent en borrador. Obtené su huella con
   `python3 <scripts>/firma huella intent/<slug>/intent.md`. Enviá todas las preguntas abiertas
   juntas, cada una por el protocolo `pregunta:`, con cuerpo
   `opciones: a) … (recomendada) · b) … · contexto: intent/<slug>/intent.md · tanda: <slug>@<huella12> <k>/<n>`.
   No agregues frenos ni aprobación a esa tanda. Si no hay dudas, dejá en `## Preguntas abiertas` del
   intent commiteado una única línea, `Ninguna.`: así `firma intent` acepta que no haya tanda; con otra
   redacción, más líneas o sin la sección, puede rechazar.
   Una repregunta conserva el número y la huella
   originales. No cierres una tanda hasta que `estado --json` muestre todos sus números contestados
   sin conflicto. Si Denis respondió 3 de 5, quedan 2 abiertas.
2. Supervisor: presentá la tanda completa con recomendadas. Solo ante «todas las recomendadas»,
   `python3 <scripts>/responder --tanda <slug>@<huella12> --recomendadas --canal supervisor --proyecto <worktree>`.
   Solo contesta abiertas con recomendada y sin conflicto de esa tanda; los frenos y la aprobación
   son preguntas separadas. Las demás respuestas van por el protocolo habitual. Para firmas y
   frenos, qué respuesta autoriza está en `SKILL.md` de supervisar.
3. Tras la tanda (o sin tanda si no hay dudas), incorporá las respuestas al intent y commitealo como borrador. Pedí a Denis el OK
   aparte, con `opciones: a) Aceptar · b) Rechazar · contexto: intent/<slug>/intent.md · versión: <huella12 vigente> · resumen: …`.
   Si cambia el texto, recalculá la huella y pedí nuevamente aprobación, sin otra tanda.
   `python3 <scripts>/firma intent <slug> --pregunta <msg_id>` verifica y pide la firma a
   `freno servir` por el socket (cuando corrés dentro de `aislado`), actualiza la cabecera solo
   después de recibir 0 y vos commiteás el archivo resultante. Un error de firma (incluida tanda
   ausente o sección de preguntas abiertas ambigua) frena, no se reemplaza por aceptación manual para delegar.
   Si falta el socket de `freno` (o cayó con la sesión viva, código `missing_freno_socket`), `firma`
   sale 1 sin registrar ni tocar la cabecera: frená y avisá a Denis, sin eludir el aislamiento.
4. Salvo la excepción de foco de arriba, antes del spec,
   `python3 <scripts>/firma verificar <slug> --hasta intent`; antes del plan,
   `python3 <scripts>/firma verificar <slug> --hasta spec`. Para este flujo, usá las plantillas
   de ai-native-sdlc, sin las puertas de brainstorming, writing-plans ni plan mode de superpowers;
   conservá requisitos, revisiones, arquitectura, pruebas y entrega. Spec y plan son borradores
   commiteados antes de despachar un revisor fresco, ajeno al autor, de solo lectura, en el mismo
   run. Título de tarea `revisión intent/<slug>/<spec|plan>.md`; el primer renglón de worker_done
   debe ser `revisión: intent/<slug>/<spec|plan>.md · commit <sha completo> · <aprobado|con-cambios|rechazado>`.
   Aplicá y verificá hallazgos, y revisá la nueva versión. Corré
   `python3 <scripts>/firma spec <slug> --revisor <ctx_…>` o
   `python3 <scripts>/firma plan <slug> --revisor <ctx_…>` con cada veredicto para que registre las
   revisiones (adentro de `aislado`, la firma pasa por el socket de `freno servir`, y ante
   `missing_freno_socket` frená y avisá a Denis). Solo si acepta, commiteá la cabecera resultante. Dos rondas seguidas sin aprobado
   (motivo `preguntar`) → pregunta a Denis y esperá. No firmes a mano. Cada revisor va en una terminal nueva: si
   comparte la de un worker que tocó el archivo o no informó `filesModified`, `firma` lo rechaza.
5. Salvo la excepción de foco de arriba, antes de crear pasos, lanzar cada worker de
   implementación/arreglo y prueba final,
   `python3 <scripts>/firma verificar <slug> --hasta plan`. Los revisores de intent/spec/plan previos al
   plan verifican la puerta que les corresponde, como en el paso 4. Antes de retomar revisá las puertas
   pendientes; una firma vencida por cambio propio o de antecedente necesita revisión y firma
   nueva, también tras un traspaso. Una salida 4 o un error impiden avanzar; `no-delegado` exige
   el flujo de foco. Solo se acepta `válida` para delegación.

## Regresión crítica o importante

Si una feature delegada ya mergeada causa un defecto crítico (pierde datos, toca dinero o seguridad,
o deja `main` inutilizable) o importante (rompe el uso normal), el worker que lo detecta avisa a su
orquestador. El orquestador con alta vigente o el supervisor manda al supervisor, al detectarlo, esté
o no arreglado, la pregunta de su gravedad:

- Crítica: asunto `pregunta: regresión crítica: <slug> · <qué se rompió>` y cuerpo
  `opciones: a) volver a foco (recomendada) · b) reanudar las firmas · resumen: …` (el de la aprobación del intent).
- Importante: asunto `pregunta: regresión importante: <slug> · <qué se rompió>` y cuerpo
  `opciones: a) volver a foco (recomendada) · b) seguir en segundo plano · resumen: …`.

Va una sola pregunta por cada defecto: antes de mandarla, mirá si ya hay una de ese defecto, y no mandes
otra al arreglarlo. Si una importante resulta crítica, mandá la crítica con ` · reemplaza a <msg_id>`
al final del asunto.
Quien la manda mantiene abierto su intent hasta la respuesta de Denis.

Solo cuenta la respuesta de Denis por el panel, el bot o el supervisor. Si contesta en la pestaña
del orquestador, pedile que responda por uno de esos canales; nadie manda `decisión:` por esa respuesta, tampoco el
supervisor (excepción al paso 3 de `SKILL.md`), porque dejaría la pregunta trabada.
Si la pregunta quedó cerrada, anulada, en conflicto o con una respuesta no válida, mandá otra con
el mismo comienzo de asunto (`pregunta: regresión crítica: …` o `pregunta: regresión importante: …`,
nunca `pregunta: conflicto`) y ` · reemplaza a <msg_id>` al final; vale la respuesta a la nueva.

Solo la crítica congela las firmas: `firma spec|plan` rechaza las del proyecto con salida 4,
`critical_regression_open` y el id de la pregunta mientras alguna crítica siga pendiente. No vence.
Si el buzón es ilegible, frena. Las firmas ya otorgadas siguen válidas. Con b) en una crítica, se
libera esa pregunta, y se vuelve a firmar solo cuando no queda ninguna crítica pendiente: entonces
quien recibe la respuesta avisa a cada run `vivo` de `estado`, con
`orca orchestration send --to run:<run> --subject "firmas reanudadas: <msg_id>"` y un cuerpo que pida
reintentar la firma pendiente. Con b) en una importante no hay firmas que reanudar.

Con a), en las dos, quien recibe la respuesta avisa al supervisor con asunto `decisión: <msg_id>` y
cuerpo `a) volver a foco`, aunque haya llegado por `reply` (excepción a `SKILL.md`); ante ese aviso o
si la respuesta pasó por él, el supervisor corre `python3 <scripts>/nivel fijar foco --proyecto <worktree>`.
En una crítica no se firma hasta entonces, y el orquestador vuelve a firmar cuando Denis, después de
ese paso por foco, pone otra vez el proyecto en `segundo-plano`. En foco las aprobaciones pendientes
son de Denis.

## Decisiones y frenos

Una duda tardía fuera de firmas, frenos y cierre se resuelve con la opción recomendada, registrando
antes de aplicarla alternativas, motivo, consecuencias, sin verificar y cómo revertir en
`intent/<slug>/decisiones/<n>-<tema>.md`, desde la plantilla de ai-native-sdlc, con `Firmó: orquestador`.
Conservá las consultas de arquitectura de house rules; si hay desacuerdo de diseño que no afecta
un freno ni el intent, decidí y registralo. Si alguien revisa una decisión, registrá la revisión con
`hallazgo revision … --sobre decision:<slug>/<n>` (`<n>`, el del nombre del archivo): con otro texto, el
resumen de cierre la da por no revisada. Si Denis revierte una decisión, quien recibe su pedido aplica
los pasos de su `## Cómo revertirla` y después lo registra desde el worktree de la feature con
`python3 <scripts>/cierre revertir <slug> <n> --fuente <msg_id|pestaña>`, que solo cambia la cabecera.

Adentro del aislamiento `gh` no
funciona (incluidos PR/CI) y `freno pedir --operacion publicar --destino <objeto> -- gh <args>`
también consulta GitHub y falla adentro: tanto `freno pedir` para una acción `gh` como la
operación de `gh` las corre Denis afuera (frená y elevá `pregunta:` sin correr `gh` ni
`freno pedir -- gh` adentro).

## Lanzamientos en segundo plano

Dos features en `feat/…` compartirían prefijo escribible (`refs/heads/feat/`). En segundo plano la
rama del orquestador es `<slug>/orq` (`<slug>` cambia `/` por `-`, p. ej. `export/orq`) y la de
cada worker en worktree propio (incluidos revisores, arreglos y prueba final) es `<slug>-p<n>/…`
(p. ej. `export-p1/paso-1`, `export-p2/prueba-final`); en foco sigue `feat/<slug>`. En alta,
mudanza y apertura de orquestador en segundo plano, usá `<slug>/orq` (y declará `rama: <slug>/orq`
en el `alta:`). Si la feature ya venía en `feat/<slug>`, pasala a `<slug>/orq` antes de seguir:
afuera de `aislado`, creá `<slug>/orq` desde `feat/<slug>` (o renombrá `feat/<slug>` a `<slug>/orq`),
mové si hay borradores sin commitear de `intent/<slug>/`, mandá un `alta:` nuevo con
`rama: <slug>/orq` y limpiá `feat/<slug>` cuando ya esté integrada o contenida sin worktree ni
sesión viva; si ya estás adentro de `aislado` en `feat/<slug>`, frená y pedí al supervisor afuera
que prepare `<slug>/orq` desde `feat/<slug>` y te relance/traspase ahí.

Todo ejecutor del flujo, también supervisor que abre orquestador, consulta de arquitectura, concilio,
revisor, prueba final y traspaso, usa `aislado` en el worktree destino. No hay fallback a lanzamiento
normal. Única excepción: el supervisor que se traspasa a sí mismo abre directo, sin `aislado`, con el comando de «Contexto» de `supervisar`, en los dos niveles; orquestadores, workers, revisores y retomas siguen con `aislado`, y si frena no se lanza. Antes de lanzar verificá nivel y la puerta aplicable arriba, y que el ejecutor tenga prueba
vigente; `aislado` rechaza si no, si falta el socket de `freno` en segundo plano (`missing_freno_socket`),
si detecta secretos versionados, si el nivel es inválido o si frena la activación. Adentro, git no hace
`gc` ni `repack`, y `uv` anda sin red con la caché del host. En la carpeta de ramas del prefijo, `aislado` deja
`montaje-de-aislado.lock`, vacío, para que el `pack-refs` del host no la borre y la sesión pueda seguir commiteando: no lo borres. Si ningún ejecutor apto está certificado o
falta el socket, avisá a Denis y frená. Nunca modifiques la configuración de agentes
para sortearlo. El supervisor que trabaja fuera del aislamiento prepara el worktree `<slug>/orq`
cuando haga falta y autoriza solo con la respuesta de Denis. Para worktree nuevo de worker o
prueba final, prepará primero con
`orca worktree create --name <nombre> --branch <slug>-p<n>/<rama> --base-branch <sha-o-rama>`
sin agente (no uses `--worktree new-child` sobre `feat/…`); usá el selector que devuelva. La
prueba final parte del SHA probado, en un destino nuevo limpio `<slug>-p<n>/…`. Cada rama aislada
requiere prefijo propio, no compartido con la principal ni con otra feature.

```sh
orca terminal create --worktree <selector> --command "sh -c '<scripts>/aislado -- codex --model <modelo> -c model_reasoning_effort=<esfuerzo>'" --json
orca terminal wait --terminal <handle> --for tui-idle
orca orchestration worker-start --terminal <handle> --task-title "<título>" --spec-file <brief> --parent <paso>
```

El handle es el devuelto por create; omití --parent si corresponde a una revisión o prueba final
sin padre, o usá --task si ya existe una tarea sin despachar. No pases --agent, --model, --effort
ni --worktree a worker-start --terminal. Pasá modelo/esfuerzo al ejecutor detrás de aislado:
`claude` / `claude-personal` con --model/--effort y `codex` como arriba. `antigravity` no se puede
certificar: no lo uses en segundo plano, aunque la tabla del `CLAUDE.md` global lo ofrezca.
Al brief de `codex` agregale: «si el sandbox de tu herramienta bloquea una operación, pedí la aprobación
por la vía normal y reintentá»: se certificó con esa frase.
`aislado` fija los modos permitidos; el perfil sale del nombre: `claude-personal` o `claude`. A esos dos les
suma `--plugin-dir` con el plugin `project-supervisor` (aviso de traspaso) y `--settings` con
`idleCompaction: false` y la telemetría fija; por eso niega un `--settings` propio (`settings_reservado`). A `codex`
le fija la telemetría por `-c` y en una copia de su `config.toml`, y rechaza lo que ganaría sobre ella
(`otel_reservado`): el mensaje dice qué sacar o cambiar. Los subagentes internos de orquestar
heredan el aislamiento. Adentro, cada worktree escribe en su propio almacén de objetos
(`<common>/supervisar/objetos/<worktree>`) y el host incorpora los objetos tras recalcular su hash:
los commits se ven afuera antes de que cambie la referencia cuando hay socket de `freno`, y lo
pendiente al lanzar (primero lo propio; lo de otras worktrees con tope de 30 s y sin esperar), al
salir (solo lo propio) y con `freno incorporar` afuera (todo). Los demás pedidos a `freno` no
incorporan. Lo que queda solo en el índice sin commitear no llega al host
hasta la próxima incorporación (mientras tanto `git diff --cached` afuera falla en ese worktree y
`git gc` falla en el repo, sin perder nada); sin socket (solo en foco), los commits se ven afuera
recién al salir, y ahí recién se descubre un objeto que git rechaza: el aviso sale en la pestaña y
afuera la rama queda incompleta hasta arreglarlo. Una sesión puede alterar su propia
vista dentro del mismo worktree (quien no confíe lee con `GIT_OBJECT_DIRECTORY=/run/supervisar/objetos`
o corre en otra worktree).

El pedido `incorporar` (y `freno incorporar` a mano) sale bien solo si todo lo del almacén entró; si
no, la referencia no cambia. Lo que no es el objeto que su nombre dice se borra y ese pedido falla una
vez (`objetos_descartados`), salvo que no se pueda borrar: ahí falla hasta sacarlo a mano. Todo lo demás se conserva y frena las referencias de esa worktree hasta
que entre o se saque: un objeto que git rechaza (`objeto_rechazado`; solo se toleran árboles con
`zeroPaddedFilemode`, `gitignoreSymlink`, `gitattributesSymlink` y `mailmapSymlink`), uno de más de
600 MiB (`objeto_excede_tope`) o uno que no se pudo leer o escribir. El mensaje nombra con su oid lo
que se conserva, hasta 10 por causa (una carpeta ilegible, por su nombre; de lo que no se pudo
escribir, solo el primero; lo que quedó pendiente por plazo no se nombra). Sumar un defecto a la lista pide
el OK de Denis. El certificado de cada ejecutor también guarda la versión de `git`, así
que una actualización de `git` lo vence y pide repetir `probar-frenos`. Si hay error al abrir o esperar, frená; no despaches a otra pestaña.

El almacén se llama como la worktree: una nueva con el nombre de una borrada hereda su objeto
retenido. Se reconoce porque el mensaje nombra un oid que ella no creó y su archivo en
`<common>/supervisar/objetos/<worktree>/<2 primeros>/<resto>` es anterior a
`<common>/worktrees/<worktree>/gitdir`. Si ningún commit lo necesita, se borra ese archivo.

Con `objeto_rechazado`, el agente de esa worktree averigua la causa antes de sacar nada. Adentro, con
el oid del mensaje (mirar y buscar qué commit lo usa recorre todos los del repo):

```sh
# objeto-retenido: mirar
git cat-file "$(git cat-file -t "$oid")" "$oid" | cat -v    # crudo: con -p git corrige los modos al mostrar
lista=$(git cat-file --batch-all-objects --batch-check='%(objecttype) %(objectname)') ||
  echo "no se pudo comprobar la lista de commits"
printf '%s\n' "$lista" | sed -n 's/^commit //p; s/ missing$//p' |   # missing: no se pudo abrir
  while read -r c; do
    # Sin tubo: `grep -q` cortaba a git y con pipefail el commit se perdía.
    contenido=$(git cat-file commit "$c" 2>/dev/null && git ls-tree -r -t "$c" 2>/dev/null) ||
      echo "no se pudo comprobar $c"
    case $contenido in *"$oid"*) git log -1 --format='usado por %h %an %s' "$c" || echo "usado por $c" ;; esac
  done
```

Borralo solo si no hace falta: ningún commit tuyo lo usa (p. ej. historia ajena traída con `fetch`,
o el commit que se frenó se puede rehacer sin él). Si salió «no se pudo comprobar», no lo borres.

```sh
# objeto-retenido: sacar
rm "$(git rev-parse --git-common-dir)/objects/$(printf %.2s "$oid")/${oid#??}"
```

`cherry-pick` y `rebase` copian la línea de autor de un commit viejo y git puede rechazarla (p. ej.
`badTimezone`). Si corresponde rehacerlo con otro autor o fecha, sacá el objeto y después:
`git commit -C <viejo> --reset-author` (tras `cherry-pick`), o `git rebase --abort` y repetí el rebase
con `--reset-author-date` (cambia la fecha, no el autor). Si no corresponde, `pregunta:`.

Si el commit lo necesita, frená y mandá `pregunta:` con la causa: qué lo creó, con el comando y la
salida que lo muestran, separando lo medido de lo deducido.

Si se agota la cuota de un ejecutor, seguí con otro modelo certificado del mismo nivel o más bajo
(según la tabla del `CLAUDE.md` global, sin modelos tope ni salir de `aislado`). Si no queda cuota
en ningún modelo del mismo nivel ni más bajo, sustituí la regla de foco y no mandes `pregunta:` a
Denis: usá la skill `despertador-limite` (`scripts/cron-despertar.sh`, `CronCreate` tras el reset
y respaldo horario `7 * * * *`) para despertar solo y retomar sin preguntar, borrando los crons al
cerrar (`CronDelete`). Funciona mientras la sesión siga abierta (si se cierra, avisa la guardia).

Para traspasar/abrir el orquestador usá la misma envoltura `sh -c` con
`<scripts>/aislado -- <perfil> -n orq-<slug> --effort <nivel> --autocompact 500k -- "$(cat <archivo>)"`
en lugar del comando directo, con `--json` y comillas que preserven el prompt y el perfil del alta; incluí en el prompt
el puntero a este archivo, el run, el registro de traspaso y los pendientes de `handoff-clear`.
Mantené las verificaciones de toma y cierre de handoff-clear. No lances si aislado frena.

## Cierre en segundo plano

Para un intent ya aceptado en foco antes de pasar a segundo plano, no corren `firma verificar`
ni `cierre frena`, y en su lugar rigen las puertas de foco (spec y plan firmados por Denis,
última prueba final aprobada, y su OK a lo que no cumpla o no sea verificable); todo lo demás
del cierre, incluidos los `freno`, va igual.

Antes de la prueba final verificá firmas hasta plan. Antes de integrar, verificá el nivel y
`python3 <scripts>/cierre frena <slug>`. Si plan cambió, nueva revisión/firma; repetí la prueba
final ante cualquier cambio fuera de `intent/` (como exige `cierre frena`) y también si cambian
criterios, comandos o restricciones del plan o del intent, aunque solo cambie `intent/`.
En el registro de la prueba final, cada punto va como `<sección> · "<cita>" → <veredicto> · <evidencia>`: uno
bloqueante sin cita, o una línea con `no cumple` o `no verificable` en otro formato, frena el cierre. Si un
punto no cumple, o no verificable afecta restricción, freno o
flujo final, elevá a Denis la pregunta con `punto: <sección> · "<cita>"`,
`opciones: a) Aceptar · b) Rechazar · versión: <sha probado> · resumen: …` (qué no cumple; el panel no muestra `punto`); no integres hasta que cierre frena
salga 0. Lo demás no verificable se muestra al principio del resumen.

Traé la principal a tu rama (git merge de la ref local desde el worktree de feature `<slug>/orq`), resolvé
conflictos, corré los checks y repetí prueba final ante cualquier cambio fuera de `intent/` respecto
del commit probado (como exige `cierre frena`) o si cambiaron criterios, comandos o restricciones
del plan o del intent, aunque solo cambie `intent/`.
Con la principal contenida en la rama, cierre frena 0, diff definitivo y permiso según freno:
`python3 <scripts>/freno comprobar --operacion integrar --destino <principal>`, pedir si requiere,
y `python3 <scripts>/freno integrar <rama feature>`. Nunca hagas git merge en la carpeta principal.
Si avanzó la principal entre la comprobación y la operación, repetí desde traerla y verificar.
`python3 <scripts>/freno publicar <principal>` publica la principal ya integrada sin permiso nuevo
(conserva la autorización habitual). Publicar un cambio protegido sin integrar a `origin/<principal>`
sí exige comprobar/pedir/habilitar; para publicar la rama de feature usa `freno publicar <rama feature>`.
Conservá entrega y comprobación del plan (si requieren operaciones fuera del aislamiento, las
hace Denis), registro de SHAs y vuelta atrás. Orden del cierre tras integrar y comprobar la entrega:
1. Limpieza de workers: pará workers sin `released`, retirá sus worktrees limpios y limpiá sus
   ramas integradas con `freno limpiar <rama>` (nunca borres un worktree pendiente; si no se puede
   limpiar, preguntá).
2. Archivo: mové `intent/<feature>/` a `intent/archivo/<feature>/` y commitealo en tu rama de trabajo.
3. Integración del archivo: traé la principal si avanzó, corré `freno comprobar`, `freno integrar <rama feature>`
   (y `freno publicar <principal>` si corresponde), inspeccionando su diff.
4. Cierre y limpieza final: enviá el `cierre:` habitual según la skill y cerrá tu pestaña solo
   después de completar entrega, limpieza de workers, archivo e integración del archivo; al final,
   la limpieza de la rama y el worktree propios del orquestador la hace el supervisor.

Supervisor: por cada `cierre:`, además del aviso habitual, mostrá
`python3 <scripts>/cierre resumen <slug> --proyecto <worktree>` (también para archivado).
El resumen abre con lo no verificable y las decisiones dudosas (disenso/riesgo, sin revisión o sin verificar),
con cómo revertir cada una; luego hechos, descartes y costo, marcado parcial cuando corresponda.
No reordenes a mano. Después de borrar el worktree del orquestador con `orca worktree rm` y con la
rama ya integrada, corré `python3 <scripts>/freno limpiar <rama>`: `rm` conserva la rama.
Para retomar un caído con su OK en segundo
plano, envolvé el comando de `estado` (o la sesión nueva con `run-use --id <run>` en el prompt si
dice «sin sesión») dentro de `aislado` en el worktree destino (`sh -c '<scripts>/aislado -- <comando>'`);
en foco va el comando de `estado` tal cual.
