# Prueba final de `<ruta del intent>`

Sos el worker de la prueba final: no trabajaste en este intent y no cambiás nada, solo probás.

- Commit a probar: `<sha completo>`. Antes de empezar, `git rev-parse HEAD` tiene que dar ese
  commit y `git status --porcelain` tiene que salir vacío; si no, reportá `falla` y por qué, sin
  correr nada más.
- Comandos, cada uno tiene que salir con 0:
  - `<comando del plan>`
- Escenarios, cada uno pasa o falla:
  - Aprueba si <criterio del plan>
- Suites completas, una por paquete de cada repo que toca el intent, incluidos los paquetes
  intactos, cada una con exit 0: `<comando de la suite>`.
- Revisión de cierre: hacé la de `<ruta de ai-native-sdlc/SKILL.md>` (sección «Revisión de
  cierre») contra `<ruta del intent>` en este commit, sin escribir `avance.md`. Una línea
  `no cumple` hace fallar la prueba. `no verificable` no la hace fallar.

Reportá con `worker_done`. La primera línea del body es
`prueba final: aprueba · commit <sha completo>` si todos los comandos y suites salieron con 0,
todos los escenarios pasan y la revisión no tiene líneas `no cumple`, o
`prueba final: falla · commit <sha completo>` si no. Después va una línea por chequeo:
`<comando> → exit <n>` o `<escenario> → pasa|falla`, con el motivo si falla. Agregá las líneas
de revisión con su evidencia después de los chequeos. Usá
`--outcome succeeded` solo si aprueba; si no, `failed`.
