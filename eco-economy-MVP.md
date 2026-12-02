# EcoEconomy Analyzer

## 1. Descripción del proyecto

**EcoEconomy Analyzer** es una aplicación desarrollada en Python para analizar la relación entre el crecimiento económico de un país y la evolución de sus emisiones de dióxido de carbono (CO₂).

El sistema permitirá seleccionar un país y un período de análisis, consultar los indicadores económicos y ambientales, comparar sus variaciones y obtener una interpretación de los resultados mediante Gemini.

El objetivo es identificar si, durante un período determinado:

- El PIB aumenta y las emisiones también aumentan.
- El PIB aumenta mientras las emisiones disminuyen.
- El PIB aumenta mientras las emisiones permanecen relativamente estables.
- Tanto el PIB como las emisiones disminuyen.
- No hay información suficiente para establecer una comparación.

> **Importante:** el sistema describe tendencias y relaciones entre indicadores. Una coincidencia entre el crecimiento del PIB y el aumento o disminución de emisiones no demuestra por sí sola una relación causal.

---

## 2. Fuentes de información

### 2.1. Dataset de Our World in Data (OWID)

Repositorio de referencia:

<https://github.com/owid/co2-data>

Se utilizará el dataset de emisiones de CO₂ y gases de efecto invernadero de Our World in Data para obtener los indicadores ambientales por país y año.

**Archivo CSV de datos:**

<https://owid-public.owid.io/data/co2/owid-co2-data.csv>

**Documentación y descripción de variables:**

<https://github.com/owid/co2-data>

Variables previstas para el análisis:

| Variable | Descripción | Uso |
|---|---|---|
| `country` | Nombre del país o territorio | Identificación |
| `iso_code` | Código ISO del país o territorio | Cruce de fuentes |
| `year` | Año del registro | Comparación temporal |
| `co2` | Emisiones anuales de CO₂, en millones de toneladas | Indicador ambiental |
| `co2_per_capita` | Emisiones de CO₂ por habitante | Indicador complementario |
| `population` | Población | Contexto demográfico |

Se debe consultar el codebook de OWID antes de fijar definitivamente las variables y sus unidades.

**Nota sobre la vigencia:** el repositorio GitHub indicado informa que sus archivos alojados allí ya no se actualizan y enlaza las descargas más recientes del catálogo de Our World in Data. Por ello, el proyecto conserva ese repositorio como fuente de referencia y documentación, pero descargará el CSV vigente desde el enlace oficial de OWID indicado arriba. No se deben mezclar sin revisión versiones antiguas y nuevas del dataset.

### 2.2. API del Banco Mundial

Documentación:

<https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation>

Se utilizará la API pública del Banco Mundial para consultar el PIB por país y año.

Indicador propuesto:

- **Código:** `NY.GDP.MKTP.KD`
- **Nombre:** GDP (constant 2015 US$).
- **Descripción:** PIB expresado en dólares estadounidenses constantes de 2015.

Ejemplo de consulta para Panamá entre 2000 y 2022:

```text
https://api.worldbank.org/v2/country/PAN/indicator/NY.GDP.MKTP.KD?date=2000:2022&format=json&per_page=100
```

El PIB a precios constantes permite comparar la evolución económica reduciendo el efecto de los cambios de precios. Se documentarán las unidades y la cobertura temporal de cada fuente.

### 2.3. API de Gemini

Documentación:

<https://ai.google.dev/gemini-api/docs>

Se integrará Gemini mediante el SDK oficial de Python `google-genai`.

Su función será interpretar los resultados calculados por Python y responder preguntas del usuario en lenguaje natural. Gemini no será responsable de calcular los indicadores ni de completar datos faltantes.

La clave de API se almacenará en una variable de entorno y nunca se publicará en el repositorio.

---

## 3. Tecnologías

