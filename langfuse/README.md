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
