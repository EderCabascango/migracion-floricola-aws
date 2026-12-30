# Reglas para trabajar en este proyecto

Simulación con datos sintéticos de la migración de una florícola a AWS. El plan por fases está en README.md.

## Quién hace qué
- Wladimir decide las reglas de negocio y aprueba cada fase.
- Quien ejecuta (Claude Code) despliega, corre, prueba y reporta. No cambia una regla de negocio por su cuenta.

## AWS
- Región: us-east-2. Perfil del CLI: `floricola`. Sesión con `aws login`; nunca crear ni guardar llaves de acceso.
- Plan gratuito: no usar "Upgrade plan" ni activar funciones avanzadas.
- Pedir aprobación antes de: crear un recurso nuevo que consuma créditos, encender la base RDS, cambiar permisos (IAM o grupos de seguridad) o borrar cualquier cosa.
- Decir siempre el costo estimado y cómo se apaga. Glue 6.0 en us-east-2: $0.308 por DPU-hora (lista de precios de AWS, 30 de diciembre de 2026).
- No repetir un job que falla sin entender antes el error. Máximo 3 corridas por tarea.

## Código
- Todo cambio lleva su prueba (`pytest -q`, requiere Java 17) y su commit, con mensaje en español.
- Todo cambio va en una rama con pull request. Nunca push directo a `main`; Wladimir une. Antes de empezar, `git pull`.
- La suite completa corre en GitHub. En la PC, solo pruebas sueltas: un contenedor a la vez y con límite de memoria.
- Ninguna clave, contraseña ni número de cuenta en el código, los commits o los reportes.
- Nada del código ni del esquema completo del ERP de origen.
- En Windows, los `.sh` se corren con Git Bash.

## Reportes
- Mostrar la salida real de los comandos. Si algo no se probó, decirlo.
- Una tarea está hecha cuando se ve en AWS, no cuando el código está escrito.
