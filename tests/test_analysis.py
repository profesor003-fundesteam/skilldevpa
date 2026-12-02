"""Pruebas unitarias del motor de análisis de la Fase 3."""

import pandas as pd

from app.models.schemas import ComparableDataset, SourceCoverage
from app.services.analysis_service import (
    analyze_comparable_dataset,
    analyze_period,
    calculate_carbon_intensity,
    calculate_variation_pct,
    classify_trend,
)
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN


def test_calculate_variation_pct_normal_and_missing():
    assert calculate_variation_pct(100.0, 125.0) == 25.0
    assert calculate_variation_pct(200.0, 150.0) == -25.0
    assert calculate_variation_pct(None, 120.0) is None
    assert calculate_variation_pct(0.0, 120.0) is None


def test_classify_trend_with_tolerance():
    assert classify_trend(0.5, tolerance_pct=1.0) == "estable"
    assert classify_trend(-0.8, tolerance_pct=1.0) == "estable"
    assert classify_trend(2.5, tolerance_pct=1.0) == "aumenta"
    assert classify_trend(-3.0, tolerance_pct=1.0) == "disminuye"
    assert classify_trend(None) == "sin_datos"


def test_calculate_carbon_intensity():
    assert calculate_carbon_intensity(50.0, 100.0) == 0.5
    assert calculate_carbon_intensity(50.0, 0.0) is None
    assert calculate_carbon_intensity(None, 100.0) is None


def test_analyze_period_decoupling_and_growth():
    res = analyze_period(
        country_code="pan",
        start_year=2000,
        end_year=2022,
        gdp_start=100.0,
        gdp_end=150.0,
        co2_start=20.0,
        co2_end=15.0,
    )
    assert res.country_code == "PAN"
    assert res.gdp_variation_pct == 50.0
    assert res.co2_variation_pct == -25.0
    assert res.gdp_trend == "aumenta"
    assert res.co2_trend == "disminuye"
    assert res.classification == "Desacoplamiento absoluto"


def test_analyze_comparable_dataset_integration():
    coverage = SourceCoverage(
        iso_code="PAN",
        requested_start_year=2015,
        requested_end_year=2020,
        owid_years=(2015, 2020),
        worldbank_years=(2015, 2020),
        comparable_years=(2015, 2020),
        missing_years=(),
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
        units={},
    )

    res = analyze_comparable_dataset(dataset)
    assert res.country_code == "PAN"
    assert res.gdp_variation_pct == 20.0
    assert res.co2_variation_pct == 20.0
    assert res.classification == "Crecimiento con mayores emisiones"