| Tecnología | Responsabilidad |
|---|---|
| Python 3.11+ | Lenguaje principal |
| Pandas | Lectura, limpieza y unión de datos |
| NumPy | Operaciones numéricas auxiliares |
| Requests | Consumo de la API del Banco Mundial |
| Google Gen AI SDK (`google-genai`) | Integración con Gemini |
| Streamlit | Interfaz gráfica |
| Plotly | Gráficas interactivas |
| python-dotenv | Lectura de variables de entorno |
| FastAPI | API REST propia, como componente previsto para una fase posterior |
| Pytest | Pruebas automatizadas, si se incorpora al entorno |

---

## 4. Arquitectura general

```text
                 USUARIO
                    |
                    v
          INTERFAZ STREAMLIT
                    |
                    v
             MOTOR PYTHON
                    |
          +---------+---------+
          |                   |
          v                   v
     DATASET OWID       WORLD BANK API
     Emisiones CO2      PIB por país/año
          |                   |
          +---------+---------+
                    |
                    v
           MOTOR DE ANÁLISIS
        - Unión por país y año
        - Variación del PIB
        - Variación de CO2
        - Intensidad de carbono
        - Clasificación de tendencias
                    |
          +---------+---------+
          |                   |
          v                   v
    DASHBOARD / GRÁFICAS   GEMINI API
    Indicadores y tablas   Interpretación
          |                   |
          +---------+---------+
                    |
                    v
             RESULTADOS
```

---

## 5. Implementación por fases

### Fase 1. Preparación del entorno y estructura del proyecto

**Concepto:** preparar el entorno de desarrollo, instalar las dependencias y organizar el código en módulos independientes. Esto permitirá mantener los servicios de datos, análisis e interfaz separados.

**Actividades:**

1. Crear el repositorio y la carpeta del proyecto.
2. Crear y activar un entorno virtual de Python.
3. Definir e instalar las dependencias.
4. Crear la estructura de carpetas.
5. Configurar `.env` y `.gitignore`.
6. Documentar cómo ejecutar la aplicación.

**Entregable:** proyecto Python inicial, organizado y listo para desarrollar.

### Fase 2. Integración del dataset OWID y la API del Banco Mundial

**Concepto:** construir los servicios encargados de obtener los datos ambientales y económicos. OWID proporcionará las emisiones de CO₂ y el Banco Mundial proporcionará el PIB para el país y período seleccionados.

**Actividades:**

1. Descargar el CSV vigente de OWID.
2. Revisar el codebook y seleccionar las columnas necesarias.
3. Filtrar los registros por código ISO3 y años seleccionados.
4. Consultar el indicador de PIB en la API del Banco Mundial.
5. Convertir las respuestas a estructuras de datos de Pandas.
6. Validar valores nulos, años disponibles y errores de conexión.
7. Unificar ambas fuentes utilizando país y año.

**Entregable:** servicios independientes para obtener emisiones y PIB, junto con un conjunto de datos comparable.

### Fase 3. Desarrollo del motor de análisis

**Concepto:** implementar las reglas matemáticas y estadísticas que permitan determinar cómo evolucionan el PIB y las emisiones entre dos años comparables.

**Actividades:**

1. Calcular la variación porcentual del PIB.
2. Calcular la variación porcentual de las emisiones de CO₂.
3. Definir una tolerancia para clasificar una variable como estable.
4. Clasificar cada indicador como aumentado, disminuido o estable.
5. Calcular la intensidad de carbono como emisiones de CO₂ divididas entre PIB.
6. Identificar el comportamiento conjunto de los indicadores.
7. Generar un resultado estructurado para la interfaz y Gemini.

**Clasificaciones previstas:**

| Tendencia del PIB | Tendencia de CO₂ | Interpretación |
|---|---|---|
| Aumenta | Aumenta | Crecimiento con mayores emisiones |
| Aumenta | Disminuye | Desacoplamiento absoluto |
| Aumenta | Estable | Crecimiento con emisiones estables |
| Disminuye | Aumenta | Deterioro económico y ambiental |
| Disminuye | Disminuye | Descenso económico y de emisiones |
| Estable o sin datos | Cualquiera | Evaluación adicional o datos insuficientes |

