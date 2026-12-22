# Política de seguridad · Security policy

🌐 **Español** · [English](#english)

## Cómo informar de una vulnerabilidad

Si encuentras un fallo de seguridad en Nodo, **no abras un issue público**. Usa el botón **«Report a vulnerability»** de la pestaña [Security](https://github.com/AJulianSec/nodo-assistant/security/advisories/new) del repositorio: el informe solo lo veo yo.

Incluye, si puedes:
- qué parte está afectada (backend, interfaz, laboratorios, módulo de Packet Tracer);
- los pasos para reproducirlo;
- el impacto que crees que tiene.

Respondo en un plazo de **7 días**. Cuando esté corregido, se publica un aviso de seguridad y se da crédito a quien lo encontró, si quiere.

## Qué cubre

Nodo está pensado para ejecutarse **solo en tu propio equipo** (`127.0.0.1`). Son especialmente interesantes:
- saltarse las defensas contra DNS rebinding o CSRF (`app/backend/security/local_guard.py`);
- inyecciones de prompt que consigan guardar recuerdos o ejecutar herramientas sin que el usuario lo confirme;
- que la corrección en vivo se conecte a direcciones que no sean privadas;
- lectura o escritura de archivos fuera de las carpetas del proyecto.

No se consideran vulnerabilidades los problemas que solo aparecen al exponer los puertos 8000 o 3000 a una red, porque la documentación lo desaconseja expresamente.

## Secretos y datos personales

- El repositorio **no contiene contraseñas, claves de API ni tokens**. Toda la historia se revisó el 22-12-2026: cada versión de cada archivo y los metadatos de los commits.
- La única contraseña que aparece es la **de práctica** que llevan los laboratorios generados (`labs/design.py`). Es pública a propósito, como el «cisco» de los apuntes, y se cambia con `NODO_LAB_PASSWORD`. No la uses nunca en un equipo real.
- Tus conversaciones, recuerdos y documentos se guardan en `database/`, que **no se sube** (`.gitignore`). Los registros van a `%LOCALAPPDATA%\Nodo\logs`, fuera del repositorio.
- GitHub tiene activados el *secret scanning* y la *push protection*, que bloquean un `push` si lleva una credencial conocida, y Dependabot para las dependencias vulnerables.

## Versiones

Solo se da soporte a la última versión de la rama `main`.

---

<a id="english"></a>
## English

Please **do not open a public issue** for security problems. Use **"Report a vulnerability"** in the repository's [Security](https://github.com/AJulianSec/nodo-assistant/security/advisories/new) tab, which keeps the report private. Include the affected part, steps to reproduce and the impact you expect. You will get an answer within **7 days**, and a security advisory will be published once it is fixed, crediting the reporter if they wish.

Nodo is meant to run **only on your own machine**. Bypasses of the DNS-rebinding or CSRF defences, prompt injections that store memories or run tools without confirmation, live grading reaching non-private addresses and file access outside the project folders are in scope. Issues that only appear after exposing ports 8000 or 3000 to a network are out of scope. Only the latest `main` is supported.

**Secrets and personal data.** The repository holds no passwords, API keys or tokens; its whole history was reviewed on 2026-12-22. The only password in it is the **practice** one used by generated labs (`labs/design.py`), public on purpose and configurable with `NODO_LAB_PASSWORD`: never use it on real equipment. Conversations, memories and documents live in `database/`, which is not committed. Secret scanning, push protection and Dependabot are enabled.
