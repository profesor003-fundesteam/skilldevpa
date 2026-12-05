"""Pruebas unitarias para helpers y graficas de la Fase 5 (Streamlit)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pandas as pd
import plotly.graph_objects as go
import pytest
import requests

from app.config import Settings
from app.exceptions import (
    ExternalAPIError,
    GeminiServiceError,
    InvalidParameterError,
)
from app.models.schemas import (
    ChatMessage,
    ComparableDataset,
    CountryInfo,
    GeminiResponse,
    SourceCoverage,
)
from app.services.analysis_service import (
    analyze_comparable_dataset,
    analyze_period,
)
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN
from frontend.api_client import EcoEconomyApiClient
from frontend.charts import (
    build_carbon_intensity_chart,
    build_gdp_co2_series_chart,
    build_owid_per_capita_chart,
    build_start_end_comparison_chart,
)
from frontend.local_client import (
    LocalEcoEconomyClient,
    create_backend_client,
    sync_streamlit_secrets_to_env,
    validate_session_api_key,
)
from frontend.ui_helpers import (
    SUGGESTED_QUESTIONS,
    build_interpretation_text,
    build_owid_context,
    build_valid_chat_history,
    filter_country_options,
    format_carbon_intensity,
    format_co2_mt,
    format_decoupling_label,
    format_gdp_usd,
    format_trend_label,
    format_variation_pct,
    validate_country_search,
)


def _sample_dataset(num_years: int = 4) -> ComparableDataset:
    """Construye un ComparableDataset de prueba con varios anos."""
    years = [2015 + i for i in range(num_years)]
    df = pd.DataFrame(
        {
            "iso_code": ["PAN"] * num_years,
            "country": ["Panama"] * num_years,
            "year": years,
            "co2": [10.0 + i * 0.5 for i in range(num_years)],
            "co2_per_capita": [2.5 + i * 0.1 for i in range(num_years)],
            "population": [4_000_000 + i * 50_000 for i in range(num_years)],
            WORLDBANK_GDP_COLUMN: [
                50_000_000_000.0 + i * 2_000_000_000.0
                for i in range(num_years)
            ],
        }
    )
    coverage = SourceCoverage(
        iso_code="PAN",
        requested_start_year=years[0],
        requested_end_year=years[-1],
        owid_years=tuple(years),
        worldbank_years=tuple(years),
        comparable_years=tuple(years),
        missing_years=(),
    )
    return ComparableDataset(
        iso_code="PAN",
        country="Panama",
        data=df,
        coverage=coverage,
        units={
            "co2": "million_tonnes_co2",
            WORLDBANK_GDP_COLUMN: "constant_2015_usd",
        },
    )


def _empty_dataset() -> ComparableDataset:
    """Construye un ComparableDataset vacio para probar casos limite."""
    df = pd.DataFrame(
        columns=[
            "iso_code",
            "country",
            "year",
            "co2",
            "co2_per_capita",
            "population",
            WORLDBANK_GDP_COLUMN,
        ]
    )
    coverage = SourceCoverage(
        iso_code="PAN",
        requested_start_year=2015,
        requested_end_year=2020,
        owid_years=(),
        worldbank_years=(),
        comparable_years=(),
        missing_years=(2015, 2016, 2017, 2018, 2019, 2020),
    )
    return ComparableDataset(
        iso_code="PAN",
        country="Panama",
        data=df,
        coverage=coverage,
        units={},
    )


class TestUiHelpers:
    """Pruebas de formateo y armado del contexto OWID para el chatbot."""

    def test_build_owid_context_extracts_summary_and_json(self) -> None:
        dataset = _sample_dataset(num_years=4)
        context = build_owid_context(dataset)

        # Debe serializarse a JSON sin errores.
        serialized = json.dumps(context)
        assert "Panama" in serialized

        summary = context["owid_summary"]
        assert summary["co2_per_capita_start"] == 2.5
        assert summary["co2_per_capita_end"] == 2.8
        assert summary["population_start"] == 4_000_000
        assert summary["population_end"] == 4_150_000
        assert summary["peak_co2"] == {"year": 2018, "co2": 11.5}
        assert summary["min_co2"] == {"year": 2015, "co2": 10.0}
        assert context["series_truncated"] is False
        assert len(context["annual_series"]) == 4

    def test_build_owid_context_samples_long_series_keeping_ends(self) -> None:
        dataset = _sample_dataset(num_years=15)
        context = build_owid_context(dataset, max_rows=5)

        series = context["annual_series"]
        assert context["series_truncated"] is True
        assert len(series) == 5
        assert series[0]["year"] == 2015
        assert series[-1]["year"] == 2029

    def test_build_owid_context_handles_empty_dataset(self) -> None:
        context = build_owid_context(_empty_dataset())

        assert context["annual_series"] == []
        assert context["owid_summary"]["peak_co2"] is None
        assert context["owid_summary"]["population_start"] is None

    def test_formatters_handle_values_and_missing(self) -> None:
        assert format_gdp_usd(1.5e12) == "USD 1.50 billones"
        assert format_gdp_usd(67.4e9) == "USD 67.40 mil millones"
        assert format_gdp_usd(540e6) == "USD 540.00 millones"
        assert format_gdp_usd(500.0) == "USD 500.00"
        assert format_gdp_usd(None) == "Sin datos"
        assert format_gdp_usd(math.nan) == "Sin datos"

        assert format_co2_mt(10.83) == "10.83 Mt CO2"
        assert format_co2_mt(None) == "Sin datos"

        assert format_variation_pct(24.812) == "+24.81%"
        assert format_variation_pct(-5.5) == "-5.50%"
        assert format_variation_pct(None) == "Sin datos"

        # 10 Mt / 50 mil millones USD = 200 t CO2 / millon USD.
        assert (
            format_carbon_intensity(10.0 / 50_000_000_000.0)
            == "200.00 t CO2 / millón USD"
        )
        assert format_carbon_intensity(None) == "Sin datos"

        assert (
            format_decoupling_label("desacoplamiento_relativo")
            == "Desacoplamiento relativo"
        )
        assert format_trend_label("aumenta") == "Aumenta"
        assert len(SUGGESTED_QUESTIONS) >= 3
        assert all(len(question) <= 100 for question in SUGGESTED_QUESTIONS)

    def test_build_interpretation_text_normal_and_missing(self) -> None:
        dataset = _sample_dataset(num_years=4)
        analysis = analyze_comparable_dataset(dataset)
        text = build_interpretation_text(analysis)
        assert "Panama" in text
        assert "2015" in text and "2018" in text

        missing = analyze_period(
            "PAN", 2015, 2020, None, 100.0, 10.0, 12.0, country="Panama"
        )
        missing_text = build_interpretation_text(missing)
        assert "No hay datos comparables" in missing_text

    def test_build_valid_chat_history_excludes_error_turns(self) -> None:
        raw_messages = [
            {"role": "user", "content": "¿Cómo cambió el PIB?"},
            {"role": "assistant", "content": "Subió un 24%."},
            {
                "role": "user",
                "content": "Pregunta fallida",
                "is_error": True,
            },
            {
                "role": "assistant",
                "content": "No se pudo completar la consulta: timeout",
                "is_error": True,
            },
        ]
        history = build_valid_chat_history(raw_messages)
        assert history == [
            ChatMessage(role="user", content="¿Cómo cambió el PIB?"),
            ChatMessage(role="assistant", content="Subió un 24%."),
        ]

    def test_country_search_validates_and_filters_correctly(self) -> None:
        options = [
            ("PAN", "Panama (PAN)"),
            ("CRI", "Costa Rica (CRI)"),
            ("ESP", "España (ESP)"),
            ("CHL", "Chile (CHL)"),
        ]

        assert validate_country_search("   ") == ""
        assert validate_country_search("  Costa Rica ") == "Costa Rica"
        assert filter_country_options(options, "") == options
        assert filter_country_options(options, "Panamá") == [
            ("PAN", "Panama (PAN)")
        ]
        assert filter_country_options(options, "espana") == [
            ("ESP", "España (ESP)")
        ]
        assert filter_country_options(options, "CRI") == [
            ("CRI", "Costa Rica (CRI)")
        ]

        invalid_inputs = [
            "Panama123",
            "Pan*ma",
            "Pan[a]",
            "Pan{a}",
            "Pan+ma",
            "Pan¨ma",
            "A" * 21,
        ]
        for bad_query in invalid_inputs:
            with pytest.raises(InvalidParameterError):
                validate_country_search(bad_query)


class TestPlotlyCharts:
    """Pruebas de construccion de graficas Plotly con datos y vacias."""

    def test_gdp_co2_series_chart_valid_and_empty(self) -> None:
        fig = build_gdp_co2_series_chart(_sample_dataset())
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 2

        empty_fig = build_gdp_co2_series_chart(_empty_dataset())
        assert isinstance(empty_fig, go.Figure)
        assert len(empty_fig.data) == 0
        assert len(empty_fig.layout.annotations) == 1

    def test_start_end_comparison_chart_valid_and_missing(self) -> None:
        analysis = analyze_comparable_dataset(_sample_dataset())
        fig = build_start_end_comparison_chart(analysis)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 1
        assert len(fig.data[0].x) == 3

        missing = analyze_period("PAN", 2015, 2020, None, None, None, None)
        empty_fig = build_start_end_comparison_chart(missing)
        assert len(empty_fig.data) == 0
        assert len(empty_fig.layout.annotations) == 1

    def test_owid_per_capita_chart_valid_empty_and_missing_col(self) -> None:
        fig = build_owid_per_capita_chart(_sample_dataset())
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 1

        empty_fig = build_owid_per_capita_chart(_empty_dataset())
        assert len(empty_fig.data) == 0

        # Dataset sin la columna co2_per_capita no debe lanzar error.
        ds = _sample_dataset()
        no_col_ds = ComparableDataset(
            iso_code=ds.iso_code,
            country=ds.country,
            data=ds.data.drop(columns=["co2_per_capita"]),
            coverage=ds.coverage,
            units=ds.units,
        )
        no_col_fig = build_owid_per_capita_chart(no_col_ds)
        assert len(no_col_fig.data) == 0

    def test_carbon_intensity_chart_valid_empty_and_zero_gdp(self) -> None:
        dataset = _sample_dataset()
        fig = build_carbon_intensity_chart(dataset)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 1
        # Primer punto: 10 Mt / 50e9 USD * 1e12 = 200 t CO2 / millon USD.
        assert list(fig.data[0].y)[0] == pytest.approx(200.0)

        empty_fig = build_carbon_intensity_chart(_empty_dataset())
        assert len(empty_fig.data) == 0
        assert len(empty_fig.layout.annotations) == 1

        # Filas con PIB <= 0 deben omitirse sin fallar por division por cero.
        zero_df = dataset.data.copy()
        zero_df[WORLDBANK_GDP_COLUMN] = 0.0
        zero_ds = ComparableDataset(
            iso_code=dataset.iso_code,
            country=dataset.country,
            data=zero_df,
            coverage=dataset.coverage,
            units=dataset.units,
        )
        zero_fig = build_carbon_intensity_chart(zero_ds)
        assert len(zero_fig.data) == 0


def _mock_api_response(
    payload: Any,
    status_code: int = 200,
) -> MagicMock:
    """Construye una respuesta HTTP simulada del servidor FastAPI."""
    response = MagicMock(spec=requests.Response)
    response.status_code = status_code
    response.json.return_value = payload
    return response


class TestEcoEconomyApiClient:
    """Pruebas del cliente HTTP que conecta Streamlit con FastAPI."""

    def test_reads_health_countries_years_and_analysis(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.request.side_effect = [
            _mock_api_response(
                {
                    "status": "ok",
                    "gemini_configured": True,
                    "gemini_model": "gemini-3.5-flash-lite",
                }
            ),
            _mock_api_response(
                {
                    "total": 1,
                    "countries": [{"iso_code": "PAN", "country": "Panama"}],
                }
            ),
            _mock_api_response({"iso_code": "PAN", "years": [2020, 2022]}),
            _mock_api_response(
                {
                    "country_code": "PAN",
                    "country": "Panama",
                    "period": {"start_year": 2020, "end_year": 2022},
                    "indicators": {
                        "gdp_start": 54_000_000_000.0,
                        "gdp_end": 67_400_000_000.0,
                        "gdp_variation_pct": 24.81,
                        "co2_start": 8.46,
                        "co2_end": 10.83,
                        "co2_variation_pct": 28.01,
                        "carbon_intensity_start": 1.56e-10,
                        "carbon_intensity_end": 1.60e-10,
                        "carbon_intensity_variation_pct": 2.56,
                    },
                    "trends": {
                        "gdp_trend": "aumenta",
                        "co2_trend": "aumenta",
                        "tolerance_pct": 1.0,
                    },
                    "classification": "Crecimiento con mayores emisiones",
                    "decoupling_status": "sin_desacoplamiento",
                    "coverage": {
                        "owid_years": [2020, 2022],
                        "worldbank_years": [2020, 2021, 2022],
                        "comparable_years": [2020, 2022],
                        "missing_years": [2021],
                    },
                    "units": {"co2": "million_tonnes_co2"},
                    "series": [
                        {
                            "year": 2020,
                            "co2": 8.46,
                            "co2_per_capita": 1.97,
                            "population": 4293258,
                            WORLDBANK_GDP_COLUMN: 54_000_000_000.0,
                        },
                        {
                            "year": 2022,
                            "co2": 10.83,
                            "co2_per_capita": 2.46,
                            "population": 4400775,
                            WORLDBANK_GDP_COLUMN: 67_400_000_000.0,
                        },
                    ],
                }
            ),
        ]

        client = EcoEconomyApiClient(
            base_url="http://127.0.0.1:8000",
            session=mock_session,
        )
        assert client.get_health()["status"] == "ok"
        assert client.get_countries() == [("PAN", "Panama (PAN)")]
        assert client.get_country_years("PAN") == [2020, 2022]

        dataset, analysis = client.get_analysis("PAN", 2020, 2022)
        assert dataset.country == "Panama"
        assert len(dataset.data) == 2
        assert dataset.coverage.owid_years == (2020, 2022)
        assert dataset.coverage.worldbank_years == (2020, 2021, 2022)
        assert analysis.classification == "Crecimiento con mayores emisiones"
        assert analysis.decoupling_status == "sin_desacoplamiento"

    def test_send_chat_and_error_handling(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.request.return_value = _mock_api_response(
            {
                "answer": "Respuesta desde FastAPI.",
                "model": "gemini-3.5-flash-lite",
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
            }
        )
        client = EcoEconomyApiClient(session=mock_session)

        resp = client.send_chat(
            country_code="PAN",
            start_year=2020,
            end_year=2022,
            question="¿Hubo desacoplamiento?",
            history=[ChatMessage(role="user", content="Hola")],
        )
        assert resp.answer == "Respuesta desde FastAPI."

        # Error HTTP del endpoint /chat debe traducirse a GeminiServiceError.
        mock_session.request.return_value = _mock_api_response(
            {"detail": "Cuota alcanzada"},
            status_code=502,
        )
        with pytest.raises(GeminiServiceError, match="Cuota alcanzada"):
            client.send_chat("PAN", 2020, 2022, "¿Hubo desacoplamiento?")

        # Error de conexion cuando FastAPI no esta encendido.
        mock_session.request.side_effect = requests.ConnectionError("refused")
        with pytest.raises(ExternalAPIError, match="uvicorn"):
            client.get_health()

        # URL invalida en el constructor.
        with pytest.raises(InvalidParameterError):
            EcoEconomyApiClient(base_url="ftp://invalido")

    def test_disables_proxy_env_for_loopback_hosts_only(self) -> None:
        local_client = EcoEconomyApiClient(base_url="http://127.0.0.1:8000")
        remote_client = EcoEconomyApiClient(
            base_url="https://api.example.com"
        )
        try:
            assert local_client._session.trust_env is False
            assert remote_client._session.trust_env is True
        finally:
            local_client.close()
            remote_client.close()


class TestLocalBackendClient:
    """Pruebas del cliente en memoria y selector automatico de backend."""

    def test_sync_streamlit_secrets_only_sets_missing_allowed_keys(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.setenv("GEMINI_MODEL", "existing-model")

        sync_streamlit_secrets_to_env(
            secrets={
                "GEMINI_API_KEY": "secret-from-streamlit",
                "GEMINI_MODEL": "ignored-override",
                "UNRELATED_KEY": "should-not-be-copied",
            }
        )

        assert (
            Settings.from_env().gemini_api_key == "secret-from-streamlit"
        )
        assert Settings.from_env().gemini_model == "existing-model"

    def test_local_client_executes_health_data_and_chat(
        self,
        tmp_path: Path,
    ) -> None:
        csv_path = tmp_path / "owid_co2.csv"
        csv_path.write_text("country,iso_code,year,co2\n", encoding="utf-8")
        settings = Settings(
            base_dir=tmp_path,
            owid_data_path=csv_path,
            owid_data_url="https://owid-public.owid.io/data/co2/owid-co2-data.csv",
            worldbank_api_base_url="https://api.worldbank.org/v2",
            worldbank_gdp_indicator="NY.GDP.MKTP.KD",
            gemini_model="gemini-3.5-flash-lite",
            http_timeout_seconds=30,
            http_max_retries=2,
            log_level="INFO",
            gemini_api_key="test-key",
        )
        mock_owid = MagicMock()
        mock_owid.get_available_countries.return_value = [
            CountryInfo(iso_code="PAN", country="Panama")
        ]
        mock_owid.get_available_years.return_value = [2015, 2018]

        mock_integration = MagicMock()
        mock_integration.get_comparable_dataset.return_value = (
            _sample_dataset(num_years=4)
        )

        client = LocalEcoEconomyClient(
            settings=settings,
            owid_service=mock_owid,
            integration_service=mock_integration,
        )

        health = client.get_health()
        assert health["status"] == "ok"
        assert health["owid_dataset_available"] is True
        assert health["gemini_configured"] is True
        assert client.get_countries() == [("PAN", "Panama (PAN)")]
        assert client.get_country_years("pan") == [2015, 2018]

        dataset, analysis = client.get_analysis("PAN", 2015, 2018)
        assert dataset.country == "Panama"
        assert analysis.country_code == "PAN"

        fake_gemini = MagicMock()
        fake_gemini.ask.return_value = GeminiResponse(
            answer="Respuesta en modo directo.",
            model="gemini-3.5-flash-lite",
            country_code="PAN",
            start_year=2015,
            end_year=2018,
        )
        with patch(
            "frontend.local_client.GeminiService.from_settings",
            return_value=fake_gemini,
        ):
            chat_resp = client.send_chat("PAN", 2015, 2018, "¿Resumen?")
        assert chat_resp.answer == "Respuesta en modo directo."
        fake_gemini.close.assert_called_once()
        client.close()

    def test_create_backend_client_respects_mode_and_auto_fallback(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        empty_env = tmp_path / ".env"

        monkeypatch.setenv("BACKEND_MODE", "local")
        local_client = create_backend_client(env_file=empty_env)
        try:
            assert isinstance(local_client, LocalEcoEconomyClient)
        finally:
            local_client.close()

        monkeypatch.setenv("BACKEND_MODE", "api")
        monkeypatch.setenv("API_BASE_URL", "http://127.0.0.1:8000")
        api_client = create_backend_client(env_file=empty_env)
        try:
            assert isinstance(api_client, EcoEconomyApiClient)
        finally:
            api_client.close()

        monkeypatch.setenv("BACKEND_MODE", "auto")
        with patch.object(
            EcoEconomyApiClient,
            "is_available",
            return_value=True,
        ):
            auto_api = create_backend_client(env_file=empty_env)
            try:
                assert isinstance(auto_api, EcoEconomyApiClient)
            finally:
                auto_api.close()

        with patch.object(
            EcoEconomyApiClient,
            "is_available",
            return_value=False,
        ):
            auto_local = create_backend_client(env_file=empty_env)
            try:
                assert isinstance(auto_local, LocalEcoEconomyClient)
            finally:
                auto_local.close()

        monkeypatch.setenv("BACKEND_MODE", "invalido")
        with pytest.raises(InvalidParameterError):
            create_backend_client(env_file=empty_env)

    def test_session_api_key_is_validated_and_never_shared_globally(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import os

        monkeypatch.delenv("GEMINI_API_KEY", raising=False)

        assert (
            validate_session_api_key("  AIzaSyDemoKey123456789  ")
            == "AIzaSyDemoKey123456789"
        )
        for bad_key in ("", "short", "AIza con espacios 123", "AIzañ12345678"):
            with pytest.raises(InvalidParameterError) as exc_info:
                validate_session_api_key(bad_key)
            assert bad_key not in str(exc_info.value) or bad_key == ""

        csv_path = tmp_path / "owid_co2.csv"
        csv_path.write_text("country,iso_code,year,co2\n", encoding="utf-8")
        settings = Settings(
            base_dir=tmp_path,
            owid_data_path=csv_path,
            owid_data_url="https://owid-public.owid.io/data/co2/owid-co2-data.csv",
            worldbank_api_base_url="https://api.worldbank.org/v2",
            worldbank_gdp_indicator="NY.GDP.MKTP.KD",
            gemini_model="gemini-3.5-flash-lite",
            http_timeout_seconds=30,
            http_max_retries=2,
            log_level="INFO",
            gemini_api_key="",
        )
        mock_integration = MagicMock()
        mock_integration.get_comparable_dataset.return_value = (
            _sample_dataset(num_years=4)
        )
        client = LocalEcoEconomyClient(
            settings=settings,
            owid_service=MagicMock(),
            integration_service=mock_integration,
        )
        assert client.supports_session_api_key is True

        fake_gemini = MagicMock()
        fake_gemini.ask.return_value = GeminiResponse(
            answer="Respuesta privada.",
            model="gemini-3.5-flash-lite",
            country_code="PAN",
            start_year=2015,
            end_year=2018,
        )
        with patch(
            "frontend.local_client.GeminiService",
            return_value=fake_gemini,
        ) as mock_cls:
            resp = client.send_chat(
                "PAN",
                2015,
                2018,
                "¿Resumen?",
                api_key="AIzaSyPrivateSessionKey12345",
            )

        assert resp.answer == "Respuesta privada."
        mock_cls.assert_called_once_with(
            api_key="AIzaSyPrivateSessionKey12345",
            model="gemini-3.5-flash-lite",
            timeout_seconds=30,
        )
        fake_gemini.close.assert_called_once()
        # Nunca debe contaminar os.environ ni el cliente cacheado.
        assert os.getenv("GEMINI_API_KEY") is None
        assert client.get_health()["gemini_configured"] is False
        client.close()

    def test_http_api_client_never_transmits_session_api_key(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.request.return_value = _mock_api_response(
            {
                "answer": "OK",
                "model": "gemini-3.5-flash-lite",
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
            }
        )
        http_client = EcoEconomyApiClient(session=mock_session)
        assert http_client.supports_session_api_key is False

        http_client.send_chat(
            "PAN",
            2020,
            2022,
            "¿Resumen?",
            api_key="AIzaSyShouldNotBeSentOverHttp",
        )
        sent_json = mock_session.request.call_args.kwargs["json"]
        assert "api_key" not in sent_json
        assert "AIzaSyShouldNotBeSentOverHttp" not in json.dumps(sent_json)
