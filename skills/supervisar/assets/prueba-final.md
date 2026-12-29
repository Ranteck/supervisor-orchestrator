# Prueba final de `<ruta del intent>`

Sos el worker de la prueba final: no trabajaste en este intent y no cambiás nada, solo probás.

- Commit del repo principal a probar: `<sha completo>`. El repo principal es la carpeta
  donde arrancás, no la carpeta principal del proyecto.
- Repos adicionales, si el intent toca varios repos: `<carpeta> · <sha integrado completo>`
  (una entrada por repo).
- Antes de cualquier chequeo del plan, escenario, suite o revisión, verificá `git rev-parse HEAD`
  y `git status --porcelain` en el repo principal, y `git -C <carpeta> rev-parse HEAD` y
  `git -C <carpeta> status --porcelain` en cada repo adicional. Todos los HEAD deben coincidir
  con sus SHAs indicados y todos los estados deben salir vacíos. Si un comando falla o una
  condición no se cumple, reportá `falla` con el repo y el motivo, sin correr nada más.
- Antes de probar, consultá `python3 <ruta absoluta de scripts/nivel>`; en segundo plano, si el
  intent fue aceptado en segundo plano, corré `python3 <ruta absoluta de scripts/firma> verificar <slug> --hasta plan`
  y si no sale 0 con `válida`, reportá `falla` y no sigas. Solo si el intent ya fue aceptado por
  Denis en foco antes del cambio de nivel en `niveles.jsonl` (comprobado con
  `python3 <ruta absoluta de scripts/traza> <slug>` y la respuesta de Denis contra `niveles.jsonl`,
  nunca juzgado por la cabecera sola), su régimen de firmas sigue por foco (Denis firma spec y plan,
  sin `firma verificar` ni `cierre frena`), aunque el nivel de seguridad del proyecto (`aislado`,
  `freno integrar`, `freno publicar`) sigue vigente. Si no hay evidencia de Denis o la fecha queda
  en duda por varios cambios de nivel, frená y preguntá (reportando `falla` sin correr nada más).
- En tu carpeta, corré `python3 <ruta absoluta de scripts/grafos>` y esperá su fin antes de la
  primera consulta. Usá graphify para documentos y CodeGraph para código; si el índice falta,
  da `fallo` o `falta_comando` o falla la consulta, leé directo.
- Comandos, cada uno tiene que salir con 0:
  - `<comando del plan>`
- Escenarios, cada uno pasa o falla:
  - Aprueba si <criterio del plan>
- Suites completas, una por paquete de cada repo que toca el intent, incluidos los paquetes
  intactos, cada una con exit 0: `<comando de la suite>`. Si el repo corre pruebas en un pipeline
  (p. ej. `.github/workflows/`), usá el mismo comando del pipeline, sin saltear ninguna, y sin lo
  que tiene la PC y el pipeline no: herramientas, identidad y configuración de git, y carpeta
  personal. Si el comando no lo aísla solo, aislalo vos (`HOME` vacía, `GIT_CONFIG_GLOBAL` y
  `GIT_CONFIG_SYSTEM` en `/dev/null`, y un `PATH` sin esas herramientas). Corré a la vez las partes
  que no dependan entre sí.
- Entrega: el plan tiene `## Entrega y vuelta atrás` con sus cinco campos completos
  (`Antes de la prueba final:`, `Después del merge:`, `Comprobación:`,
  `Señal para volver atrás:`, `Cómo deshacer:`) o la línea `No aplica: <motivo>`; si no, `falla`.
  Cada paso de `Antes de la prueba final:` se verifica con su comprobación; si no se cumple,
  `falla`. Plan: `<ruta del plan>`.
- Revisión de cierre: hacé la de `<ruta de ai-native-sdlc/SKILL.md>` (sección «Revisión de
  cierre») contra `<ruta del intent>` en este commit, sin escribir `avance.md`. Una línea
  `no cumple` hace fallar la prueba. `no verificable` no la hace fallar.
- Pruebas tocadas (si te pasaron líneas de `pruebas.py mirar`): leé la diferencia de cada una y
  reportá una línea por archivo, copiada exacta de `mirar` (sin viñeta ni espacios al inicio),
  cambiando solo el estado final por `legítima · <referencia>` o `sin motivo · <qué afloja>`:
  `prueba tocada: <ruta> · <anterior>..<nuevo> · legítima · <referencia>` o
  `prueba tocada: <ruta> · <anterior>..<nuevo> · sin motivo · <qué afloja>`. En renombres conservá
  `<nuevo>:<destino>` y en borradas el `<nuevo>` en ceros que imprime `mirar`. La referencia es
  `<ruta> REQ-<n>` (un `.md` dentro de `intent/`, con ese `REQ-<n>` presente en el commit revisado)
  o un `msg_…` de la bandeja (que no sea un `worker_done` y tenga fecha legible no posterior al
  despacho del revisor), nunca una cita. No uses ` · ` extra en la referencia ni en `<qué afloja>`, porque
  rompe el formato de la línea. Tampoco `→`, `->`, «no cumple» ni «no verificable» en esas líneas, porque
  `cierre` los lee como veredicto. Una
  `sin motivo` hace fallar la prueba.

Reportá con `worker_done`. La primera línea del body es
`prueba final: aprueba · commit <sha completo>` si todos los comandos y suites salieron con 0,
todos los escenarios pasan, ninguna prueba tocada es `sin motivo` y la revisión no tiene líneas
`no cumple`, o
`prueba final: falla · commit <sha completo>` si no. Debajo de esa primera línea, agregá
`repo <carpeta> · commit <sha>` por cada repo adicional, con el SHA indicado en esta plantilla.
Después va una línea por chequeo:
`<comando> → exit <n>` o `<escenario> → pasa|falla`, con el motivo si falla. Con más de un repo, el
comando nombra su carpeta. Con `aprueba`, un
chequeo fallido solo se admite si el mismo comando o escenario pasa en una línea posterior o, en una
prueba negativa, como `<comando> → exit <n> (esperado)`. Agregá las líneas
de revisión con su evidencia y las de `prueba tocada:` (si hubo) después de los chequeos. Usá
`--outcome succeeded` solo si aprueba; si no, `failed`.
