"""
query_engine.py - Motor de execução de consultas sobre DataFrames pandas.
Recebe intenções interpretadas pelo agente de IA e executa as operações
correspondentes no DataFrame, retornando resultados estruturados.
"""

import pandas as pd
import numpy as np
import re
import json
from typing import Any, Optional
from backend.excel_service import dataframe_to_json, get_descriptive_stats


class QueryResult:
    """Encapsula o resultado de uma consulta."""
    def __init__(
        self,
        answer_text: str,
        data: Optional[list] = None,
        chart_data: Optional[dict] = None,
        intent: str = "UNKNOWN",
        code: str = "",
        error: Optional[str] = None,
    ):
        self.answer_text = answer_text
        self.data = data or []
        self.chart_data = chart_data
        self.intent = intent
        self.code = code
        self.error = error

    def to_dict(self) -> dict:
        return {
            "answer_text": self.answer_text,
            "data": self.data,
            "chart_data": self.chart_data,
            "intent": self.intent,
            "code": self.code,
            "error": self.error,
            "has_chart": self.chart_data is not None,
            "has_table": len(self.data) > 0,
        }


def find_column(df: pd.DataFrame, keyword: str) -> Optional[str]:
    """
    Busca uma coluna no DataFrame por similaridade de nome.
    Suporta correspondência parcial e case-insensitive.
    """
    keyword = keyword.lower().strip()
    cols = df.columns.tolist()

    # Correspondência exata
    if keyword in cols:
        return keyword

    # Correspondência parcial
    for col in cols:
        if keyword in col or col in keyword:
            return col

    # Busca por palavras-chave em português (aliases comuns)
    aliases = {
        "renda": ["renda", "salario", "salário", "receita", "valor", "income", "wage"],
        "nome": ["nome", "name", "pessoa", "pessoa", "beneficiario", "beneficiário"],
        "bairro": ["bairro", "distrito", "regiao", "região", "zona", "neighborhood", "area", "localidade"],
        "cidade": ["cidade", "municipio", "município", "city"],
        "idade": ["idade", "age", "anos"],
        "data": ["data", "date", "dt", "dia"],
        "telefone": ["telefone", "fone", "celular", "phone", "tel"],
        "cpf": ["cpf", "documento", "doc"],
        "sexo": ["sexo", "genero", "gênero", "sex", "gender"],
        "status": ["status", "situacao", "situação", "estado"],
    }

    for canonical, kws in aliases.items():
        if any(kw in keyword for kw in kws):
            for col in cols:
                if any(kw in col for kw in kws):
                    return col

    return None


def execute_count(df: pd.DataFrame, params: dict) -> QueryResult:
    """Conta registros totais ou com filtro aplicado."""
    filter_col = params.get("filter_col")
    filter_val = params.get("filter_val")
    filter_op = params.get("filter_op", "eq")

    if filter_col:
        col = find_column(df, filter_col)
        if col is None:
            return QueryResult(
                f"Não encontrei a coluna '{filter_col}' na planilha.",
                error="column_not_found"
            )
        df_filtered = _apply_filter(df, col, filter_val, filter_op)
        count = len(df_filtered)
        op_text = _op_to_text(filter_op, filter_val)
        code = f"df[df['{col}'] {_op_symbol(filter_op)} {repr(filter_val)}].shape[0]"
        return QueryResult(
            f"**{count}** registros encontrados com '{col}' {op_text}.",
            data=dataframe_to_json(df_filtered, max_rows=100) if count <= 100 else [],
            intent="COUNT_FILTER",
            code=code,
        )
    else:
        count = len(df)
        return QueryResult(
            f"A planilha possui **{count}** registros no total.",
            intent="COUNT",
            code="df.shape[0]",
        )


def execute_mean(df: pd.DataFrame, params: dict) -> QueryResult:
    """Calcula a média de uma coluna numérica."""
    col_kw = params.get("column")
    col = find_column(df, col_kw) if col_kw else _first_numeric_col(df)

    if col is None:
        return QueryResult("Não encontrei uma coluna numérica válida para calcular a média.")

    if df[col].dtype not in [np.float64, np.int64, np.float32, np.int32]:
        return QueryResult(f"A coluna '{col}' não é numérica.")

    mean_val = df[col].mean()
    code = f"df['{col}'].mean()"
    return QueryResult(
        f"A média da coluna **'{col}'** é **{mean_val:,.2f}**.",
        intent="MEAN",
        code=code,
    )


def execute_sum(df: pd.DataFrame, params: dict) -> QueryResult:
    """Calcula a soma de uma coluna numérica."""
    col_kw = params.get("column")
    col = find_column(df, col_kw) if col_kw else _first_numeric_col(df)

    if col is None:
        return QueryResult("Não encontrei uma coluna numérica para somar.")

    total = df[col].sum()
    code = f"df['{col}'].sum()"
    return QueryResult(
        f"A soma total da coluna **'{col}'** é **{total:,.2f}**.",
        intent="SUM",
        code=code,
    )


