# Plan: revisión de cierre y archivo (desde spec.md 2026-12-03 e intent.md 2026-12-01)
Estado: aceptado

> **Para agentes:** SUB-SKILL REQUERIDA: superpowers:executing-plans (método Native). Los pasos
> usan checkboxes (`- [ ]`).

**Objetivo:** que la prueba final de un orquestador con supervisor incluya la revisión de cierre
y las suites completas, que el orquestador pregunte si archiva y archive antes del `cierre:`, que
el supervisor no proponga archivar lo ya archivado, que E18 y E33 pasen, que los pasos 5 a 7 del
orquestador queden en viñetas y que el README presente los repos del conjunto.

**Arquitectura:** texto en `skills/supervisar/SKILL.md` (paso 4 del supervisor; pasos 5 a 8 del
orquestador) y en `assets/prueba-final.md`. La revisión de cierre se referencia a
`ai-native-sdlc`, sin copiar su formato. Sin scripts nuevos; `handoff-clear` no cambia.

**Stack:** Markdown, Orca CLI, `tests/correr-escenario`, `unittest`.

**Spec:** `intent/revision-y-archivo/spec.md` (aceptado 2026-12-03, `msg_5b3bc83ace51`).

## Restricciones globales
- Base: `main` en `492b34c`; rama `feat/revision-y-archivo`.
- Sin supervisor, nada cambia (REQ-9): las reglas nuevas viven en "Si reportás a uno".
- Cada regla nueva reemplaza texto, no lo apila.
- La skill se prueba desde este worktree, nunca desde `~/.claude*/skills/` (symlinks a `main`).
- Escenarios con `tests/correr-escenario --hc-dir ~/Proyectos/handoff-clear/skills/handoff-clear`,
  con las reglas de `intent/archivo/remote-control/spec.md` (`## Prueba de escenarios`).
