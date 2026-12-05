"""Pruebas unitarias para configuracion y validadores base."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import (
    DEFAULT_GEMINI_MODEL,
    Settings,
    is_deprecated_gemini_model,
)
from app.exceptions import ConfigurationError, InvalidParameterError
from app.utils.helpers import (
    normalize_iso_code,
    resolve_safe_path,
    validate_https_url,
    validate_year_range,
)


class TestNormalizeIsoCode:
    """Casos de prueba para validacion y normalizacion de codigos ISO3."""

    def test_normalizes_lowercase_and_whitespace(self) -> None:
        assert normalize_iso_code(" pan ") == "PAN"

    @pytest.mark.parametrize(
        "bad_value", ["", "PA", "PANA", "123", "OWID_WRL"]
    )
    def test_rejects_invalid_iso_codes(self, bad_value: str) -> None:
        with pytest.raises(InvalidParameterError):
            normalize_iso_code(bad_value)

    def test_rejects_non_string(self) -> None:
        with pytest.raises(InvalidParameterError):
            normalize_iso_code(123)  # type: ignore[arg-type]


class TestValidateYearRange:
    """Casos de prueba para validacion de rangos de anos."""

    def test_accepts_valid_range(self) -> None:
        assert validate_year_range(2000, 2022, max_year=2025) == (2000, 2022)

    def test_accepts_same_start_and_end_year(self) -> None:
        assert validate_year_range(2020, 2020, max_year=2025) == (2020, 2020)

    def test_rejects_inverted_range(self) -> None:
        with pytest.raises(InvalidParameterError):
            validate_year_range(2022, 2000, max_year=2025)

    def test_rejects_boolean_values(self) -> None:
        with pytest.raises(InvalidParameterError):
            validate_year_range(True, 2020, max_year=2025)  # type: ignore[arg-type]

    def test_rejects_out_of_bounds_years(self) -> None:
        with pytest.raises(InvalidParameterError):
            validate_year_range(1700, 2020, max_year=2025)
        with pytest.raises(InvalidParameterError):
            validate_year_range(2000, 2030, max_year=2025)


class TestSecurityHelpers:
    """Casos de prueba para URLs HTTPS y resolucion segura de rutas."""

    def test_accepts_https_url_and_strips_trailing_slash(self) -> None:
        url = validate_https_url("https://api.worldbank.org/v2/")
        assert url == "https://api.worldbank.org/v2"

    @pytest.mark.parametrize(
        "bad_url",
        [
            "",
            "http://api.worldbank.org/v2",
            "file:///etc/passwd",
            "https://",
        ],
    )
    def test_rejects_non_https_or_malformed_url(self, bad_url: str) -> None:
        with pytest.raises(InvalidParameterError):
            validate_https_url(bad_url)

    def test_blocks_relative_path_traversal(self, tmp_path: Path) -> None:
        with pytest.raises(InvalidParameterError):
            resolve_safe_path("../secret.csv", tmp_path)

    def test_allows_relative_path_inside_base_dir(
        self, tmp_path: Path
    ) -> None:
        resolved = resolve_safe_path("data/owid_co2.csv", tmp_path)
        assert resolved == (tmp_path / "data" / "owid_co2.csv").resolve()


class TestSettings:
    """Casos de prueba para carga y sanitizacion de configuracion."""

    def test_loads_valid_defaults_and_hides_api_key_in_repr(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("GEMINI_API_KEY", "test-secret-token-value")
        monkeypatch.setenv("OWID_DATA_PATH", "data/owid_co2.csv")
        monkeypatch.setenv("HTTP_TIMEOUT_SECONDS", "20")

        settings = Settings.from_env(
            env_file=tmp_path / ".env",
            base_dir=tmp_path,
        )

        assert settings.http_timeout_seconds == 20
        assert settings.gemini_api_key == "test-secret-token-value"
        assert "test-secret-token-value" not in repr(settings)

    def test_rejects_invalid_http_url_in_env(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(
            "WORLDBANK_API_BASE_URL",
            "http://api.worldbank.org/v2",
        )
        with pytest.raises(ConfigurationError):
            Settings.from_env(env_file=tmp_path / ".env", base_dir=tmp_path)

    def test_default_gemini_model_is_3_5_flash_lite(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.delenv("GEMINI_MODEL", raising=False)
        with caplog.at_level("WARNING"):
            settings = Settings.from_env(
                env_file=tmp_path / ".env",
                base_dir=tmp_path,
            )

        assert DEFAULT_GEMINI_MODEL == "gemini-3.5-flash-lite"
        assert settings.gemini_model == "gemini-3.5-flash-lite"
        assert is_deprecated_gemini_model(settings.gemini_model) is False
        assert not caplog.records

    @pytest.mark.parametrize(
        "deprecated_model",
        ["gemini-1.5-flash", "gemini-1.5-pro", "gemini-2.5-flash"],
    )
    def test_logs_warning_when_deprecated_gemini_model_configured(
        self,
        deprecated_model: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setenv("GEMINI_MODEL", deprecated_model)
        with caplog.at_level("WARNING"):
            settings = Settings.from_env(
                env_file=tmp_path / ".env",
                base_dir=tmp_path,
            )

        assert settings.gemini_model == deprecated_model
        assert is_deprecated_gemini_model(deprecated_model) is True
        assert any(
            deprecated_model in record.message
            and "gemini-3.5-flash-lite" in record.message
            for record in caplog.records
        )

    def test_parses_cors_origins_and_rejects_wildcard(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(
            "CORS_ALLOWED_ORIGINS",
            "http://localhost:8501/, https://app.example.com",
        )
        settings = Settings.from_env(
            env_file=tmp_path / ".env",
            base_dir=tmp_path,
        )
        assert settings.cors_allowed_origins == (
            "http://localhost:8501",
            "https://app.example.com",
        )

        monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*")
        with pytest.raises(ConfigurationError):
            Settings.from_env(env_file=tmp_path / ".env", base_dir=tmp_path)
