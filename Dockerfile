FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends p7zip-full ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY tg_bot.py ./
COPY bot.py ./
COPY backend_control.py ./
COPY dashboard.py ./
COPY extractor.py ./
COPY task_store.py ./

CMD ["python", "-X", "utf8", "tg_bot.py"]
