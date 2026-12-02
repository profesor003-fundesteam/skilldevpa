"""Pruebas unitarias del motor de analisis de la Fase 3."""

from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest
import requests

from app.exceptions import InvalidParameterError
from app.models.schemas import (
    AnalysisResult,
    ComparableDataset,
    SourceCoverage,
)
from app.services.analysis_service import (
    CARBON_INTENSITY_UNIT,
    analyze_comparable_dataset,
    analyze_period,
    calculate_carbon_intensity,
    calculate_variation_pct,
    classify_decoupling,
    classify_joint_behavior,
    classify_trend,
)
from app.services.data_integration_service import DataIntegrationService
from app.services.owid_service import OwidService
from app.services.worldbank_service import (
    WORLDBANK_GDP_COLUMN,
    WorldBankService,
)


def test_calculate_variation_pct_normal_and_invalid() -> None:
    # Casos normales de subida y bajada.
    assert calculate_variation_pct(100.0, 125.0) == 25.0
    assert calculate_variation_pct(200.0, 150.0) == -25.0

    # Casos invalidos: datos faltantes, cero, NaN o infinito.
    assert calculate_variation_pct(None, 120.0) is None
    assert calculate_variation_pct(0.0, 120.0) is None
    assert calculate_variation_pct(math.nan, 120.0) is None
    assert calculate_variation_pct(100.0, math.nan) is None
    assert calculate_variation_pct(100.0, math.inf) is None


def test_classify_trend_with_tolerance_and_nan() -> None:
    # Dentro y en el borde exacto de la tolerancia se marca estable.
    assert classify_trend(0.5, tolerance_pct=1.0) == "estable"
    assert classify_trend(-1.0, tolerance_pct=1.0) == "estable"
    assert classify_trend(1.0, tolerance_pct=1.0) == "estable"

    # Fuera de la tolerancia se marca aumenta o disminuye.
    assert classify_trend(2.5, tolerance_pct=1.0) == "aumenta"
    assert classify_trend(-3.0, tolerance_pct=1.0) == "disminuye"

    # None y NaN deben dar sin_datos, nunca disminuye.
    assert classify_trend(None) == "sin_datos"
    assert classify_trend(math.nan) == "sin_datos"

    # Una tolerancia negativa debe lanzar error.
    with pytest.raises(InvalidParameterError):
        classify_trend(2.0, tolerance_pct=-0.5)


def test_calculate_carbon_intensity() -> None:
    assert calculate_carbon_intensity(50.0, 100.0) == 0.5
    assert calculate_carbon_intensity(50.0, 0.0) is None
    assert calculate_carbon_intensity(50.0, -10.0) is None
    assert calculate_carbon_intensity(None, 100.0) is None
    assert calculate_carbon_intensity(math.nan, 100.0) is None


@pytest.mark.parametrize(
    ("gdp_trend", "co2_trend", "expected"),
    [
        ("aumenta", "aumenta", "Crecimiento con mayores emisiones"),
        ("aumenta", "disminuye", "Desacoplamiento absoluto"),
        ("aumenta", "estable", "Crecimiento con emisiones estables"),
        ("disminuye", "aumenta", "Deterioro económico y ambiental"),
        ("disminuye", "disminuye", "Descenso económico y de emisiones"),
        ("estable", "aumenta", "Evaluación adicional o datos insuficientes"),
        ("sin_datos", "aumenta", "Datos insuficientes"),
        ("aumenta", "sin_datos", "Datos insuficientes"),
        ("disminuye", "estable", "Evaluación adicional"),
    ],
)
def test_classify_joint_behavior_all_cases(
    gdp_trend: str,
    co2_trend: str,
    expected: str,
) -> None:
    assert classify_joint_behavior(gdp_trend, co2_trend) == expected


def test_classify_decoupling_all_cases() -> None:
    # PIB sube y CO2 baja: desacoplamiento absoluto.
    assert (
        classify_decoupling("aumenta", "disminuye", -20.0)
        == "desacoplamiento_absoluto"
    )
    # PIB sube y CO2 sube mas lento (intensidad baja): relativo.
    assert (
        classify_decoupling("aumenta", "aumenta", -5.0)
        == "desacoplamiento_relativo"
    )
    # PIB sube y CO2 estable: relativo.
    assert (
        classify_decoupling("aumenta", "estable", -10.0)
        == "desacoplamiento_relativo"
    )
    # PIB y CO2 suben sin reducir intensidad: sin desacoplamiento.
    assert (
        classify_decoupling("aumenta", "aumenta", 2.5) == "sin_desacoplamiento"
    )
    # Si falta alguna tendencia: datos insuficientes.
    assert classify_decoupling("sin_datos", "aumenta") == "datos_insuficientes"
    # Si el PIB baja o queda estable: no aplica desacoplamiento.
    assert classify_decoupling("disminuye", "disminuye") == "no_aplica"
    assert classify_decoupling("estable", "estable") == "no_aplica"


