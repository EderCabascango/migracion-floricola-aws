# Entorno oficial de pruebas: Linux, Java 17, PostgreSQL y el mismo Spark (4.1.1) e Iceberg (1.11.0) que AWS Glue 6.0.
#   docker build -t floricola-pruebas .
#   docker run --rm -v "${PWD}:/app:ro" floricola-pruebas
# El codigo se monta en solo lectura; no necesita credenciales de AWS.
FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps postgresql \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-dev.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt

# Iceberg y el conector de PostgreSQL quedan junto a los demas jar de Spark; se comprueba su huella
ARG MAVEN=https://repo1.maven.org/maven2
RUN cd "$(python -c 'import pyspark; print(pyspark.__path__[0])')/jars" \
    && python -c "import sys, urllib.request as u; [u.urlretrieve(x, x.rsplit('/', 1)[1]) for x in sys.argv[1:]]" \
       $MAVEN/org/apache/iceberg/iceberg-spark-runtime-4.1_2.13/1.11.0/iceberg-spark-runtime-4.1_2.13-1.11.0.jar \
       $MAVEN/org/postgresql/postgresql/42.7.15/postgresql-42.7.15.jar \
    && echo "f9b1e4a18797c58ae406104ef5c75d1b64a373c5  iceberg-spark-runtime-4.1_2.13-1.11.0.jar" | sha1sum -c - \
    && echo "b914f940d45e3a661e9faab38b0091f432b65c27  postgresql-42.7.15.jar" | sha1sum -c -

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
ENTRYPOINT ["python", "-m", "pytest", "-p", "no:cacheprovider"]
CMD ["-q"]
