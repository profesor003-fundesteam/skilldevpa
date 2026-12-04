# Guía para crear la Presentación (PPT) — EcoEconomy Analyzer

Esta guía contiene la estructura recomendada **diapositiva por diapositiva**, el texto base y las indicaciones exactas para las capturas de pantalla que vas a tomar. Está redactada con base en la implementación real del proyecto.

---

## Contenido detallado por sección

### Slide 1 — Portada
- **Título:** **EcoEconomy Analyzer**
- **Subtítulo:** Plataforma web para analizar la relación entre crecimiento económico (PIB) y emisiones de CO₂ con interpretación asistida por IA.

---

### Slide 2 — Planteamiento del problema
**Idea central (para resumir en 3–4 viñetas en la slide):**
- Evaluar si un país logra crecer económicamente sin disparar su impacto ambiental es clave para el desarrollo sostenible, pero los datos económicos y ambientales suelen encontrarse en **fuentes separadas, formatos distintos y con años incompletos**.
- Quienes desean estudiar esta relación (estudiantes, docentes, investigadores o ciudadanos) deben descargar archivos manualmente, limpiar valores nulos, cruzar códigos de país y calcular métricas como variaciones porcentuales o intensidad de carbono.
- Además, interpretar indicadores macroeconómicos y ambientales sin apoyo contextual puede resultar complejo, y usar modelos de IA genéricos sin datos verificados suele provocar **cifras inventadas (alucinaciones)**.

**Pregunta guía que puedes poner destacada en la slide:**
> *¿Cómo facilitar el análisis transparente, comparable y comprensible entre el crecimiento del PIB y las emisiones de CO₂ de más de 220 países a partir de datos abiertos oficiales?*

---

### Slide 3 — ¿En qué consiste el proyecto?
**Resumen ejecutivo:**
**EcoEconomy Analyzer** es una aplicación web FullStack desarrollada en Python que cruza automáticamente datos públicos de **Our World in Data (OWID)** (emisiones de CO₂, CO₂ per cápita y población) con la API oficial del **Banco Mundial** (PIB real a precios constantes de 2015).

A partir de un país y un rango de años elegidos por el usuario, el sistema:
1. **Unifica** ambas fuentes utilizando el código ISO3 y únicamente años comparables válidos.
2. **Calcula** mediante un motor matemático en Python la variación porcentual del PIB, la variación de CO₂, la **intensidad de carbono** (`CO₂ / PIB`) y el nivel de **desacoplamiento** (absoluto, relativo o sin desacoplamiento).
3. **Visualiza** resultados mediante métricas, gráficas interactivas y tablas descargables en CSV.
4. **Interpreta** los hallazgos en lenguaje natural a través de un asistente con **Gemini**, restringido estrictamente a los datos calculados.

**Alineación con valores de la UNESCO (ideal como recuadro lateral):**
- **Desarrollo sostenible:** permite observar si el crecimiento económico reduce su huella de carbono.
- **Acceso abierto al conocimiento:** usa fuentes públicas, verificables y descargables.
- **Equidad global:** cobertura de +220 países y territorios (incluyendo Panamá) bajo las mismas métricas.
- **Transparencia:** muestra explícitamente los años con datos faltantes y aclara que tendencia conjunta no implica causalidad directa.

---

### Slide 4 — Objetivos

#### Objetivo General
Desarrollar una aplicación web interactiva en Python que integre datos abiertos económicos y ambientales para analizar, visualizar e interpretar la relación entre el crecimiento del PIB y las emisiones de CO₂ por país y período.

#### Objetivos Específicos
1. **Integrar fuentes oficiales heterogéneas:** combinar el dataset de emisiones de **Our World in Data (OWID)** con el indicador de PIB constante (`NY.GDP.MKTP.KD`) de la **API del Banco Mundial**.
2. **Construir un motor de análisis confiable:** calcular variaciones porcentuales, intensidad de carbono y clasificación automática de tendencias y desacoplamiento económico-ambiental.
3. **Desacoplar backend y frontend:** exponer los cálculos y consultas mediante una **API REST en FastAPI** consumida por un dashboard interactivo en **Streamlit y Plotly**.
4. **Incorporar IA generativa controlada:** integrar **Google Gemini** como asistente conversacional que responda en español exclusivamente sobre el contexto numérico calculado por Python.
5. **Garantizar calidad y reproducibilidad:** validar la lógica, los endpoints y el manejo de errores mediante pruebas automatizadas con **Pytest** y estándares de estilo con **Ruff**.

