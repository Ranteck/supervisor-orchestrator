# Plan: `supervisar-orca` (desde spec.md 2026-12-09 e intent.md 2026-12-09)
Estado: aceptado

Plan corto: las tareas 1 a 3 se usan solas, sin el plugin.

## Decisión de diseño a aprobar
El panel del plugin no reimplementa las reglas de "pregunta abierta": corre el script `estado`
de la tarea 2 (`--json`) para cada repo de `project.list`, en la misma terminal temporal de D2.
Así las reglas viven una sola vez, en la skill. Costo: el plugin depende de que la skill esté
instalada y de `python3`.

## Archivos que cambian
- En este repo (existen): `skills/supervisar/SKILL.md`, `skills/supervisar/assets/resumen.md`,
  `tests/escenarios.md` y `tests/correr-escenario`.
- En este repo (nuevos): `skills/supervisar/scripts/estado` (Python, solo biblioteca estándar,
  como `avisos`), `tests/test_estado.py`, `tests/orca/` (salidas JSON de Orca sin datos
  sensibles, servidas por un `orca` falso en el `PATH`), `.claude-plugin/marketplace.json`,
  `orca-catalog.json` y `tests/test_catalogo.py`.
- Repo nuevo y local `~/Proyectos/supervisar-orca`, con la estructura de `arquitectura.md` §4
  (manifiesto, `src/` con fuentes, vigía, worker y panel, `test/`, README). Crearlo en GitHub
  pide OK aparte.
- `~/Proyectos/handoff-clear` (existe): `.claude-plugin/` nuevo, en la tarea 7.

## Tests a escribir
| Test (comportamiento observable) | REQ |
| --- | --- |
| Escenario: el alta trae sesión y perfil | REQ-11 |
| Escenario: el traspaso manda un alta nuevo al mismo run, sin duplicado ni huérfano | REQ-11 |
| `estado` da las abiertas de las fixtures; dos corridas iguales; el `orca` falso no recibe escrituras | REQ-12 |
| `estado` arma "Sesiones" con el comando para retomar | REQ-13 |
| Panel: dos proyectos con antigüedad; la respondida sale; el conflicto se marca; los mensajes ajenos no aparecen | REQ-1, REQ-2, REQ-4 |
| Worker: tras reiniciarse muestra lo mismo, sin estado de preguntas | REQ-3 |
| `evaluar()`: una fixture por condición (a–e), su negativo y "ya despertado" | REQ-5 |
| Worker: un solo `terminal.sendText` por causa; al supervisor si me espera a mí | REQ-6 |
| Worker: ningún `sendText` a una pestaña `working` o `blocked` | REQ-7 |
| El manifiesto pide solo los permisos listados, sin bot ni `serve` | REQ-8 |
| `orca plugin test` corre en el repo del plugin | REQ-9 |
| `test_catalogo.py`: cada versión del catálogo nombra versiones existentes y compatibles | REQ-10 |

## Orden de trabajo
### Tarea 1: registro en el alta (REQ-11)
`SKILL.md`: el alta suma `· sesión: <id> · perfil: <claude|claude-personal>`; tras un traspaso la
nueva sesión manda alta, y el supervisor toma el alta más reciente del run. Se suman escenarios.

### Tarea 2: script `estado` (REQ-12, REQ-13)
Lee `orchestration inbox`, `task-list`, `worktree ps` y `terminal list` en JSON, y llama a
`avisos` para cada pestaña. Imprime la lista numerada de abiertas y el resumen de
`assets/resumen.md` con "Sesiones"; con `--json`, lo mismo en JSON. No escribe nada.

### Tarea 3: el supervisor usa `estado` (REQ-12)
Los pasos 3 y 4 de `SKILL.md` pasan a "corré `estado` y mostrá su salida". El supervisor se queda
con lo que pide criterio: push, `reply`, preguntas y "Para cerrar". Se vuelven a correr los
escenarios E3, E9 a E14 y E17. Desde acá se usa.

### Tarea 4: verificar los supuestos del plugin
Los Concerns de la spec, contra la documentación de Orca 1.4.300, anotados en
`arquitectura.md`. Solo lectura.

### Tarea 5: panel (REQ-1 a 4, 8 y 9)
Repo nuevo, manifiesto, fuentes vía `estado --json`, worker y panel.

### Tarea 6: vigía (REQ-5 a 7)
`evaluar()` puro, evento `agent.status.changed`, ítem de barra de estado, despertar con marca
guardada (D1 a).

### Tarea 7: distribución (REQ-10)
Plugin de Claude Code con `supervisar`, `handoff-clear` y hooks; marketplace y catálogo de Orca
en este repo.

### Tarea 8 (rama aparte): bot (REQ-14)
Después de la tarea 3, worktree `feat/supervisar-orca-bot` desde `feat/supervisar-orca`, solo
local: nunca se pushea ni se mergea sin OK. El supervisor del repo pasa a ser `bot:Supervisor`, y
cada `pregunta:` se vuelve un item "Te necesita" con `reply` al run. Sin symlinks de configuración
salvo con OK.

### Tarea 9: orquestador caído e instalación (REQ-5(f), REQ-6, REQ-11; enmienda 2026-12-10)
- (a) `caidos` en `estado --json` con sus tests; lectura en `fuentes.ts`, `protocol.ts`, panel y
  vigía, con un test sin eventos ni pedidos del panel. En `SKILL.md`, ante un caído el supervisor
  propone `orca terminal create --worktree path:<worktree> --command "<perfil> --resume
  <sesión>"` y espera el OK de Denis.
- (b) Instalar el plugin en la Orca de Denis desde `~/Proyectos/supervisar-orca` con `dryRun`
  activado y verificarlo con `orca plugin list`.

## Riesgos
- Cambiar `SKILL.md` puede romper escenarios que hoy pasan: la tarea 3 los vuelve a correr.
- La API de plugins de Orca cambia seguido: la tarea 4 va antes de escribir código del plugin.
- La rama del bot toca el mismo `SKILL.md`: arranca después de la tarea 3 para no pisarse.

## Prueba
- `python3 -m unittest discover tests` (incluye `estado` y el catálogo).
- `tests/correr-escenario` con los escenarios nuevos y los que se vuelven a correr.
- `orca plugin test` en `~/Proyectos/supervisar-orca`.
- Un recorrido real: reiniciar Orca con dos orquestadores vivos y retomarlos con "Sesiones".
- La prueba final de `supervisar` (paso 8), en una carpeta limpia.
