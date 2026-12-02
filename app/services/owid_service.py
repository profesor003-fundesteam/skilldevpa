"""Servicio de lectura, validacion y filtrado del dataset de OWID."""

from __future__ import annotations

import csv
import logging
import os
from pathlib import Path

import pandas as pd
import requests

from app.exceptions import DataSourceError, ExternalAPIError
from app.models.schemas import CountryInfo
from app.utils.helpers import (
    ISO3_PATTERN,
    normalize_iso_code,
    validate_https_url,
    validate_year_range,
)

logger = logging.getLogger(__name__)

# Columnas seleccionadas del codebook oficial de Our World in Data (CO2).
OWID_REQUIRED_COLUMNS: tuple[str, ...] = (
    "country",
    "iso_code",
    "year",
    "co2",
    "co2_per_capita",
    "population",
)

OWID_UNITS: dict[str, str] = {
    "co2": "million_tonnes_co2",
    "co2_per_capita": "tonnes_co2_per_capita",
    "population": "people",
}

MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024
DOWNLOAD_CHUNK_SIZE = 65_536


class OwidService:
    """Gestiona la carga local, filtrado y actualizacion del CSV de OWID."""

    def __init__(
        self,
        data_path: Path,
        data_url: str | None = None,
        timeout_seconds: int = 15,
    ) -> None:
        """Inicializa el servicio con la ruta local y URL oficial opcional.

        Args:
            data_path: Ruta al archivo CSV de emisiones de OWID.
            data_url: URL HTTPS oficial de OWID para actualizar el archivo.
            timeout_seconds: Tiempo maximo de espera para descargas HTTP.
        """
        self._data_path = Path(data_path)
        self._data_url = (
            validate_https_url(data_url) if data_url is not None else None
        )
        self._timeout_seconds = timeout_seconds
        self._dataframe: pd.DataFrame | None = None

    @property
    def data_path(self) -> Path:
        """Ruta configurada para el archivo CSV local de OWID."""
        return self._data_path

    def load_dataset(self, force_reload: bool = False) -> pd.DataFrame:
        """Carga y limpia las columnas requeridas del dataset local de OWID.

        Descarta agregados regionales o supranacionales (registros sin codigo
        ISO3 valido o con prefijos ``OWID_``) y normaliza los tipos numericos.

        Args:
            force_reload: Si es ``True``, vuelve a leer el archivo desde disco.

        Returns:
            Copia del DataFrame limpio ordenado por ``iso_code`` y ``year``.

        Raises:
            DataSourceError: Si el archivo no existe, no puede leerse o carece
                de columnas requeridas.
        """
        if self._dataframe is not None and not force_reload:
            return self._dataframe.copy()

        if not self._data_path.is_file():
            raise DataSourceError(
                f"No se encontro el archivo OWID en '{self._data_path}'."
            )

        self._validate_csv_header(self._data_path)

        try:
            df = pd.read_csv(
                self._data_path,
                usecols=list(OWID_REQUIRED_COLUMNS),
                dtype={"country": "string", "iso_code": "string"},
                low_memory=False,
            )
        except (OSError, ValueError, pd.errors.ParserError) as exc:
            raise DataSourceError(
                f"Error al leer el archivo CSV de OWID: {exc}"
            ) from exc

        cleaned = self._clean_dataframe(df)
        self._dataframe = cleaned
        logger.info(
            "Dataset OWID cargado: %d registros validos, %d paises.",
            len(cleaned),
            cleaned["iso_code"].nunique(),
        )
        return cleaned.copy()

    def get_available_countries(self) -> list[CountryInfo]:
        """Devuelve el catalogo ordenado de paises con codigo ISO3 valido.

        Returns:
            Lista de ``CountryInfo`` ordenada alfabeticamente por nombre.
        """
        df = self.load_dataset()
        unique_countries = (
            df[["iso_code", "country"]]
            .drop_duplicates(subset=["iso_code"], keep="last")
            .sort_values(by="country", kind="mergesort")
        )
        return [
            CountryInfo(iso_code=str(row.iso_code), country=str(row.country))
            for row in unique_countries.itertuples(index=False)
        ]

    def get_available_years(
        self,
        iso_code: str,
        require_co2: bool = True,
    ) -> list[int]:
        """Devuelve los anos ordenados disponibles en OWID para un pais."""
        normalized_iso = normalize_iso_code(iso_code)
        df = self.load_dataset()
        country_df = df.loc[df["iso_code"] == normalized_iso]
        if require_co2:
            country_df = country_df.dropna(subset=["co2"])
        if country_df.empty:
            return []
        return sorted(country_df["year"].astype(int).unique().tolist())

    def get_emissions(
        self,
        iso_code: str,
        start_year: int,
        end_year: int,
        drop_missing_co2: bool = False,
    ) -> pd.DataFrame:
        """Filtra emisiones de CO2 para un pais y rango cerrado de anos.

        Args:
            iso_code: Codigo de pais en formato ISO3 (ejemplo: ``PAN``).
            start_year: Ano inicial del rango.
            end_year: Ano final del rango.
            drop_missing_co2: Si es ``True``, excluye filas con ``co2`` nulo.

        Returns:
            DataFrame con columnas del codebook de OWID ordenado por ``year``.

        Raises:
            InvalidParameterError: Si ``iso_code`` o los anos son invalidos.
            DataSourceError: Si falla la lectura del dataset local.
        """
        normalized_iso = normalize_iso_code(iso_code)
        valid_start, valid_end = validate_year_range(start_year, end_year)

        df = self.load_dataset()
        mask = (
            (df["iso_code"] == normalized_iso)
            & (df["year"] >= valid_start)
            & (df["year"] <= valid_end)
        )
        filtered = df.loc[mask].copy()

        if drop_missing_co2:
            filtered = filtered.dropna(subset=["co2"])

        return filtered.sort_values(by="year").reset_index(drop=True)

    def download_latest_dataset(
        self,
        target_path: Path | None = None,
        session: requests.Session | None = None,
    ) -> Path:
        """Descarga la version vigente del CSV de OWID de forma atomica.

        Escribe primero en un archivo temporal, valida el encabezado esperado
        del codebook y reemplaza el archivo destino solo si la validacion pasa.

        Args:
            target_path: Ruta de destino opcional (por defecto ``data_path``).
            session: Sesion HTTP opcional para inyeccion en pruebas.

        Returns:
            Ruta del archivo CSV actualizado.

        Raises:
            DataSourceError: Si no hay URL configurada o el CSV es invalido.
            ExternalAPIError: Si ocurre un error de red, HTTP o de tamano.
        """
        if self._data_url is None:
            raise DataSourceError(
                "No se ha configurado OWID_DATA_URL para descargar el CSV."
            )

        destination = Path(target_path) if target_path else self._data_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp_path = destination.with_suffix(f"{destination.suffix}.tmp")

        http_client = session or requests.Session()
        close_session = session is None

        try:
            with http_client.get(
                self._data_url,
                timeout=self._timeout_seconds,
                stream=True,
                headers={"User-Agent": "EcoEconomyAnalyzer/0.1"},
            ) as response:
                response.raise_for_status()
                self._write_stream_to_file(response, temp_path)

            self._validate_csv_header(temp_path)
            os.replace(temp_path, destination)
            if destination.resolve() == self._data_path.resolve():
                self._dataframe = None
            logger.info("Dataset OWID actualizado en '%s'.", destination)
            return destination
        except requests.RequestException as exc:
            self._cleanup_temp_file(temp_path)
            raise ExternalAPIError(
                f"No se pudo descargar el dataset de OWID: {exc}"
            ) from exc
        except (DataSourceError, ExternalAPIError, OSError):
            self._cleanup_temp_file(temp_path)
            raise
        finally:
            if close_session:
                http_client.close()

    @staticmethod
    def _validate_csv_header(csv_path: Path) -> None:
        """Verifica que el archivo CSV incluya todas las columnas esperadas."""
        try:
            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                reader = csv.reader(handle)
                header = next(reader, None)
        except OSError as exc:
            raise DataSourceError(
                f"No se pudo abrir el archivo CSV '{csv_path}': {exc}"
            ) from exc

        if not header:
            raise DataSourceError(
                f"El archivo CSV '{csv_path}' esta vacio o sin encabezados."
            )

        missing = [
            col for col in OWID_REQUIRED_COLUMNS if col not in set(header)
        ]
        if missing:
            raise DataSourceError(
                "El dataset OWID no contiene las columnas requeridas: "
                f"{', '.join(missing)}."
            )

    @staticmethod
    def _clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
        """Filtra paises ISO3 validos y normaliza los tipos del DataFrame."""
        cleaned = df.copy()
        cleaned["iso_code"] = (
            cleaned["iso_code"].astype("string").str.strip().str.upper()
        )
        cleaned["country"] = cleaned["country"].astype("string").str.strip()

        valid_iso_mask = cleaned["iso_code"].fillna("").str.match(ISO3_PATTERN)
        valid_country_mask = cleaned["country"].fillna("") != ""
        cleaned = cleaned.loc[valid_iso_mask & valid_country_mask].copy()

        cleaned["year"] = pd.to_numeric(cleaned["year"], errors="coerce")
        cleaned = cleaned.dropna(subset=["year"])
        cleaned["year"] = cleaned["year"].astype(int)

        for numeric_col in ("co2", "co2_per_capita", "population"):
            cleaned[numeric_col] = pd.to_numeric(
                cleaned[numeric_col], errors="coerce"
            )

        cleaned = (
            cleaned[list(OWID_REQUIRED_COLUMNS)]
            .drop_duplicates(subset=["iso_code", "year"], keep="last")
            .sort_values(by=["iso_code", "year"], kind="mergesort")
            .reset_index(drop=True)
        )
        return cleaned

    @staticmethod
    def _write_stream_to_file(
        response: requests.Response,
        temp_path: Path,
    ) -> None:
        """Escribe una descarga HTTP en disco respetando el limite maximo."""
        downloaded_bytes = 0
        with temp_path.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                if not chunk:
                    continue
                downloaded_bytes += len(chunk)
                if downloaded_bytes > MAX_DOWNLOAD_BYTES:
                    raise ExternalAPIError(
                        "La descarga del CSV de OWID supero el limite "
                        f"permitido ({MAX_DOWNLOAD_BYTES} bytes)."
                    )
                handle.write(chunk)

    @staticmethod
    def _cleanup_temp_file(path: Path) -> None:
        """Elimina un archivo temporal si quedo en disco tras un fallo."""
        if path.exists():
            try:
                path.unlink()
            except OSError:
                logger.warning(
                    "No se pudo eliminar el archivo temporal '%s'.", path
                )
