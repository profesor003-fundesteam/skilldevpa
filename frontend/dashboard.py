"""Interfaz grafica interactiva con Streamlit y chatbot Gemini + OWID."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import streamlit as st

# Asegura que la raiz del proyecto este en sys.path al ejecutar Streamlit.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import Settings  # noqa: E402
from app.exceptions import (  # noqa: E402
    ConfigurationError,
    EcoEconomyError,
    GeminiServiceError,
)
from app.models.schemas import (  # noqa: E402
    AnalysisResult,
    ChatMessage,
    ComparableDataset,
)
from app.services import (  # noqa: E402
    DataIntegrationService,
    GeminiService,
    OwidService,
    WorldBankService,
    analyze_comparable_dataset,
)
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN  # noqa: E402
from frontend.charts import (  # noqa: E402
    build_gdp_co2_series_chart,
    build_owid_per_capita_chart,
    build_start_end_comparison_chart,
)
from frontend.ui_helpers import (  # noqa: E402
    SUGGESTED_QUESTIONS,
    build_interpretation_text,
    build_owid_context,
    format_carbon_intensity,
    format_co2_mt,
    format_decoupling_label,
    format_gdp_usd,
    format_variation_pct,
)

DEFAULT_COUNTRY_ISO = "PAN"
DEFAULT_START_YEAR = 2000
DEFAULT_END_YEAR = 2022
MAX_CHAT_INPUT_CHARS = 100


@st.cache_resource
def get_settings() -> Settings:
    """Carga una sola vez la configuracion validada desde .env."""
    return Settings.from_env()


@st.cache_resource
def get_owid_service() -> OwidService:
    """Mantiene en memoria el servicio OWID para evitar releer el CSV."""
    settings = get_settings()
    return OwidService(
        data_path=settings.owid_data_path,
        data_url=settings.owid_data_url,
        timeout_seconds=settings.http_timeout_seconds,
    )


@st.cache_resource
def get_integration_service() -> DataIntegrationService:
    """Reutiliza los servicios OWID y Banco Mundial entre recargas."""
    settings = get_settings()
    wb_service = WorldBankService(
        base_url=settings.worldbank_api_base_url,
        indicator=settings.worldbank_gdp_indicator,
        timeout_seconds=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
    )
    return DataIntegrationService(
        owid_service=get_owid_service(),
        worldbank_service=wb_service,
    )


@st.cache_resource
def get_gemini_service(
    api_key: str,
    model: str,
    timeout_seconds: int,
) -> GeminiService:
    """Crea y reutiliza una instancia de GeminiService."""
    return GeminiService(
        api_key=api_key,
        model=model,
        timeout_seconds=timeout_seconds,
    )


@st.cache_data(ttl=3600)
def load_country_options() -> list[tuple[str, str]]:
    """Devuelve pares (iso_code, etiqueta) ordenados para el selector."""
    countries = get_owid_service().get_available_countries()
    return [
        (item.iso_code, f"{item.country} ({item.iso_code})")
        for item in countries
    ]


@st.cache_data(ttl=3600)
def load_available_years(iso_code: str) -> list[int]:
    """Devuelve solo los anos con emisiones validas en OWID para el pais."""
    return get_owid_service().get_available_years(
        iso_code=iso_code,
        require_co2=True,
    )


@st.cache_data(ttl=1800)
def load_analysis_bundle(
    iso_code: str,
    start_year: int,
    end_year: int,
    tolerance_pct: float,
    only_comparable_years: bool,
) -> tuple[ComparableDataset, AnalysisResult, dict[str, Any]]:
    """Obtiene dataset, ejecuta el analisis y arma el contexto OWID."""
    integrator = get_integration_service()
    dataset = integrator.get_comparable_dataset(
        iso_code=iso_code,
        start_year=start_year,
        end_year=end_year,
        only_comparable_years=only_comparable_years,
    )
    analysis = analyze_comparable_dataset(
        dataset=dataset,
        start_year=start_year,
        end_year=end_year,
        tolerance_pct=tolerance_pct,
    )
    owid_context = build_owid_context(dataset)
    return dataset, analysis, owid_context


def _sync_chat_context(context_key: tuple[str, int, int, float]) -> None:
    """Reinicia el chat cuando cambia el pais o el rango de anos."""
    if st.session_state.get("chat_context_key") != context_key:
        st.session_state["chat_context_key"] = context_key
        st.session_state["chat_messages"] = []
        st.session_state["pending_prompt"] = None


def _render_sidebar(
    country_options: list[tuple[str, str]],
    settings: Settings,
) -> dict[str, Any] | None:
    """Dibuja los controles de consulta no editables en la barra lateral."""
    st.sidebar.header("Parámetros de consulta")

    labels = [label for _, label in country_options]
    iso_by_label = {label: iso for iso, label in country_options}

    # Preseleccionamos Panama si existe en el catalogo local.
    default_idx = 0
    for idx, (iso, _) in enumerate(country_options):
        if iso == DEFAULT_COUNTRY_ISO:
            default_idx = idx
            break

    # filter_mode=None desactiva la escritura manual en el selector.
    selected_label = st.sidebar.selectbox(
        "País (catálogo OWID)",
        options=labels,
        index=default_idx,
        accept_new_options=False,
        filter_mode=None,
    )
    selected_iso = iso_by_label[selected_label]

    # Solo mostramos los anos reales que existen en OWID para este pais.
    available_years = load_available_years(selected_iso)
    if not available_years:
        st.sidebar.warning(
            "Este país no tiene años con datos de CO2 en el dataset OWID."
        )
        return None

    default_start = (
        DEFAULT_START_YEAR
        if DEFAULT_START_YEAR in available_years
        else available_years[0]
    )
    start_idx = available_years.index(default_start)

    col_start, col_end = st.sidebar.columns(2)
    start_year = int(
        col_start.selectbox(
            "Año inicial",
            options=available_years,
            index=start_idx,
            key=f"start_year_{selected_iso}",
            accept_new_options=False,
            filter_mode=None,
        )
    )

    # El ano final solo permite elegir anos del dataset mayores o iguales.
    valid_end_years = [
        year for year in available_years if year >= start_year
    ]
    end_key = f"end_year_{selected_iso}"
    if (
        end_key in st.session_state
        and st.session_state[end_key] not in valid_end_years
    ):
        st.session_state[end_key] = valid_end_years[-1]

    default_end = (
        DEFAULT_END_YEAR
        if DEFAULT_END_YEAR in valid_end_years
        else valid_end_years[-1]
    )
    end_idx = valid_end_years.index(default_end)

    end_year = int(
        col_end.selectbox(
            "Año final",
            options=valid_end_years,
            index=end_idx,
            key=end_key,
            accept_new_options=False,
            filter_mode=None,
        )
    )

    st.sidebar.caption(
        f"Años disponibles en OWID: {available_years[0]} - "
        f"{available_years[-1]}"
    )

    tolerance_pct = float(
        st.sidebar.slider(
            "Tolerancia para tendencia estable (%)",
            min_value=0.0,
            max_value=10.0,
            value=1.0,
            step=0.5,
        )
    )
    show_incomplete = st.sidebar.checkbox(
        "Mostrar años incompletos en la tabla",
        value=False,
    )

    st.sidebar.divider()
    st.sidebar.caption(f"Modelo Gemini: {settings.gemini_model}")
    if settings.gemini_api_key:
        st.sidebar.success("Gemini API: configurada")
    else:
        st.sidebar.warning("Gemini API: falta GEMINI_API_KEY en .env")

    return {
        "iso_code": selected_iso,
        "start_year": start_year,
        "end_year": end_year,
        "tolerance_pct": tolerance_pct,
        "only_comparable_years": not show_incomplete,
    }


def _render_overview_tab(
    dataset: ComparableDataset,
    analysis: AnalysisResult,
) -> None:
    """Muestra indicadores principales, interpretacion y graficas."""
    col1, col2, col3, col4 = st.columns(4)
    col1.metric(
        label="Variación del PIB",
        value=format_variation_pct(analysis.gdp_variation_pct),
        delta=(
            f"{format_gdp_usd(analysis.gdp_start)} -> "
            f"{format_gdp_usd(analysis.gdp_end)}"
        ),
        delta_color="off",
    )
    col2.metric(
        label="Variación de CO2",
        value=format_variation_pct(analysis.co2_variation_pct),
        delta=(
            f"{format_co2_mt(analysis.co2_start)} -> "
            f"{format_co2_mt(analysis.co2_end)}"
        ),
        delta_color="off",
    )
    col3.metric(
        label="Intensidad de carbono (final)",
        value=format_carbon_intensity(analysis.carbon_intensity_end),
        delta=format_variation_pct(analysis.carbon_intensity_variation_pct),
        delta_color="inverse",
    )
    col4.metric(
        label="Desacoplamiento",
        value=format_decoupling_label(analysis.decoupling_status),
        delta=analysis.classification,
        delta_color="off",
    )

    st.subheader("Interpretación del motor Python")
    interpretation = build_interpretation_text(analysis)
    if analysis.classification == "Datos insuficientes":
        st.warning(interpretation)
    else:
        st.info(interpretation)

    if dataset.coverage.missing_years:
        missing_text = ", ".join(
            str(year) for year in dataset.coverage.missing_years
        )
        st.caption(
            f"Años sin datos comparables en el período solicitado: "
            f"{missing_text}."
        )

    st.plotly_chart(
        build_gdp_co2_series_chart(dataset),
        width="stretch",
    )

    left_chart, right_chart = st.columns(2)
    left_chart.plotly_chart(
        build_start_end_comparison_chart(analysis),
        width="stretch",
    )
    right_chart.plotly_chart(
        build_owid_per_capita_chart(dataset),
        width="stretch",
    )


def _render_data_tab(dataset: ComparableDataset) -> None:
    """Muestra la tabla de datos OWID + Banco Mundial y descarga CSV."""
    c1, c2, c3 = st.columns(3)
    c1.metric("Años comparables", len(dataset.coverage.comparable_years))
    c2.metric("Años con datos en OWID", len(dataset.coverage.owid_years))
    c3.metric("Años faltantes", len(dataset.coverage.missing_years))

    if dataset.data.empty:
        st.warning("No existen registros para el país y período elegidos.")
        return

    display_df = dataset.data.rename(
        columns={
            "year": "Año",
            "country": "País",
            "iso_code": "ISO3",
            "co2": "CO2 (Mt)",
            "co2_per_capita": "CO2 per cápita (t/hab)",
            "population": "Población",
            WORLDBANK_GDP_COLUMN: "PIB constante 2015 (USD)",
        }
    )
    st.dataframe(display_df, width="stretch", hide_index=True)

    csv_bytes = display_df.to_csv(index=False).encode("utf-8")
    file_name = (
        f"eco_economy_{dataset.iso_code}_"
        f"{dataset.coverage.requested_start_year}_"
        f"{dataset.coverage.requested_end_year}.csv"
    )
    st.download_button(
        label="Descargar tabla en CSV",
        data=csv_bytes,
        file_name=file_name,
        mime="text/csv",
    )


def _process_chat_question(
    question: str,
    analysis: AnalysisResult,
    owid_context: dict[str, Any],
    settings: Settings,
) -> None:
    """Envia la pregunta a Gemini y guarda el turno en session_state."""
    cleaned_question = question.strip()
    if not cleaned_question:
        return

    # Doble validacion del limite de 100 caracteres por seguridad.
    if len(cleaned_question) > MAX_CHAT_INPUT_CHARS:
        st.warning(
            f"La pregunta no puede superar {MAX_CHAT_INPUT_CHARS} caracteres."
        )
        return

    messages: list[dict[str, str]] = st.session_state["chat_messages"]
    history = [
        ChatMessage(role=msg["role"], content=msg["content"])
        for msg in messages
    ]

    messages.append({"role": "user", "content": cleaned_question})
    try:
        gemini = get_gemini_service(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.http_timeout_seconds,
        )
        with st.spinner("Consultando a Gemini con los datos de OWID..."):
            response = gemini.ask(
                question=cleaned_question,
                analysis=analysis,
                history=history,
                extra_context=owid_context,
            )
        messages.append({"role": "assistant", "content": response.answer})
    except (ConfigurationError, GeminiServiceError, EcoEconomyError) as exc:
        messages.append(
            {
                "role": "assistant",
                "content": f"No se pudo completar la consulta: {exc}",
            }
        )


def _apply_clean_styles() -> None:
    """Ajusta margenes y espaciado para una interfaz mas limpia y comoda."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 2rem;
            padding-bottom: 2rem;
        }
        div[data-testid="stChatMessage"] {
            padding: 0.85rem 1rem;
            border-radius: 0.75rem;
            margin-bottom: 0.5rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_chatbot_tab(
    analysis: AnalysisResult,
    owid_context: dict[str, Any],
    settings: Settings,
) -> None:
    """Renderiza el chatbot en un diseno limpio de dos columnas."""
    country_name = analysis.country or analysis.country_code
    decoupling_label = format_decoupling_label(analysis.decoupling_status)

    # Encabezado compacto con acciones alineadas a la derecha.
    header_col, btn_summary_col, btn_clear_col = st.columns(
        [6, 2, 1.5],
        vertical_alignment="center",
    )
    header_col.subheader("Asistente de consultas")
    header_col.caption(
        f"Contexto activo: {country_name} ({analysis.country_code}) | "
        f"{analysis.start_year} - {analysis.end_year} | {decoupling_label}"
    )

    if not settings.gemini_api_key:
        st.warning(
            "Para activar el chatbot, agrega tu GEMINI_API_KEY en el archivo "
            ".env y recarga la página."
        )
        return

    if btn_summary_col.button(
        "Resumen automático",
        type="primary",
        width="stretch",
    ):
        st.session_state["pending_prompt"] = (
            "Resume los datos del análisis y del dataset OWID para este "
            "país y período."
        )
        st.rerun()

    if btn_clear_col.button("Limpiar", width="stretch"):
        st.session_state["chat_messages"] = []
        st.session_state["pending_prompt"] = None
        st.rerun()

    st.divider()

    # Columna izquierda: ventana de chat. Columna derecha: guia y sugerencias.
    col_chat, col_panel = st.columns([7, 3], gap="large")

    with col_chat:
        chat_box = st.container(height=430, border=True)

        # Si hay una pregunta pendiente desde los botones, la procesamos aqui.
        pending = st.session_state.get("pending_prompt")
        if pending:
            st.session_state["pending_prompt"] = None
            with chat_box:
                _process_chat_question(
                    question=pending,
                    analysis=analysis,
                    owid_context=owid_context,
                    settings=settings,
                )

        with chat_box:
            messages = st.session_state["chat_messages"]
            if not messages:
                with st.chat_message("assistant"):
                    st.markdown(
                        f"Hola. Estoy listo para responder tus preguntas "
                        f"sobre **{country_name}** "
                        f"({analysis.start_year}-{analysis.end_year}) usando "
                        f"los datos calculados y el dataset OWID.\n\n"
                        "Elige una pregunta rápida en el panel derecho o "
                        "escribe tu consulta abajo."
                    )
            else:
                for msg in messages:
                    with st.chat_message(msg["role"]):
                        st.markdown(msg["content"])

        # Caja de texto con limite de 100 caracteres debajo del chat.
        user_input = st.chat_input(
            "Escribe tu pregunta sobre el país o OWID (máximo 100 "
            "caracteres)...",
            max_chars=MAX_CHAT_INPUT_CHARS,
        )
        if user_input:
            st.session_state["pending_prompt"] = user_input
            st.rerun()

    with col_panel:
        with st.container(border=True):
            st.markdown("**Datos en contexto**")
            st.caption(
                f"PIB: {format_variation_pct(analysis.gdp_variation_pct)} | "
                f"CO2: {format_variation_pct(analysis.co2_variation_pct)}"
            )
            st.caption(f"Clasificación: {analysis.classification}")
            st.caption(
                "El asistente responde únicamente sobre el análisis y el "
                "dataset OWID."
            )

        st.markdown("**Preguntas rápidas**")
        for idx, suggestion in enumerate(SUGGESTED_QUESTIONS):
            if st.button(
                suggestion,
                key=f"suggested_q_{idx}",
                width="stretch",
            ):
                st.session_state["pending_prompt"] = suggestion
                st.rerun()


def main() -> None:
    """Punto de entrada principal de la interfaz Streamlit."""
    st.set_page_config(
        page_title="EcoEconomy Analyzer",
        layout="wide",
    )
    _apply_clean_styles()

    st.title("EcoEconomy Analyzer")
    st.caption(
        "Análisis comparativo entre crecimiento económico (Banco Mundial) y "
        "emisiones de CO2 (Our World in Data). Una tendencia conjunta no "
        "demuestra causalidad directa."
    )

    try:
        settings = get_settings()
        country_options = load_country_options()
    except EcoEconomyError as exc:
        st.error(f"Error al iniciar la aplicación: {exc}")
        return

    if not country_options:
        st.error("No se encontraron países válidos en el dataset OWID.")
        return

    params = _render_sidebar(country_options, settings)
    if params is None:
        return

    context_key = (
        params["iso_code"],
        params["start_year"],
        params["end_year"],
        params["tolerance_pct"],
    )
    _sync_chat_context(context_key)

    try:
        with st.spinner("Cargando datos de OWID y Banco Mundial..."):
            dataset, analysis, owid_context = load_analysis_bundle(
                iso_code=params["iso_code"],
                start_year=params["start_year"],
                end_year=params["end_year"],
                tolerance_pct=params["tolerance_pct"],
                only_comparable_years=params["only_comparable_years"],
            )
    except EcoEconomyError as exc:
        st.error(f"No se pudieron obtener los datos: {exc}")
        return

    tab_overview, tab_data, tab_chat = st.tabs(
        [
            "Resumen y Gráficas",
            "Datos OWID y Banco Mundial",
            "Asistente Chatbot (Gemini + OWID)",
        ]
    )

    with tab_overview:
        _render_overview_tab(dataset, analysis)
    with tab_data:
        _render_data_tab(dataset)
    with tab_chat:
        _render_chatbot_tab(analysis, owid_context, settings)


if __name__ == "__main__":
    main()
