FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AEGIS_PROJECT_ROOT=/app

WORKDIR /app
COPY . /app

FROM base AS runtime
RUN python -m pip install --no-cache-dir ".[api,data]"
CMD ["aegis", "doctor"]

FROM runtime AS test
RUN python -m pip install --no-cache-dir ".[dev]"
CMD ["pytest"]
