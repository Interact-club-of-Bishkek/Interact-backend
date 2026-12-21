#!/bin/bash
set -e

# Ожидание базы данных
echo "Ожидание PostgreSQL..."
while ! nc -z "$DB_HOST" "${DB_PORT:-5432}"; do
  sleep 0.5
done
echo "PostgreSQL запущен!"

echo "Применение миграций Django..."
python manage.py migrate --noinput

echo "Сбор статических файлов..."
python manage.py collectstatic --noinput

# Запуск Gunicorn
echo "Запуск Gunicorn..."
exec gunicorn interact.wsgi:application --bind 0.0.0.0:8000 --workers 3