"""desplegar.sh con un 'aws' de mentira que solo anota lo que le piden: no toca AWS."""
import json
import os
import shutil
import subprocess

import pytest

from conftest import RAIZ

BUCKET = "s3://fuyu-floricola-lake-wladi"


def desplegar(tmp_path, parte):
    """Lo que desplegar.sh le pidio a aws, una lista por llamada."""
    falso = tmp_path / "aws"
    # get-job falla: el job aun no existe y hay que crearlo
    falso.write_text('#!/bin/bash\nprintf "%s\\t" "$@" >> "$ANOTADO"; echo >> "$ANOTADO"\n[ "$2" != get-job ]\n')
    falso.chmod(0o755)
    anotado = tmp_path / "anotado"
    subprocess.run([shutil.which("bash"), str(RAIZ / "infra/desplegar.sh"), parte], check=True,
                   env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "ANOTADO": str(anotado)})
    return [linea.strip("\t").split("\t") for linea in anotado.read_text().splitlines()]


@pytest.mark.skipif(os.name == "nt", reason="se prueba en Docker (Linux)")
@pytest.mark.parametrize("parte, nombre, codigo, rol", [
    ("silver", "bronze-a-silver", "silver.py", "AWSGlueServiceRole-floricola"),
    ("gold", "silver-a-gold", "gold.py", "floricola-gold-glue"),
])
def test_publica_codigo_configuracion_y_job(tmp_path, parte, nombre, codigo, rol):
    llamadas = desplegar(tmp_path, parte)
    copias = {c[2]: c[3] for c in llamadas if c[:2] == ["s3", "cp"]}
    assert copias["config/negocio.json"] == f"{BUCKET}/config/negocio.json"
    assert copias[f"glue/{codigo}"] == f"{BUCKET}/scripts/{codigo}"
    assert copias.get("sql/gold") == (f"{BUCKET}/scripts/gold" if parte == "gold" else None)
    crear = next(c for c in llamadas if c[:2] == ["glue", "create-job"])
    definicion = json.loads(crear[crear.index("--cli-input-json") + 1])
    assert crear[crear.index("--name") + 1] == nombre
    assert definicion["Role"] == rol and "Connections" not in definicion
    assert definicion["DefaultArguments"] == {"--datalake-formats": "iceberg", "--base": BUCKET}
    assert not any("start-job-run" in c for c in llamadas)       # desplegar no ejecuta


@pytest.mark.skipif(os.name == "nt", reason="se prueba en Docker (Linux)")
def test_conciliacion_son_dos_jobs_y_solo_uno_usa_la_base(tmp_path):
    llamadas = desplegar(tmp_path, "conciliacion")
    jobs = {c[c.index("--name") + 1]: json.loads(c[c.index("--cli-input-json") + 1]) for c in llamadas if c[:2] == ["glue", "create-job"]}
    assert set(jobs) == {"origen-a-auditoria", "conciliacion"}
    assert {j["Role"] for j in jobs.values()} == {"floricola-conciliacion-glue"}
    assert jobs["origen-a-auditoria"]["Connections"] == {"Connections": ["rds-floricola"]}
    assert "Connections" not in jobs["conciliacion"]
    assert ["s3", "cp", "config/conciliacion.json", f"{BUCKET}/config/conciliacion.json"] in llamadas
    assert not any("start-job-run" in c for c in llamadas)