---

### Slide 5 — Arquitectura del sistema
Puedes dibujar este flujo simple con cajas y flechas en tu PPT:

```text
[ Usuario ]
     │
     ▼
[ Frontend: Streamlit + Plotly ]  (Dashboard, filtros, gráficas, tabla CSV, chat)
     │  HTTP / JSON (EcoEconomyApiClient)
     ▼
[ Backend: API REST FastAPI ]     (/health, /countries, /analysis/{iso}, /chat)
     │
     ├──► [ Servicios de Datos ]
     │       ├── Dataset OWID (CSV local: CO₂, CO₂ per cápita, población)
     │       └── API Banco Mundial (PIB constante 2015 - NY.GDP.MKTP.KD)
     │
     ├──► [ Motor de Análisis Python (Pandas / NumPy) ]
     │       └── Cruce ISO3+año, variaciones %, intensidad de carbono, desacoplamiento
     │
     └──► [ Servicio IA: Google Gemini (google-genai) ]
             └── Interpreta resultados en español sin recalcular ni inventar cifras
```

---

### Slide 6 — Herramientas y tecnologías utilizadas

| Categoría | Herramienta | Rol en el proyecto |
|---|---|---|
| **Lenguaje base** | Python 3.11+ | Lenguaje principal de todo el ecosistema FullStack |
| **Backend / API** | FastAPI + Uvicorn | API REST modular (`/health`, `/countries`, `/analysis`, `/chat`) con documentación Swagger |
| **Frontend / UI** | Streamlit | Interfaz web interactiva con filtros laterales, pestañas y chat |
| **Visualización** | Plotly | Gráficas interactivas (series temporales, comparativas y per cápita) |
| **Datos y cálculo** | Pandas y NumPy | Limpieza, cruce por país/año y cálculos estadísticos |
| **Consumo HTTP** | Requests | Consultas con timeout y reintentos a la API del Banco Mundial y backend |
| **IA Generativa** | Google Gen AI SDK (`google-genai` / Gemini 2.5 Flash) | Asistente en lenguaje natural basado en el contexto del análisis |
| **Fuentes abiertas** | Our World in Data (OWID) & World Bank API | Datos públicos de emisiones de CO₂ y PIB real constante (USD 2015) |
| **Configuración** | `python-dotenv` | Gestión segura de variables de entorno (`.env`) y `GEMINI_API_KEY` |
| **Calidad y pruebas** | Pytest (89 pruebas) + Ruff | Pruebas unitarias/integración y validación de estilo PEP 8 |

---

### Slides 7 a 11 — Explicación de resultados y guía de capturas

> **Tip para tus capturas:** antes de tomarlas, inicia el backend (`uvicorn app.api.app:app --reload`) y el frontend (`streamlit run frontend/dashboard.py`), y usa un país representativo (por ejemplo, **Panamá (`PAN`) del 2000 al 2022**, que es el caso por defecto del sistema).

#### Slide 7 — Resultado 1: Parámetros, KPIs e interpretación automática
- **[AQUÍ VA TU CAPTURA 1]:** Vista superior del dashboard en la pestaña **"Resumen y Gráficas"** mostrando la barra lateral izquierda (país, rango de años, tolerancia y estado *"API y Gemini: listos"*) junto con las **4 tarjetas de métricas** y el recuadro **"Interpretación del motor Python"**.
- **Breve descripción para la slide:**
  - El panel lateral permite seleccionar entre más de 220 países, ajustar el rango de años disponibles y definir la tolerancia para tendencias estables, mostrando en tiempo real la conexión con FastAPI y Gemini.
  - Las tarjetas resumen inmediatamente la **variación del PIB**, la **variación de CO₂**, la **intensidad de carbono final** y el estado de **desacoplamiento**, acompañados de una interpretación automática generada por reglas determinísticas en Python.

