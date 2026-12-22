# ─────────────────────────────────────────────────────────────────────────────
# AutoJustice Nexus — Dockerfile
# Multi-stage build: slim Python + Tesseract OCR
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim AS base

# Tesseract with Hindi, a Devanagari font for PDFs, ffprobe for video metadata, curl for health checks
RUN apt-get -o Acquire::Retries=8 update && apt-get -o Acquire::Retries=8 install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-hin \
    tesseract-ocr-eng \
    fonts-lohit-deva \
    ffmpeg \
    curl \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy and install Python dependencies first (layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt

# Copy application code
COPY backend/ ./backend/

# Create required directories and non-root user
RUN mkdir -p backend/uploads backend/firs \
    && useradd -m -u 1000 appuser \
    && chown -R appuser:appuser /app

# Set environment variables
ENV PYTHONPATH=/app/backend
ENV TESSERACT_PATH=tesseract
# The image is always run behind a proxy (Render, HF Spaces, nginx) that sets X-Forwarded-For.
ENV TRUST_PROXY=true

USER appuser

# Expose port (Render/Cloud Run inject $PORT at runtime)
EXPOSE 8000
ENV PORT=8000

# WORKDIR backend so relative paths (templates/, static/) work, then uvicorn main:app.
# Shell form so ${PORT} expands on Render (sets PORT=10000 by default).
WORKDIR /app/backend
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
