# EcoEconomy Analyzer

**Grupo:** SkillDevPA

**EcoEconomy Analyzer** es una aplicación web desarrollada en Python para analizar la relación entre el crecimiento económico (**PIB real**) y la evolución de las emisiones de dióxido de carbono (**CO₂**) por país y período. Combina datos abiertos de **Our World in Data (OWID)** y la API pública del **Banco Mundial**, ejecuta los cálculos estadísticos en Python y ofrece interpretación en lenguaje natural mediante **Gemini**.

> **Nota metodológica:** el sistema describe tendencias y relaciones entre indicadores económicos y ambientales. La coincidencia temporal entre la variación del PIB y la variación de emisiones no demuestra por sí sola una relación causal directa.

---

## 1. Planteamiento del problema

Evaluar si un país logra sostener crecimiento económico sin incrementar proporcionalmente su huella de carbono es fundamental para el seguimiento del desarrollo sostenible. Sin embargo, realizar este análisis de forma confiable presenta tres obstáculos prácticos:

1. **Dispersión y heterogeneidad de fuentes:** los registros históricos de emisiones de CO₂ y los indicadores macroeconómicos provienen de organismos distintos, con formatos diferentes, agregados regionales mezclados con países y coberturas temporales incompletas.
2. **Riesgo metodológico al cruzar series:** comparar PIB nominal sin ajuste por inflación o mezclar series de PIB con distinto año base produce variaciones distorsionadas.
3. **Interpretación poco accesible y riesgo de alucinaciones con IA:** analizar métricas como intensidad de carbono o desacoplamiento requiere contexto técnico, pero consultar modelos de IA genéricos sin datos verificados suele generar cifras inventadas.

**EcoEconomy Analyzer** resuelve estos problemas automatizando la limpieza, el cruce por código ISO3 y año, el cálculo determinístico en Python y la explicación controlada mediante IA generativa basada únicamente en datos calculados.

---

## 2. Objetivos

### Objetivo general
Desarrollar una aplicación web modular en Python que integre datos abiertos económicos y ambientales para calcular, visualizar e interpretar la relación entre el crecimiento del PIB y las emisiones de CO₂ de más de 220 países.

### Objetivos específicos
1. **Integrar fuentes oficiales heterogéneas:** cruzar el dataset de emisiones de **Our World in Data (OWID)** con el indicador de PIB a precios constantes (`NY.GDP.MKTP.KD`) de la **API del Banco Mundial**, conservando únicamente años comparables válidos y reportando los faltantes.
2. **Implementar un motor de análisis determinístico:** calcular en Python variaciones porcentuales, intensidad de carbono (`CO₂ / PIB`), tendencias individuales y clasificación de desacoplamiento (absoluto, relativo o sin desacoplamiento).
3. **Desacoplar el backend de la interfaz gráfica:** exponer el acceso a datos, el análisis y el asistente mediante una **API REST con FastAPI** consumida por un dashboard interactivo en **Streamlit y Plotly** (con soporte de ejecución directa en memoria para despliegues sin servidor aparte).
4. **Incorporar interpretación asistida controlada:** integrar **Google Gemini** (`google-genai`) en español restringido estrictamente al contexto JSON calculado por Python y al resumen verificado del dataset, sin recalcular ni completar datos faltantes.
5. **Asegurar calidad, seguridad y mantenibilidad:** validar entradas externas, gestionar credenciales mediante variables de entorno, aplicar normas **PEP 8** con **Ruff** y respaldar los módulos con pruebas automatizadas en **Pytest**.

---

## 3. Bases de datos y fuentes utilizadas

