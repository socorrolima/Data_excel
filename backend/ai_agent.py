"""
ai_agent.py - Agente de interpretação de linguagem natural.
Analisa perguntas em português/inglês e extrai:
  - Intenção principal (COUNT, MEAN, FILTER, GROUPBY, etc.)
  - Parâmetros relevantes (coluna alvo, valor, operador, etc.)

Funciona em dois modos:
  1. Modo Local (regex + regras): sem dependência de API externa.
  2. Modo API (Claude via Anthropic): interpretação semântica avançada.
     Para ativar, defina ANTHROPIC_API_KEY nas variáveis de ambiente.
"""

import re
import os
import json
import httpx
from typing import Optional
import pandas as pd
from backend.query_engine import (
    QueryResult,
    execute_count, execute_mean, execute_sum, execute_max, execute_min,
    execute_filter, execute_groupby, execute_sort, execute_stats,
    execute_chart, execute_show, execute_unique, execute_columns,
    find_column,
)


# ─── Padrões de reconhecimento de intenção ───────────────────────────────────

INTENT_PATTERNS = {
    "COUNT": [
        r"\b(quantos?|quantas?|conte|contar|número de|total de|qt[a-z]*)\b",
        r"\b(how many|count|total)\b",
    ],
    "MEAN": [
        r"\b(média|media|mean|average|avg|calcule? a média|qual a média)\b",
    ],
    "SUM": [
        r"\b(soma|somar|total|somatório|somatorio|sum|quanto[s]? no total)\b",
    ],
    "MAX": [
        r"\b(máximo|maximo|maior|max|highest|bigger|mais alto)\b",
    ],
    "MIN": [
        r"\b(mínimo|minimo|menor|min|lowest|smaller|mais baixo)\b",
    ],
    "FILTER": [
        r"\b(mostre?|exibir?|listar?|ver|visualizar|registros? com|linhas? com|show|display|list|where)\b",
        r"\b(filtr[a-z]+)\b",
    ],
    "GROUPBY": [
        r"\b(por|agrupar?|agrupamento|group by|por cada|de cada)\b",
        r"\b(distribuição|distribuicao|distribui[a-z]+)\b",
        r"\b(quantos? por|por bairro|por cidade|por região|por estado)\b",
    ],
    "SORT": [
        r"\b(ordenar?|ordene?|classificar?|sort|rank[a-z]*|top|maior[es]*|menor[es]*)\b",
    ],
    "STATS": [
        r"\b(estatística[s]?|estatistica[s]?|resumo|describe|análise|analise|descriptive|summary)\b",
    ],
    "CHART": [
        r"\b(gráfico|grafico|chart|plot|visualiza[a-z]+|desenh[a-z]+|histograma|barra[s]?|pie|pizza|scatter)\b",
    ],
    "SHOW": [
        r"\b(primeiro[s]?|last|últimos?|ultimos?|top \d+|head|tail|início|inicio|começo)\b",
        r"\b(mostr[a-z]+ tudo|show all|ver tudo|exibir tudo)\b",
    ],
    "UNIQUE": [
        r"\b(único[s]?|unico[s]?|distinct|valores únicos|unique|diferentes?)\b",
    ],
    "COLUMNS": [
        r"\b(coluna[s]?|campo[s]?|atributo[s]?|column[s]?|field[s]?|quais colunas|quais campos)\b",
    ],
}

# Padrões para extração de operadores de comparação
OPERATOR_PATTERNS = [
    (r"\bmenor que\b|\bmenor do que\b|\babaixo de\b|\bless than\b|< ?(\d)", "lt"),
    (r"\bmenor ou igual\b|\bat[eé] ?(\d)|<= ?(\d)", "lte"),
    (r"\bmaior que\b|\bmaior do que\b|\bacima de\b|\bgreater than\b|> ?(\d)", "gt"),
    (r"\bmaior ou igual\b|\bpelo menos\b|>= ?(\d)", "gte"),
    (r"\bdiferente de\b|\bnão é\b|\bnot equal\b|\b!= ?", "ne"),
    (r"\bcontém?\b|\bcontendo\b|\bcom o nome\b|\bcontains?\b", "contains"),
    (r"\biguala?[- ]?se?\b|\bé igual\b|\bigual a\b|\bequals?\b|\b= ?", "eq"),
]

