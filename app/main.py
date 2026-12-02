"""Punto de entrada base para verificacion del entorno de ejecucion."""

from __future__ import annotations

import logging

from app.config import Settings, configure_logging

logger = logging.getLogger(__name__)


def main() -> int:
    """Inicializa la configuracion y verifica el estado base del proyecto.

    Returns:
        Codigo de salida ``0`` cuando la configuracion es valida.
    """
    settings = Settings.from_env()
    configure_logging(settings.log_level)

    dataset_exists = settings.owid_data_path.is_file()
    logger.info(
        "EcoEconomy Analyzer inicializado | OWID disponible=%s | "
        "indicador_pib=%s",
        dataset_exists,
        settings.worldbank_gdp_indicator,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
