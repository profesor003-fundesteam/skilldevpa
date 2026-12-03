# EcoEconomy Analyzer

**EcoEconomy Analyzer** es una aplicación web para analizar la relación entre el crecimiento económico (**PIB**) y la evolución de las emisiones de dióxido de carbono (**CO₂**) de distintos países a lo largo del tiempo.

Permite seleccionar un país y un rango de años, visualizar gráficas interactivas, explorar tablas de datos descargables y hacer consultas en lenguaje natural sobre los resultados obtenidos.

> **Nota:** el sistema describe tendencias entre indicadores económicos y ambientales. Que el PIB y las emisiones cambien al mismo tiempo no demuestra por sí solo una relación de causa y efecto.

---

## Datos que consumimos y valores de la UNESCO

El proyecto trabaja con datos públicos de **Our World in Data (OWID)** (emisiones totales de CO₂, CO₂ per cápita y población) y del **Banco Mundial** (PIB real a precios constantes de 2015).

El uso de estos datos se alinea con los valores de la **UNESCO**:

- **Desarrollo sostenible y cuidado del medio ambiente:** los datos de emisiones de CO₂ y crecimiento económico permiten observar si un país logra crecer reduciendo su impacto ambiental (desacoplamiento e intensidad de carbono).
- **Acceso abierto al conocimiento y educación:** se utilizan fuentes públicas y verificables para que estudiantes, docentes y ciudadanos puedan consultar, entender y descargar información confiable.
- **Equidad y diversidad global:** el dataset abarca más de 220 países y territorios (incluyendo países en desarrollo como Panamá) bajo las mismas métricas comparables.
- **Transparencia basada en evidencia:** solo se comparan años con registros válidos en ambas fuentes, mostrando de forma clara los períodos donde faltan datos.

---

## Requisitos

- Python 3.11 o superior.
- Conexión a internet.
- Clave de API de Google AI Studio (`GEMINI_API_KEY`) si deseas usar el asistente de consultas: https://aistudio.google.com/apikey

---

## Cómo ejecutar el proyecto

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

```powershell
python -m pip install -r requirements.txt
```

### 3. Configurar el archivo `.env`

Copia la plantilla de configuración y agrega tu `GEMINI_API_KEY` dentro del archivo `.env`:

```powershell
Copy-Item .env.example .env
```

### 4. Iniciar la aplicación

Abre **dos terminales** (ambas con el entorno `.venv` activo):

**Terminal 1 — Iniciar el servidor de datos:**

```powershell
uvicorn app.api.app:app --reload
```

**Terminal 2 — Abrir la interfaz gráfica:**

```powershell
streamlit run frontend/dashboard.py
```

Luego abre en tu navegador: `http://localhost:8501`

---

## Fuentes y licencia

- Emisiones de CO₂ y población: [Our World in Data (OWID)](https://github.com/owid/co2-data)
- Producto Interno Bruto (PIB): [Banco Mundial](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation)
- Licencia del proyecto: [LICENSE](LICENSE)