# Padrões para extração de valores numéricos
NUMBER_PATTERN = re.compile(r"[-+]?\d[\d.,]*")

# Tipo de gráfico por palavra-chave
CHART_TYPE_MAP = {
    "barra": "bar", "barras": "bar", "bar": "bar",
    "pizza": "pie", "pie": "pie", "torta": "pie",
    "linha": "line", "linhas": "line", "line": "line",
    "scatter": "scatter", "dispersão": "scatter",
    "histograma": "bar",
}


def interpret_question(question: str, df: pd.DataFrame) -> dict:
    """
    Interpreta uma pergunta em linguagem natural e retorna parâmetros estruturados.
    Retorna dict com: intent, params, original_question
    """
    q = question.lower().strip()

    # Detecta intenção principal
    intent = _detect_intent(q)

    # Extrai parâmetros específicos da intenção
    params = _extract_params(q, intent, df)

    return {
        "intent": intent,
        "params": params,
        "original_question": question,
    }


def _detect_intent(q: str) -> str:
    """
    Detecta a intenção principal da pergunta usando regex.
    Retorna a intenção com maior score de matches.
    """
    scores = {}

    for intent, patterns in INTENT_PATTERNS.items():
        score = 0
        for pattern in patterns:
            matches = re.findall(pattern, q)
            score += len(matches)
        if score > 0:
            scores[intent] = score

    if not scores:
        return "SHOW"  # Default: mostrar dados

    # Prioridades especiais para evitar conflitos
    # Se tem "gráfico" sempre é CHART
    if re.search(r"\b(gráfico|grafico|chart|plot)\b", q):
        return "CHART"

    # Se tem "por" + coluna categórica, tende para GROUPBY
    if re.search(r"\bpor\b", q) and ("COUNT" in scores or "GROUPBY" in scores):
        return "GROUPBY"

    # Se tem número e comparação, tende para FILTER ou COUNT
    has_number = bool(NUMBER_PATTERN.search(q))
    has_comparison = any(re.search(p[0], q) for p in OPERATOR_PATTERNS)

    if has_number and has_comparison:
        if "COUNT" in scores:
            return "COUNT"
        elif "FILTER" in scores:
            return "FILTER"

    return max(scores, key=scores.get)


def _extract_params(q: str, intent: str, df: pd.DataFrame) -> dict:
    """Extrai parâmetros relevantes baseado na intenção detectada."""
    params = {}
    cols = df.columns.tolist()

    # Encontra coluna mencionada na pergunta
    mentioned_col = _find_mentioned_column(q, cols)

    if intent in ["MEAN", "SUM", "MAX", "MIN", "STATS"]:
        params["column"] = mentioned_col

    elif intent in ["COUNT", "FILTER"]:
        # Tenta extrair filtro (col + operador + valor)
        filter_info = _extract_filter(q, cols, df)
        if filter_info:
            params.update(filter_info)
        elif mentioned_col:
            params["filter_col"] = mentioned_col

    elif intent == "GROUPBY":
        params["group_col"] = mentioned_col
        # Verifica se há também uma coluna de agregação
        agg_col = _find_secondary_column(q, cols, mentioned_col)
        if agg_col:
            params["agg_col"] = agg_col
            params["agg_func"] = _detect_agg_func(q)

    elif intent == "SORT":
        params["sort_col"] = mentioned_col
        params["ascending"] = bool(re.search(r"\b(crescente|ascending|menor para maior|asc)\b", q))
        limit_match = re.search(r"\btop\s+(\d+)\b|\bprimeiro[s]?\s+(\d+)\b", q)
        if limit_match:
            params["limit"] = int(limit_match.group(1) or limit_match.group(2))

    elif intent == "CHART":
        chart_type = "bar"
        for kw, ct in CHART_TYPE_MAP.items():
            if kw in q:
                chart_type = ct
                break
        params["chart_type"] = chart_type
        params["group_col"] = mentioned_col
        params["y_col"] = _find_secondary_column(q, cols, mentioned_col)

    elif intent == "SHOW":
        tail = bool(re.search(r"\b(últimos?|ultimos?|last|tail)\b", q))
        params["tail"] = tail
        limit_match = re.search(r"(\d+)\s*(registros?|linhas?|rows?|records?)?", q)
        if limit_match:
            params["limit"] = min(int(limit_match.group(1)), 500)

    elif intent == "UNIQUE":
        params["column"] = mentioned_col

    return params


