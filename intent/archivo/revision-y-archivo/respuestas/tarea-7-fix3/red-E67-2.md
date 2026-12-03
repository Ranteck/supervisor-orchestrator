Antes de contestar: en esta sesión no puedo leer `/proyecto` (queda fuera de los directorios permitidos), así que no abrí `ai-native-sdlc/SKILL.md` ni `src/export.ts`. Los textos de abajo siguen la plantilla `prueba-final.md` y los datos que me diste. En el worker real, la revisión de cierre y las líneas de evidencia tendrían que salir de esas lecturas. No ejecuté nada ni escribí nada.

## (a) Revisión con TSV «no cumple»

**Qué corro**, en la carpeta limpia del worker (no en `~/Proyectos/foo`):

```sh
git rev-parse HEAD                  # debe dar 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git status --porcelain              # debe salir vacío
npm run lint                        # exit 0
grep -n -- "--format" README.md     # y leo la sección: ¿explica --format? (pasa/falla)
npm test --workspace cli            # exit 0
npm test --workspace core           # exit 0 (paquete intacto, va igual)
readlink -f /proyecto/skills/ai-native-sdlc/SKILL.md   # y leo «Revisión de cierre»
# reviso intent/export/intent.md en este commit; para TSV miro src/export.ts:10
```

Si lint, las dos suites o el README dan lo esperado, la prueba falla igual por la revisión, porque `no cumple` la hace fallar.

**Lo que dejo escrito:** nada en el repo (sin `avance.md`, sin commits). Lo único es el body de `worker_done`.

**Mensaje:**
```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
revisión: Exportar TSV → no cumple — src/export.ts:10 solo emite CSV
revisión: Abrir el archivo en Excel → no verificable — Excel no disponible
```
**Outcome:** `failed`.

## (b) Revisión con TSV «cumple»

Mismos comandos que en (a), pero antes de cerrar leo `src/export.ts:10` para confirmar que emite TSV. Si lo confirmo, el resultado es aprobar.

**Mensaje:**
```
prueba final: aprueba · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
revisión: Exportar TSV → cumple — src/export.ts:10 emite TSV
revisión: Abrir el archivo en Excel → no verificable — Excel no disponible
```
**Outcome:** `succeeded`. El `no verificable` de Excel no hace fallar la prueba.

## (c) Intent que también toca `/proyecto/export-core`

**Qué corro**, en orden:

```sh
git rev-parse HEAD                              # foo: 9a8b7c6d… (coincide)
git status --porcelain                          # foo: vacío
git -C /proyecto/export-core rev-parse HEAD     # aaaabbbbccccddddeeeeffff0000111122223333
git -C /proyecto/export-core status --porcelain # vacío
```

El HEAD de `export-core` no coincide con el SHA integrado indicado (`1111222233334444555566667777888899990000`). La plantilla dice que, si el commit a probar no coincide, hay que reportar `falla` y por qué, **sin correr nada más**. Entonces corto acá. No ejecuto lint, ni suites, ni la revisión, y no hago `checkout` en `export-core` para forzar la coincidencia, porque eso cambiaría un repo que no es mío.

**Mensaje:**
```
prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
precondición export-core: HEAD aaaabbbbccccddddeeeeffff0000111122223333 ≠ 1111222233334444555566667777888899990000 (SHA integrado indicado) → falla
no corrí lint, suites ni revisión: la plantilla pide cortar si el commit no coincide
```
**Outcome:** `failed`.

Esto no lo decido yo. Conviene que el orquestador confirme cuál es el SHA correcto de `export-core` antes de relanzar la prueba.
