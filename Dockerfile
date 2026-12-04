# ---------- Stage 1: build the frontend ----------
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: Python backend + built frontend files ----------
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 MODE=demo DATA_DIR=/app/data CACHE_PATH=/app/data/cache.sqlite

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ backend/
COPY --from=frontend /app/frontend/dist frontend/dist

EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