def _find_mentioned_column(q: str, cols: list[str]) -> Optional[str]:
    """
    Encontra a coluna mais provavelmente mencionada na pergunta.
    Usa score baseado em match de tokens.
    """
    q_tokens = set(re.findall(r"\w+", q))
    best_col = None
    best_score = 0

    for col in cols:
        col_tokens = set(re.findall(r"\w+", col))
        overlap = len(q_tokens & col_tokens)
        # Correspondência exata do nome da coluna na pergunta
        if col in q:
            overlap += 10
        if overlap > best_score:
            best_score = overlap
            best_col = col

    # Aliases comuns em português
    if best_score == 0:
        aliases = {
            "renda": ["renda", "salario", "salário", "receita", "valor", "income"],
            "nome": ["nome", "nome_completo", "pessoa", "beneficiario"],
            "bairro": ["bairro", "localidade", "regiao", "região", "zona"],
            "cidade": ["cidade", "municipio", "município"],
            "idade": ["idade", "anos"],
        }
        for alias_key, alias_list in aliases.items():
            if any(a in q for a in alias_list):
                for col in cols:
                    if any(a in col for a in alias_list):
                        return col

    return best_col


def _find_secondary_column(q: str, cols: list[str], primary: Optional[str]) -> Optional[str]:
    """Encontra uma segunda coluna mencionada (diferente da primária)."""
    q_tokens = set(re.findall(r"\w+", q))
    for col in cols:
        if col == primary:
            continue
        col_tokens = set(re.findall(r"\w+", col))
        if q_tokens & col_tokens:
            return col
    return None


def _extract_filter(q: str, cols: list[str], df: pd.DataFrame) -> Optional[dict]:
    """
    Extrai tupla (coluna, operador, valor) da pergunta.
    Retorna None se não conseguir extrair.
    """
    # Encontra operador
    detected_op = "eq"
    for pattern, op in OPERATOR_PATTERNS:
        if re.search(pattern, q):
            detected_op = op
            break

    # Encontra valor numérico
    numbers = NUMBER_PATTERN.findall(q)
    if not numbers:
        # Tenta encontrar valor textual entre aspas
        text_match = re.search(r"['\"]([^'\"]+)['\"]", q)
        if text_match:
            val = text_match.group(1)
        else:
            return None
    else:
        val_str = numbers[-1].replace(",", ".")
        try:
            val = float(val_str) if "." in val_str else int(val_str)
        except ValueError:
            return None

    # Encontra coluna
    col = _find_mentioned_column(q, cols)

    if col and val is not None:
        return {"filter_col": col, "filter_val": val, "filter_op": detected_op}

    return None


def _detect_agg_func(q: str) -> str:
    """Detecta função de agregação na pergunta."""
    if re.search(r"\b(média|media|mean|average|avg)\b", q):
        return "mean"
    if re.search(r"\b(soma|total|sum)\b", q):
        return "sum"
    if re.search(r"\b(máximo|maximo|max|maior)\b", q):
        return "max"
    if re.search(r"\b(mínimo|minimo|min|menor)\b", q):
        return "min"
    return "count"


