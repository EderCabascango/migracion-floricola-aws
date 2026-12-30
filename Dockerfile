# Entorno oficial de pruebas: Linux, Java 17, PostgreSQL y las versiones de requirements-dev.txt.
#   docker build -t floricola-pruebas .
#   docker run --rm -v "${PWD}:/app:ro" floricola-pruebas
# El codigo se monta en solo lectura; no necesita credenciales de AWS.
FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps postgresql \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-dev.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
ENTRYPOINT ["python", "-m", "pytest", "-p", "no:cacheprovider"]
CMD ["-q"]
