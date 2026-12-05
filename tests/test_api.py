"""Pruebas de integracion para los endpoints FastAPI de la Fase 6."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests
from fastapi.testclient import TestClient

from app.api.app import GENERIC_DATA_SOURCE_ERROR, create_app
from app.api.dependencies import (
    get_gemini_service,
    get_integration_service,
    get_owid_service,
    get_settings,
)
from app.config import Settings
from app.exceptions import (
    ConfigurationError,
    DataSourceError,
    GeminiServiceError,
)
from app.services.data_integration_service import DataIntegrationService
from app.services.gemini_service import GeminiService
from app.services.owid_service import OwidService
from app.services.worldbank_service import WorldBankService

SAMPLE_OWID_CSV = (
    "country,year,iso_code,population,co2,co2_per_capita\n"
    "Panama,2020,PAN,4293258,8.46,1.97\n"
    "Panama,2022,PAN,4400775,10.83,2.46\n"
    "Costa Rica,2020,CRI,5123105,7.31,1.43\n"
)


def _mock_wb_session(payload: object) -> MagicMock:
    """Crea una sesion HTTP mock que devuelve un JSON del Banco Mundial."""
    response = MagicMock(spec=requests.Response)
    response.status_code = 200
    response.json.return_value = payload
    response.raise_for_status.return_value = None

    session = MagicMock(spec=requests.Session)
    session.get.return_value = response
    return session


def _build_test_client(
    tmp_path: Path,
    gemini_answer: str = "Respuesta simulada de Gemini.",
    gemini_error: Exception | None = None,
    wb_error: Exception | None = None,
) -> TestClient:
    """Arma un TestClient de FastAPI con dependencias aisladas en memoria."""
    csv_path = tmp_path / "owid_test.csv"
    csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")

    settings = Settings(
        base_dir=tmp_path,
        owid_data_path=csv_path,
        owid_data_url="https://owid-public.owid.io/data/co2/owid-co2-data.csv",
        worldbank_api_base_url="https://api.worldbank.org/v2",
        worldbank_gdp_indicator="NY.GDP.MKTP.KD",
        gemini_model="gemini-3.5-flash-lite",
        http_timeout_seconds=15,
        http_max_retries=1,
        log_level="INFO",
        gemini_api_key="fake-key-for-tests",
    )
    owid_service = OwidService(data_path=csv_path)

    wb_payload = [
        {"page": 1, "pages": 1, "per_page": 100, "total": 2},
        [
            {
                "country": {"id": "PA", "value": "Panama"},
                "countryiso3code": "PAN",
                "date": "2020",
                "value": 54_000_000_000.0,
            },
            {
                "country": {"id": "PA", "value": "Panama"},
                "countryiso3code": "PAN",
                "date": "2022",
                "value": 67_400_000_000.0,
            },
        ],
    ]
    wb_session = _mock_wb_session(wb_payload)
    if wb_error is not None:
        wb_session.get.side_effect = wb_error
    wb_service = WorldBankService(session=wb_session)
    integration_service = DataIntegrationService(owid_service, wb_service)

    mock_genai_client = MagicMock()
    if gemini_error is not None:
        mock_genai_client.models.generate_content.side_effect = gemini_error
    else:
        mock_genai_client.models.generate_content.return_value = (
            SimpleNamespace(text=gemini_answer)
        )
    gemini_service = GeminiService(
        model="gemini-3.5-flash-lite",
        client=mock_genai_client,
    )

    api = create_app()
    api.dependency_overrides[get_settings] = lambda: settings
    api.dependency_overrides[get_owid_service] = lambda: owid_service
    api.dependency_overrides[get_integration_service] = (
        lambda: integration_service
    )
    api.dependency_overrides[get_gemini_service] = lambda: gemini_service
    return TestClient(api)


class TestHealthAndCountriesEndpoints:
    """Pruebas de /health, /countries y /countries/{code}/years."""

    def test_health_returns_ok_and_status_flags(self, tmp_path: Path) -> None:
        client = _build_test_client(tmp_path)
        response = client.get("/health")

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["owid_dataset_available"] is True
        assert body["gemini_configured"] is True
        assert body["gemini_model"] == "gemini-3.5-flash-lite"
        assert body["worldbank_indicator"] == "NY.GDP.MKTP.KD"

    def test_countries_lists_and_filters_by_search(
        self, tmp_path: Path
    ) -> None:
        client = _build_test_client(tmp_path)

        all_resp = client.get("/countries")
        assert all_resp.status_code == 200
        assert all_resp.json()["total"] == 2

        filtered = client.get("/countries", params={"search": "pan"})
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert filtered.json()["countries"][0]["iso_code"] == "PAN"

    def test_country_years_returns_dataset_years_and_validates_iso(
        self, tmp_path: Path
    ) -> None:
        client = _build_test_client(tmp_path)

        ok_resp = client.get("/countries/pan/years")
        assert ok_resp.status_code == 200
        assert ok_resp.json() == {
            "iso_code": "PAN",
            "years": [2020, 2022],
            "min_year": 2020,
            "max_year": 2022,
        }

        bad_resp = client.get("/countries/INVALID/years")
        assert bad_resp.status_code == 400


class TestAnalysisEndpoint:
    """Pruebas del endpoint GET /analysis/{country_code}."""

    def test_returns_analysis_and_optional_series(
        self, tmp_path: Path
    ) -> None:
        client = _build_test_client(tmp_path)
        response = client.get(
            "/analysis/pan",
            params={
                "start_year": 2020,
                "end_year": 2022,
                "include_series": True,
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["country_code"] == "PAN"
        assert body["country"] == "Panama"
        assert body["classification"] == "Crecimiento con mayores emisiones"
        assert body["decoupling_status"] == "sin_desacoplamiento"
        assert body["coverage"]["owid_years"] == [2020, 2022]
        assert body["coverage"]["worldbank_years"] == [2020, 2022]
        assert len(body["series"]) == 2
        assert body["series"][0]["year"] == 2020

    def test_rejects_inverted_years_and_invalid_iso(
        self, tmp_path: Path
    ) -> None:
        client = _build_test_client(tmp_path)

        inverted = client.get(
            "/analysis/PAN",
            params={"start_year": 2022, "end_year": 2020},
        )
        assert inverted.status_code == 400

        bad_iso = client.get(
            "/analysis/12",
            params={"start_year": 2020, "end_year": 2022},
        )
        assert bad_iso.status_code == 400

    def test_returns_502_when_worldbank_fails(self, tmp_path: Path) -> None:
        client = _build_test_client(
            tmp_path,
            wb_error=requests.Timeout("timed out"),
        )
        response = client.get(
            "/analysis/PAN",
            params={"start_year": 2020, "end_year": 2022},
        )
        assert response.status_code == 502

    def test_sanitizes_internal_paths_on_data_source_error(
        self, tmp_path: Path
    ) -> None:
        failing_owid = MagicMock(spec=OwidService)
        failing_owid.get_available_countries.side_effect = DataSourceError(
            "No se encontro /var/private/secret/owid.csv"
        )
        api = create_app()
        api.dependency_overrides[get_owid_service] = lambda: failing_owid
        client = TestClient(api)

        response = client.get("/countries")
        assert response.status_code == 500
        assert response.json()["detail"] == GENERIC_DATA_SOURCE_ERROR
        assert "/var/private/secret" not in response.text


class TestChatEndpoint:
    """Pruebas del endpoint POST /chat."""

    def test_chat_returns_gemini_answer(self, tmp_path: Path) -> None:
        client = _build_test_client(
            tmp_path,
            gemini_answer="El PIB y el CO2 de Panama aumentaron.",
        )
        response = client.post(
            "/chat",
            json={
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
                "question": "¿Que ocurrio con el PIB y CO2?",
                "history": [
                    {"role": "user", "content": "Hola"},
                    {"role": "assistant", "content": "Hola, dime tu duda."},
                ],
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["answer"] == "El PIB y el CO2 de Panama aumentaron."
        assert body["country_code"] == "PAN"
        assert body["model"] == "gemini-3.5-flash-lite"

    def test_chat_validates_question_and_history_limits(
        self, tmp_path: Path
    ) -> None:
        client = _build_test_client(tmp_path)

        too_long = client.post(
            "/chat",
            json={
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
                "question": "a" * 301,
            },
        )
        assert too_long.status_code == 422

        blank = client.post(
            "/chat",
            json={
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
                "question": "   ",
            },
        )
        assert blank.status_code == 422

        too_much_history = client.post(
            "/chat",
            json={
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
                "question": "¿Hubo desacoplamiento?",
                "history": [
                    {"role": "user", "content": f"msg {idx}"}
                    for idx in range(21)
                ],
            },
        )
        assert too_much_history.status_code == 422

    def test_chat_includes_owid_summary_in_gemini_prompt(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "owid_summary.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")
        owid_service = OwidService(data_path=csv_path)
        wb_payload = [
            {"page": 1, "pages": 1, "per_page": 100, "total": 2},
            [
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2020",
                    "value": 54_000_000_000.0,
                },
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2022",
                    "value": 67_400_000_000.0,
                },
            ],
        ]
        wb_service = WorldBankService(session=_mock_wb_session(wb_payload))
        integration = DataIntegrationService(owid_service, wb_service)

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="Pico en 2022."
        )
        gemini_service = GeminiService(
            model="gemini-3.5-flash-lite", client=mock_client
        )

        api = create_app()
        api.dependency_overrides[get_integration_service] = lambda: integration
        api.dependency_overrides[get_gemini_service] = lambda: gemini_service
        client = TestClient(api)

        response = client.post(
            "/chat",
            json={
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
                "question": "¿En que ano hubo mas emisiones?",
            },
        )
        assert response.status_code == 200
        sent_prompt = (
            mock_client.models.generate_content.call_args.kwargs["contents"]
        )
        assert '"owid_summary"' in sent_prompt
        assert '"peak_co2"' in sent_prompt

    @pytest.mark.parametrize(
        ("exc", "expected_status"),
        [
            (ConfigurationError("Falta GEMINI_API_KEY"), 503),
            (GeminiServiceError("Cuota alcanzada"), 502),
        ],
    )
    def test_chat_translates_domain_errors(
        self,
        tmp_path: Path,
        exc: Exception,
        expected_status: int,
    ) -> None:
        client = _build_test_client(tmp_path, gemini_error=exc)
        response = client.post(
            "/chat",
            json={
                "country_code": "PAN",
                "start_year": 2020,
                "end_year": 2022,
                "question": "¿Hubo desacoplamiento?",
            },
        )
        assert response.status_code == expected_status


class TestSecurityMiddlewares:
    """Pruebas de cabeceras HTTP defensivas, CORS restrictivo y rate limit."""

    def test_adds_security_headers_and_no_store_on_sensitive_paths(
        self, tmp_path: Path
    ) -> None:
        client = _build_test_client(tmp_path)
        response = client.get("/health")

        assert response.status_code == 200
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cache-control"] == "no-store"

    def test_cors_allows_configured_origin_and_blocks_unknown_origin(
        self, tmp_path: Path
    ) -> None:
        client = _build_test_client(tmp_path)

        allowed = client.get(
            "/health",
            headers={"Origin": "http://localhost:8501"},
        )
        assert allowed.status_code == 200
        assert (
            allowed.headers.get("access-control-allow-origin")
            == "http://localhost:8501"
        )

        blocked = client.get(
            "/health",
            headers={"Origin": "https://evil.example.com"},
        )
        assert blocked.status_code == 200
        assert "access-control-allow-origin" not in blocked.headers

    def test_rate_limits_post_chat_with_429_and_retry_after(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "owid_rl.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")
        owid_service = OwidService(data_path=csv_path)
        wb_payload = [
            {"page": 1, "pages": 1, "per_page": 100, "total": 2},
            [
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2020",
                    "value": 54_000_000_000.0,
                },
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2022",
                    "value": 67_400_000_000.0,
                },
            ],
        ]
        wb_service = WorldBankService(session=_mock_wb_session(wb_payload))
        integration = DataIntegrationService(owid_service, wb_service)

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="Respuesta OK."
        )
        gemini_service = GeminiService(
            model="gemini-3.5-flash-lite",
            client=mock_client,
        )

        api = create_app(rate_limit_requests=2, rate_limit_window_seconds=60)
        api.dependency_overrides[get_integration_service] = lambda: integration
        api.dependency_overrides[get_gemini_service] = lambda: gemini_service
        client = TestClient(api)

        body = {
            "country_code": "PAN",
            "start_year": 2020,
            "end_year": 2022,
            "question": "¿Hubo desacoplamiento?",
        }
        assert client.post("/chat", json=body).status_code == 200
        assert client.post("/chat", json=body).status_code == 200

        blocked = client.post("/chat", json=body)
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) >= 1
        assert blocked.headers["x-content-type-options"] == "nosniff"
        assert "Demasiadas consultas" in blocked.json()["detail"]