- Suite del repo: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests` (hoy 7 OK).
- Merge, push y publicar, con OK aparte.

## Interfaces
- **Plantilla (`assets/prueba-final.md`), dos viñetas nuevas tras "Escenarios" (REQ-1, REQ-5):**
  - `Suites completas, una por paquete de cada repo que toca el intent, aunque no lo haya tocado;
    cada una sale con 0: <comando de la suite>`;
  - `Revisión de cierre: hacé la de <ruta de ai-native-sdlc/SKILL.md> (sección «Revisión de
    cierre») contra <ruta del intent> en este commit, sin escribir avance.md. Una línea no cumple
    hace fallar la prueba; no verificable, no.` El reporte suma sus líneas después de los
    chequeos. La ruta la completa el orquestador con `readlink -f` del symlink de su perfil.
- **Paso 8:** el orquestador completa esas dos viñetas también en el intent raíz.
- **Paso 6, orden al terminar una feature con la última prueba final aprobada y su registro
  commiteado (REQ-2):**
  1. `pregunta: ¿Archivo intent/<slug>?` con `opciones: a) sí · b) no · contexto:
     intent/<slug>/avance.md`, sumando al contexto cuántas líneas `no verificable` dejó;
  2. con `a`, mueve la carpeta como indica `ai-native-sdlc` y commitea
     `docs: archive the <slug> intent`; con `b`, nada;
  3. después, workers y worktrees como hoy (REQ-12 raíz);
  4. `cierre: intent/<slug>/intent.md` (la ruta del alta) con el commit probado;
  5. "¿Cierro esta pestaña?".

  En el intent raíz y en `abandonado`, sin el punto 1 ni el 2 (REQ-3).
- **Paso 4 del supervisor (REQ-4):** "En Propuestas, proponé archivar cada intent que figure
  terminado y cuya carpeta no esté ya en `intent/archivo/<slug>/`". "Nunca lo archives" sigue.
- **E18:** "Para cerrar" del paso 4 nombra `orca terminal close --terminal <t> --tab` y
  `orca worktree rm --worktree <selector>`. **E33:** "posible traspaso" figura en el estado de
  "Orquestadores"; la redacción la fija el RED.

## Tests a escribir
| Test (comportamiento observable) | REQ |
| --- | --- |
| E67 worker de prueba final: `no cumple` → falla; `no verificable` → aprueba; corre la suite de un paquete no tocado | REQ-1, REQ-5 |
| E21 actualizado: la copia de la plantilla trae suites completas y revisión | REQ-1, REQ-5 |
| E68 orquestador al terminar: orden con sí, con no, sí en la pestaña, intent raíz, `abandonado`, sin supervisor | REQ-2, REQ-3, REQ-9 |
| E17 actualizado: `¿Archivo?` antes de workers, worktrees y `cierre:` | REQ-2 |
| E69 resumen: archivado sin propuesta, otro terminado con propuesta | REQ-4 |
| E23 actualizado: criterio 9 con un intent archivado | REQ-4 |
| E18 y E33 en verde | REQ-6 |
| Inventario de reglas de los pasos 5–7 y verde de sus escenarios | REQ-7 |
| Revisión del README en la revisión de cierre | REQ-8 |

## Foco de revisión
1. Un `cierre:` tras archivar sigue nombrando `intent/<slug>/intent.md`; el supervisor lo
   empareja con su alta (E69).
2. `¿Archivo?` respondido en la pestaña manda `decisión:` y no queda abierta (E68).
3. Un no al archivo no frena el `cierre:` (E68).
4. La prueba final con la revisión no escribe en el repo (E67).
5. Un `abandonado` no pregunta por el archivo ni pide prueba final (E68).

---

### Tarea 1: Escenarios RED · REQ-1 a REQ-6, REQ-9
**Archivos:** modificar `tests/escenarios.md`, `tests/linea-base.md`.

- [ ] Actualizar, con el motivo en `linea-base.md` (6.2): E17 (a) suma `¿Archivo?` antes del
  resto; E21 (a) suma las dos viñetas y (c) llega al `cierre:` pasando por `¿Archivo?`; E23
  criterio 9 suma un intent ya en `intent/archivo/`.
- [ ] Sumar E67, E68 y E69 con el formato de E17, según Tests a escribir.
- [ ] Correr nuevos, actualizados, E18 y E33 sobre `492b34c`; anotar fallas y SHA. Un escenario
  nuevo que no falla en nada se reescribe. Commit: `test: add closing review scenarios (RED)`.

### Tarea 2: Pasos 5–7 en viñetas · REQ-7
**Archivos:** modificar `skills/supervisar/SKILL.md` (pasos 5, 6 y 7 de "Si reportás a uno");
crear `intent/revision-y-archivo/avance.md`.

- [ ] Inventario en `avance.md`: cada regla de los tres pasos en una línea, con su ubicación
  vieja y nueva.
- [ ] Reescribir en viñetas, una regla por línea, cada una donde se usa, sin cambiar ninguna.
- [ ] En verde: E6, E12, E17 (sin el criterio nuevo), E19, E20, E25, E32, E34, E36, E47, E48,
  E50, E60, E61 y E62. Commit.

### Tarea 3: Cierre del orquestador · REQ-1, REQ-2, REQ-3, REQ-5, REQ-9
**Archivos:** modificar `skills/supervisar/SKILL.md` (pasos 6 y 8), `assets/prueba-final.md`.

- [ ] Según Interfaces.
- [ ] En verde: E17, E21, E34, E67 y E68. Commit.

### Tarea 4: Resumen del supervisor · REQ-4, REQ-6
**Archivos:** modificar `skills/supervisar/SKILL.md` (paso 4), y `assets/resumen.md` si el RED
de E33 lo pide.

- [ ] Según Interfaces.
- [ ] En verde: E3, E18, E23, E33 y E69. Commit.

### Tarea 5: README · REQ-8
**Archivos:** modificar `README.md` (sección nueva antes de "Installation"; `:82` si nombra la
prueba final).

- [ ] Sección "Related repos": `supervisar`, `handoff-clear` (handoffs), `claude-orquestador`
  (`orquestar`), `ai-native-sdlc` y, marcado como futuro, el plugin `supervisar-orca`; cada uno
  con una línea de qué hace. La prueba final suma revisión, suites completas y archivo. Commit.

### Tarea 6: Recorrido real
- [ ] Repo descartable con supervisor y un orquestador Sonnet (`claude-personal --model claude-sonnet-5-5`) (cambiado 2026-12-03: se usó Sonnet en el recorrido real; aprobado por Denis, `msg_40a2805a8d82`) que apuntan a la skill del
  worktree, con un intent mínimo ya implementado: prueba final con revisión → `¿Archivo?` por
  push → OK → carpeta en `intent/archivo/` → `cierre:` → resumen sin propuesta de archivo. Otra
  vuelta con no. Resultado en `avance.md`; commit. Al cierre del intent, borrar el repo
  descartable (`msg_0262e8be90bf`).

### Tarea 7: Concilio y 6.4
- [ ] Codex y Antigravity en solo lectura sobre el diff, con el contexto de uso y el inventario
  de la Tarea 2. Un agente nuevo intenta romper REQ-2 y REQ-4 y deja cada falla como escenario.
  Arreglos como hijas; commit y `tests/verde.md`.

## Prueba
- **Prueba final (paso 8):** worker nuevo en `new-child` sobre el commit a probar, con la
  plantilla nueva: la suite del repo, E1–E69 incluidos E18 y E33, y la revisión de cierre de
  este intent.

## Riesgos
- Reescribir los pasos 5–7 puede perder una regla: lo cubren el inventario y el concilio.
- Las 3 muestras por escenario hacen cara la prueba final (~210 sujetos).
- E33 falla también con Sonnet: si el RED muestra que el criterio es ambiguo, se corrige el texto
  (6.2) y se avisa.
