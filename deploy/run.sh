#!/bin/bash
# Лежит на сервере в /root/deploy/run.sh (копия этого файла).
# Ключ GitHub в /root/.ssh/authorized_keys может запускать только его (command="...").
# Скачивает свежий main и запускает deploy/deploy.sh из репозитория.
set -uo pipefail
exec 9>/var/lock/interact-deploy.lock
flock -n 9 || { echo "Другой деплой ещё идёт"; exit 1; }

cd /root/Interact-backend || exit 1
OLD="$(git rev-parse HEAD)"
git pull -q origin main || { echo "Не удалось скачать код (git pull)"; exit 1; }
if git diff --quiet "$OLD" HEAD; then
    echo "Новых изменений нет"
    exit 0
fi
bash deploy/deploy.sh "$OLD" 2>&1 | tee -a /root/deploy/deploy.log
exit "${PIPESTATUS[0]}"
