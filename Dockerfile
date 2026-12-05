FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN python -m pip install --no-cache-dir --no-compile . \
    && useradd --no-log-init --create-home --uid 10001 --shell /usr/sbin/nologin appuser

USER appuser

ENTRYPOINT ["chat2ctx"]