def execute_max(df: pd.DataFrame, params: dict) -> QueryResult:
    col_kw = params.get("column")
    col = find_column(df, col_kw) if col_kw else _first_numeric_col(df)
    if col is None:
        return QueryResult("Não encontrei coluna numérica para calcular máximo.")
    val = df[col].max()
    idx = df[col].idxmax()
    row = df.iloc[idx]
    code = f"df['{col}'].max()"
    return QueryResult(
        f"O valor **máximo** da coluna **'{col}'** é **{val:,.2f}**.",
        data=dataframe_to_json(pd.DataFrame([row]), max_rows=1),
        intent="MAX",
        code=code,
    )


def execute_min(df: pd.DataFrame, params: dict) -> QueryResult:
    col_kw = params.get("column")
    col = find_column(df, col_kw) if col_kw else _first_numeric_col(df)
    if col is None:
        return QueryResult("Não encontrei coluna numérica para calcular mínimo.")
    val = df[col].min()
    idx = df[col].idxmin()
    row = df.iloc[idx]
    code = f"df['{col}'].min()"
    return QueryResult(
        f"O valor **mínimo** da coluna **'{col}'** é **{val:,.2f}**.",
        data=dataframe_to_json(pd.DataFrame([row]), max_rows=1),
        intent="MIN",
        code=code,
    )


def execute_filter(df: pd.DataFrame, params: dict) -> QueryResult:
    """Filtra registros com base em condição."""
    filter_col = params.get("filter_col")
    filter_val = params.get("filter_val")
    filter_op = params.get("filter_op", "eq")
    limit = params.get("limit", 100)

    if not filter_col:
        return QueryResult("Não entendi qual coluna usar como filtro.")

    col = find_column(df, filter_col)
    if col is None:
        return QueryResult(f"Não encontrei a coluna '{filter_col}' na planilha.")

    df_filtered = _apply_filter(df, col, filter_val, filter_op)
    count = len(df_filtered)
    op_text = _op_to_text(filter_op, filter_val)
    code = f"df[df['{col}'] {_op_symbol(filter_op)} {repr(filter_val)}]"

    if count == 0:
        return QueryResult(
            f"Nenhum registro encontrado com '{col}' {op_text}.",
            intent="FILTER",
            code=code,
        )

    return QueryResult(
        f"**{count}** registros encontrados com **'{col}'** {op_text}. Mostrando os primeiros {min(count, limit)}:",
        data=dataframe_to_json(df_filtered.head(limit)),
        intent="FILTER",
        code=code,
    )


def execute_groupby(df: pd.DataFrame, params: dict) -> QueryResult:
    """Agrupa dados e conta ou agrega por uma coluna categórica."""
    group_col = params.get("group_col")
    agg_col = params.get("agg_col")
    agg_func = params.get("agg_func", "count")

    if not group_col:
        return QueryResult("Não entendi por qual coluna agrupar.")

    col = find_column(df, group_col)
    if col is None:
        return QueryResult(f"Não encontrei a coluna '{group_col}' para agrupar.")

    try:
        if agg_func == "count" or not agg_col:
            result = df.groupby(col).size().reset_index(name="contagem")
            result = result.sort_values("contagem", ascending=False)
            code = f"df.groupby('{col}').size().reset_index(name='contagem').sort_values('contagem', ascending=False)"
            answer = f"Agrupamento por **'{col}'** — {len(result)} grupos encontrados:"
        else:
            agg_c = find_column(df, agg_col)
            if agg_c is None:
                return QueryResult(f"Não encontrei a coluna '{agg_col}' para agregar.")
            result = df.groupby(col)[agg_c].agg(agg_func).reset_index()
            result.columns = [col, f"{agg_func}_{agg_c}"]
            result = result.sort_values(f"{agg_func}_{agg_c}", ascending=False)
            code = f"df.groupby('{col}')['{agg_c}'].{agg_func}().reset_index()"
            answer = f"**{agg_func.capitalize()}** de '{agg_c}' agrupado por **'{col}'**:"

        # Prepara dados para gráfico de barras
        chart_data = _build_bar_chart(result, col, result.columns[-1], f"Agrupamento por {col}")

        return QueryResult(
            answer,
            data=dataframe_to_json(result),
            chart_data=chart_data,
            intent="GROUPBY",
            code=code,
        )
    except Exception as e:
        return QueryResult(f"Erro ao agrupar dados: {str(e)}", error=str(e))


