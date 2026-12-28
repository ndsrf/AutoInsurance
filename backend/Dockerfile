FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

FROM base AS app
COPY . .

# Servidor de desarrollo de Temporal para los tests.
FROM temporalio/admin-tools:1.33.0 AS temporal-cli

FROM base AS test
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY --from=temporal-cli /usr/local/bin/temporal /usr/local/bin/temporal
ENV TEMPORAL_CLI=/usr/local/bin/temporal
COPY . .
