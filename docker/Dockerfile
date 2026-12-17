# Imagen única para los cinco microservicios.
#   SERVICE_MODULE paquete de src/ (gateway, auth_service, catalog_service, prices_service, ocr_service)
#   WITH_TESSERACT "true" solo para el servicio OCR
FROM python:3.12-slim

ARG SERVICE_MODULE
ARG WITH_TESSERACT=false

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src \
    SERVICE_MODULE=${SERVICE_MODULE}

RUN if [ "$WITH_TESSERACT" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-spa tesseract-ocr-eng libgl1 libglib2.0-0 \
      && rm -rf /var/lib/apt/lists/*; \
    fi

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# Se copia todo src/: el gateway importa los esquemas de los servicios para documentar /docs.
COPY src /app/src
# App web que consume la API (el gateway la sirve en /app).
COPY web /app/web
COPY alembic.ini /app/alembic.ini
COPY migrations /app/migrations

RUN useradd --create-home --uid 10001 tcgask
USER tcgask

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health' if '${SERVICE_MODULE}' != 'gateway' else 'http://127.0.0.1:8000/api/v1/health', timeout=2).status == 200 else 1)"

CMD ["sh", "-c", "uvicorn ${SERVICE_MODULE}.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