def execute_sort(df: pd.DataFrame, params: dict) -> QueryResult:
    """Ordena o DataFrame por uma ou mais colunas."""
    sort_col = params.get("sort_col")
    ascending = params.get("ascending", False)
    limit = params.get("limit", 20)

    if not sort_col:
        return QueryResult("Não entendi por qual coluna ordenar.")

    col = find_column(df, sort_col)
    if col is None:
        return QueryResult(f"Não encontrei a coluna '{sort_col}' para ordenar.")

    order_text = "crescente" if ascending else "decrescente"
    df_sorted = df.sort_values(col, ascending=ascending)
    code = f"df.sort_values('{col}', ascending={ascending}).head({limit})"

    return QueryResult(
        f"Registros ordenados por **'{col}'** (ordem {order_text}). Mostrando top {limit}:",
        data=dataframe_to_json(df_sorted.head(limit)),
        intent="SORT",
        code=code,
    )


def execute_stats(df: pd.DataFrame, params: dict) -> QueryResult:
    """Retorna estatísticas descritivas completas."""
    col_kw = params.get("column")

    if col_kw:
        col = find_column(df, col_kw)
        if col is None:
            return QueryResult(f"Não encontrei a coluna '{col_kw}'.")
        if df[col].dtype not in [np.float64, np.int64, np.float32, np.int32]:
            # Para colunas categóricas, mostra distribuição
            vc = df[col].value_counts().reset_index()
            vc.columns = [col, "frequencia"]
            return QueryResult(
                f"Distribuição da coluna **'{col}'** ({df[col].nunique()} valores únicos):",
                data=dataframe_to_json(vc),
                intent="STATS",
                code=f"df['{col}'].value_counts()",
            )
        stats = df[col].describe()
        result_df = pd.DataFrame({"métrica": stats.index, "valor": stats.values})
        return QueryResult(
            f"Estatísticas da coluna **'{col}'**:",
            data=dataframe_to_json(result_df),
            intent="STATS",
            code=f"df['{col}'].describe()",
        )
    else:
        stats = get_descriptive_stats(df)
        if not stats:
            return QueryResult("Não há colunas numéricas para gerar estatísticas.")

        rows = []
        for col, s in stats.items():
            rows.append({
                "coluna": col,
                "contagem": int(s.get("count", 0)),
                "média": round(s.get("mean", 0), 2),
                "mín": round(s.get("min", 0), 2),
                "máx": round(s.get("max", 0), 2),
                "desvio_padrão": round(s.get("std", 0), 2),
            })
        return QueryResult(
            f"Resumo estatístico de **{len(rows)} colunas numéricas**:",
            data=rows,
            intent="STATS",
            code="df.describe()",
        )


def execute_chart(df: pd.DataFrame, params: dict) -> QueryResult:
    """Gera dados para gráfico baseado na pergunta."""
    chart_type = params.get("chart_type", "bar")
    x_col = params.get("x_col")
    y_col = params.get("y_col")
    group_col = params.get("group_col")

    # Determina colunas automaticamente
    if group_col:
        x_col = find_column(df, group_col)
    elif x_col:
        x_col = find_column(df, x_col)
    else:
        # Primeira coluna categórica
        x_col = _first_categorical_col(df)

    if y_col:
        y_col = find_column(df, y_col)
    else:
        y_col = _first_numeric_col(df)

    if not x_col or not y_col:
        return QueryResult("Não consegui identificar colunas adequadas para o gráfico.")

    try:
        # Agrega dados para o gráfico
        result = df.groupby(x_col)[y_col].mean().reset_index()
        result.columns = [x_col, y_col]
        result = result.sort_values(y_col, ascending=False).head(20)

        labels = result[x_col].astype(str).tolist()
        values = [round(float(v), 2) if not pd.isna(v) else 0 for v in result[y_col].tolist()]

        chart_data = {
            "type": chart_type,
            "labels": labels,
            "datasets": [{
                "label": f"Média de {y_col} por {x_col}",
                "data": values,
                "backgroundColor": _generate_colors(len(labels)),
                "borderColor": "#1a1a2e",
                "borderWidth": 1,
            }],
            "title": f"{y_col.replace('_', ' ').title()} por {x_col.replace('_', ' ').title()}",
            "xLabel": x_col.replace("_", " ").title(),
            "yLabel": y_col.replace("_", " ").title(),
        }

        code = f"df.groupby('{x_col}')['{y_col}'].mean().sort_values(ascending=False)"
        return QueryResult(
            f"Gráfico de **{y_col}** por **{x_col}** gerado com {len(labels)} categorias:",
            data=dataframe_to_json(result),
            chart_data=chart_data,
            intent="CHART",
            code=code,
        )
    except Exception as e:
        return QueryResult(f"Erro ao gerar gráfico: {str(e)}", error=str(e))


