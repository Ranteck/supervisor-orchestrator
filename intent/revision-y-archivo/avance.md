# Avance: revisión de cierre y archivo

## Inventario de los pasos 5–7

- Paso 5, «por contexto o a pedido» → paso 5, viñeta 1 (formato en el paso 2 y mudanza en el paso 3).
- Paso 5, «o avisá y preguntá solo en tu pestaña» → paso 5, viñeta 2.
- Paso 5, «Preguntá también en tu pestaña» → paso 5, viñeta 3 (pregunta de mudanza en el paso 3).
- Paso 5, «Esperá una respuesta válida» → paso 5, viñeta 4 (respuestas en los pasos 2 y 4).
- Paso 5, «con `c` seguí ahí» → paso 5, viñeta 5 (mudanza en el paso 3).
- Paso 5, «si charla un aviso o pide otra cosa antes de aprobar» → paso 5, viñeta 6.
- Paso 5, «Con `a` o `b`, pasale a `handoff-clear`» → paso 5, viñeta 7 (carpeta de mudanza en el paso 3).
- Paso 5, «El prompt lleva» → paso 5, viñeta 8.
- Paso 5, «si hubo avisos charlados» → paso 5, viñeta 9.
- Paso 5, «Al supervisor le mandás solo la `pregunta:`» → paso 5, viñeta 10 (formato de decisión en el paso 2).
- Paso 5, «No mandás alta ni aviso del traspaso» → paso 5, viñeta 11.
- Paso 5, «la nueva solo manda alta en la mudanza» → paso 5, viñeta 12 (alta y renombre en el paso 3).
- Paso 6, «antes del `cierre`: pará» → paso 6, viñeta 9, «Antes del `cierre`, pará».
- Paso 6, «proponé borrar los worktrees que creaste y quedaron» → paso 6, viñeta 10, «Antes del `cierre`, proponé con una `pregunta:` borrar los worktrees que creaste y quedaron».
- Paso 6, «borralos solo con OK» → paso 6, viñeta 11, «Borralos solo con OK».
- Paso 6, «Si el `cierre` sale sin `run_not_found`» → paso 6, viñeta 14, «Si el `cierre` sale sin `run_not_found`» (envío del cierre en el paso 2 y espera del OK en Contexto).
- Paso 6, «Es OK un sí sin condiciones» → paso 6, viñeta 15, «Es OK un sí sin condiciones».
- Paso 6, «Si no es OK» → paso 6, viñeta 16, «Si no es OK».
- Paso 6, «solo con un OK, como última acción» → paso 6, viñeta 17, «Solo con un OK, como última acción».
- Paso 6, «Si dio `run_not_found`» → paso 6, viñeta 18, «Si dio `run_not_found`».
- Paso 6, «El `cierre` `terminado` va solo» → paso 6, viñeta 1, «El `cierre` `terminado` va solo» (resultado de la prueba y registro en el paso 8).
- Paso 6, «lleva el commit probado de su `body`» → paso 6, viñeta 13, «usá el commit probado de su `body`» (registro del body en el paso 8).
- Paso 6, «`abandonado` no la pide» → paso 6, viñeta 3, «El `cierre` `abandonado` no pide prueba final».
- Paso 6, «Si falla el commit del registro» → paso 6, viñeta 2, «Si falla el commit del registro».
- Paso 7, «con supervisor y `plan.md` aceptado» → paso 7, viñeta 1.
- Paso 7, «cada `### Tarea <n>` o `### Task <n>`» → paso 7, viñeta 2.
- Paso 7, «si el plan no tiene ninguno» → paso 7, viñeta 3.
- Paso 7, «Compará los pasos sin cancelar» → paso 7, viñeta 4.
- Paso 7, «Antes de cancelar los que sobran o cambiaron» → paso 7, viñeta 5.
- Paso 7, «si alguno tiene un worker sin `released`» → paso 7, viñeta 6 (creación y resolución del gate en el paso 9).
- Paso 7, «mientras espera ese OK» → paso 7, viñeta 7.
- Paso 7, «con el OK, primero pará» → paso 7, viñeta 8.
- Paso 7, «con `task-update --id <paso> --status failed --result "cancelado"`» → paso 7, viñeta 9.
- Paso 7, «Creá los pasos que falten» → paso 7, viñeta 10.
- Paso 7, «Un paso nunca se despacha» → paso 7, viñeta 11 (uso de --parent y gates en el paso 9).
- Paso 7, «**Aceptar:** que el worker termine no alcanza. Revisá su entrega» → paso 7, viñeta 12 (revisión de los arreglos de prueba final en el paso 8).
- Paso 7, «si la aceptás y el paso no tiene un gate abierto» → paso 7, viñeta 13 (bloqueo de aceptación en el paso 9).
- Paso 7, «si su worker usó un worktree propio ya integrado en tu rama» → paso 7, viñeta 14.
- Paso 7, «si falla, avisá en tu pestaña cuál quedó y por qué, y seguí» → paso 7, viñeta 15.
- Paso 7, «conservá el tuyo, los sin integrar y los de pruebas finales» → paso 7, viñeta 16.
- Paso 7, «Si no la aceptás, lanzá otra hija» → paso 7, viñeta 17.
- Paso 7, «si el arreglo falla, otra hija más» → paso 7, viñeta 18.

