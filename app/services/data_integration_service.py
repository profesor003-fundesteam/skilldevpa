"""Integracion y validacion de cobertura entre OWID y el Banco Mundial."""

from __future__ import annotations

import logging

import pandas as pd

from app.config import Settings
from app.models.schemas import ComparableDataset, SourceCoverage
from app.services.owid_service import OWID_UNITS, OwidService
from app.services.worldbank_service import (
    WORLDBANK_GDP_COLUMN,
    WORLDBANK_GDP_UNIT,
    WorldBankService,
)
from app.utils.helpers import normalize_iso_code, validate_year_range

logger = logging.getLogger(__name__)

INTEGRATED_COLUMNS: tuple[str, ...] = (
    "iso_code",
    "country",
    "year",
    "co2",
    "co2_per_capita",
    "population",
    WORLDBANK_GDP_COLUMN,
)


def _empty_integrated_dataframe() -> pd.DataFrame:
    """Construye un DataFrame vacio con el esquema unificado de indicadores."""
    return pd.DataFrame(
        {
            "iso_code": pd.Series(dtype="string"),
            "country": pd.Series(dtype="string"),
            "year": pd.Series(dtype="int64"),
            "co2": pd.Series(dtype="float64"),
            "co2_per_capita": pd.Series(dtype="float64"),
            "population": pd.Series(dtype="float64"),
            WORLDBANK_GDP_COLUMN: pd.Series(dtype="float64"),
        }
    )