def execute_show(df: pd.DataFrame, params: dict) -> QueryResult:
    """Mostra os primeiros/últimos N registros."""
    limit = params.get("limit", 20)
    tail = params.get("tail", False)
    df_result = df.tail(limit) if tail else df.head(limit)
    code = f"df.{'tail' if tail else 'head'}({limit})"
    return QueryResult(
        f"Mostrando os {'últimos' if tail else 'primeiros'} **{len(df_result)}** registros:",
        data=dataframe_to_json(df_result),
        intent="SHOW",
        code=code,
    )


def execute_unique(df: pd.DataFrame, params: dict) -> QueryResult:
    """Lista valores únicos de uma coluna."""
    col_kw = params.get("column")
    col = find_column(df, col_kw) if col_kw else _first_categorical_col(df)
    if col is None:
        return QueryResult("Não encontrei a coluna especificada.")

    unique_vals = df[col].dropna().unique().tolist()
    unique_str = [str(v) for v in unique_vals[:50]]
    code = f"df['{col}'].unique()"
    return QueryResult(
        f"A coluna **'{col}'** possui **{len(unique_vals)}** valores únicos: {', '.join(unique_str[:20])}{'...' if len(unique_vals) > 20 else ''}",
        intent="UNIQUE",
        code=code,
    )


def execute_columns(df: pd.DataFrame, params: dict) -> QueryResult:
    """Lista todas as colunas da planilha."""
    cols = df.columns.tolist()
    result = [{"coluna": c, "tipo": str(df[c].dtype)} for c in cols]
    return QueryResult(
        f"A planilha possui **{len(cols)} colunas**: {', '.join(cols)}",
        data=result,
        intent="COLUMNS",
        code="df.columns.tolist()",
    )


# ─── Helpers internos ────────────────────────────────────────────────────────

def _apply_filter(df: pd.DataFrame, col: str, val: Any, op: str) -> pd.DataFrame:
    """Aplica um filtro no DataFrame."""
    try:
        # Tenta converter valor para numérico se a coluna for numérica
        if df[col].dtype in [np.float64, np.int64, np.float32, np.int32]:
            val = float(str(val).replace(",", "."))

        if op == "eq":
            return df[df[col] == val]
        elif op == "ne":
            return df[df[col] != val]
        elif op == "lt":
            return df[df[col] < val]
        elif op == "lte":
            return df[df[col] <= val]
        elif op == "gt":
            return df[df[col] > val]
        elif op == "gte":
            return df[df[col] >= val]
        elif op == "contains":
            return df[df[col].astype(str).str.contains(str(val), case=False, na=False)]
        elif op == "startswith":
            return df[df[col].astype(str).str.startswith(str(val), na=False)]
        else:
            return df[df[col] == val]
    except Exception:
        return df[df[col].astype(str).str.contains(str(val), case=False, na=False)]


def _op_to_text(op: str, val: Any) -> str:
    mapping = {
        "eq": f"igual a '{val}'",
        "ne": f"diferente de '{val}'",
        "lt": f"menor que {val}",
        "lte": f"menor ou igual a {val}",
        "gt": f"maior que {val}",
        "gte": f"maior ou igual a {val}",
        "contains": f"contendo '{val}'",
        "startswith": f"começando com '{val}'",
    }
    return mapping.get(op, f"= {val}")


def _op_symbol(op: str) -> str:
    mapping = {"eq": "==", "ne": "!=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}
    return mapping.get(op, "==")


def _first_numeric_col(df: pd.DataFrame) -> Optional[str]:
    for col in df.columns:
        if df[col].dtype in [np.float64, np.int64, np.float32, np.int32]:
            return col
    return None


def _first_categorical_col(df: pd.DataFrame) -> Optional[str]:
    for col in df.columns:
        if df[col].dtype == object and df[col].nunique() < len(df) * 0.5:
            return col
    return df.columns[0] if len(df.columns) > 0 else None


def _build_bar_chart(df: pd.DataFrame, x_col: str, y_col: str, title: str) -> dict:
    labels = df[x_col].astype(str).tolist()[:20]
    values = [round(float(v), 2) if not pd.isna(v) else 0 for v in df[y_col].tolist()[:20]]
    return {
        "type": "bar",
        "labels": labels,
        "datasets": [{
            "label": y_col.replace("_", " ").title(),
            "data": values,
            "backgroundColor": _generate_colors(len(labels)),
        }],
        "title": title,
        "xLabel": x_col.replace("_", " ").title(),
        "yLabel": y_col.replace("_", " ").title(),
    }


def _generate_colors(n: int) -> list[str]:
    """Gera paleta de cores para gráficos."""
    palette = [
        "#4f46e5", "#7c3aed", "#2563eb", "#0891b2", "#059669",
        "#d97706", "#dc2626", "#db2777", "#7c3aed", "#0284c7",
        "#16a34a", "#ca8a04", "#9333ea", "#e11d48", "#0369a1",
    ]
    return [palette[i % len(palette)] for i in range(n)]
