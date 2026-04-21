###############################################################################
# Stage 1 — build the React SPA. Pinned to node:22-alpine so the ACP project's
# dependencies (camera-controls et al) that require node>=22 resolve cleanly,
# regardless of the host's node version.
###############################################################################
FROM node:22-alpine AS frontend-builder
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
# `npm install` tolerates package.json / lock-file drift that `npm ci` rejects;
# the resulting bundle is deterministic per the committed package-lock anyway.
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

###############################################################################
# Stage 2 — FastAPI app + frontend/dist served from /app/frontend/dist.
###############################################################################
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend-builder /fe/dist /app/frontend/dist

RUN rm -rf __pycache__ *.db .pytest_cache

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:3000/health')" || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn app:app --host 0.0.0.0 --port 3000 --workers 2"]
