FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir .
RUN useradd --uid 1000 mono && mkdir /data && chown mono /data
USER mono
ENV MNA_DATA_DIR=/data MNA_BIND=0.0.0.0 MNA_PORT=8420
EXPOSE 8420
HEALTHCHECK --interval=30s --timeout=4s CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8420/api/health'))"]
CMD ["python", "-m", "mono"]