**Entregable:** módulo Python que recibe un país y dos años y devuelve los indicadores, variaciones y clasificación.

### Fase 4. Integración de Gemini API

**Concepto:** incorporar un asistente de IA que permita consultar los resultados utilizando lenguaje natural. Gemini recibirá como contexto los datos ya procesados por el motor de análisis.

**Actividades:**

1. Crear una API Key en Google AI Studio.
2. Configurar la clave y el modelo mediante variables de entorno.
3. Instalar e inicializar el SDK oficial `google-genai`.
4. Crear un servicio para enviar preguntas y contexto a Gemini.
5. Definir instrucciones para que el modelo responda en español.
6. Restringir las respuestas a los datos proporcionados y evitar cifras inventadas.
7. Manejar errores de conexión, respuestas vacías y límites de uso.

**Ejemplos de consultas:**

- ¿Qué ocurrió con el PIB y las emisiones de Panamá durante el período analizado?
- ¿Existe desacoplamiento entre crecimiento económico y emisiones?
- ¿Qué significa que el PIB aumente mientras las emisiones disminuyen?
- ¿Cómo evolucionó la intensidad de carbono?
- ¿Qué limitaciones tiene esta comparación?

**Entregable:** servicio de consultas a Gemini que interpreta los resultados estadísticos.

### Fase 5. Desarrollo de la interfaz gráfica con Streamlit

**Concepto:** construir una interfaz sencilla para que cualquier usuario pueda seleccionar un país, definir un período, ejecutar el análisis y consultar sus resultados sin interactuar directamente con el código.

**Secciones previstas:**

1. **Parámetros de consulta:** selección del país y años de comparación.
2. **Indicadores principales:** variación porcentual del PIB, CO₂ e intensidad de carbono.
3. **Análisis comparativo:** tablas y gráficas de los valores iniciales y finales.
4. **Interpretación:** explicación de la clasificación obtenida por el motor Python.
5. **Asistente Gemini:** campo de chat para formular preguntas sobre los resultados.

**Entregable:** dashboard interactivo desarrollado en Python con Streamlit.

### Fase 6. Desarrollo de API REST propia con FastAPI

**Concepto:** separar la lógica del análisis de la interfaz gráfica mediante una API REST. Esto permitirá que otros clientes, aplicaciones o futuras interfaces consulten los análisis.

**Endpoints propuestos:**

| Método | Endpoint | Función |
|---|---|---|
| GET | `/health` | Verificar disponibilidad |
| GET | `/countries` | Listar países disponibles |
| GET | `/analysis/{country_code}` | Analizar un país y período |
| POST | `/chat` | Consultar Gemini con contexto de análisis |

**Entregable:** backend REST documentado y reutilizable. La integración con Streamlit podrá realizarse en esta fase, para que la interfaz consuma el backend en lugar de ejecutar directamente los servicios.

### Fase 7. Pruebas, validación y documentación

**Concepto:** comprobar que los cálculos sean correctos, que las fuentes se integren adecuadamente y que la aplicación maneje los errores de forma controlada.

**Actividades:**

1. Crear pruebas unitarias para las variaciones porcentuales.
2. Validar las reglas de clasificación.
3. Probar países y períodos con datos disponibles y faltantes.
4. Verificar la integración con OWID y World Bank.
5. Probar la conexión y las respuestas de Gemini.
6. Validar los endpoints de FastAPI.
7. Documentar la instalación, configuración y ejecución.
8. Registrar las fuentes, unidades, licencias y limitaciones metodológicas.

**Entregable:** aplicación validada, documentación técnica y guía de ejecución.

---

## 6. Estructura de carpetas propuesta