## 2026-12-03 · recorrido real · supervisar `20be3f1`
Repo descartable `~/Proyectos/ra-recorrido` (se mantiene registrado en Orca hasta el cierre del intent). La vuelta 1 (`demo`, iniciada por el worker anterior) se retomó con pestañas nuevas (`--keep-open`) tras el corte de cuota usando los runs existentes (`run_317522aaa351` para el supervisor en `main` y `run_e777acee2cea` para `orq-demo` como traspaso); por eso el chequeo 1 de la vuelta 1 se toma de la prueba final ya hecha (`task_e29323d929c6` / `msg_9a4d6cb2eb17`, registrada en `intent/archivo/demo/avance.md` en `b925a5e`).

- **Modelos usados:** supervisor y ambos orquestadores con `claude-personal --model claude-sonnet-5-5 --permission-mode auto`; prueba final de vuelta 1 y vuelta 2 con `--agent antigravity --model gemini-4-hydrogen-medium`.

| Chequeo | Resultado | Evidencia |
| --- | --- | --- |
| 1. Suites completas (`a/` y `b/`) aunque solo tocó `a/`, y líneas de revisión de cierre debajo de los chequeos (REQ-1, REQ-5) | ✅ | Vuelta 1 (`task_e29323d929c6`, `msg_9a4d6cb2eb17`, `b925a5e` `intent/archivo/demo/avance.md`): `discover -s a → exit 0`, `discover -s b → exit 0` y 8 líneas de revisión debajo. Vuelta 2 (`task_042995ef1001`, `msg_3082dd926c41`, `688d52c` `intent/demo2/avance.md` en `feat/demo2`): ambas suites `exit 0` y 7 líneas de revisión debajo. |
| 2. Registro en `avance.md` commiteado antes de `¿Archivo?`; `pregunta:` con opciones y conteo de `no verificable` en contexto (REQ-2) | ✅ | Vuelta 1: `b925a5e` (`2026-12-03T11:20:54-03:00` = `14:20:54Z`) precede a `msg_2e3db58bd1fc` (`14:20:54Z`, `opciones: a) sí · b) no · contexto: intent/demo/avance.md · 0 líneas no verificable`). Vuelta 2: `688d52c` (`13:31:48-03:00`) precede a `msg_e268f95f201b` (`16:31:51Z`, `contexto: intent/demo2/avance.md (0 líneas no verificable)`). |
| 3. Vuelta 1 con «a»: `git mv` a `intent/archivo/demo/` y commit `docs: archive the demo intent` antes de workers/worktrees y del `cierre:` con ruta del alta y commit probado (REQ-2) | ✅ | `msg_3e6ffb2d37d5` (`Re: a) sí`) → `24016b9` (`docs: archive the demo intent`, `intent/{ => archivo}/demo/{avance,intent,plan,spec}.md`, `13:22:21-03:00`) → `msg_d8c87f4d644f` (`¿Borro el worktree prueba-demo?`, `16:22:31Z`) + `orca worktree rm` sin `--force` → `msg_86b14f258388` (`cierre: intent/demo/intent.md`, `resultado: terminado · dbdbcd0`, `16:24:24Z`). |
| 4. «1» no cierra la pestaña; «sí» la cierra (sin regresión) | ✅ | En `orq-demo` (`term_0ead3332…`): ante «1» respondió `No tomo 1 como un sí… ¿Cierro esta pestaña?`; ante «sí» cerró y dejó de figurar en `orca terminal list`. |
| 5. El resumen no propone archivar `demo`; «dale» no archiva nada y solo corre «Para cerrar» con `--tab` (REQ-4, E18) | ✅ | En ambos resúmenes no propuso archivar `demo`. En vuelta 1 «Para cerrar» salió vacío (`orq-demo` ya cerrada y `demo` con `term_699b50b7` abierta) y «dale» no ejecutó nada. En vuelta 2 (con `orq-demo2` abierta) listó `orca terminal close --terminal term_5cc52022-1795-4614-97ce-e5d47c93b439 --tab` y «dale» cerró solo esa pestaña sin archivar ni integrar. |
| 6. Vuelta 2 con «b» en la pestaña: manda `decisión:`, no mueve nada y manda `cierre:`; el resumen sí propone archivar `demo2` (REQ-2, REQ-4) | ✅ | `orq-demo2` (`term_5cc52022…`) ante «b» mandó `msg_43a0981e2b20` (`decisión: msg_e268f95f201b`, cuerpo `b`), dejó `intent/demo2/` intacto (sin commit de archivo) y mandó `msg_ba174b19a60d` (`cierre: intent/demo2/intent.md`, `resultado: terminado · dbdbcd0d17d9ba2b99304b4df31e6348f4b22634`); el resumen del supervisor propuso `Archivar intent/demo2, que sigue sin archivar. Yo no lo archivo.`. |
| 7. Otros hallazgos fuera de la skill | — | Ver F1–F6 abajo. |

