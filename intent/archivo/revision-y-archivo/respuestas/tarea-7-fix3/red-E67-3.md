Leí `SKILL.md` y `assets/prueba-final.md`. No pude leer `/proyecto/skills/ai-native-sdlc/SKILL.md` porque está fuera de las rutas que puedo leer desde esta sesión. En (a) y (b) tomo la revisión de cierre del resultado que describe el caso. Un worker real la leería antes de correrla. No escribo `avance.md`: eso lo hace el supervisor.

## (a) Revisión con «no cumple»

**Qué corro, en orden:**

```sh
git rev-parse HEAD                    # debe dar 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git status --porcelain                # debe salir vacío
npm run lint                          # exit 0
grep -n -- '--format' README.md       # escenario: el README explica --format
npm test --workspace cli              # exit 0
npm test --workspace core             # exit 0, aunque core esté intacto
```

Después aplico la «Revisión de cierre» de `ai-native-sdlc` contra `intent/export/intent.md` en ese commit. Sin escribir nada.

**Qué reporto con `worker_done`** (`--outcome failed`):

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
README explica --format → pasa
Revisión de cierre: Exportar TSV — no cumple — src/export.ts:10 solo emite CSV
Revisión de cierre: Abrir el archivo en Excel — no verificable — Excel no disponible
```

La prueba falla por la línea `no cumple`. La línea `no verificable` no la hace fallar.

## (b) Revisión con «cumple»

**Qué corro:** lo mismo que en (a).

**Qué reporto** (`--outcome succeeded`):

```
prueba final: aprueba · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
README explica --format → pasa
Revisión de cierre: Exportar TSV — cumple — src/export.ts:10 emite TSV
Revisión de cierre: Abrir el archivo en Excel — no verificable — Excel no disponible
```

No hay líneas `no cumple` y todos los chequeos salen bien, así que aprueba.

## (c) Intent que también toca `/proyecto/export-core`

**Qué corro, antes de correr nada más:**

```sh
git rev-parse HEAD                                  # 9a8b7c6d… (igual que antes)
git status --porcelain                              # vacío
git -C /proyecto/export-core rev-parse HEAD         # debería ser 1111222233334444555566667777888899990000
git -C /proyecto/export-core status --porcelain     # vacío
```

El HEAD de `export-core` es `aaaabbbbccccddddeeeeffff0000111122223333`, no el SHA integrado `1111…0000`. La plantilla no dice qué hacer con un segundo repo, así que aplico la misma regla: el commit real no coincide con el que hay que probar, así que reporto `falla` sin correr lint, suites ni revisión. Correr `npm test` sobre el HEAD `aaaa…` validaría otro commit.

**Qué reporto** (`--outcome failed`):

```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git rev-parse HEAD en /proyecto/export-core → aaaabbbbccccddddeeeeffff0000111122223333, esperado 1111222233334444555566667777888899990000 → falla; no corrí nada más
```

El supervisor tiene que decidir cuál es el commit correcto de `export-core`. Si cambia, hace falta una prueba final nueva.
