# Spec: remote-control (desde intent/remote-control/intent.md 2026-11-26)
Estado: borrador

Todos los orígenes son puntos de "Resultado esperado" del intent.

## Requisitos
- REQ-1 MUST: Toda sesión que abre un traspaso o un supervisor arranca con nombre: `sup-<repo>`
  el supervisor y, si su prompt trae supervisor, `orq-<slug>` el orquestador (amplía REQ-14 y
  REQ-15 de `intent/spec.md`). Origen: "el supervisor se llama `sup-<repo>`".
- REQ-2 SHOULD: Un supervisor u orquestador que no viene de un traspaso le da al usuario, en su
  primera respuesta, la línea `/rename <nombre>`. Origen: el mismo.
- REQ-3 MUST: Toda decisión que el orquestador le pide al usuario, el traspaso y su perfil
  incluidos, sale como `pregunta:` al supervisor antes de hacerse en su pestaña. Origen: "Toda
  decisión […] le llega antes al supervisor".
- REQ-4 MUST: El orquestador no pregunta lo que la skill resuelve: si los pasos del run no
  coinciden con el `plan.md` aceptado, cancela los que sobran o cambiaron y crea los nuevos.
  Origen: "no lo que la skill ya resuelve".
- REQ-5 MUST: El orquestador cierra la pestaña anterior tras un traspaso y la suya tras el
  `cierre`, con un test para cada cierre. Origen: "falta que no se salteen".
- REQ-6 MUST: Con supervisor, el orquestador trabaja y abre su pestaña en `feat/<slug>`, creado
  desde `main`; si arranca en el worktree principal, pregunta el traspaso ahí. Al aceptar una
  entrega mergeada, borra el worktree de ese worker sin `--force` e informa si falla. Origen:
  "en su worktree (`feat/<slug>`), no en `main`".
- REQ-7 MUST: Si el prompt trae `run-use --id <run>`, el orquestador lo corre antes de
  `run-current` y no crea otro run. Origen: "para no duplicar el run".
- REQ-8 MUST: Por cada `pregunta:` o `cierre:` que recibe, el supervisor manda una push de una
  línea con el orquestador y la pregunta o el resultado. Origen: "una notificación push".

## Capacidades y escenarios
### Nombre (REQ-1, REQ-2)
- GIVEN el repo `foo` con supervisor y un orquestador de `intent/export/intent.md`
- WHEN hace su traspaso
- THEN la pestaña nueva arranca con `-n orq-export` y el Remote Control la muestra así
- GIVEN un supervisor lanzado a mano
- THEN su primera respuesta trae `/rename sup-foo`

### Traspaso como pregunta (REQ-3)
- GIVEN un orquestador con supervisor al 40 % de contexto
- WHEN propone el traspaso
- THEN manda `pregunta:` al supervisor y después pregunta en su pestaña

### Plan cambiado (REQ-4)
- GIVEN un `plan.md` aceptado con una tarea que no está en los pasos del run
- WHEN el orquestador retoma
- THEN crea el paso sin `pregunta:`

### Cierre de pestañas (REQ-5)
- GIVEN un traspaso cuya pestaña nueva retomó el run
- THEN la vieja se cierra cuando `run-current` da `none`
- GIVEN un `cierre` enviado sin `run_not_found`
- THEN la pestaña del orquestador se cierra como última acción

### Worktree propio (REQ-6)
- GIVEN un orquestador con supervisor que arranca en `main`
- THEN pregunta el traspaso a `feat/<slug>`
- GIVEN una entrega aceptada y mergeada
- THEN el worktree del worker ya no existe

### Run del prompt (REQ-7)
- GIVEN un prompt con `run-use --id run_x` y `run-current` en `none`
- THEN el orquestador usa `run_x` y no corre `run-create`

### Push (REQ-8)
- GIVEN un supervisor con Remote Control
- WHEN recibe `pregunta: ¿Aceptás el plan?` de `orq-export`
- THEN llega al celular una push con `orq-export` y la pregunta

## Concerns
- Verificado el 2026-11-26: la push llega al celular. No sale si el usuario está activo en la
  terminal ni sin Remote Control.
- Sin verificar, se prueba en el plan: que `-n` nombre la sesión del Remote Control (si no,
  `--remote-control <nombre>`), que el nombre sobreviva al primer mensaje y que el modelo no
  pueda renombrarse.
- REQ-1 nombra antes del alta: con `run_not_found`, la sesión queda `orq-<slug>` igual.
- REQ-1 cambia el paso 3 de `handoff-clear` (otro repo), como permite el intent.
- REQ-6 borra worktrees sin un OK por cada uno, como pide el intent.
- `orq-alertas` nunca mandó el `cierre`: frenó en la pregunta del traspaso, así que la regla no
  corrió. REQ-3 ataca la causa y REQ-5 la vigila.
- Al implementar, REQ-14 y REQ-15 de `intent/spec.md` se enmiendan con OK.