#### Slide 8 — Resultado 2: Gráficas interactivas de tendencias
- **[AQUÍ VA TU CAPTURA 2]:** Parte inferior de la pestaña **"Resumen y Gráficas"** donde se ven las gráficas de **Plotly**: la serie temporal comparativa de PIB y CO₂, la comparativa de año inicial vs. año final y la evolución de CO₂ per cápita.
- **Breve descripción para la slide:**
  - Las gráficas interactivas permiten explorar año a año cómo evolucionan el PIB y las emisiones totales en paralelo, comparar directamente los valores de inicio y cierre del período y complementar el análisis con el comportamiento de las emisiones **per cápita**.

#### Slide 9 — Resultado 3: Tabla de datos verificables y descarga CSV
- **[AQUÍ VA TU CAPTURA 3]:** Pestaña **"Datos OWID y Banco Mundial"** mostrando los 3 indicadores de cobertura (*Años comparables*, *Años con datos en OWID*, *Años faltantes*), la tabla unificada y el botón **"Descargar tabla en CSV"**.
- **Breve descripción para la slide:**
  - Garantiza la transparencia del análisis: el usuario puede auditar exactamente cuántos años tuvieron datos completos en ambas fuentes, revisar cada registro anual unificado (CO₂, CO₂ per cápita, población y PIB constante 2015) y exportar el dataset filtrado en formato **CSV** para estudios posteriores.

#### Slide 10 — Resultado 4: Asistente conversacional con Gemini
- **[AQUÍ VA TU CAPTURA 4]:** Pestaña **"Asistente Chatbot (Gemini + OWID)"** después de presionar **"Resumen automático"** o una pregunta rápida (por ejemplo, sobre desacoplamiento o intensidad de carbono), mostrando la conversación a la izquierda y el panel de *"Datos en contexto"* + *"Preguntas rápidas"* a la derecha.
- **Breve descripción para la slide:**
  - Permite consultar los resultados en lenguaje natural en español mediante botones de preguntas sugeridas, resumen automático o consultas libres (con validación de longitud).
  - La IA recibe únicamente el resumen calculado por Python y la serie verificada de OWID/Banco Mundial, asegurando respuestas claras, educativas y sin datos inventados.

#### Slide 11 — Validación técnica y arquitectura desacoplada *(Opcional pero muy valorada en evaluaciones técnicas)*
- **[AQUÍ VA TU CAPTURA 5]:** Pantalla de `http://127.0.0.1:8000/docs` (Swagger UI de FastAPI mostrando `/health`, `/countries`, `/countries/{country_code}/years`, `/analysis/{country_code}` y `/chat`) y/o terminal con el resultado de `pytest` (**89 passed**).
- **Breve descripción para la slide:**
  - Al exponer toda la lógica en una API REST documentada con FastAPI, el motor de análisis queda listo para ser consumido por futuras aplicaciones web o móviles.
  - El proyecto cuenta con **89 pruebas automatizadas** que validan cálculos, servicios externos, endpoints y manejo de errores, además de verificación de calidad de código con Ruff.

---

### Slide 12 — Conclusiones e impacto
**Puntos clave para cerrar con fuerza:**
- **Solución funcional de extremo a extremo:** se logró un sistema FullStack modular en Python que transforma datos crudos de dos organismos internacionales en conocimiento visual y comprensible en segundos.
- **Rigor metodológico:** el análisis describe correlaciones y tendencias (desacoplamiento absoluto/relativo), dejando claro que la coincidencia entre PIB y CO₂ no prueba causalidad por sí sola.
- **IA responsable:** Python realiza el 100 % de los cálculos matemáticos y Gemini actúa exclusivamente como capa de interpretación apoyada en evidencia.
- **Escalabilidad:** gracias a FastAPI y las pruebas automatizadas, el proyecto puede extenderse fácilmente a nuevos indicadores ambientales (energías renovables, emisiones por sector o comparaciones multi-país).

---

## Consejos rápidos al armar tu PPT
- **Regla de oro visual:** usa máximo 3–5 viñetas cortas por diapositiva y deja el detalle explicado en tu exposición oral (notas del presentador).
- **Paleta sugerida:** blanco/gris muy claro de fondo, **verde esmeralda** (ambiente/CO₂) y **azul profundo** (economía/PIB) para mantener coherencia visual con la temática eco-económica.
- **Tamaño de capturas:** recorta la ventana del navegador sin barras innecesarias y haz zoom al 100 %–110 % para que los números de las métricas y ejes se lean bien a distancia.