| Fuente | Ubicación / Endpoint | Variables / Indicador | Unidad | Uso en el sistema |
|---|---|---|---|---|
| **Our World in Data (OWID)** | Archivo local `data/owid_co2.csv` (actualizable desde [catálogo oficial OWID](https://owid-public.owid.io/data/co2/owid-co2-data.csv)) | `country`, `iso_code`, `year`, `co2`, `co2_per_capita`, `population` | `co2`: millones de toneladas métricas (Mt); `co2_per_capita`: toneladas/habitante; `population`: habitantes | Serie histórica ambiental y contexto demográfico para 223 países con código ISO3 válido (se descartan agregados como `OWID_WRL` o continentes) |
| **API del Banco Mundial (v2)** | `https://api.worldbank.org/v2/country/{iso3}/indicator/NY.GDP.MKTP.KD` | `NY.GDP.MKTP.KD` (*GDP, constant 2015 US$*) | Dólares estadounidenses constantes de 2015 | Serie anual de PIB real libre de distorsión inflacionaria |

### Criterios de integridad de datos
- El PIB empleado en todos los cálculos proviene exclusivamente del **Banco Mundial**; la columna `gdp` del CSV de OWID se descarta intencionalmente para evitar inconsistencias metodológicas y de año base.
- Las consultas al Banco Mundial utilizan caché en memoria con expiración (TTL) y reintentos controlados ante fallos transitorios (`429` y `5xx`).
- Solo se calculan variaciones e intensidad sobre años con datos válidos en ambas fuentes; los años sin cobertura se informan explícitamente al usuario.

### Alineación con los valores de la UNESCO
- **Desarrollo sostenible:** facilita evaluar si el crecimiento económico reduce su intensidad de carbono.
- **Acceso abierto al conocimiento:** emplea datos públicos, verificables y exportables en formato CSV.
- **Equidad global:** cubre más de 220 países y territorios —incluido Panamá— bajo criterios uniformes.
- **Transparencia:** distingue correlación de causalidad y visibiliza de forma explícita cualquier año faltante.

---

## 4. Herramientas y tecnologías

| Categoría | Herramienta | Responsabilidad |
|---|---|---|
| Lenguaje | Python 3.11+ | Desarrollo integral del backend, análisis y frontend |
| Backend REST | FastAPI + Uvicorn | Endpoints REST documentados con OpenAPI/Swagger (`/docs`) |
| Interfaz web | Streamlit | Dashboard interactivo con filtros laterales, pestañas y chat |
| Visualización | Plotly | Gráficas interactivas de series temporales, variaciones y per cápita |
| Procesamiento de datos | Pandas y NumPy | Limpieza, cruce por `iso_code`/`year` y cálculos numéricos |
| Cliente HTTP | Requests | Consumo de la API del Banco Mundial y comunicación cliente-API |
| IA generativa | Google Gen AI SDK (`google-genai`, modelo por defecto `gemini-3.5-flash-lite`) | Interpretación en español del análisis calculado |
| Configuración | `python-dotenv` | Carga validada de variables de entorno desde `.env` |
| Calidad y pruebas | Pytest + Ruff | Pruebas unitarias/integración y verificación de PEP 8 y reglas de seguridad |

---

## 5. Arquitectura y organización del código

```text
Usuario
  │
  ▼
Frontend (Streamlit + Plotly)
  │  HTTP/JSON (EcoEconomyApiClient) o ejecución local en memoria (BACKEND_MODE)
  ▼
Backend REST (FastAPI: /health, /countries, /countries/{iso}/years, /analysis/{iso}, /chat)
  ├── OwidService               -> Lectura, limpieza y descarga atómica de data/owid_co2.csv
  ├── WorldBankService          -> Consulta HTTPS a NY.GDP.MKTP.KD con paginación y caché TTL
  ├── DataIntegrationService    -> Cruce por ISO3 y año + reporte de cobertura temporal
  ├── AnalysisService           -> Variación %, intensidad de carbono, tendencias y desacoplamiento
  └── GeminiService             -> Interpretación en lenguaje natural sobre el contexto JSON
```

### Estructura del repositorio

```text
skilldevpa/
├── app/
│   ├── __init__.py
│   ├── config.py                     # Carga validada de variables de entorno y advertencia de modelos obsoletos
│   ├── exceptions.py                 # Jerarquía de excepciones de dominio
│   ├── main.py                       # Verificación CLI de configuración y disponibilidad del dataset
│   ├── api/
│   │   ├── app.py                    # Instancia FastAPI, ciclo de vida (lifespan) y manejo de errores HTTP
│   │   ├── dependencies.py           # Inyección y cierre controlado de servicios cacheados y clientes
│   │   ├── routes.py                 # Endpoints REST (/health, /countries, /analysis, /chat)
│   │   ├── schemas.py                # Esquemas Pydantic de validación de entrada y salida
│   │   └── security.py               # Cabeceras HTTP defensivas, CORS restrictivo y rate limiting en /chat
│   ├── models/
│   │   └── schemas.py                # Dataclasses tipadas (CountryInfo, SourceCoverage, ComparableDataset, AnalysisResult)
│   ├── services/
│   │   ├── owid_service.py           # Carga, filtrado por ISO3/años y descarga segura de OWID
│   │   ├── worldbank_service.py      # Cliente API del Banco Mundial con reintentos y caché LRU+TTL
│   │   ├── data_integration_service.py # Unificación de fuentes y cálculo de cobertura
│   │   ├── analysis_service.py       # Motor matemático de variaciones, intensidad y desacoplamiento
│   │   └── gemini_service.py         # Integración con google-genai y control de alcance en español
│   └── utils/
│       ├── context_builder.py        # Serialización de series y resumen OWID (picos y extremos) para Gemini
│       └── helpers.py                # Validación ISO3, rangos de años, HTTPS y rutas seguras
├── data/
│   ├── .gitkeep
│   └── owid_co2.csv                  # Dataset base de emisiones de OWID
├── frontend/
│   ├── api_client.py                 # Cliente HTTP hacia FastAPI (con bypass de proxy para localhost)
│   ├── local_client.py               # Adaptador en memoria para modo directo / Streamlit Cloud
│   ├── charts.py                     # Gráficas interactivas en Plotly
│   ├── ui_helpers.py                 # Formateadores, preguntas sugeridas y filtro de historial
│   └── dashboard.py                  # Aplicación principal Streamlit
├── tests/
│   ├── test_analysis.py              # Pruebas del motor matemático y clasificación de desacoplamiento
│   ├── test_api.py                   # Pruebas de integración de endpoints FastAPI y manejo de errores
│   ├── test_config_and_helpers.py    # Pruebas de configuración, seguridad y validadores
│   ├── test_frontend.py              # Pruebas de helpers, gráficas y cliente API/local
│   ├── test_gemini_service.py        # Pruebas del servicio Gemini con cliente simulado
│   └── test_services.py              # Pruebas de OWID, Banco Mundial, caché TTL e integración
├── .env.example                      # Plantilla de variables de entorno sin credenciales
├── .gitignore
├── eco-economy-MVP.md                # Especificación funcional y plan por fases
├── pyproject.toml                    # Configuración de Ruff (PEP 8 + seguridad) y Pytest
├── requirements.txt                  # Dependencias de ejecución
└── requirements-dev.txt              # Dependencias de desarrollo y pruebas
```

### Endpoints de la API REST (FastAPI)

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/health` | Estado del servicio, disponibilidad de `owid_co2.csv` y configuración de Gemini |
| `GET` | `/countries` | Catálogo de países ISO3 válidos (admite parámetro opcional `?search=`) |
| `GET` | `/countries/{country_code}/years` | Lista de años con registros válidos de CO₂ en OWID para un país |
| `GET` | `/analysis/{country_code}` | Cruce OWID + Banco Mundial, cálculo de métricas, cobertura y serie anual opcional |
| `POST` | `/chat` | Consulta en lenguaje natural a Gemini sobre el análisis y resumen OWID del período |

---

## 6. Breve explicación del resultado

El sistema entrega una aplicación funcional de extremo a extremo organizada en tres vistas dentro del dashboard:

1. **Resumen y Gráficas:** a partir del país y rango de años seleccionados (por defecto **Panamá, 2000–2022**), muestra cuatro tarjetas de indicadores clave (variación porcentual del PIB, variación de CO₂, intensidad de carbono final y estado de desacoplamiento), una interpretación automática generada por reglas determinísticas en Python y cuatro gráficas interactivas en Plotly: evolución conjunta de PIB y CO₂, comparación porcentual entre extremos, serie de CO₂ per cápita y evolución anual de la intensidad de carbono.
2. **Datos OWID y Banco Mundial:** presenta el conteo exacto de años comparables, años en OWID y años faltantes, junto con una tabla anual formateada y un botón para exportar el subconjunto filtrado en formato **CSV**.
3. **Asistente Chatbot (Gemini + OWID):** permite solicitar un resumen automático, elegir preguntas sugeridas o formular consultas libres en español (hasta 300 caracteres). El modelo responde exclusivamente con base en las cifras calculadas por Python y el resumen estadístico de OWID (incluyendo picos máximos/mínimos de emisiones), aplicando sanitización y delimitadores frente a *prompt injection* y rechazando temas ajenos al análisis. Además, en despliegues donde no existe una clave global en el servidor, permite ingresar una `GEMINI_API_KEY` privada aislada por sesión.

La solución cuenta con **114 pruebas automatizadas** en `pytest` (sin depender de red mediante *mocks*), controles de seguridad HTTP (cabeceras defensivas, CORS restrictivo y *rate limiting* en `/chat`) y documentación interactiva de la API en `/docs`.

---

## 7. Instalación, configuración y ejecución

### Requisitos previos
- Python 3.11 o superior.
- Conexión a internet para instalar dependencias, consultar la API del Banco Mundial y usar Gemini.
- Clave gratuita de Google AI Studio (`GEMINI_API_KEY`) si deseas habilitar el asistente conversacional: https://aistudio.google.com/apikey

### 1. Crear y activar el entorno virtual

En **Windows (PowerShell)**:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

En **Linux / macOS**:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Instalar dependencias

Ejecución estándar:

```powershell
python -m pip install -r requirements.txt
```

Desarrollo (incluye `pytest` y `ruff`):

```powershell
python -m pip install -r requirements-dev.txt
```

### 3. Configurar variables de entorno

Copia la plantilla `.env.example` a `.env` y completa `GEMINI_API_KEY`:

```powershell
Copy-Item .env.example .env
```

Variables principales:

| Variable | Descripción | Valor por defecto |
|---|---|---|
| `GEMINI_API_KEY` | Clave de API de Google AI Studio (opcional para usar gráficas y tablas) | *(vacío)* |
| `GEMINI_MODEL` | Modelo de Gemini a consultar | `gemini-3.5-flash-lite` |
| `OWID_DATA_PATH` | Ruta local del archivo CSV de OWID | `data/owid_co2.csv` |
| `WORLDBANK_GDP_INDICATOR` | Indicador de PIB en el Banco Mundial | `NY.GDP.MKTP.KD` |
| `BACKEND_MODE` | Modo de conexión de Streamlit (`auto`, `api` o `local`) | `auto` |
| `API_BASE_URL` | URL base del servidor FastAPI local | `http://127.0.0.1:8000` |
| `HTTP_TIMEOUT_SECONDS` | Tiempo máximo de espera por consulta HTTP (1–120 s) | `15` |
| `HTTP_MAX_RETRIES` | Reintentos automáticos ante fallos transitorios (0–10) | `3` |
| `CORS_ALLOWED_ORIGINS` | Orígenes CORS permitidos en FastAPI (separados por coma, sin `*`) | `http://localhost:8501,http://127.0.0.1:8501` |
| `CHAT_RATE_LIMIT_REQUESTS` | Límite de consultas a `POST /chat` por cliente y ventana | `20` |
| `CHAT_RATE_LIMIT_WINDOW_SECONDS` | Duración de la ventana del *rate limit* en segundos | `60` |

> **Seguridad:** el archivo `.env` está excluido en `.gitignore`. Nunca subas claves reales al repositorio ni a `.env.example`.

### 4. Ejecutar la aplicación

**Modo completo (recomendado — API FastAPI + Dashboard Streamlit):** abre dos terminales con `.venv` activo.

Terminal 1 — Backend FastAPI:

```powershell
uvicorn app.api.app:app --reload
```

Terminal 2 — Frontend Streamlit:

```powershell
streamlit run frontend/dashboard.py
```

- Dashboard web: `http://localhost:8501`
- Documentación Swagger de la API: `http://127.0.0.1:8000/docs`

*(Nota: con `BACKEND_MODE=auto`, si ejecutas únicamente Streamlit sin iniciar Uvicorn, la interfaz utiliza automáticamente los servicios Python en memoria).*

### 5. Verificación de calidad y pruebas

```powershell
ruff check app frontend tests
pytest -v
```

---

## 8. Atribuciones y licencia

- Emisiones de CO₂, CO₂ per cápita y población: [Our World in Data — CO₂ and Greenhouse Gas Emissions](https://github.com/owid/co2-data).
- Producto Interno Bruto (PIB constante 2015 USD): [World Bank Indicators API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation).
- Licencia del código fuente: [LICENSE](LICENSE).