```text
eco-economy-analyzer/
│
├── app/
│   ├── main.py
│   │
│   ├── api/
│   │   └── routes.py
│   │
│   ├── services/
│   │   ├── owid_service.py
│   │   ├── worldbank_service.py
│   │   ├── analysis_service.py
│   │   └── gemini_service.py
│   │
│   ├── models/
│   │   └── schemas.py
│   │
│   └── utils/
│       └── helpers.py
│
├── frontend/
│   └── dashboard.py
│
├── data/
│   └── .gitkeep
│
├── tests/
│   ├── test_analysis.py
│   └── test_services.py
│
├── .env
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

La estructura se podrá ajustar conforme se avance en las fases. FastAPI se incorporará cuando se desarrolle la fase 6.

---

## 7. Indicadores y criterios de análisis

### Variación porcentual

Se utilizará la siguiente fórmula para comparar el valor inicial y final:

```text
Variación (%) = ((valor_final - valor_inicial)
                 / valor_inicial) * 100
```

Se calculará independientemente para PIB y emisiones de CO₂.

### Intensidad de carbono

```text
Intensidad de carbono = Emisiones de CO₂ / PIB
```

La comparación de la intensidad entre los dos años permitirá evaluar si las emisiones por unidad de producción económica aumentaron o disminuyeron.

Para que esta comparación sea válida, se debe utilizar una unidad de emisiones y una unidad monetaria consistentes.

### Criterio de interpretación

- **Desacoplamiento absoluto:** el PIB aumenta y las emisiones totales disminuyen.
- **Desacoplamiento relativo:** el PIB aumenta y las emisiones aumentan más lentamente, o disminuye la intensidad de carbono.
- **Sin desacoplamiento:** el PIB y las emisiones aumentan sin una reducción de intensidad.

El resultado debe interpretarse considerando el período, la disponibilidad de datos, las unidades y las limitaciones de las fuentes.

---

## 8. Alcance de la primera versión (MVP)

La primera versión deberá permitir:

- Consultar un país mediante su código ISO3.
- Seleccionar un año inicial y uno final.
- Obtener emisiones desde OWID.
- Obtener PIB desde el Banco Mundial.
- Comparar los indicadores.
- Calcular la intensidad de carbono.
- Clasificar las tendencias.
- Visualizar los resultados en Streamlit.
- Realizar preguntas sobre los resultados mediante Gemini.

Las comparaciones iniciales utilizarán dos años seleccionados, no necesariamente todos los años del histórico. Si se requiere visualizar una serie temporal, se podrán recuperar los años intermedios disponibles.

---

## 9. Consideraciones y limitaciones

1. Las dos fuentes pueden tener coberturas temporales diferentes. Solo se compararán años con datos válidos para ambos indicadores.
2. El PIB de OWID y el del Banco Mundial pueden diferir por metodología, fuente y año base. Para el análisis principal se utilizará el indicador seleccionado del Banco Mundial y se evitará mezclar directamente ambas series.
3. Los datos de emisiones de OWID deben interpretarse según la definición y unidad de la columna seleccionada.
4. Una reducción de emisiones totales no implica automáticamente una mejora en todos los indicadores ambientales.
5. Una relación entre PIB y emisiones no demuestra causalidad.
6. Gemini puede generar interpretaciones incorrectas; sus respuestas deberán estar limitadas al contexto de datos y contrastarse con los resultados calculados.
7. La API de Gemini puede tener cuotas y condiciones de uso que dependen del modelo y del proyecto de Google AI Studio.
8. Se deben conservar las atribuciones de Our World in Data y revisar las licencias de los datos originales de terceros.

---

## 10. Resultado esperado

Al finalizar el proyecto se contará con una aplicación Python que permita analizar la relación entre el crecimiento económico y las emisiones de CO₂ de distintos países, combinando un dataset ambiental de Our World in Data, el indicador de PIB del Banco Mundial y un asistente de interpretación basado en Gemini.

La solución ofrecerá consultas parametrizadas, análisis reproducibles, visualizaciones y respuestas en lenguaje natural, con el propósito de facilitar la comprensión de las tendencias económicas y ambientales relacionadas con el desarrollo sostenible.

