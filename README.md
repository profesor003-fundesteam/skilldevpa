# EcoEconomy Analyzer

Aplicación en Python para contrastar el crecimiento económico (PIB) y la evolución de las emisiones de dióxido de carbono (CO₂) por país y período, combinando el dataset de **Our World in Data (OWID)**, la API pública del **Banco Mundial** e interpretación asistida mediante **Gemini**.

> **Nota metodológica:** el sistema describe tendencias y relaciones estadísticas entre indicadores macroeconómicos y ambientales. La coincidencia temporal entre crecimiento del PIB y variación de emisiones no implica causalidad directa.

---

## Fuentes de datos y unidades

| Fuente | Indicador / Columnas | Unidad | Propósito |
|---|---|---|---|
| **Our World in Data (OWID)** (`data/owid_co2.csv`) | `country`, `iso_code`, `year`, `co2`, `co2_per_capita`, `population` | `co2`: millones de toneladas métricas; `co2_per_capita`: toneladas/habitante | Serie histórica de emisiones y contexto demográfico |
| **Banco Mundial** (API v2) | `NY.GDP.MKTP.KD` (*GDP, constant 2015 US$*) | Dólares estadounidenses constantes de 2015 | Evolución real del PIB sin distorsión inflacionaria |
| **Gemini API** (`google-genai`) | Contexto estructurado calculado por Python | N/A | Interpretación en lenguaje natural (sin realizar cálculos) |

Para preservar consistencia metodológica, el PIB utilizado en el análisis proviene exclusivamente del Banco Mundial y no se mezcla con la columna `gdp` incluida en el CSV de OWID.

---

## Estructura del proyecto

```text
skilldevpa/
├── app/
│   ├── __init__.py
│   ├── config.py          # Carga y validación de variables de entorno
│   ├── exceptions.py      # Excepciones de dominio
│   ├── main.py            # Verificación de entorno y punto de entrada base
│   ├── api/               # Capa REST (Fase 6 - FastAPI)
│   ├── models/
│   │   └── schemas.py     # Contratos de datos entre capas
│   ├── services/          # Servicios de datos, analisis e integraciones
│   │   ├── owid_service.py             # Carga, limpieza y descarga de OWID
│   │   ├── worldbank_service.py        # Cliente API v2 del Banco Mundial
│   │   ├── data_integration_service.py # Cruce por ISO3/año y cobertura
│   │   ├── analysis_service.py         # Variaciones, intensidad y tendencias
│   │   └── gemini_service.py           # Interpretacion en lenguaje natural
│   └── utils/
│       └── helpers.py     # Validación de ISO3, años, URLs HTTPS y rutas
├── data/
│   ├── .gitkeep
│   └── owid_co2.csv       # Dataset base de emisiones de OWID
├── frontend/              # Interfaz Streamlit y chatbot (Fase 5)
│   ├── charts.py          # Graficas interactivas con Plotly
│   ├── dashboard.py       # Aplicacion principal con chatbot Gemini + OWID
│   └── ui_helpers.py      # Formateo legible y contexto OWID para el chat
├── tests/                 # Pruebas automatizadas con pytest
├── .env.example           # Plantilla de variables de entorno (sin secretos)
├── .gitignore
├── eco-economy-MVP.md     # Especificación funcional y plan por fases
├── pyproject.toml         # Configuración de Ruff (PEP 8) y Pytest
├── requirements.txt       # Dependencias de ejecución
└── requirements-dev.txt   # Dependencias de desarrollo y pruebas
```

---

## Requisitos previos

- Python 3.11 o superior.
- Acceso a internet para instalar dependencias y consultar la API del Banco Mundial (y Gemini en fases posteriores).

---

## Instalación y configuración

### 1. Crear y activar el entorno virtual

En Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

En Linux / macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Instalar dependencias

Para ejecución estándar:

```powershell
python -m pip install -r requirements.txt
```

Para desarrollo (incluye `pytest` y `ruff` para validación PEP 8 y reglas de seguridad):

```powershell
python -m pip install -r requirements-dev.txt
```

