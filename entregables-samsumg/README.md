# Entregables — EcoEconomy Analyzer

Esta carpeta almacena los entregables requeridos del proyecto (documentación, presentaciones, diagramas, capturas de evidencia, informes, etc.).

## Contenido actual

- [guia-ppt-ecoeconomy.md](./guia-ppt-ecoeconomy.md): Guía diapositiva por diapositiva para armar la presentación (PPT) del proyecto (planteamiento, objetivos, arquitectura, herramientas, resultados y guía de capturas).

## Notas importantes

- Esta carpeta está **completamente aislada** del código fuente (`app/`, `frontend/`) y de las pruebas (`tests/`), por lo que agregar o modificar archivos aquí no afecta la ejecución de FastAPI, Streamlit ni las pruebas con `pytest`.
- Está excluida del linter `ruff` en `pyproject.toml` para que notebooks o scripts de apoyo no rompan las validaciones de estilo del código.
- **Buena práctica con Git/GitHub:** evita subir archivos mayores a 100 MB (por ejemplo, videos pesados, presentaciones ppt); para grabaciones o demos largas, conviene incluir un enlace en un archivo `.md` o `.txt`.
