# Korea Public Data API — production image
# Runs on any container host with a single PORT variable (Render, Fly.io, Koyeb,
# Cloud Run). No build-time secrets; the data.go.kr key is injected at runtime.
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# Dependencies first so the layer is cached between deploys.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY openapi.json ./openapi.json

# Run as an unprivileged user.
RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# One worker is right for a free 512 MB instance; the in-memory cache lives
# inside the process, so more workers mean more upstream calls, not less.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
