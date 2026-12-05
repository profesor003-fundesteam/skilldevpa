"""Interfaz grafica Streamlit conectada a la API REST de FastAPI."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import streamlit as st

# Asegura que la raiz del proyecto este en sys.path al ejecutar Streamlit.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.exceptions import (  # noqa: E402
    EcoEconomyError,
    GeminiServiceError,
    InvalidParameterError,
)
from app.models.schemas import (  # noqa: E402
    AnalysisResult,
    ComparableDataset,
)
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN  # noqa: E402
from frontend.charts import (  # noqa: E402
    build_carbon_intensity_chart,
    build_gdp_co2_series_chart,
    build_owid_per_capita_chart,
    build_start_end_comparison_chart,
)
from frontend.local_client import (  # noqa: E402
    BackendClient,
    create_backend_client,
    sync_streamlit_secrets_to_env,
    validate_session_api_key,
)
from frontend.ui_helpers import (  # noqa: E402
    MAX_COUNTRY_SEARCH_CHARS,
    SUGGESTED_QUESTIONS,
    build_interpretation_text,
    build_valid_chat_history,
    filter_country_options,
    format_carbon_intensity,
    format_co2_mt,
    format_decoupling_label,
    format_gdp_usd,
    format_variation_pct,
)

DEFAULT_COUNTRY_ISO = "PAN"
DEFAULT_START_YEAR = 2000
DEFAULT_END_YEAR = 2022
MAX_CHAT_INPUT_CHARS = 300
SESSION_API_KEY_STATE = "session_gemini_api_key"


def _get_session_api_key() -> str:
    """Devuelve la API key privada de la sesion actual (nunca global)."""
    raw = st.session_state.get(SESSION_API_KEY_STATE, "")
    return raw.strip() if isinstance(raw, str) else ""


@st.cache_resource
def get_api_client() -> BackendClient:
    """Crea una sola vez el cliente backend (FastAPI local o modo directo)."""
    sync_streamlit_secrets_to_env()
    return create_backend_client()


@st.cache_data(ttl=60)
def load_api_health() -> dict[str, Any]:
    """Consulta el estado del backend FastAPI mediante GET /health."""
    return get_api_client().get_health()


@st.cache_data(ttl=3600)
def load_country_options() -> list[tuple[str, str]]:
    """Obtiene el catalogo de paises desde GET /countries."""
    return get_api_client().get_countries()


@st.cache_data(ttl=3600)
def load_available_years(iso_code: str) -> list[int]:
    """Obtiene los anos reales del pais desde GET /countries/{iso}/years."""
    return get_api_client().get_country_years(iso_code)


@st.cache_data(ttl=1800)
def load_analysis_bundle(
    iso_code: str,
    start_year: int,
    end_year: int,
    tolerance_pct: float,
    only_comparable_years: bool,
) -> tuple[ComparableDataset, AnalysisResult]:
    """Consulta GET /analysis/{iso} en FastAPI y devuelve los modelos."""
    return get_api_client().get_analysis(
        iso_code=iso_code,
        start_year=start_year,
        end_year=end_year,
        tolerance_pct=tolerance_pct,
        only_comparable_years=only_comparable_years,
    )


def _sync_chat_context(context_key: tuple[str, int, int, float]) -> None:
    """Reinicia el chat cuando cambia el pais o el rango de anos."""
    if st.session_state.get("chat_context_key") != context_key:
        st.session_state["chat_context_key"] = context_key
        st.session_state["chat_messages"] = []
        st.session_state["pending_prompt"] = None


def _render_sidebar(
    country_options: list[tuple[str, str]],
    health: dict[str, Any],
    api_base_url: str,
    has_session_key: bool = False,
) -> dict[str, Any] | None:
    """Dibuja los controles de consulta no editables en la barra lateral."""
    st.sidebar.header("Parámetros de consulta")

    raw_country_search = st.sidebar.text_input(
        "Buscar país",
        max_chars=MAX_COUNTRY_SEARCH_CHARS,
        placeholder="Ej: Panama, Chile, PAN",
        help=(
            f"Solo letras y espacios (máximo {MAX_COUNTRY_SEARCH_CHARS} "
            "caracteres). Sin números ni símbolos especiales."
        ),
    )

    filtered_options = country_options
    if raw_country_search.strip():
        try:
            matches = filter_country_options(
                country_options,
                raw_country_search,
            )
        except InvalidParameterError as exc:
            st.sidebar.warning(str(exc))
        else:
            if matches:
                filtered_options = matches
                st.sidebar.caption(
                    f"Coincidencias encontradas: {len(matches)}"
                )
            else:
                st.sidebar.info(
                    "No se encontraron países para esa búsqueda. "
                    "Mostrando el catálogo completo."
                )

    labels = [label for _, label in filtered_options]
    iso_by_label = {label: iso for iso, label in filtered_options}

    # Preseleccionamos Panama si existe en las opciones visibles.
    default_idx = 0
    for idx, (iso, _) in enumerate(filtered_options):
        if iso == DEFAULT_COUNTRY_ISO:
            default_idx = idx
            break

    # Busqueda difusa sobre el catalogo sin permitir opciones fuera de lista.
    selected_label = st.sidebar.selectbox(
        "País (catálogo OWID)",
        options=labels,
        index=default_idx,
        accept_new_options=False,
        filter_mode="fuzzy",
    )
    selected_iso = iso_by_label[selected_label]

    # Solo mostramos los anos reales que devuelve la API para este pais.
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

    with st.sidebar.expander("Opciones avanzadas", expanded=False):
        tolerance_pct = float(
            st.slider(
                "Tolerancia para tendencia estable (%)",
                min_value=0.0,
                max_value=10.0,
                value=1.0,
                step=0.5,
            )
        )
        show_incomplete = st.checkbox(
            "Mostrar años incompletos en la tabla",
            value=False,
        )

    st.sidebar.divider()
    if health.get("gemini_configured"):
        st.sidebar.success("Backend y Gemini: listos")
    elif has_session_key:
        st.sidebar.success("Gemini activo (clave solo en tu sesión)")
    else:
        st.sidebar.warning(
            "Gemini API: agrega tu clave en el chat o en Secrets"
        )

    with st.sidebar.expander("Estado del sistema", expanded=False):
        st.caption(f"Backend: {api_base_url}")
        st.caption(f"Modelo Gemini: {health.get('gemini_model', 'N/A')}")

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

    st.plotly_chart(
        build_carbon_intensity_chart(dataset),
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
    column_config = {
        "Año": st.column_config.NumberColumn("Año", format="%d"),
        "CO2 (Mt)": st.column_config.NumberColumn("CO2 (Mt)", format="%.2f"),
        "CO2 per cápita (t/hab)": st.column_config.NumberColumn(
            "CO2 per cápita (t/hab)",
            format="%.2f",
        ),
        "Población": st.column_config.NumberColumn(
            "Población",
            format="%,.0f",
        ),
        "PIB constante 2015 (USD)": st.column_config.NumberColumn(
            "PIB constante 2015 (USD)",
            format="%,.0f",
        ),
    }
    st.dataframe(
        display_df,
        width="stretch",
        hide_index=True,
        column_config=column_config,
    )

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
    session_api_key: str | None = None,
) -> None:
    """Envia la pregunta al backend activo (FastAPI o modo directo)."""
    cleaned_question = question.strip()
    if not cleaned_question:
        return

    # Doble validacion del limite de caracteres antes de llamar la API.
    if len(cleaned_question) > MAX_CHAT_INPUT_CHARS:
        st.warning(
            f"La pregunta no puede superar {MAX_CHAT_INPUT_CHARS} caracteres."
        )
        return

    messages: list[dict[str, Any]] = st.session_state["chat_messages"]
    history = build_valid_chat_history(messages)

    try:
        with st.spinner("Consultando a Gemini con los datos del análisis..."):
            response = get_api_client().send_chat(
                country_code=analysis.country_code,
                start_year=analysis.start_year,
                end_year=analysis.end_year,
                question=cleaned_question,
                tolerance_pct=analysis.tolerance_pct,
                history=history,
                api_key=session_api_key,
            )
        messages.append({"role": "user", "content": cleaned_question})
        messages.append({"role": "assistant", "content": response.answer})
    except (GeminiServiceError, EcoEconomyError) as exc:
        messages.append(
            {
                "role": "user",
                "content": cleaned_question,
                "is_error": True,
            }
        )
        messages.append(
            {
                "role": "assistant",
                "content": f"No se pudo completar la consulta: {exc}",
                "is_error": True,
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


def _render_session_api_key_form() -> None:
    """Muestra un formulario seguro para usar una API key solo en la sesion."""
    st.info(
        "El servidor no tiene configurada una `GEMINI_API_KEY` compartida. "
        "Puedes ingresar tu propia clave abajo para usar el asistente en "
        "esta sesión."
    )
    with st.form("session_gemini_key_form", clear_on_submit=True):
        raw_key = st.text_input(
            "GEMINI_API_KEY (solo para tu sesión actual)",
            type="password",
            placeholder="AIza...",
            autocomplete="off",
            help=(
                "Tu clave se guarda únicamente en la memoria privada de tu "
                "sesión actual. Otros usuarios no pueden verla ni usarla, y "
                "se borra al cerrar la pestaña o pulsar 'Quitar clave'."
            ),
        )
        submitted = st.form_submit_button(
            "Activar chatbot en esta sesión",
            type="primary",
        )
        if submitted:
            try:
                validated = validate_session_api_key(raw_key)
            except InvalidParameterError as exc:
                st.error(str(exc))
            else:
                st.session_state[SESSION_API_KEY_STATE] = validated
                st.rerun()

    st.caption(
        "Seguridad: la clave nunca se guarda en GitHub, en disco ni en "
        "variables compartidas del servidor. Puedes crear una gratuita en "
        "Google AI Studio (aistudio.google.com/apikey)."
    )


def _render_chatbot_tab(
    analysis: AnalysisResult,
    gemini_configured: bool,
    supports_session_key: bool = False,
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

    session_key = _get_session_api_key() if supports_session_key else ""
    using_session_key = (not gemini_configured) and bool(session_key)

    if not gemini_configured and not using_session_key:
        if supports_session_key:
            _render_session_api_key_form()
        else:
            st.warning(
                "Para activar el chatbot, agrega tu GEMINI_API_KEY en el "
                "archivo .env, reinicia FastAPI y recarga esta página."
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

        # Procesamos la pregunta pendiente dentro del area del chat.
        pending = st.session_state.get("pending_prompt")
        if pending:
            st.session_state["pending_prompt"] = None
            with chat_box:
                _process_chat_question(
                    question=pending,
                    analysis=analysis,
                    session_api_key=session_key if using_session_key else None,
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

        # Caja de texto con limite de 300 caracteres debajo del chat.
        user_input = st.chat_input(
            f"Escribe tu pregunta sobre el país o OWID (máximo "
            f"{MAX_CHAT_INPUT_CHARS} caracteres)...",
            max_chars=MAX_CHAT_INPUT_CHARS,
        )
        if user_input:
            st.session_state["pending_prompt"] = user_input
            st.rerun()

    with col_panel:
        if using_session_key:
            with st.container(border=True):
                st.markdown("**Clave privada de sesión**")
                st.caption(
                    "Activa solo para ti en esta pestaña. No se comparte con "
                    "otros usuarios."
                )
                if st.button(
                    "Quitar clave de esta sesión",
                    width="stretch",
                ):
                    st.session_state.pop(SESSION_API_KEY_STATE, None)
                    st.session_state["pending_prompt"] = None
                    st.rerun()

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
        client = get_api_client()
        health = load_api_health()
        country_options = load_country_options()
    except EcoEconomyError as exc:
        st.error(f"No se pudo inicializar el backend: {exc}")
        st.info(
            "Si usas modo FastAPI local, inicia el servidor en otra "
            "terminal:\n\n`uvicorn app.api.app:app --reload`"
        )
        return

    if not country_options:
        st.error("No se encontraron países disponibles en el dataset OWID.")
        return

    has_session_key = client.supports_session_api_key and bool(
        _get_session_api_key()
    )
    params = _render_sidebar(
        country_options,
        health,
        client.backend_label,
        has_session_key=has_session_key,
    )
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
        with st.spinner("Consultando datos de OWID y Banco Mundial..."):
            dataset, analysis = load_analysis_bundle(
                iso_code=params["iso_code"],
                start_year=params["start_year"],
                end_year=params["end_year"],
                tolerance_pct=params["tolerance_pct"],
                only_comparable_years=params["only_comparable_years"],
            )
    except EcoEconomyError as exc:
        st.error(f"No se pudieron obtener los datos desde la API: {exc}")
        st.caption(
            "La API externa del Banco Mundial puede tardar unos segundos "
            "extra en responder. Intenta nuevamente."
        )
        if st.button("Reintentar consulta", type="primary"):
            st.rerun()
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
        _render_chatbot_tab(
            analysis=analysis,
            gemini_configured=bool(health.get("gemini_configured")),
            supports_session_key=client.supports_session_api_key,
        )


if __name__ == "__main__":
    main()
