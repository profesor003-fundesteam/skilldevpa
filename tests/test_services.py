"""Pruebas unitarias para los servicios de la Fase 2 (OWID y Banco Mundial)."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pandas as pd
import pytest
import requests

from app.exceptions import (
    DataSourceError,
    ExternalAPIError,
    InvalidParameterError,
)
from app.services.data_integration_service import DataIntegrationService
from app.services.owid_service import MAX_DOWNLOAD_BYTES, OwidService
from app.services.worldbank_service import (
    WORLDBANK_GDP_COLUMN,
    WorldBankService,
)

SAMPLE_OWID_CSV = (
    "country,year,iso_code,population,gdp,co2,co2_per_capita\n"
    "World,2020,OWID_WRL,7800000000,1000,35000.0,4.5\n"
    "Asia,2020,,4600000000,500,20000.0,4.3\n"
    "Panama,2019,PAN,4234698,999999,12.19,2.88\n"
    "Panama,2020,PAN,4293258,999999,8.46,1.97\n"
    "Panama,2021,PAN,4345410,999999,,\n"
    "Panama,2022,PAN,4400775,999999,10.83,2.46\n"
    "Costa Rica,2020,CRI,5123105,888888,7.31,1.43\n"
)


def _mock_json_response(
    payload: Any,
    status_code: int = 200,
) -> MagicMock:
    """Construye una respuesta mock de ``requests.Response`` con JSON."""
    response = MagicMock(spec=requests.Response)
    response.status_code = status_code
    response.json.return_value = payload
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(
            f"HTTP {status_code}"
        )
    else:
        response.raise_for_status.return_value = None
    return response


class TestOwidService:
    """Pruebas del servicio local y de descarga del dataset de OWID."""

    def test_loads_valid_countries_and_excludes_aggregates(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "owid.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")

        service = OwidService(data_path=csv_path)
        df = service.load_dataset()

        assert list(df["iso_code"].unique()) == ["CRI", "PAN"]
        assert "gdp" not in df.columns
        assert list(df.columns) == [
            "country",
            "iso_code",
            "year",
            "co2",
            "co2_per_capita",
            "population",
        ]

    def test_lists_available_countries_sorted(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "owid.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")

        countries = OwidService(data_path=csv_path).get_available_countries()
        assert [(c.iso_code, c.country) for c in countries] == [
            ("CRI", "Costa Rica"),
            ("PAN", "Panama"),
        ]

    def test_filters_emissions_by_iso_and_years(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "owid.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")

        service = OwidService(data_path=csv_path)
        all_rows = service.get_emissions("pan", 2020, 2022)
        non_null = service.get_emissions(
            "pan", 2020, 2022, drop_missing_co2=True
        )

        assert all_rows["year"].tolist() == [2020, 2021, 2022]
        assert pd.isna(all_rows.loc[1, "co2"])
        assert non_null["year"].tolist() == [2020, 2022]

    def test_lists_available_years_for_country(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "owid.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")

        service = OwidService(data_path=csv_path)
        assert service.get_available_years("pan") == [2019, 2020, 2022]
        assert service.get_available_years("pan", require_co2=False) == [
            2019,
            2020,
            2021,
            2022,
        ]
        assert service.get_available_years("ZZZ") == []

    def test_raises_when_file_is_missing(self, tmp_path: Path) -> None:
        service = OwidService(data_path=tmp_path / "missing.csv")
        with pytest.raises(DataSourceError):
            service.load_dataset()

    def test_raises_when_required_columns_are_missing(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "invalid.csv"
        csv_path.write_text("country,year,iso_code\nPanama,2020,PAN\n")

        service = OwidService(data_path=csv_path)
        with pytest.raises(DataSourceError):
            service.load_dataset()

    def test_downloads_dataset_atomically_and_replaces_target(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "owid_latest.csv"
        mock_response = MagicMock(spec=requests.Response)
        mock_response.__enter__.return_value = mock_response
        mock_response.__exit__.return_value = None
        mock_response.raise_for_status.return_value = None
        mock_response.iter_content.return_value = [
            SAMPLE_OWID_CSV.encode("utf-8")
        ]

        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = mock_response

        service = OwidService(
            data_path=target,
            data_url="https://owid-public.owid.io/data/co2/owid-co2-data.csv",
        )
        saved_path = service.download_latest_dataset(session=mock_session)

        assert saved_path == target
        assert target.is_file()
        assert not target.with_suffix(".csv.tmp").exists()

    def test_download_cleans_up_temp_file_on_invalid_header(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "owid_bad.csv"
        mock_response = MagicMock(spec=requests.Response)
        mock_response.__enter__.return_value = mock_response
        mock_response.__exit__.return_value = None
        mock_response.raise_for_status.return_value = None
        mock_response.iter_content.return_value = [b"col_a,col_b\n1,2\n"]

        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = mock_response

        service = OwidService(
            data_path=target,
            data_url="https://owid-public.owid.io/data/co2/owid-co2-data.csv",
        )
        with pytest.raises(DataSourceError):
            service.download_latest_dataset(session=mock_session)

        assert not target.exists()
        assert not target.with_suffix(".csv.tmp").exists()

    def test_download_rejects_oversized_stream(self, tmp_path: Path) -> None:
        target = tmp_path / "owid_big.csv"
        mock_response = MagicMock(spec=requests.Response)
        mock_response.__enter__.return_value = mock_response
        mock_response.__exit__.return_value = None
        mock_response.raise_for_status.return_value = None
        mock_response.iter_content.return_value = [
            b"x" * (MAX_DOWNLOAD_BYTES + 1)
        ]

        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = mock_response

        service = OwidService(
            data_path=target,
            data_url="https://owid-public.owid.io/data/co2/owid-co2-data.csv",
        )
        with pytest.raises(ExternalAPIError):
            service.download_latest_dataset(session=mock_session)

        assert not target.with_suffix(".csv.tmp").exists()


class TestWorldBankService:
    """Pruebas del cliente HTTP de la API del Banco Mundial."""

    def test_fetches_and_parses_paginated_gdp_series(self) -> None:
        page_1 = [
            {"page": 1, "pages": 2, "per_page": 2, "total": 3},
            [
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2022",
                    "value": 67400000000.0,
                },
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2021",
                    "value": None,
                },
            ],
        ]
        page_2 = [
            {"page": 2, "pages": 2, "per_page": 2, "total": 3},
            [
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2020",
                    "value": 54000000000.0,
                }
            ],
        ]

        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.side_effect = [
            _mock_json_response(page_1),
            _mock_json_response(page_2),
        ]

        service = WorldBankService(session=mock_session)
        df = service.get_gdp("pan", 2020, 2022)

        assert mock_session.get.call_count == 2
        assert df["year"].tolist() == [2020, 2021, 2022]
        assert df["iso_code"].tolist() == ["PAN", "PAN", "PAN"]
        assert pd.isna(df.loc[1, WORLDBANK_GDP_COLUMN])
        assert df.loc[2, WORLDBANK_GDP_COLUMN] == pytest.approx(67400000000.0)

    def test_handles_empty_records_gracefully(self) -> None:
        empty_payload = [
            {"page": 1, "pages": 0, "per_page": 100, "total": 0},
            None,
        ]
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = _mock_json_response(empty_payload)

        service = WorldBankService(session=mock_session)
        df = service.get_gdp("PAN", 2020, 2022)

        assert df.empty
        assert list(df.columns) == [
            "iso_code",
            "country",
            "year",
            WORLDBANK_GDP_COLUMN,
        ]

    def test_raises_on_worldbank_api_error_message(self) -> None:
        error_payload = [
            {
                "message": [
                    {
                        "id": "120",
                        "key": "Invalid value",
                        "value": "The provided parameter value is not valid",
                    }
                ]
            }
        ]
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = _mock_json_response(error_payload)

        service = WorldBankService(session=mock_session)
        with pytest.raises(ExternalAPIError, match="Invalid value"):
            service.get_gdp("ZZZ", 2020, 2022)

    def test_raises_on_timeout_and_http_error(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.side_effect = requests.Timeout("timed out")

        service = WorldBankService(session=mock_session)
        with pytest.raises(ExternalAPIError, match="Tiempo de espera"):
            service.get_gdp("PAN", 2020, 2022)

        mock_session.get.side_effect = None
        mock_session.get.return_value = _mock_json_response({}, 503)
        with pytest.raises(ExternalAPIError):
            service.get_gdp("PAN", 2020, 2022)

    def test_rejects_invalid_indicator_or_insecure_url(self) -> None:
        with pytest.raises(InvalidParameterError):
            WorldBankService(base_url="http://api.worldbank.org/v2")
        with pytest.raises(InvalidParameterError):
            WorldBankService(indicator="NY.GDP/../../evil")

    def test_caches_gdp_responses_and_protects_cached_copy(self) -> None:
        wb_payload = [
            {"page": 1, "pages": 1, "per_page": 100, "total": 1},
            [
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2022",
                    "value": 67_400_000_000.0,
                }
            ],
        ]
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = _mock_json_response(wb_payload)

        service = WorldBankService(
            session=mock_session,
            cache_ttl_seconds=60,
        )
        first = service.get_gdp("PAN", 2020, 2022)
        first.loc[0, WORLDBANK_GDP_COLUMN] = 0.0

        second = service.get_gdp("PAN", 2020, 2022)
        assert mock_session.get.call_count == 1
        assert second.loc[0, WORLDBANK_GDP_COLUMN] == pytest.approx(
            67_400_000_000.0
        )

        service.clear_cache()
        service.get_gdp("PAN", 2020, 2022)
        assert mock_session.get.call_count == 2


class TestDataIntegrationService:
    """Pruebas de unificacion y reporte de cobertura entre OWID y WB."""

    def test_integrates_sources_and_reports_exact_coverage(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "owid.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")
        owid_service = OwidService(data_path=csv_path)

        # Banco Mundial tiene 2019 (nulo), 2020 (valido), 2021 (valido),
        # 2022 (valido). OWID tiene 2021 con CO2 nulo.
        wb_payload = [
            {"page": 1, "pages": 1, "per_page": 100, "total": 4},
            [
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2019",
                    "value": None,
                },
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2020",
                    "value": 54000000000.0,
                },
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2021",
                    "value": 62000000000.0,
                },
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2022",
                    "value": 67400000000.0,
                },
            ],
        ]
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = _mock_json_response(wb_payload)
        wb_service = WorldBankService(session=mock_session)

        integrator = DataIntegrationService(
            owid_service=owid_service,
            worldbank_service=wb_service,
        )
        result = integrator.get_comparable_dataset("PAN", 2019, 2022)

        assert result.iso_code == "PAN"
        assert result.country == "Panama"
        assert result.coverage.owid_years == (2019, 2020, 2022)
        assert result.coverage.worldbank_years == (2020, 2021, 2022)
        assert result.coverage.comparable_years == (2020, 2022)
        assert result.coverage.missing_years == (2019, 2021)
        assert result.coverage.has_comparable_data is True
        assert result.coverage.has_boundary_years is False

        assert result.data["year"].tolist() == [2020, 2022]
        assert result.data[WORLDBANK_GDP_COLUMN].tolist() == pytest.approx(
            [54000000000.0, 67400000000.0]
        )
        assert result.units["co2"] == "million_tonnes_co2"
        assert result.units[WORLDBANK_GDP_COLUMN] == "constant_2015_usd"

    def test_outer_mode_preserves_partial_years_for_diagnostics(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "owid.csv"
        csv_path.write_text(SAMPLE_OWID_CSV, encoding="utf-8")
        owid_service = OwidService(data_path=csv_path)

        wb_payload = [
            {"page": 1, "pages": 1, "per_page": 100, "total": 2},
            [
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2020",
                    "value": 54000000000.0,
                },
                {
                    "country": {"id": "PA", "value": "Panama"},
                    "countryiso3code": "PAN",
                    "date": "2022",
                    "value": 67400000000.0,
                },
            ],
        ]
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.return_value = _mock_json_response(wb_payload)
        wb_service = WorldBankService(session=mock_session)

        integrator = DataIntegrationService(owid_service, wb_service)
        result = integrator.get_comparable_dataset(
            "PAN", 2019, 2022, only_comparable_years=False
        )

        assert result.data["year"].tolist() == [2019, 2020, 2021, 2022]
        assert pd.isna(result.data.loc[0, WORLDBANK_GDP_COLUMN])
        assert pd.isna(result.data.loc[2, "co2"])
