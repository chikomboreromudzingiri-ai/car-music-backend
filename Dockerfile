FROM python:3.11-slim

# System environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DENO_INSTALL="/usr/local"

# Install system dependencies (ffmpeg, ca-certificates, nodejs, curl, unzip for yt-dlp JS solver)
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg ca-certificates nodejs curl unzip && \
    rm -rf /var/lib/apt/lists/*

# Install Deno JS runtime for yt-dlp EJS challenge solver
RUN curl -fsSL https://deno.land/install.sh | sh

WORKDIR /app

# Copy requirements and upgrade dependencies to latest versions
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade -r requirements.txt

# Copy application files and create downloads directory
COPY main.py .
RUN mkdir -p /app/downloads

# Expose default port
EXPOSE 8000

# Start FastAPI server using Render's PORT environment variable with fallback to 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
