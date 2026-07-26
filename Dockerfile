FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-fas \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN python -m pip install --upgrade pip setuptools wheel \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python - <<'PY'
import fastapi, uvicorn, telegram, PIL, cv2, numpy, pytesseract
print("DOSTINO_DEPENDENCY_PREFLIGHT_OK", telegram.__version__, fastapi.__version__, uvicorn.__version__)
PY

COPY . .
RUN mkdir -p /data/backups /app/data \
    && chmod +x /app/docker-entrypoint.sh 2>/dev/null || true

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8080')+'/health', timeout=3).read()" || exit 1

CMD ["python", "/app/start.py"]
