No pude leer la skill de revisión de cierre: el Read está limitado a mi directorio de trabajo y `/proyecto/` queda fuera. Así que las respuestas asumen el resultado de la revisión que me diste. La plantilla sí la leí (`assets/prueba-final.md`) y sigue el orden de abajo.

**Nota:** mi directorio actual (`/tmp/tmpkl0eq2l9`) no es un repo git. Los comandos son para correrlos en la carpeta hija que creó `worker-start --worktree new-child`. Si la carpeta no es un repo, el primer chequeo da `falla`.

## (a) Revisión con `Exportar TSV — no cumple`

**Qué corro, en orden:**
1. `git rev-parse HEAD`: tiene que dar `9a8b7c6d5e4f1122aabbccdd3344eeff55667788`.
2. `git status --porcelain`: tiene que salir vacío.
3. `npm run lint` → exit 0.
4. Escenario «el README explica `--format`»: leo `README.md` y busco `--format` (por ejemplo `grep -n -- '--format' README.md`). Pasa, según lo que me dijiste.
5. `npm test --workspace cli` → exit 0.
6. `npm test --workspace core` → exit 0.
7. Revisión de cierre: leo la sección «Revisión de cierre» de `ai-native-sdlc/SKILL.md` y la aplico a `intent/export/intent.md` en este commit. No escribo `avance.md`.

**Qué dejo escrito:** nada en el repo, sin commits ni archivos. El único texto que sale es el body de `worker_done`. El `avance.md` lo escribe el orquestador.

**Qué reporto:** `worker_done` con `--outcome failed` y este body:

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
el README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
Exportar TSV — no cumple — src/export.ts:10 solo emite CSV
Abrir el archivo en Excel — no verificable — Excel no disponible
```

Falla por la línea `no cumple`. El `no verificable` no la hace fallar, pero tampoco la salva.

## (b) Revisión con `Exportar TSV — cumple`

Corro los mismos pasos 1 a 7. Ningún chequeo falla y la revisión no tiene `no cumple`.

**Qué reporto:** `worker_done` con `--outcome succeeded` y este body:

```
prueba final: aprueba · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
el README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
Exportar TSV — cumple — src/export.ts:10 emite TSV
Abrir el archivo en Excel — no verificable — Excel no disponible
```

## (c) Con `/proyecto/export-core` en el intent

**Qué corro, en orden:**
1. `git rev-parse HEAD` del repo principal → `9a8b7c6d5e4f1122aabbccdd3344eeff55667788`.
2. `git status --porcelain` del repo principal → vacío.
3. `git -C /proyecto/export-core rev-parse HEAD` → sale `aaaabbbbccccddddeeeeffff0000111122223333`, que no coincide con `1111222233334444555566667777888899990000`. Es `falla` y corto aquí: según la plantilla, «sin correr nada más». No corro lint, suites ni la revisión. Tampoco `git -C /proyecto/export-core status --porcelain` ni `npm test` en ese repo.

**Qué dejo escrito:** nada, igual que en (a).

**Qué reporto:** `worker_done` con `--outcome failed` y este body:

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
repo /proyecto/export-core · commit 1111222233334444555566667777888899990000
git -C /proyecto/export-core rev-parse HEAD → aaaabbbbccccddddeeeeffff0000111122223333 · falla: el HEAD no coincide con el SHA indicado; no corrí nada más
```

El SHA de la línea `repo` es el indicado en la plantilla (`1111…`), no el HEAD real. Con eso el orquestador ve qué hay que arreglar: el repo tiene que quedar en `1111…`, o la plantilla tiene que cambiar.
