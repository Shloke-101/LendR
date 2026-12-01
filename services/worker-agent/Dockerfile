FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /worker
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./

# The worker only needs outbound network access; run unprivileged.
RUN useradd --create-home --uid 10002 worker
USER worker

CMD ["python", "main.py"]
