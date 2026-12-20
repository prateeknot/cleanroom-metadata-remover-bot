# syntax=docker/dockerfile:1.7

FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# DejaVu fonts power the Pillow report card renderer.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY bot ./bot

RUN groupadd --system cleanroom \
    && useradd --system --gid cleanroom --home-dir /app --shell /usr/sbin/nologin cleanroom \
    && mkdir -p /app/data \
    && chown -R cleanroom:cleanroom /app

USER cleanroom

ENV DATABASE_PATH=/app/data/cleanroom.sqlite3

VOLUME ["/app/data"]

CMD ["python", "-m", "bot"]
