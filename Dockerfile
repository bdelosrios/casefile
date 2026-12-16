# One image for the four services; SERVICE chooses which one a container runs.
# Built and run on 2026-12-14 (Docker 29, linux/arm64): as one demonstration
# container (compose.yaml) and as four containers on PostgreSQL
# (compose.services.yaml).
FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npx vite build --outDir /out/app

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.lock ./
RUN pip install -r requirements.lock
COPY format/ format/
COPY connector/ connector/
COPY signer/ signer/
RUN pip install --no-deps -e format -e connector -e signer
COPY central/ central/
COPY manager/ manager/
COPY examples/ examples/
COPY demo/ demo/
COPY scripts/ scripts/
COPY deploy/ deploy/
COPY --from=web /out/app manager/static/app
RUN useradd --create-home app && mkdir -p /data && chown -R app /data /app
USER app
ENV VAR_DIR=/data PORT=8080
EXPOSE 8080
ENTRYPOINT ["sh", "deploy/start.sh"]
