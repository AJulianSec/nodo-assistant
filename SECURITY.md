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

## Versiones

Solo se da soporte a la última versión de la rama `main`.

---

<a id="english"></a>
## English

Please **do not open a public issue** for security problems. Use **"Report a vulnerability"** in the repository's [Security](https://github.com/AJulianSec/nodo-assistant/security/advisories/new) tab, which keeps the report private. Include the affected part, steps to reproduce and the impact you expect. You will get an answer within **7 days**, and a security advisory will be published once it is fixed, crediting the reporter if they wish.

Nodo is meant to run **only on your own machine**. Bypasses of the DNS-rebinding or CSRF defences, prompt injections that store memories or run tools without confirmation, live grading reaching non-private addresses and file access outside the project folders are in scope. Issues that only appear after exposing ports 8000 or 3000 to a network are out of scope. Only the latest `main` is supported.
