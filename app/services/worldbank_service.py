"""Cliente HTTP para consultar el PIB desde la API del Banco Mundial."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import OrderedDict
from typing import Any

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.exceptions import ExternalAPIError, InvalidParameterError
from app.utils.helpers import (
    normalize_iso_code,
    validate_https_url,
    validate_year_range,
)

logger = logging.getLogger(__name__)

DEFAULT_WORLDBANK_BASE_URL = "https://api.worldbank.org/v2"
DEFAULT_GDP_INDICATOR = "NY.GDP.MKTP.KD"
WORLDBANK_GDP_COLUMN = "gdp_constant_2015_usd"
WORLDBANK_GDP_UNIT = "constant_2015_usd"
WORLDBANK_COLUMNS: tuple[str, ...] = (
    "iso_code",
    "country",
    "year",
    WORLDBANK_GDP_COLUMN,
)

DEFAULT_PER_PAGE = 500
MAX_PAGES = 50
DEFAULT_CACHE_TTL_SECONDS = 1800
DEFAULT_CACHE_MAX_ENTRIES = 128
INDICATOR_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
RETRYABLE_STATUS_CODES = (429, 500, 502, 503, 504)


def _build_http_session(max_retries: int) -> requests.Session:
    """Construye una sesion HTTP con reintentos para fallos transitorios."""
    session = requests.Session()
    retry_strategy = Retry(
        total=max_retries,
        connect=max_retries,
        read=max_retries,
        status=max_retries,
        backoff_factor=0.5,
        status_forcelist=RETRYABLE_STATUS_CODES,
        allowed_methods=frozenset({"GET"}),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)
    session.headers.update(
        {
            "Accept": "application/json",
            "User-Agent": "EcoEconomyAnalyzer/0.1",
        }
    )
    return session


def _empty_gdp_dataframe() -> pd.DataFrame:
    """Genera un DataFrame vacio con el esquema tipado esperado para PIB."""
    return pd.DataFrame(
        {
            "iso_code": pd.Series(dtype="string"),
            "country": pd.Series(dtype="string"),
            "year": pd.Series(dtype="int64"),
            WORLDBANK_GDP_COLUMN: pd.Series(dtype="float64"),
        }
    )


class WorldBankService:
    """Consulta el indicador de PIB a precios constantes del Banco Mundial."""

    def __init__(
        self,
        base_url: str = DEFAULT_WORLDBANK_BASE_URL,
        indicator: str = DEFAULT_GDP_INDICATOR,
        timeout_seconds: int = 15,
        max_retries: int = 3,
        session: requests.Session | None = None,
        cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        cache_max_entries: int = DEFAULT_CACHE_MAX_ENTRIES,
    ) -> None:
        """Inicializa el cliente de la API del Banco Mundial.

        Args:
            base_url: Endpoint base HTTPS de la API v2 del Banco Mundial.
            indicator: Codigo del indicador macroeconomico a consultar.
            timeout_seconds: Tiempo maximo de espera por peticion HTTP.
            max_retries: Cantidad maxima de reintentos ante fallos 429/5xx.
            session: Sesion HTTP opcional para inyeccion en pruebas.
            cache_ttl_seconds: Vigencia del cache en memoria (0 lo desactiva).
            cache_max_entries: Cantidad maxima de consultas almacenadas.

        Raises:
            InvalidParameterError: Si la URL, indicador o limites son
                invalidos.
        """
        self._base_url = validate_https_url(base_url)
        cleaned_indicator = (
            indicator.strip() if isinstance(indicator, str) else ""
        )
        if not INDICATOR_PATTERN.match(cleaned_indicator):
            raise InvalidParameterError(
                f"Codigo de indicador invalido: '{indicator}'."
            )
        if timeout_seconds < 1 or timeout_seconds > 120:
            raise InvalidParameterError(
                "timeout_seconds debe estar entre 1 y 120."
            )
        if max_retries < 0 or max_retries > 10:
            raise InvalidParameterError(
                "max_retries debe estar entre 0 y 10."
            )
        if cache_ttl_seconds < 0:
            raise InvalidParameterError(
                "cache_ttl_seconds debe ser mayor o igual a 0."
            )
        if cache_max_entries < 1:
            raise InvalidParameterError(
                "cache_max_entries debe ser mayor o igual a 1."
            )

        self._indicator = cleaned_indicator
        self._timeout_seconds = timeout_seconds
        self._owns_session = session is None
        self._session = session or _build_http_session(max_retries)
        self._cache_ttl_seconds = cache_ttl_seconds
        self._cache_max_entries = cache_max_entries
        self._cache_lock = threading.Lock()
        self._cache: OrderedDict[
            tuple[str, int, int], tuple[float, pd.DataFrame]
        ] = OrderedDict()

    @property
    def indicator(self) -> str:
        """Codigo de indicador configurado para las consultas de PIB."""
        return self._indicator

    def clear_cache(self) -> None:
        """Limpia todas las entradas almacenadas en el cache en memoria."""
        with self._cache_lock:
            self._cache.clear()

    def close(self) -> None:
        """Cierra la sesion HTTP interna y libera el cache en memoria."""
        self.clear_cache()
        if self._owns_session:
            self._session.close()

    def _get_cached_dataframe(
        self,
        key: tuple[str, int, int],
    ) -> pd.DataFrame | None:
        """Devuelve una copia del DataFrame cacheado si sigue vigente."""
        if self._cache_ttl_seconds <= 0:
            return None

        now = time.monotonic()
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires_at, cached_df = entry
            if now >= expires_at:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return cached_df.copy()

    def _store_cached_dataframe(
        self,
        key: tuple[str, int, int],
        df: pd.DataFrame,
    ) -> None:
        """Almacena una copia del DataFrame respetando el limite LRU y TTL."""
        if self._cache_ttl_seconds <= 0:
            return

        expires_at = time.monotonic() + self._cache_ttl_seconds
        with self._cache_lock:
            self._cache[key] = (expires_at, df.copy())
            self._cache.move_to_end(key)
            while len(self._cache) > self._cache_max_entries:
                self._cache.popitem(last=False)

    def get_gdp(
        self,
        iso_code: str,
        start_year: int,
        end_year: int,
        drop_missing_gdp: bool = False,
    ) -> pd.DataFrame:
        """Obtiene la serie anual de PIB para un pais y rango cerrado de anos.

        Args:
            iso_code: Codigo ISO3 del pais (ejemplo: ``PAN``).
            start_year: Ano inicial del periodo.
            end_year: Ano final del periodo.
            drop_missing_gdp: Si es ``True``, excluye anos con PIB nulo.

        Returns:
            DataFrame ordenado por ``year`` con columnas ``iso_code``,
            ``country``, ``year`` y ``gdp_constant_2015_usd``.

        Raises:
            InvalidParameterError: Si los parametros de entrada son invalidos.
            ExternalAPIError: Si la API falla o devuelve un formato invalido.
        """
        normalized_iso = normalize_iso_code(iso_code)
        valid_start, valid_end = validate_year_range(start_year, end_year)
        cache_key = (normalized_iso, valid_start, valid_end)

        df = self._get_cached_dataframe(cache_key)
        if df is not None:
            logger.debug(
                "PIB obtenido desde cache local: %s (%d-%d).",
                normalized_iso,
                valid_start,
                valid_end,
            )
        else:
            records = self._fetch_all_pages(
                normalized_iso, valid_start, valid_end
            )
            if not records:
                logger.info(
                    "Banco Mundial sin registros para %s (%d-%d).",
                    normalized_iso,
                    valid_start,
                    valid_end,
                )
                df = _empty_gdp_dataframe()
            else:
                df = self._records_to_dataframe(
                    records=records,
                    fallback_iso=normalized_iso,
                    start_year=valid_start,
                    end_year=valid_end,
                )
                logger.info(
                    "PIB recuperado desde Banco Mundial: %s (%d-%d) -> %d "
                    "filas.",
                    normalized_iso,
                    valid_start,
                    valid_end,
                    len(df),
                )
            self._store_cached_dataframe(cache_key, df)

        if drop_missing_gdp:
            return df.dropna(subset=[WORLDBANK_GDP_COLUMN]).reset_index(
                drop=True
            )
        return df

    def _fetch_all_pages(
        self,
        iso_code: str,
        start_year: int,
        end_year: int,
    ) -> list[dict[str, Any]]:
        """Consulta todas las paginas disponibles para el pais y periodo."""
        endpoint = (
            f"{self._base_url}/country/{iso_code}"
            f"/indicator/{self._indicator}"
        )
        all_records: list[dict[str, Any]] = []
        page = 1
        total_pages = 1

        while page <= total_pages:
            if page > MAX_PAGES:
                raise ExternalAPIError(
                    "La respuesta del Banco Mundial excedio el limite de "
                    f"{MAX_PAGES} paginas."
                )

            payload = self._request_page(
                endpoint=endpoint,
                start_year=start_year,
                end_year=end_year,
                page=page,
            )
            metadata, page_records = self._parse_payload(payload)
            total_pages = self._extract_total_pages(metadata)

            if page_records:
                all_records.extend(page_records)
            if total_pages == 0:
                break
            page += 1

        return all_records

    def _request_page(
        self,
        endpoint: str,
        start_year: int,
        end_year: int,
        page: int,
    ) -> Any:
        """Ejecuta una peticion GET individual contra el Banco Mundial."""
        params = {
            "date": f"{start_year}:{end_year}",
            "format": "json",
            "per_page": DEFAULT_PER_PAGE,
            "page": page,
        }
        try:
            response = self._session.get(
                endpoint,
                params=params,
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
        except requests.Timeout as exc:
            raise ExternalAPIError(
                "Tiempo de espera agotado al consultar la API del Banco "
                "Mundial."
            ) from exc
        except requests.RequestException as exc:
            raise ExternalAPIError(
                f"Error de comunicacion con la API del Banco Mundial: {exc}"
            ) from exc

        try:
            return response.json()
        except ValueError as exc:
            raise ExternalAPIError(
                "La API del Banco Mundial devolvio una respuesta JSON "
                "invalida."
            ) from exc

    @staticmethod
    def _parse_payload(
        payload: Any,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Valida la estructura ``[metadata, records]`` del Banco Mundial."""
        if not isinstance(payload, list) or not payload:
            raise ExternalAPIError(
                "Formato inesperado en la respuesta del Banco Mundial."
            )

        first_item = payload[0]
        if isinstance(first_item, dict) and "message" in first_item:
            messages = first_item.get("message")
            detail = _extract_api_error_detail(messages)
            raise ExternalAPIError(
                f"La API del Banco Mundial rechazo la consulta: {detail}"
            )

        if len(payload) < 2 or not isinstance(first_item, dict):
            raise ExternalAPIError(
                "Respuesta incompleta desde la API del Banco Mundial."
            )

        raw_records = payload[1]
        if raw_records is None:
            return first_item, []
        if not isinstance(raw_records, list):
            raise ExternalAPIError(
                "El bloque de registros del Banco Mundial no es una lista."
            )

        records = [item for item in raw_records if isinstance(item, dict)]
        return first_item, records

    @staticmethod
    def _extract_total_pages(metadata: dict[str, Any]) -> int:
        """Extrae el total de paginas reportado por los metadatos de la API."""
        raw_pages = metadata.get("pages", 1)
        try:
            pages = int(raw_pages)
        except (TypeError, ValueError) as exc:
            raise ExternalAPIError(
                "Metadatos de paginacion invalidos en la respuesta del Banco "
                "Mundial."
            ) from exc
        return max(pages, 0)

    @staticmethod
    def _records_to_dataframe(
        records: list[dict[str, Any]],
        fallback_iso: str,
        start_year: int,
        end_year: int,
    ) -> pd.DataFrame:
        """Convierte registros JSON crudos en un DataFrame limpio y tipado."""
        parsed_rows: list[dict[str, Any]] = []
        for item in records:
            raw_iso = item.get("countryiso3code") or fallback_iso
            country_info = item.get("country")
            country_name = (
                str(country_info.get("value", "")).strip()
                if isinstance(country_info, dict)
                else ""
            )
            parsed_rows.append(
                {
                    "iso_code": str(raw_iso).strip().upper(),
                    "country": country_name,
                    "year": item.get("date"),
                    WORLDBANK_GDP_COLUMN: item.get("value"),
                }
            )

        df = pd.DataFrame(parsed_rows)
        df["iso_code"] = df["iso_code"].astype("string")
        df["country"] = df["country"].astype("string")
        df["year"] = pd.to_numeric(df["year"], errors="coerce")
        df[WORLDBANK_GDP_COLUMN] = pd.to_numeric(
            df[WORLDBANK_GDP_COLUMN], errors="coerce"
        )

        df = df.dropna(subset=["year"]).copy()
        df["year"] = df["year"].astype("int64")
        df = df.loc[
            (df["year"] >= start_year) & (df["year"] <= end_year)
        ].copy()

        df = (
            df[list(WORLDBANK_COLUMNS)]
            .drop_duplicates(subset=["iso_code", "year"], keep="last")
            .sort_values(by="year", kind="mergesort")
            .reset_index(drop=True)
        )
        return df


def _extract_api_error_detail(messages: Any) -> str:
    """Construye un resumen legible a partir del bloque de error de la API."""
    if isinstance(messages, list) and messages:
        first = messages[0]
        if isinstance(first, dict):
            key = str(first.get("key", "")).strip()
            value = str(first.get("value", "")).strip()
            combined = ": ".join(part for part in (key, value) if part)
            if combined:
                return combined
    return "parametro o indicador no valido."
