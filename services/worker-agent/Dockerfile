FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# FFmpeg for video jobs (Blender runs in the separate lendr/runner image).
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg  && rm -rf /var/lib/apt/lists/*

WORKDIR /worker
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./

# The worker only needs outbound network access; run unprivileged.
RUN useradd --create-home --uid 10002 worker
USER worker
ENV LENDR_SANDBOX=native

CMD ["python", "main.py"]
