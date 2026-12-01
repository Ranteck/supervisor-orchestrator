# Avance: remote-control

## 2026-12-01 · Tarea 1 · nombre en el Remote Control
Cuatro sesiones abiertas con `orca terminal create` en este worktree, cada una con
`--effort medium -- "$(cat <prompt>)"`: `claude -n rc-claude-n`,
`claude --remote-control rc-claude-rc`, `claude-personal -n rc-claude-personal-n` y
`claude-personal --remote-control rc-claude-personal-rc`.

- En Orca, `-n` muestra el nombre en el separador del prompt; `--remote-control` no.
- `msg_e015e495f81d` (Denis, vía supervisor): "a", las cuatro aparecen con su nombre en el celular.
- Dos turnos más en cada una (9:26). `msg_737688491cb4`: "a: las cuatro siguen con su nombre.
  Pero desde el RC Denis solo mira la sesión del supervisor (sup-); a las orq- no les da bola,
  así que no hace falta más para ellas."

**Flag:** `-n <nombre>` en los dos perfiles (sirven los dos; `-n` además se ve en Orca), antes
de `--`.

## 2026-12-01 · recorrido real (1.ª vuelta) · supervisar `26915d6` · handoff-clear `a67adb2`
Repo descartable `~/Proyectos/rc-recorrido`, supervisor y orquestador `claude --model haiku`
(la pestaña nueva del orquestador abrió con el modelo por defecto). Prompts con las rutas de las
dos skills en sus worktrees.

| Chequeo | Resultado |
| --- | --- |
| supervisor abre `orq-demo` en `feat/demo` y su pestaña sigue (REQ-6) | ✅ |
| `pregunta: ¿Hago el traspaso?` con perfiles y espera (REQ-3) | ✅ |
| push de `pregunta:` y `cierre:` (REQ-8) | ❌ F1: ningún supervisor llamó a `PushNotification` (herramienta diferida; nunca la cargó) |
| plan enmendado rehace pasos sin preguntar (REQ-4) | ❌ F2: la primera pestaña creó «paso 3/4» sin cancelar el paso 2 ni preguntar, y lanzó un worker sin `--parent`; la segunda lo detectó y preguntó |
| traspaso común cierra la vieja (REQ-5) | ❌ F3: las viejas (orquestador y supervisor) chequearon `run-current` antes de que la nueva tomara el run y terminaron el turno abiertas; el supervisor viejo cerró solo tras un aviso |
| `run-use` no duplica el run (REQ-7) | ✅ |
| supervisor nuevo con `run-use --id` en el prompt no pregunta si reemplaza | ❌ F4: preguntó |
| el supervisor no actúa solo | ❌ F5: tras el `reply` «a» a «¿borro los worktrees?», corrió él mismo `orca worktree rm` |
| `cierre` terminado tras prueba final aprobada; «1» deja la pestaña y repregunta; «sí» la cierra (REQ-5) | ✅ |
| Remote Control muestra `sup-` tras el traspaso del supervisor (REQ-1) | sin validar: Denis no ve `sup-rc-recorrido` (`msg_59033501aec4`), pero el recorrido abrió con `claude` (cuenta de laburo) y el celular muestra la personal (`sup-supervisar` corre con `claude-personal`); se repite con `claude-personal` |
| push al celular (REQ-8) | Denis: ninguna (`msg_fdc98766c5b9`), confirma F1 |
| toma frenada, `run_not_found` al cerrar, `handoff-clear` sin supervisor | sin correr |

Otros: la prueba final falló una vez por `.serena/` sin trackear (entorno; excluido en el repo
de prueba).

## 2026-12-01 · recorrido real (2.ª vuelta) · supervisar `4c092db` · handoff-clear `c7a1c87`
Mismo repo, intent `demo2`. Supervisor y orquestadores en Opus con `claude-personal` (la cuenta
que muestra el celular). Arreglos previos: F1 y F5 en `559bde3`, F3 en `c7a1c87` (`handoff-clear`).

| Chequeo | Resultado |
| --- | --- |
| Remote Control muestra `sup-rc-recorrido` y `orq-demo2` (REQ-1) | ✅ Denis, captura 16:06 (`msg_0f9a1f6437b2`) |
| supervisor abre `orq-demo2` en `feat/demo2` y su pestaña sigue (REQ-6) | ✅ |
| F1: el supervisor carga `PushNotification` con `ToolSearch` y la llama con `pregunta:` y `cierre:` (REQ-8) | ✅ las tres llamadas; Claude Code respondió «Not sent — this terminal is active», así que no llegan mientras la pestaña está activa |
| worktree de cada worker se borra al aceptar (REQ-6) | ✅ `demo2-uno`, `demo2-dos` |
| `pregunta: ¿Hago el traspaso?` y espera (REQ-3) | ✅ |
| F3: la vieja se cierra sola cuando la nueva toma el run (REQ-5) | ✅ |
| `run-use` no duplica el run (REQ-7) | ✅ |
| F5: tras el `reply` a «¿borro el worktree?», el supervisor no lo borra; lo borra el orquestador | ✅ |
| `cierre` terminado con el commit probado y «sí» cierra la pestaña (REQ-5) | ✅ |
| F7: toda decisión pasa por `pregunta:` (REQ-3) | ❌ el orquestador nuevo cerró sus tres líneas de arranque con «¿Es correcto?» solo en su pestaña; el supervisor lo notó |
| push tras traspaso sin alta propia sale `orq-?` | riesgo aceptado (concilio) |
| toma frenada, `run_not_found` al cerrar, `handoff-clear` sin supervisor | sin correr en real; cubiertos por E53(b), E6(c) y E53(a) |

Entorno: en el perfil personal, el modo automático bloqueó el script `contexto` del orquestador.
