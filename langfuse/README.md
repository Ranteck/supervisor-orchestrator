# Langfuse local (a demanda)

Basado en el [Docker Compose oficial de Langfuse](https://langfuse.com/self-hosting/deployment/docker-compose) ([`docker-compose.yml`](https://github.com/langfuse/langfuse/blob/main/docker-compose.yml)), con todas las imágenes fijadas a versión o digest y todos los puertos publicados solo en `127.0.0.1`.

## 1. Preparar secretos en `.env`

`supervisar/langfuse/.env` está ignorado por Git. `traza` lo lee solo de la carpeta principal del repo, no de un worktree. Crealo con secretos aleatorios antes del primer arranque (o copiando `.env.example` y completando los placeholders):

```sh
cd supervisar/langfuse
PG=$(openssl rand -hex 16)
MINIO=$(openssl rand -hex 16)
cat > .env <<EOF
NEXTAUTH_URL=http://127.0.0.1:3000
POSTGRES_USER=postgres
POSTGRES_DB=postgres
POSTGRES_PASSWORD=${PG}
DATABASE_URL=postgresql://postgres:${PG}@postgres:5432/postgres
SALT=$(openssl rand -hex 16)
ENCRYPTION_KEY=$(openssl rand -hex 32)
NEXTAUTH_SECRET=$(openssl rand -hex 32)
CLICKHOUSE_USER=clickhouse
CLICKHOUSE_PASSWORD=$(openssl rand -hex 16)
REDIS_AUTH=$(openssl rand -hex 16)
MINIO_ROOT_USER=minio
MINIO_ROOT_PASSWORD=${MINIO}
LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_BATCH_EXPORT_SECRET_ACCESS_KEY=${MINIO}
EOF
```

## 2. Levantar

```sh
cd supervisar/langfuse
docker compose up -d
```

Esperá a que responda (suele tardar 2-3 minutos la primera vez):

```sh
curl -sf http://127.0.0.1:3000/api/public/health
```

## 3. Crear claves y apuntar `traza --exportar`

1. Abrí <http://127.0.0.1:3000>, creá tu usuario (Sign up), una organización y un proyecto.
2. En **Project Settings → API Keys**, generá un par de claves (`pk-lf-...` y `sk-lf-...`).
3. Agregalas al mismo `supervisar/langfuse/.env` con la URL base (sin `/api/public/otel/v1/traces`, porque `traza` se lo agrega):

```dotenv
SUPERVISAR_LANGFUSE_URL=http://127.0.0.1:3000
SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-...
SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-...
```

4. Exportá el trace de un intent hacia `/api/public/otel/v1/traces`:

```sh
cd "$(git rev-parse --show-toplevel)"
./supervisar/skills/supervisar/scripts/traza <slug> --exportar
```

El `trace_id` se mantiene al reexportar el mismo intent. Los spans `chat` conservan sus IDs si se agregan
eventos y se mantiene la señal elegida para ese participante. Si cambia la señal elegida (por ejemplo,
cuando llegan logs y antes solo había métricas), Langfuse puede conservar spans `chat` de ambas exportaciones.
La primera reexportación desde una versión que numeraba los eventos también puede duplicar esos spans.

El trace exporta rutas de worktree y nombra a cada participante por rol y handle, por ejemplo
`worker:term_…`. Los títulos de tareas solo se muestran en el Markdown local. El trace excluye
prompts, respuestas y cuerpos de mensajes.

## 4. Bajar

```sh
cd supervisar/langfuse
docker compose down
```

Para borrar también los volúmenes locales (datos y contraseñas guardadas): `docker compose down -v`.

## 5. Opcional: claves en Bitwarden Secrets Manager

Sin Bitwarden, todo sigue con el `.env` de los pasos anteriores.

### Secretos a cargar

En Bitwarden, creá un secreto por cada uno de estos nombres, con el valor de tu `.env`.

- Compose requiere `POSTGRES_PASSWORD`, `DATABASE_URL`, `SALT`, `ENCRYPTION_KEY`, `NEXTAUTH_SECRET`, `CLICKHOUSE_PASSWORD`, `REDIS_AUTH` y `MINIO_ROOT_PASSWORD`. Si falta alguno de los ocho, falla. Las tres `LANGFUSE_S3_*_SECRET_ACCESS_KEY` usan por defecto `MINIO_ROOT_PASSWORD`.
- Al guardar la credencial se comprueba que estén `SUPERVISAR_LANGFUSE_PUBLIC_KEY` y `SUPERVISAR_LANGFUSE_SECRET_KEY`.

Con `--env-file /dev/null`, Compose también pierde las opciones de tu `.env`. Cargá las secretas en Bitwarden con su nombre (`LANGFUSE_INIT_USER_PASSWORD`, `LANGFUSE_AI_API_KEY`, `SMTP_CONNECTION_URL`, por ejemplo) y pasá las demás como variables de entorno solo al comando de `bws` y sus procesos hijos.

### Comparar antes de levantar

Abrí una terminal nueva para que una variable exportada no tape diferencias. Reemplazá `<id>` por el ID del proyecto de Bitwarden. La comparación excluye las dos claves de exportación.

```zsh
cd supervisar/langfuse
a=$(docker compose config --hash '*' | sort)
b=$(bws run --project-id <id> -- "docker compose --env-file /dev/null config --hash '*'" | sort)
if [ -z "$a" ] || [ -z "$b" ]; then echo 'NO SE PUDO COMPARAR'
elif [ "$a" = "$b" ]; then echo IGUALES
else echo DISTINTAS; diff <(echo "$a") <(echo "$b") | grep '^[<>]' | cut -d' ' -f2 | sort -u; fi
```

- `NO SE PUDO COMPARAR` indica que faltó una configuración. Revisá el error de Compose o Bitwarden.
- `DISTINTAS` lista los servicios que cambian. No levantes Langfuse hasta corregir las diferencias.
- `IGUALES` confirma que los servicios tienen la misma configuración. Ya podés levantar Langfuse.

```sh
bws run --project-id <id> -- docker compose --env-file /dev/null up -d
```

Sin los secretos en el `.env`, usá también `bws run --project-id <id> -- docker compose --env-file /dev/null` seguido de `down`, `ps` o `logs`.

### Credencial para `traza --exportar`

Guardá la URL y las dos claves cifradas con systemd para exportar sin el token de Bitwarden. Reemplazá `http://127.0.0.1:3000` por la `SUPERVISAR_LANGFUSE_URL` de tu `.env`.

```sh
mkdir -p -m 700 ~/.config/credstore.encrypted
bws run --project-id <id> -- ': "${SUPERVISAR_LANGFUSE_PUBLIC_KEY:?}" "${SUPERVISAR_LANGFUSE_SECRET_KEY:?}"; printf "SUPERVISAR_LANGFUSE_URL=http://127.0.0.1:3000\nSUPERVISAR_LANGFUSE_PUBLIC_KEY=%s\nSUPERVISAR_LANGFUSE_SECRET_KEY=%s\n" "$SUPERVISAR_LANGFUSE_PUBLIC_KEY" "$SUPERVISAR_LANGFUSE_SECRET_KEY" | systemd-creds encrypt --user --name=langfuse-export - "$HOME/.config/credstore.encrypted/langfuse-export"' && echo GUARDADA
```

`traza` usa la credencial solo cuando systemd se la entrega; corrido a mano sigue con el `.env`. La ruta de `LoadCredentialEncrypted` va absoluta (`$HOME/…`): así la unidad falla si falta el archivo.

### Exportar cada hora

Si cambiás las claves de exportación en Bitwarden, volvé a guardar la credencial, ejecutá `systemctl --user stop supervisar-langfuse` y relanzá la unidad con el comando de abajo. La unidad conserva la credencial que recibió al arrancar.

```sh
systemd-run --user --unit=supervisar-langfuse --collect -p SyslogIdentifier=supervisar-langfuse \
  --working-directory=<carpeta principal del repo> --setenv=PATH="$PATH" \
  -p LoadCredentialEncrypted=langfuse-export:"$HOME/.config/credstore.encrypted/langfuse-export" \
  /usr/bin/bash -c 'while true; do supervisar/skills/supervisar/scripts/traza <slug> --exportar; sleep 3600; done'
```

Para exportar varios intents, reemplazá `-c '…'` por la ruta absoluta de un script propio. La salida queda en `journalctl --user -t supervisar-langfuse` (con `-u` pueden faltar líneas de procesos cortos) y la unidad no vuelve sola tras reiniciar la PC.

### Exportar al cerrar un intent

```sh
systemd-run --user --wait --pipe --collect \
  --working-directory=<carpeta principal del repo> --setenv=PATH="$PATH" \
  -p LoadCredentialEncrypted=langfuse-export:"$HOME/.config/credstore.encrypted/langfuse-export" \
  <carpeta principal del repo>/supervisar/skills/supervisar/scripts/traza <slug> --exportar
```