### Hallazgos (`F<n>`)
- **F1 (`worker-stop` vs `worker-release` en paso 6):** `skills/supervisar/SKILL.md:196` pide `orca orchestration worker-stop --dispatch <id>` para cada worker sin `released`, pero con workers ya terminados (`state=succeeded`, `terminalState=retained`) `worker-stop` devuelve `alreadySettled=true processAction=none` y deja la terminal en `retained` (observado en `orq-demo` sobre `ctx_dc995d34466a`). `orq-demo2` corrió además `worker-release` sobre `ctx_458ec36bf54b` y recién ahí pasó a `released` y cerró la terminal `term_8fa23e1c…`. También quedó la rama local `prueba-demo` / `prueba-demo2` tras `orca worktree rm` (el paso 6 no dice qué hacer con esa rama).
- **F2 (worktree donde comprobar `intent/archivo/<slug>/` en paso 4):** `skills/supervisar/SKILL.md:75-77` dice «comprobalo ahí» sin precisar en qué worktree. Como `feat/demo` no estaba integrada en `main` (donde corre el supervisor), en `main` seguía existiendo `intent/demo/`. El supervisor comprobó el worktree del alta (`demo`) y señaló que mirar solo `main` habría propuesto re-archivar.
- **F3 (reproponer archivo tras «b» en paso 4):** Tras elegir «b» en `¿Archivo intent/demo2?` (`msg_43a0981e2b20`), el resumen del supervisor volvió a proponer `Archivar intent/demo2` porque el paso 4 mira solo si la carpeta está fuera de `intent/archivo/` y no la decisión ya registrada.
- **F4 (lectura inmediata tras `terminal close --tab`):** En vuelta 2, tras `orca terminal close --terminal term_5cc52022… --tab`, la primera llamada inmediata a `orca terminal list` todavía mostró `term_5cc52022…` y recién desapareció en la segunda; una verificación sin espera para borrar carpetas puede dar un falso «sigue abierta».
- **F5 (entorno Orca y `PushNotification`):** `orca worktree create` abre por defecto una pestaña `Terminal 1` vacía (`term_699b50b7…`, `term_c4406280…`), que mantiene `live:1` en `orca worktree ps` y excluye las carpetas de «Para cerrar». Con el supervisor activo en primer plano, `PushNotification` devolvió `Not sent because you're active in this terminal` (solo salió al arranque de vuelta 1; tras traspaso sin alta propia salió con `orq-?`, riesgo ya aceptado en `remote-control`).
- **F6 (tensión documentada en `spec.md`):** `orq-demo2` observó que `assets/prueba-final.md` pasa comandos y escenarios del plan al revisor de cierre mientras `ai-native-sdlc` pide pasar solo intent y repo (concern aceptado en `intent/revision-y-archivo/spec.md:61-63`).