class DataIntegrationService:
    """Unifica emisiones de CO2 (OWID) y PIB (Banco Mundial) por pais y ano."""

    def __init__(
        self,
        owid_service: OwidService,
        worldbank_service: WorldBankService,
    ) -> None:
        """Inicializa el servicio con las dependencias de ambas fuentes.

        Args:
            owid_service: Servicio de lectura del dataset de OWID.
            worldbank_service: Cliente de la API del Banco Mundial.
        """
        self._owid_service = owid_service
        self._worldbank_service = worldbank_service

    @classmethod
    def from_settings(cls, settings: Settings) -> DataIntegrationService:
        """Construye el servicio completo a partir de ``Settings``.

        Args:
            settings: Configuracion validada de la aplicacion.

        Returns:
            Instancia lista de ``DataIntegrationService``.
        """
        owid_service = OwidService(
            data_path=settings.owid_data_path,
            data_url=settings.owid_data_url,
            timeout_seconds=settings.http_timeout_seconds,
        )
        worldbank_service = WorldBankService(
            base_url=settings.worldbank_api_base_url,
            indicator=settings.worldbank_gdp_indicator,
            timeout_seconds=settings.http_timeout_seconds,
            max_retries=settings.http_max_retries,
        )
        return cls(
            owid_service=owid_service,
            worldbank_service=worldbank_service,
        )

    def close(self) -> None:
        """Libera recursos internos de las fuentes de datos configuradas."""
        self._worldbank_service.close()

    def get_comparable_dataset(
        self,
        iso_code: str,
        start_year: int,
        end_year: int,
        only_comparable_years: bool = True,
    ) -> ComparableDataset:
        """Cruza emisiones de OWID y PIB del Banco Mundial por pais y ano.

        El PIB proviene exclusivamente del Banco Mundial (``NY.GDP.MKTP.KD``)
        para mantener consistencia metodologica y evitar mezclar series con
        distinto ano base.

        Args:
            iso_code: Codigo ISO3 del pais (ejemplo: ``PAN``).
            start_year: Ano inicial del analisis.
            end_year: Ano final del analisis.
            only_comparable_years: Si es ``True`` (por defecto), conserva solo
                los anos con valores validos (no nulos) en ambas fuentes. Si es
                ``False``, realiza una union externa para diagnostico.

        Returns:
            ``ComparableDataset`` con el DataFrame unificado, metadatos de
            cobertura temporal y unidades documentadas.
        """
        normalized_iso = normalize_iso_code(iso_code)
        valid_start, valid_end = validate_year_range(start_year, end_year)

        owid_df = self._owid_service.get_emissions(
            iso_code=normalized_iso,
            start_year=valid_start,
            end_year=valid_end,
            drop_missing_co2=False,
        )
        wb_df = self._worldbank_service.get_gdp(
            iso_code=normalized_iso,
            start_year=valid_start,
            end_year=valid_end,
            drop_missing_gdp=False,
        )

        coverage = self._build_coverage(
            iso_code=normalized_iso,
            start_year=valid_start,
            end_year=valid_end,
            owid_df=owid_df,
            wb_df=wb_df,
        )
        merged_df = self._merge_sources(
            owid_df=owid_df,
            wb_df=wb_df,
            only_comparable_years=only_comparable_years,
        )
        country_name = self._resolve_country_name(
            owid_df=owid_df,
            wb_df=wb_df,
            fallback_iso=normalized_iso,
        )

        units = {
            **OWID_UNITS,
            WORLDBANK_GDP_COLUMN: WORLDBANK_GDP_UNIT,
        }

        logger.info(
            "Integracion completada para %s (%d-%d): %d anos comparables "
            "de %d solicitados.",
            normalized_iso,
            valid_start,
            valid_end,
            len(coverage.comparable_years),
            valid_end - valid_start + 1,
        )

        return ComparableDataset(
            iso_code=normalized_iso,
            country=country_name,
            data=merged_df,
            coverage=coverage,
            units=units,
        )

    @staticmethod
    def _build_coverage(
        iso_code: str,
        start_year: int,
        end_year: int,
        owid_df: pd.DataFrame,
        wb_df: pd.DataFrame,
    ) -> SourceCoverage:
        """Calcula los anos validos, compartidos y faltantes entre fuentes."""
        owid_years = tuple(
            sorted(
                owid_df.dropna(subset=["co2"])["year"]
                .astype(int)
                .unique()
                .tolist()
            )
        )
        wb_years = tuple(
            sorted(
                wb_df.dropna(subset=[WORLDBANK_GDP_COLUMN])["year"]
                .astype(int)
                .unique()
                .tolist()
            )
        )
        comparable_set = set(owid_years) & set(wb_years)
        comparable_years = tuple(sorted(comparable_set))
        missing_years = tuple(
            year
            for year in range(start_year, end_year + 1)
            if year not in comparable_set
        )
        return SourceCoverage(
            iso_code=iso_code,
            requested_start_year=start_year,
            requested_end_year=end_year,
            owid_years=owid_years,
            worldbank_years=wb_years,
            comparable_years=comparable_years,
            missing_years=missing_years,
        )

    @staticmethod
    def _merge_sources(
        owid_df: pd.DataFrame,
        wb_df: pd.DataFrame,
        only_comparable_years: bool,
    ) -> pd.DataFrame:
        """Une ambos DataFrames por ``iso_code`` y ``year``."""
        if owid_df.empty and wb_df.empty:
            return _empty_integrated_dataframe()

        owid_prepared = owid_df.rename(columns={"country": "country_owid"})
        wb_prepared = wb_df.rename(columns={"country": "country_wb"})

        how = "inner" if only_comparable_years else "outer"
        merged = pd.merge(
            owid_prepared,
            wb_prepared,
            on=["iso_code", "year"],
            how=how,
        )

        if merged.empty:
            return _empty_integrated_dataframe()

        country_owid = merged["country_owid"].replace("", pd.NA)
        country_wb = merged["country_wb"].replace("", pd.NA)
        merged["country"] = (
            country_owid.combine_first(country_wb)
            .combine_first(merged["iso_code"])
            .astype("string")
        )

        if only_comparable_years:
            merged = merged.dropna(subset=["co2", WORLDBANK_GDP_COLUMN])

        if merged.empty:
            return _empty_integrated_dataframe()

        merged["iso_code"] = merged["iso_code"].astype("string")
        merged["year"] = merged["year"].astype("int64")

        return (
            merged[list(INTEGRATED_COLUMNS)]
            .sort_values(by="year", kind="mergesort")
            .reset_index(drop=True)
        )

    @staticmethod
    def _resolve_country_name(
        owid_df: pd.DataFrame,
        wb_df: pd.DataFrame,
        fallback_iso: str,
    ) -> str:
        """Resuelve el nombre legible del pais priorizando OWID."""
        for source_df in (owid_df, wb_df):
            if not source_df.empty and "country" in source_df.columns:
                non_empty = (
                    source_df["country"]
                    .dropna()
                    .astype(str)
                    .str.strip()
                )
                non_empty = non_empty[non_empty != ""]
                if not non_empty.empty:
                    return str(non_empty.iloc[-1])
        return fallback_iso
