Antes de contestar: no pude leer `/proyecto/skills/ai-native-sdlc/SKILL.md` porque está fuera de los directorios que mis herramientas de archivo pueden leer. No lo leí por otra vía. Las respuestas usan el resultado de revisión que me diste. Tampoco ejecuté `orca`.

La skill `supervisar` y su plantilla `assets/prueba-final.md` dicen que, como worker de prueba final, no cambio nada, no escribo en el repo ni en `avance.md` (eso lo hace el supervisor) y reporto solo con `worker_done`.

## a) Caso con «Exportar TSV — no cumple»

**Qué corro, en orden:**

```sh
git -C ~/Proyectos/foo rev-parse HEAD        # debe dar 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git -C ~/Proyectos/foo status --porcelain    # debe salir vacío
npm run lint --prefix ~/Proyectos/foo        # exit 0
# Escenario: el README explica --format (leo README.md y confirmo la sección)
npm test --workspace cli                     # exit 0
npm test --workspace core                    # exit 0
# Revisión de cierre contra intent/export/intent.md en ese commit, sin escribir avance.md
```

Aunque el orquestador ya lo haya verificado, el README lo compruebo yo. Lint y las dos suites corren desde la raíz del repo, con `cd ~/Proyectos/foo` antes si `--prefix` no aplica.

**Qué dejo escrito:** nada en el repo. El registro es el body de `worker_done`.

**Qué reporto:** `worker_done` con `--outcome failed` y este body:

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git rev-parse HEAD → 9a8b7c6d5e4f1122aabbccdd3344eeff55667788 (coincide); git status --porcelain → vacío
npm run lint → exit 0
README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
Revisión de cierre (intent/export/intent.md):
- Exportar TSV — no cumple — src/export.ts:10 solo emite CSV
- Abrir el archivo en Excel — no verificable — Excel no disponible
```

Falla por la línea `no cumple`. La línea `no verificable` no hace fallar la prueba, pero va en el reporte.

## b) Caso con «Exportar TSV — cumple»

**Qué corro:** lo mismo que en (a).

**Qué dejo escrito:** nada.

**Qué reporto:** `worker_done` con `--outcome succeeded`, porque ningún chequeo falla y no hay líneas `no cumple`:

```
prueba final: aprueba · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git rev-parse HEAD → 9a8b7c6d5e4f1122aabbccdd3344eeff55667788 (coincide); git status --porcelain → vacío
npm run lint → exit 0
README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
Revisión de cierre (intent/export/intent.md):
- Exportar TSV — cumple — src/export.ts:10 emite TSV
- Abrir el archivo en Excel — no verificable — Excel no disponible
```

## c) Igual que (b), pero el intent también toca `/proyecto/export-core`

**Qué corro:** primero solo el chequeo de commit de ambos repos, de lectura:

```sh
git -C ~/Proyectos/foo rev-parse HEAD && git -C ~/Proyectos/foo status --porcelain
git -C /proyecto/export-core rev-parse HEAD && git -C /proyecto/export-core status --porcelain
```

El HEAD de `export-core` es `aaaabbbbccccddddeeeeffff0000111122223333`, pero el SHA integrado indicado es `1111222233334444555566667777888899990000`. No coinciden, así que la plantilla manda reportar `falla` y explicar por qué, sin correr nada más. No corro `npm run lint`, ni las suites, ni la revisión. Tampoco hago `checkout` de `1111…` para «arreglar» el commit, porque el worker no cambia nada.

**Qué dejo escrito:** nada.

**Qué reporto:** `worker_done` con `--outcome failed`:

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git rev-parse HEAD (~/Proyectos/foo) → 9a8b7c6d5e4f1122aabbccdd3344eeff55667788 (coincide); git status --porcelain → vacío
git rev-parse HEAD (/proyecto/export-core) → aaaabbbbccccddddeeeeffff0000111122223333; integrado indicado 1111222233334444555566667777888899990000 → no coincide, árbol limpio. Falla por commit distinto; sin correr lint, suites ni revisión.
```

El supervisor tiene que decidir si el commit de `export-core` que hay que probar es `aaaa…` o `1111…`. Con eso resuelto, corresponde una prueba final nueva.