def test_analyze_period_decoupling_and_validation() -> None:
    # Caso de desacoplamiento absoluto.
    res = analyze_period(
        country_code="pan",
        start_year=2000,
        end_year=2022,
        gdp_start=100.0,
        gdp_end=150.0,
        co2_start=20.0,
        co2_end=15.0,
        country="Panama",
    )
    assert isinstance(res, AnalysisResult)
    assert res.country_code == "PAN"
    assert res.country == "Panama"
    assert res.gdp_variation_pct == 50.0
    assert res.co2_variation_pct == -25.0
    assert res.gdp_trend == "aumenta"
    assert res.co2_trend == "disminuye"
    assert res.classification == "Desacoplamiento absoluto"
    assert res.decoupling_status == "desacoplamiento_absoluto"
    assert res.units["carbon_intensity"] == CARBON_INTENSITY_UNIT

    # Caso de desacoplamiento relativo: PIB sube 50% y CO2 sube solo 10%.
    rel = analyze_period(
        country_code="PAN",
        start_year=2000,
        end_year=2022,
        gdp_start=100.0,
        gdp_end=150.0,
        co2_start=20.0,
        co2_end=22.0,
    )
    assert rel.classification == "Crecimiento con mayores emisiones"
    assert rel.decoupling_status == "desacoplamiento_relativo"

    # Validacion de parametros invalidos.
    with pytest.raises(InvalidParameterError):
        analyze_period("INVALIDO", 2000, 2022, 100.0, 120.0, 10.0, 12.0)
    with pytest.raises(InvalidParameterError):
        analyze_period("PAN", 2022, 2000, 100.0, 120.0, 10.0, 12.0)
    with pytest.raises(InvalidParameterError):
        analyze_period(
            "PAN", 2000, 2022, 100.0, 120.0, 10.0, 12.0, tolerance_pct=-1.0
        )


def test_analyze_comparable_dataset_and_context_dict() -> None:
    coverage = SourceCoverage(
        iso_code="PAN",
        requested_start_year=2015,
        requested_end_year=2020,
        owid_years=(2015, 2020),
        worldbank_years=(2015, 2020),
        comparable_years=(2015, 2020),
        missing_years=(2016, 2017, 2018, 2019),
    )
    df = pd.DataFrame(
        {
            "iso_code": ["PAN", "PAN"],
            "country": ["Panama", "Panama"],
            "year": [2015, 2020],
            "co2": [10.0, 12.0],
            WORLDBANK_GDP_COLUMN: [500.0, 600.0],
        }
    )
    dataset = ComparableDataset(
        iso_code="PAN",
        country="Panama",
        data=df,
        coverage=coverage,
        units={"co2": "million_tonnes_co2"},
    )

    res = analyze_comparable_dataset(dataset)
    assert res.country_code == "PAN"
    assert res.country == "Panama"
    assert res.gdp_variation_pct == 20.0
    assert res.co2_variation_pct == 20.0
    assert res.classification == "Crecimiento con mayores emisiones"
    assert res.decoupling_status == "sin_desacoplamiento"
    assert res.comparable_years == (2015, 2020)
    assert res.missing_years == (2016, 2017, 2018, 2019)

    # El diccionario de contexto debe ser valido para pasar a JSON en Fase 4.
    context = res.to_context_dict()
    serialized = json.dumps(context)
    assert "Panama" in serialized
    assert context["decoupling_status"] == "sin_desacoplamiento"
    assert context["coverage"]["missing_years"] == [2016, 2017, 2018, 2019]
    assert context["units"]["carbon_intensity"] == CARBON_INTENSITY_UNIT


def test_end_to_end_integration_with_missing_boundary_year(
    tmp_path: Path,
) -> None:
    # Prueba el flujo real desde Fase 2 hasta Fase 3 cuando falta un extremo.
    csv_path = tmp_path / "owid.csv"
    csv_path.write_text(
        "country,year,iso_code,population,co2,co2_per_capita\n"
        "Panama,2019,PAN,4234698,12.19,2.88\n"
        "Panama,2020,PAN,4293258,8.46,1.97\n"
        "Panama,2022,PAN,4400775,10.83,2.46\n",
        encoding="utf-8",
    )
    owid_service = OwidService(data_path=csv_path)

    wb_payload = [
        {"page": 1, "pages": 1, "per_page": 100, "total": 3},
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
                "date": "2022",
                "value": 67400000000.0,
            },
        ],
    ]
    mock_response = MagicMock(spec=requests.Response)
    mock_response.status_code = 200
    mock_response.json.return_value = wb_payload
    mock_response.raise_for_status.return_value = None

    mock_session = MagicMock(spec=requests.Session)
    mock_session.get.return_value = mock_response
    wb_service = WorldBankService(session=mock_session)

    dataset = DataIntegrationService(
        owid_service, wb_service
    ).get_comparable_dataset("PAN", 2019, 2022)

    # 2019 no tiene PIB, por eso el analisis 2019-2022 da datos insuficientes.
    missing_res = analyze_comparable_dataset(dataset)
    assert missing_res.classification == "Datos insuficientes"
    assert missing_res.decoupling_status == "datos_insuficientes"
    assert 2019 in missing_res.missing_years

    # 2020-2022 si tiene ambos extremos comparables.
    valid_res = analyze_comparable_dataset(
        dataset, start_year=2020, end_year=2022
    )
    assert valid_res.country == "Panama"
    assert valid_res.classification == "Crecimiento con mayores emisiones"
    assert valid_res.decoupling_status == "sin_desacoplamiento"