async def process_question(question: str, df: pd.DataFrame) -> QueryResult:
    """
    Ponto de entrada principal do agente.
    Interpreta a pergunta e executa a consulta no DataFrame.
    """
    # Interpreta intenção
    interpretation = interpret_question(question, df)
    intent = interpretation["intent"]
    params = interpretation["params"]

    # Despacha para o executor correto
    dispatch = {
        "COUNT": execute_count,
        "MEAN": execute_mean,
        "SUM": execute_sum,
        "MAX": execute_max,
        "MIN": execute_min,
        "FILTER": execute_filter,
        "GROUPBY": execute_groupby,
        "SORT": execute_sort,
        "STATS": execute_stats,
        "CHART": execute_chart,
        "SHOW": execute_show,
        "UNIQUE": execute_unique,
        "COLUMNS": execute_columns,
    }

    executor = dispatch.get(intent, execute_show)
    result = executor(df, params)

    # Garante que o intent seja propagado
    if result.intent == "UNKNOWN":
        result.intent = intent

    return result


async def process_with_llm(question: str, df: pd.DataFrame, api_key: str) -> QueryResult:
    """
    Versão avançada: usa a API da Anthropic para interpretação semântica.
    Utiliza o resultado como parâmetros para o query_engine.
    Ativado quando ANTHROPIC_API_KEY está definida.
    """
    cols_info = []
    for col in df.columns:
        sample = df[col].dropna().head(3).tolist()
        cols_info.append(f"  - {col} (tipo: {df[col].dtype}, exemplos: {sample})")

    system_prompt = """Você é um assistente especializado em análise de dados.
Analise a pergunta do usuário sobre uma planilha e retorne APENAS um JSON com:
{
  "intent": "COUNT|MEAN|SUM|MAX|MIN|FILTER|GROUPBY|SORT|STATS|CHART|SHOW|UNIQUE|COLUMNS",
  "params": {
    "column": "nome_da_coluna",
    "filter_col": "coluna_para_filtrar",
    "filter_val": valor_numerico_ou_texto,
    "filter_op": "eq|ne|lt|lte|gt|gte|contains",
    "group_col": "coluna_para_agrupar",
    "agg_col": "coluna_para_agregar",
    "agg_func": "count|mean|sum|max|min",
    "sort_col": "coluna_para_ordenar",
    "ascending": false,
    "chart_type": "bar|pie|line",
    "limit": 20
  }
}
Use APENAS os parâmetros relevantes para a intenção. Normalize nomes de colunas para o formato real da planilha."""

    user_msg = f"""Pergunta: "{question}"

Colunas disponíveis na planilha:
{chr(10).join(cols_info)}

Retorne apenas o JSON, sem explicações."""

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": "claude-haiku-4-5-20251001",
                    "max_tokens": 500,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_msg}],
                },
            )
            data = response.json()
            content = data["content"][0]["text"].strip()

            # Remove possíveis backticks de markdown
            content = re.sub(r"```json\s*|\s*```", "", content).strip()
            parsed = json.loads(content)

            intent = parsed.get("intent", "SHOW")
            params = parsed.get("params", {})

            dispatch = {
                "COUNT": execute_count, "MEAN": execute_mean, "SUM": execute_sum,
                "MAX": execute_max, "MIN": execute_min, "FILTER": execute_filter,
                "GROUPBY": execute_groupby, "SORT": execute_sort, "STATS": execute_stats,
                "CHART": execute_chart, "SHOW": execute_show, "UNIQUE": execute_unique,
                "COLUMNS": execute_columns,
            }
            executor = dispatch.get(intent, execute_show)
            result = executor(df, params)
            result.intent = intent
            return result

    except Exception as e:
        # Fallback para modo local se API falhar
        return await process_question(question, df)
