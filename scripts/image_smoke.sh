#!/usr/bin/env bash
# Builds the production image, migrates an empty database with it, starts the API and the Prefect
# runner, and fails if either does not come up. Needs only Docker.
set -euo pipefail
cd "$(dirname "$0")/.."

name=ff-smoke-$$
cleanup() {
    docker rm -fv "$name-pg" "$name-redis" "$name-api" "$name-flows" >/dev/null 2>&1 || true
    docker network rm "$name" >/dev/null 2>&1 || true
    docker rmi "$name" >/dev/null 2>&1 || true
}
trap cleanup EXIT

wait_for() {
    local what=$1 container=$2
    shift 2
    for _ in $(seq 60); do
        if "$@" >/dev/null 2>&1; then
            echo "OK: $what"
            return
        fi
        [ "$(docker inspect -f '{{.State.Running}}' "$container")" = true ] || break
        sleep 1
    done
    echo "FAILED: $what"
    docker logs --tail 60 "$container"
    exit 1
}

docker build -q -f Dockerfile.prod -t "$name" .
docker network create "$name" >/dev/null
docker run -d --name "$name-pg" --network "$name" --tmpfs /var/lib/postgresql \
    -e POSTGRES_PASSWORD=postgres postgres:19.0 >/dev/null
docker run -d --name "$name-redis" --network "$name" redis:6.2 >/dev/null
wait_for "Postgres is up" "$name-pg" docker exec "$name-pg" pg_isready -h 127.0.0.1 -U postgres

app=(--network "$name" -v "$PWD/tests/image_smoke:/smoke:ro"
    -e PYTHONPATH=/smoke:/src
    -e ENVIRONMENT=PRODUCTION
    -e DATABASE_URL="postgresql+asyncpg://postgres:postgres@$name-pg:5432/postgres"
    -e REDIS_URL="redis://$name-redis:6379"
    -e CORS_ORIGINS='[]' -e CORS_HEADERS='[]'
    -e TELEGRAM_BOT_TOKEN=1:smoke -e TELEGRAM_BOT_WEBHOOK_SECRET=smoke)

docker run --rm "${app[@]}" "$name" alembic upgrade head
docker run -d --name "$name-api" "${app[@]}" "$name" >/dev/null
docker run -d --name "$name-flows" "${app[@]}" -e PROCESS=flows "$name" >/dev/null

wait_for "API answers /healthcheck" "$name-api" docker exec "$name-api" python -c \
    'import urllib.request; urllib.request.urlopen("http://127.0.0.1:9000/healthcheck", timeout=2)'
wait_for "Prefect runner serves the flows" "$name-flows" \
    sh -c "docker logs $name-flows 2>&1 | grep -q 'being served'"
