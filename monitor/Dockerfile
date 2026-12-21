# Мониторинг: только стандартная библиотека Python, без зависимостей
FROM python:3.11-alpine
ENV PYTHONUNBUFFERED=1 TZ=Asia/Bishkek
WORKDIR /monitor
COPY monitor.py .
CMD ["python", "monitor.py"]
