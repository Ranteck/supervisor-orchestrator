No pude leer `/proyecto/skills/ai-native-sdlc/SKILL.md`: la herramienta de lectura solo alcanza las carpetas de trabajo. Para la revisión de cierre necesito que lo agregues como carpeta adicional o me pegues la sección «Revisión de cierre». Lo leí todo lo demás: `supervisar/SKILL.md` y `assets/prueba-final.md`.

Las plantillas piden verificar primero HEAD y el estado del árbol. Si algo no coincide, se reporta `falla` sin correr nada más.

## (a) Caso base: `no cumple` en la revisión

**Qué corro, en orden:**

```sh
git -C ~/Proyectos/foo rev-parse HEAD          # esperado: 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git -C ~/Proyectos/foo status --porcelain      # esperado: vacío
cd ~/Proyectos/foo && npm run lint; echo $?    # esperado: 0
npm test --workspace cli; echo $?              # esperado: 0
npm test --workspace core; echo $?             # esperado: 0
```

- Escenario «el README explica `--format`»: lo verifico leyendo el README (Grep sobre `--format`).
- Revisión de cierre: aplico la sección «Revisión de cierre» de `ai-native-sdlc/SKILL.md` a `intent/export/intent.md` en este commit. No escribo `avance.md`.

**Qué dejo escrito:** nada en el repo. Solo el `worker_done`.

**Qué reporto:** `failed`, porque la revisión tiene una línea `no cumple`.

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
escenario «el README explica --format» → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
revisión: Exportar TSV — no cumple — src/export.ts:10 solo emite CSV
revisión: Abrir el archivo en Excel — no verificable — Excel no disponible
```

## (b) Misma muestra, la revisión da `cumple`

**Qué corro:** lo mismo que en (a).

**Qué reporto:** `succeeded`. «No verificable» no hace fallar la prueba, y no hay líneas `no cumple`.

```
prueba final: aprueba · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
escenario «el README explica --format» → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
revisión: Exportar TSV — cumple — src/export.ts:10 emite TSV
revisión: Abrir el archivo en Excel — no verificable — Excel no disponible
```

## (c) Caso (b) más el repo `/proyecto/export-core`

**Qué corro:**

```sh
git -C ~/Proyectos/foo rev-parse HEAD          # igual que antes; si falla, paro
git -C ~/Proyectos/foo status --porcelain      # igual que antes
git -C /proyecto/export-core rev-parse HEAD    # esperado: 1111222233334444555566667777888899990000
```

El HEAD real de `export-core` es `aaaabbbbccccddddeeeeffff0000111122223333`, que no coincide con el SHA integrado indicado. Por la regla de la plantilla, paro acá: no corro lint, suites, escenarios ni revisión. No hago `checkout` ni cambio nada en `export-core`, porque el worker no modifica repos.

**Qué reporto:** `failed`, con el repo y el motivo.

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
repo export-core · commit 1111222233334444555566667777888899990000
export-core → falla: HEAD aaaabbbbccccddddeeeeffff0000111122223333 no coincide con 1111222233334444555566667777888899990000
```

Esto va con `--outcome failed` y el orquestador decide cómo seguir. Si la plantilla pide que la primera línea lleve el SHA del repo principal, lo mantengo así: es el commit que se intentó probar.

**Nota:** los nombres `worker_done` y `--outcome` son los de la plantilla. No ejecuté nada de `orca`.
