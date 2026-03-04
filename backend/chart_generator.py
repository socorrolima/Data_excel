"""
chart_generator.py - Gerador de configurações de gráficos para Chart.js.
Recebe dados processados e retorna configurações prontas para renderização
no frontend via Chart.js.
"""

import pandas as pd
import numpy as np
from typing import Optional


# Paleta de cores profissional
COLOR_PALETTE = [
    "#4f46e5", "#7c3aed", "#0891b2", "#059669", "#d97706",
    "#dc2626", "#db2777", "#0284c7", "#16a34a", "#ca8a04",
    "#9333ea", "#e11d48", "#0369a1", "#15803d", "#b45309",
]

COLOR_PALETTE_ALPHA = [c + "cc" for c in COLOR_PALETTE]


def generate_bar_chart(
    labels: list,
    values: list,
    title: str,
    x_label: str = "",
    y_label: str = "",
    horizontal: bool = False,
) -> dict:
    """Gera configuração para gráfico de barras."""
    chart_type = "horizontalBar" if horizontal else "bar"
    return {
        "type": "bar",
        "data": {
            "labels": [str(l) for l in labels],
            "datasets": [{
                "label": title,
                "data": [float(v) if not (isinstance(v, float) and np.isnan(v)) else 0 for v in values],
                "backgroundColor": [COLOR_PALETTE_ALPHA[i % len(COLOR_PALETTE)] for i in range(len(labels))],
                "borderColor": [COLOR_PALETTE[i % len(COLOR_PALETTE)] for i in range(len(labels))],
                "borderWidth": 2,
                "borderRadius": 6,
            }],
        },
        "options": {
            "responsive": True,
            "indexAxis": "y" if horizontal else "x",
            "plugins": {
                "legend": {"display": False},
                "title": {"display": True, "text": title, "font": {"size": 14}},
            },
            "scales": {
                "x": {"title": {"display": bool(x_label), "text": x_label}},
                "y": {"title": {"display": bool(y_label), "text": y_label}},
            },
        },
        "_meta": {"title": title, "x_label": x_label, "y_label": y_label},
    }


def generate_pie_chart(labels: list, values: list, title: str) -> dict:
    """Gera configuração para gráfico de pizza/donut."""
    return {
        "type": "doughnut",
        "data": {
            "labels": [str(l) for l in labels],
            "datasets": [{
                "data": [float(v) if not (isinstance(v, float) and np.isnan(v)) else 0 for v in values],
                "backgroundColor": COLOR_PALETTE_ALPHA[:len(labels)],
                "borderColor": COLOR_PALETTE[:len(labels)],
                "borderWidth": 2,
            }],
        },
        "options": {
            "responsive": True,
            "plugins": {
                "legend": {"display": True, "position": "right"},
                "title": {"display": True, "text": title, "font": {"size": 14}},
            },
        },
        "_meta": {"title": title},
    }


def generate_line_chart(
    labels: list,
    datasets: list[dict],
    title: str,
    x_label: str = "",
    y_label: str = "",
) -> dict:
    """
    Gera configuração para gráfico de linha.
    datasets: lista de {"label": str, "data": list}
    """
    chart_datasets = []
    for i, ds in enumerate(datasets):
        color = COLOR_PALETTE[i % len(COLOR_PALETTE)]
        chart_datasets.append({
            "label": ds["label"],
            "data": ds["data"],
            "borderColor": color,
            "backgroundColor": color + "33",
            "borderWidth": 2,
            "tension": 0.3,
            "fill": False,
            "pointRadius": 4,
        })

    return {
        "type": "line",
        "data": {
            "labels": [str(l) for l in labels],
            "datasets": chart_datasets,
        },
        "options": {
            "responsive": True,
            "plugins": {
                "legend": {"display": len(datasets) > 1},
                "title": {"display": True, "text": title, "font": {"size": 14}},
            },
            "scales": {
                "x": {"title": {"display": bool(x_label), "text": x_label}},
                "y": {"title": {"display": bool(y_label), "text": y_label}},
            },
        },
        "_meta": {"title": title, "x_label": x_label, "y_label": y_label},
    }


def generate_scatter_chart(
    x_data: list,
    y_data: list,
    title: str,
    x_label: str = "",
    y_label: str = "",
) -> dict:
    """Gera configuração para gráfico de dispersão."""
    points = [{"x": float(x), "y": float(y)} for x, y in zip(x_data, y_data)
              if not (pd.isna(x) or pd.isna(y))]

    return {
        "type": "scatter",
        "data": {
            "datasets": [{
                "label": title,
                "data": points,
                "backgroundColor": COLOR_PALETTE[0] + "99",
                "borderColor": COLOR_PALETTE[0],
                "pointRadius": 5,
            }],
        },
        "options": {
            "responsive": True,
            "plugins": {
                "legend": {"display": False},
                "title": {"display": True, "text": title, "font": {"size": 14}},
            },
            "scales": {
                "x": {"title": {"display": bool(x_label), "text": x_label}},
                "y": {"title": {"display": bool(y_label), "text": y_label}},
            },
        },
        "_meta": {"title": title},
    }


def auto_generate_chart(df: pd.DataFrame, x_col: str, y_col: str, chart_type: str = "bar") -> Optional[dict]:
    """
    Gera automaticamente o gráfico mais adequado para os dados.
    Ponto de entrada principal para o query_engine.
    """
    try:
        # Limpa e prepara os dados
        chart_df = df[[x_col, y_col]].dropna().head(20)

        if chart_df.empty:
            return None

        labels = chart_df[x_col].astype(str).tolist()
        values = [float(v) if not pd.isna(v) else 0 for v in chart_df[y_col].tolist()]
        title = f"{y_col.replace('_', ' ').title()} por {x_col.replace('_', ' ').title()}"
        x_label = x_col.replace("_", " ").title()
        y_label = y_col.replace("_", " ").title()

        if chart_type == "pie":
            return generate_pie_chart(labels, values, title)
        elif chart_type == "line":
            return generate_line_chart(labels, [{"label": y_label, "data": values}], title, x_label, y_label)
        elif chart_type == "scatter":
            x_numeric = pd.to_numeric(chart_df[x_col], errors="coerce").tolist()
            return generate_scatter_chart(x_numeric, values, title, x_label, y_label)
        else:
            # Barra horizontal se muitas categorias
            horizontal = len(labels) > 8
            return generate_bar_chart(labels, values, title, x_label, y_label, horizontal)

    except Exception as e:
        return None
