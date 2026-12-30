default:
  just --list

up:
  docker-compose up -d

kill:
  docker-compose kill

build:
  docker-compose build

ps:
  docker-compose ps

exec *args:
  docker-compose exec app {{args}}

logs *args:
    docker-compose logs {{args}} -f

mm *args:
  docker compose exec app alembic revision --autogenerate -m "{{args}}"

migrate:
  docker compose exec app alembic upgrade head

downgrade *args:
  docker compose exec app alembic downgrade {{args}}

ruff *args:
  docker compose exec app ruff {{args}}

lint:
  docker compose exec app ruff check --fix src/ tests/
  docker compose exec app ruff format src/ tests/

lint-check:
  docker compose exec app ruff check src/ tests/
  docker compose exec app ruff format --check src/ tests/

# Fail on code-quality findings the base commit does not have; `just strict --debt`, `just strict --brief`.
strict *args:
  python3 scripts/strict.py {{args}}

backup:
  docker compose exec app_db scripts/backup

# examples:
# "just get-backup dump_name_2021-01-01..backup.gz" to copy particular backup
# "just get-backup" to copy directory (backups) with all dumps
mount-docker-backup *args:
  docker cp app_db:/backups/{{args}} ./{{args}}

restore *args:
    docker compose exec app_db scripts/restore {{args}}

# Run tests like CI on throwaway Postgres + Redis containers; no .env needed.
# just test-local tests/feed_turn -x
test-local *args='tests/ -x -q':
  #!/usr/bin/env bash
  set -eu
  trap 'docker rm -f ff_test_pg ff_test_redis >/dev/null 2>&1' EXIT
  docker rm -f ff_test_pg ff_test_redis >/dev/null 2>&1
  docker run -d --rm --name ff_test_pg --tmpfs /var/lib/postgresql -e POSTGRES_PASSWORD=postgres -p 55432:5432 postgres:19.0 >/dev/null
  docker run -d --rm --name ff_test_redis --tmpfs /data -p 56379:6379 redis:6.2 >/dev/null
  until docker exec ff_test_pg pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done
  DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:55432/postgres \
  REDIS_URL=redis://localhost:56379 \
  TELEGRAM_BOT_TOKEN=fake:token TELEGRAM_BOT_USERNAME=test_bot TELEGRAM_BOT_WEBHOOK_SECRET=test_secret \
  MEME_STORAGE_TELEGRAM_CHAT_ID=-1001234567890 UPLOADED_MEMES_REVIEW_CHAT_ID=-1001234567890 \
  ADMIN_LOGS_CHAT_ID=-1001234567890 \
  python3 -m pytest {{args}}
