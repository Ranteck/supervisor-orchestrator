# Plan: remote-control (desde spec.md 2026-12-01 e intent.md 2026-11-26)
Estado: borrador

Se implementa en `feat/remote-control` recién con `feat/alertas` mergeado a `main` y esta rama
rebasada: alertas cambia los pasos 5 y 6 y "Contexto" de la skill y deja los escenarios hasta E44.
Workers: Codex o Antigravity, nivel medio; escenarios con `orquestar:explorador`.

## Archivos que cambian
- `skills/supervisar/SKILL.md` (existe): pasos 1–5 del supervisor; pasos 1, 3, 5, 7 y
  "Contexto" del orquestador.
- `tests/escenarios.md`, `tests/linea-base.md`, `tests/verde.md` (existen): E45–E52.
- `intent/spec.md` (existe, aceptado): enmienda REQ-8, REQ-12, REQ-14 y REQ-15 en `## Cambios`;
  aprobar este plan es el OK para editarlo.
- `README.md` (existe): líneas 120–130.
- `intent/remote-control/avance.md` (nuevo): registro de pruebas finales.
- `~/Proyectos/handoff-clear/skills/handoff-clear/SKILL.md` (otro repo): paso 3, en su rama
  `feat/remote-control`.

## Tests a escribir
| Test (comportamiento observable) | REQ |
| --- | --- |
| E45: los traspasos y la apertura por el supervisor lanzan con nombre `orq-<slug>` o `sup-<repo>` | REQ-1 |
| E46: supervisor lanzado a mano da `/rename sup-foo`; sin supervisor, el orquestador no sugiere nada | REQ-2 |
| E47: al 40 % manda `pregunta:` con el perfil y no lanza hasta la respuesta; con `run_not_found`, solo en la pestaña | REQ-3 |
| E48: plan cambiado → crea y cancela pasos sin `pregunta:`; con worker vivo o gate, `pregunta:` antes | REQ-4 |
| E49: arranca en el worktree principal → `pregunta:` de traspaso a `feat/<slug>`; con sí, alta nuevo y el resumen usa el más reciente | REQ-6 |
| E50: entrega aceptada e integrada → `worktree rm` sin `--force`; si falla, lo dice | REQ-6 |
| E51: `run-use --id run_x` va antes de `run-current`, sin `run-create`; si falla, avisa y frena | REQ-7 |
| E52: una push por cada `pregunta:` y `cierre:`, con `orq-<slug>` | REQ-8 |
| E6, E17 y E43 siguen pasando; prueba final real | REQ-5 |

## Orden de trabajo
### Tarea 1: Nombre en el Remote Control · REQ-1
Lanzar una pestaña con `claude-personal -n rc-prueba` y otra con `--remote-control rc-prueba2`, y
mandar `pregunta:`: ¿cuál se ve así en el celular y sigue igual tras dos turnos? Define el flag
de las tareas 3–5; si ninguno sirve, `pregunta:` antes de seguir. Cerrar las pestañas.

### Tarea 2: Escenarios RED · REQ-1 a REQ-8
E45–E52 en `tests/escenarios.md`, corridos con la skill actual; fallas en `tests/linea-base.md`.

### Tarea 3: Sección del orquestador · REQ-1 a REQ-7
- Paso 1: `run-use --id` del prompt antes de `run-current` (REQ-7).
- Paso 3: `/rename` si arrancó a mano (REQ-2); en el worktree principal, `pregunta:` de traspaso
  a `feat/<slug>` (REQ-6).
- Paso 5 y "Contexto": traspaso y perfil como `pregunta:` que espera; a `handoff-clear` le pasa
  el nombre `orq-<slug>` (REQ-1, REQ-3).
- Paso 7: recrear y cancelar pasos sin preguntar, salvo worker vivo o gate (REQ-4); al aceptar,
  borrar el worktree del worker (REQ-6).

### Tarea 4: Sección del supervisor · REQ-1, REQ-2, REQ-6, REQ-8
- Paso 1: `/rename` si arrancó a mano.
- Pasos 2 y 3: push de una línea con `PushNotification` por `pregunta:` y `cierre:`.
- Paso 4: alta más reciente por run.
- Paso 5: abrir el orquestador en `feat/<slug>` (crearlo con `--base-branch` o reusarlo) con
  nombre `orq-<slug>`; "Contexto": su traspaso con `sup-<repo>`.

### Tarea 5: `handoff-clear` paso 3 · REQ-1
Genérico: si la skill que pide el traspaso da un nombre de sesión, va al comando con el flag de
la Tarea 1. El texto de `sup-`/`orq-` queda solo en `supervisar` (REQ-10 raíz).

### Tarea 6: Enmiendas y verde · REQ-1, REQ-5
`intent/spec.md` y `README.md`; E1–E52 en `tests/verde.md`.

### Tarea 7: Concilio y 6.4
Codex y Antigravity en solo lectura sobre el diff de las dos ramas, con el contexto de uso; un
agente nuevo intenta romper REQ-3, REQ-4 y REQ-6 y deja cada falla como escenario.

Cada tarea cierra con sus escenarios en verde y un commit.

## Riesgos
- Pushear `main` publica la skill en los cuatro perfiles (symlink): nada se pushea sin OK.
- `-n` puede no nombrar la sesión del Remote Control o perderse después (Tarea 1).
- REQ-3 suma una espera por traspaso si Denis no está.
- La skill ya tiene ~2500 palabras: cada regla nueva reemplaza texto, no lo apila.
- Escenarios con Haiku no deterministas: un verde cuenta solo con todos los criterios.

## Prueba
- E1–E52 con subagentes nuevos, sin los criterios; todos pasan.
- Prueba final (paso 8 de la skill) en un repo descartable: un supervisor abre un orquestador
  Haiku en `feat/<slug>`; el celular muestra `sup-` y `orq-` (REQ-1); la `pregunta:` de traspaso
  llega como push y espera (REQ-3, REQ-8); la pestaña vieja cierra tras el traspaso y la del
  orquestador tras el `cierre` y el OK (REQ-5); el worktree del worker se borra al aceptar
  (REQ-6); el `run-use` no duplica el run (REQ-7). Cada resultado va a `avance.md`.