### 3. Configurar variables de entorno

Copiar la plantilla `.env.example` a `.env` y completar los valores locales:

```powershell
Copy-Item .env.example .env
```

Variables principales:

| Variable | Descripción | Valor por defecto |
|---|---|---|
| `GEMINI_API_KEY` | Clave de API de Google AI Studio (requerida a partir de la Fase 4) | *(vacío)* |
| `GEMINI_MODEL` | Modelo de Gemini a consultar | `gemini-2.5-flash` |
| `OWID_DATA_PATH` | Ruta al CSV local de emisiones de OWID | `data/owid_co2.csv` |
| `OWID_DATA_URL` | URL HTTPS oficial para actualización del dataset OWID | `https://owid-public.owid.io/data/co2/owid-co2-data.csv` |
| `WORLDBANK_API_BASE_URL` | Endpoint base HTTPS de la API del Banco Mundial | `https://api.worldbank.org/v2` |
| `WORLDBANK_GDP_INDICATOR` | Código de indicador de PIB en Banco Mundial | `NY.GDP.MKTP.KD` |
| `HTTP_TIMEOUT_SECONDS` | Tiempo máximo de espera por petición saliente (1–120 s) | `15` |
| `HTTP_MAX_RETRIES` | Reintentos automáticos ante fallos transitorios HTTP (0–10) | `3` |
| `LOG_LEVEL` | Nivel de registro (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) | `INFO` |

> **Seguridad:** el archivo `.env` está excluido en `.gitignore`. No registrar claves de API en el código fuente ni en `.env.example`.

---

## Verificación del entorno y calidad de código

Comprobar la inicialización de la configuración y disponibilidad del dataset local:

```powershell
python -m app.main
```

Validar estilo PEP 8 y reglas de análisis estático con Ruff:

```powershell
ruff check app frontend tests
```

Ejecutar la interfaz gráfica interactiva con Streamlit (Fase 5):

```powershell
streamlit run frontend/dashboard.py
```

Ejecutar la suite de pruebas:

```powershell
pytest
```

---

## Ejemplo rapido de uso con Gemini (Fase 4)

Con `GEMINI_API_KEY` configurada en `.env` y el entorno virtual activo:

```python
from app.config import Settings
from app.services import (
    DataIntegrationService,
    GeminiService,
    analyze_comparable_dataset,
)

settings = Settings.from_env()
dataset = DataIntegrationService.from_settings(settings).get_comparable_dataset(
    "PAN", 2000, 2022
)
analysis = analyze_comparable_dataset(dataset)

gemini = GeminiService.from_settings(settings)
response = gemini.ask(
    "¿Que ocurrio con el PIB y las emisiones de Panama?",
    analysis,
)
print(response.answer)
```

---

## Estado de implementación por fases

- [x] **Fase 1:** Preparación del entorno, estructura modular, configuración segura y documentación base.
- [x] **Fase 2:** Integración del dataset OWID, cliente de la API del Banco Mundial y servicio de unificación con cobertura temporal.
- [x] **Fase 3:** Motor de análisis (variaciones porcentuales, intensidad de carbono, desacoplamiento y clasificación).
- [x] **Fase 4:** Integración con Gemini API (`google-genai`).
- [x] **Fase 5:** Interfaz gráfica interactiva con Streamlit, gráficas Plotly y chatbot Gemini + OWID.
- [ ] **Fase 6:** API REST desacoplada con FastAPI.
- [ ] **Fase 7:** Validación integral, cobertura de pruebas y documentación final.

El detalle completo de cada fase se encuentra en [eco-economy-MVP.md](eco-economy-MVP.md).

---

## Atribución y licencia

- Los datos de emisiones proceden de [Our World in Data — CO₂ and Greenhouse Gas Emissions](https://github.com/owid/co2-data) y conservan sus licencias y atribuciones de origen.
- Los datos económicos proceden de la [API de Indicadores del Banco Mundial](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation).
- El código del proyecto se distribuye bajo la licencia definida en [LICENSE](LICENSE).
