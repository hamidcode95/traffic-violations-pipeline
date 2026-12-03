FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# dependencies first: this layer is cached until requirements.txt changes
COPY requirements.txt .
RUN pip install -r requirements.txt

# application code only - data/ and logs/ are mounted as volumes (never baked into the image)
COPY src ./src
COPY sql ./sql
COPY tests ./tests
COPY pytest.ini .

# non-root user; docker-compose runs the container with the host user's uid/gid so that
# files written to ./data/processed and ./logs belong to you, not to root
RUN groupadd -g 1000 app && useradd -u 1000 -g app -m app \
    && mkdir -p data/raw data/processed logs \
    && chown -R app:app /app
USER app

CMD ["python", "-m", "src.pipeline"]
