FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QQ_ASSISTANT_APP_ROOT=/app \
    QQ_ASSISTANT_INBOX_DIR=/app/inbox \
    QQ_ASSISTANT_WINDOWS_CONFIG_FILE=/app/data/windows_config.json \
    QQ_ASSISTANT_TEMPLATES_DIR=/app/app/templates \
    QQ_ASSISTANT_STATIC_DIR=/app/app/static

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends bash \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/inbox/tasks /app/inbox/videos /app/inbox/send_packages/staging /app/data /app/output /app/logs

EXPOSE 8766

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8766"]
