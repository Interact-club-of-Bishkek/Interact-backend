#!/bin/bash
# Выкладка на прод. Запускается из /root/deploy/run.sh на сервере уже ПОСЛЕ git pull:
#   bash deploy/deploy.sh <коммит до обновления>
# Порядок: бэкап базы → сборка → перезапуск бэкенда (миграции и статику делает entrypoint)
# → проверка сайта. Мониторинг и nginx перезапускаются, только если менялись их файлы.
set -euo pipefail

OLD="$1"
NEW="$(git rev-parse HEAD)"
SITE="https://interact-club.kg/"
CHANGED="$(git diff --name-only "$OLD" "$NEW")"

say() { echo "[$(date '+%F %T')] $*"; }

# Если деплой сорвался, возвращаем папку с кодом на прошлый коммит. Иначе повторный
# запуск увидит, что код уже свежий, и напишет «Новых изменений нет», ничего не выложив.
# Контейнеры и базу это не откатывает. --keep не трогает локальные правки на сервере.
on_exit() {
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        say "Деплой не завершён. Исправьте причину и запустите его ещё раз"
        git reset -q --keep "$OLD" || say "Не удалось вернуть код на $OLD, верните вручную"
    fi
}
trap on_exit EXIT

say "Обновление $(git rev-parse --short "$OLD") → $(git rev-parse --short "$NEW")"
echo "$CHANGED" | sed 's/^/  /'

say "Бэкап базы"
/root/backups/backup_db.sh
say "Бэкап: $(ls -t /root/backups/daily | head -1)"

say "Сборка бэкенда"
docker compose build -q backend

say "Перезапуск бэкенда"
STARTED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
docker compose up -d --no-deps backend

say "Жду, пока бэкенд поднимется"
ok=""
for _ in $(seq 1 45); do
    if docker logs --since "$STARTED" interact_backend 2>&1 | grep -q "Listening at"; then ok=1; break; fi
    sleep 2
done
docker logs --since "$STARTED" interact_backend 2>&1 | grep -E "Applying|Traceback|Error" | sed 's/^/  /' || true
if [ -z "$ok" ]; then
    say "ОШИБКА: бэкенд не запустился за 90 секунд"
    docker logs --since "$STARTED" interact_backend 2>&1 | tail -40
    exit 1
fi

if echo "$CHANGED" | grep -q "^monitor/"; then
    say "Менялся мониторинг — пересобираю"
    docker compose build -q monitor
    docker compose up -d --no-deps monitor
fi

if echo "$CHANGED" | grep -q "^nginx/"; then
    say "Менялся nginx — проверяю конфиг"
    img="$(docker inspect -f '{{.Config.Image}}' interact_nginx)"
    docker run --rm --add-host backend:127.0.0.1 \
        -v "$PWD/nginx/default.conf:/etc/nginx/conf.d/default.conf:ro" "$img" nginx -t
    # Конфиг подключён одним файлом: после git pull nginx видит его только после перезапуска
    docker restart interact_nginx >/dev/null
fi

say "Проверка сайта"
sleep 3
code=""
for _ in 1 2 3 4 5; do
    code="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$SITE" || true)"
    [ "$code" = "200" ] && break
    sleep 3
done
if [ "$code" != "200" ]; then
    say "ОШИБКА: сайт отвечает $code"
    exit 1
fi
if docker logs --since "$STARTED" interact_backend 2>&1 | grep -q "Traceback"; then
    say "ВНИМАНИЕ: в логе бэкенда есть ошибки"
    docker logs --since "$STARTED" interact_backend 2>&1 | grep -A15 "Traceback" | tail -40
    exit 1
fi
say "Готово: сайт отвечает 200, ошибок в логе нет"
