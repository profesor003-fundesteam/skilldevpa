"""Graficas interactivas con Plotly para EcoEconomy Analyzer."""

from __future__ import annotations

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from app.models.schemas import AnalysisResult, ComparableDataset
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN

# Paleta sobria y consistente para todas las graficas.
COLOR_GDP = "#1f77b4"
COLOR_CO2 = "#d62728"
COLOR_INTENSITY = "#2ca02c"
COLOR_PER_CAPITA = "#ff7f0e"
COLOR_NEUTRAL = "#6c757d"


def _build_empty_chart(title: str, message: str) -> go.Figure:
    """Devuelve una figura limpia con un aviso cuando faltan datos."""
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 14, "color": COLOR_NEUTRAL},
    )
    fig.update_layout(
        title=title,
        xaxis={"visible": False},
        yaxis={"visible": False},
        height=360,
        margin={"l": 20, "r": 20, "t": 50, "b": 20},
    )
    return fig


def build_gdp_co2_series_chart(dataset: ComparableDataset) -> go.Figure:
    """Grafica la evolucion anual del PIB y las emisiones de CO2."""
    title = f"Evolución del PIB y emisiones de CO2 - {dataset.country}"
    df = dataset.data.dropna(
        subset=["year", "co2", WORLDBANK_GDP_COLUMN]
    ).sort_values(by="year")

    if df.empty:
        return _build_empty_chart(
            title=title,
            message="No hay años comparables para graficar PIB y CO2.",
        )

    # Convertimos el PIB a miles de millones para que el eje sea legible.
    gdp_billions = df[WORLDBANK_GDP_COLUMN] / 1e9

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Scatter(
            x=df["year"],
            y=gdp_billions,
            name="PIB (mil millones USD 2015)",
            mode="lines+markers",
            line={"color": COLOR_GDP, "width": 2.5},
            hovertemplate=(
                "Año %{x}<br>PIB: %{y:,.2f} mil M USD<extra></extra>"
            ),
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=df["year"],
            y=df["co2"],
            name="Emisiones CO2 (Mt)",
            mode="lines+markers",
            line={"color": COLOR_CO2, "width": 2.5},
            hovertemplate="Año %{x}<br>CO2: %{y:,.2f} Mt<extra></extra>",
        ),
        secondary_y=True,
    )

    fig.update_layout(
        title=title,
        hovermode="x unified",
        height=420,
        margin={"l": 40, "r": 40, "t": 60, "b": 40},
        legend={"orientation": "h", "y": 1.12, "x": 0.0},
    )
    fig.update_xaxes(title_text="Año")
    fig.update_yaxes(
        title_text="PIB (mil millones USD constantes 2015)",
        secondary_y=False,
    )
    fig.update_yaxes(
        title_text="Emisiones de CO2 (millones de toneladas)",
        secondary_y=True,
    )
    return fig


def build_start_end_comparison_chart(analysis: AnalysisResult) -> go.Figure:
    """Compara las variaciones porcentuales entre ano inicial y final."""
    title = (
        f"Variación porcentual ({analysis.start_year} - {analysis.end_year})"
    )
    items = [
        ("PIB", analysis.gdp_variation_pct, COLOR_GDP),
        ("Emisiones CO2", analysis.co2_variation_pct, COLOR_CO2),
        (
            "Intensidad de carbono",
            analysis.carbon_intensity_variation_pct,
            COLOR_INTENSITY,
        ),
    ]
    valid_items = [item for item in items if item[1] is not None]

    if not valid_items:
        return _build_empty_chart(
            title=title,
            message="No hay variaciones suficientes para comparar extremos.",
        )

    labels = [item[0] for item in valid_items]
    values = [float(item[1]) for item in valid_items]
    colors = [item[2] for item in valid_items]

    fig = go.Figure(
        data=[
            go.Bar(
                x=labels,
                y=values,
                marker_color=colors,
                text=[f"{val:+.2f}%" for val in values],
                textposition="outside",
                hovertemplate="%{x}: %{y:+.2f}%<extra></extra>",
            )
        ]
    )
    fig.add_hline(y=0, line_dash="dash", line_color=COLOR_NEUTRAL)
    fig.update_layout(
        title=title,
        yaxis_title="Variación (%)",
        height=380,
        margin={"l": 40, "r": 20, "t": 60, "b": 40},
        showlegend=False,
    )
    return fig


def build_owid_per_capita_chart(dataset: ComparableDataset) -> go.Figure:
    """Grafica la evolucion de CO2 por habitante del dataset OWID."""
    title = f"CO2 per cápita (OWID) - {dataset.country}"
    if "co2_per_capita" not in dataset.data.columns:
        return _build_empty_chart(
            title=title,
            message="No existe la columna co2_per_capita en los datos.",
        )

    df = dataset.data.dropna(subset=["year", "co2_per_capita"]).sort_values(
        by="year"
    )
    if df.empty:
        return _build_empty_chart(
            title=title,
            message="No hay datos de CO2 per cápita en este período.",
        )

    fig = go.Figure(
        data=[
            go.Scatter(
                x=df["year"],
                y=df["co2_per_capita"],
                mode="lines+markers",
                fill="tozeroy",
                line={"color": COLOR_PER_CAPITA, "width": 2.2},
                name="CO2 per cápita",
                hovertemplate="Año %{x}<br>%{y:,.2f} t/hab<extra></extra>",
            )
        ]
    )
    fig.update_layout(
        title=title,
        xaxis_title="Año",
        yaxis_title="Toneladas de CO2 por habitante",
        height=380,
        margin={"l": 40, "r": 20, "t": 60, "b": 40},
        showlegend=False,
    )
    return fig


def build_carbon_intensity_chart(dataset: ComparableDataset) -> go.Figure:
    """Grafica la evolucion anual de la intensidad de carbono (CO2 / PIB)."""
    title = f"Intensidad de carbono anual - {dataset.country}"
    required_cols = {"year", "co2", WORLDBANK_GDP_COLUMN}
    if not required_cols.issubset(dataset.data.columns):
        return _build_empty_chart(
            title=title,
            message="Faltan columnas requeridas para calcular intensidad.",
        )

    df = dataset.data.dropna(
        subset=["year", "co2", WORLDBANK_GDP_COLUMN]
    ).copy()
    df = df.loc[df[WORLDBANK_GDP_COLUMN] > 0].sort_values(by="year")

    if df.empty:
        return _build_empty_chart(
            title=title,
            message="No hay datos válidos para graficar intensidad.",
        )

    # Convierte millones de toneladas / USD a toneladas / millon de USD.
    intensity_t_per_million_usd = (df["co2"] / df[WORLDBANK_GDP_COLUMN]) * 1e12

    fig = go.Figure(
        data=[
            go.Scatter(
                x=df["year"],
                y=intensity_t_per_million_usd,
                mode="lines+markers",
                line={"color": COLOR_INTENSITY, "width": 2.4},
                name="Intensidad de carbono",
                hovertemplate=(
                    "Año %{x}<br>%{y:,.2f} t CO2 / millón USD<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(
        title=title,
        xaxis_title="Año",
        yaxis_title="Toneladas de CO2 por millón de USD (2015)",
        height=380,
        margin={"l": 40, "r": 20, "t": 60, "b": 40},
        showlegend=False,
    )
    return fig
