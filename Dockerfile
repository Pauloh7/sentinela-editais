# The collection in a container, with the same pinned dependencies as the scheduled run:
#   docker build -t sentinela-editais .
#   docker run --rm -v "$PWD/data:/app/data" sentinela-editais collect cities.yaml data
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml README.md cities.yaml ./
COPY sentinela ./sentinela
RUN pip install --no-cache-dir --no-deps . && useradd --create-home sentinela && chown sentinela /app
USER sentinela

ENTRYPOINT ["sentinela"]
CMD ["--help"]
