"""
excel_service.py - Serviço de leitura e processamento de planilhas Excel.
Responsável por carregar arquivos Excel, detectar tipos de colunas,
gerar estatísticas descritivas e manter um cache de DataFrames em memória.
"""

import pandas as pd
import numpy as np
import json
import os
from typing import Optional
from pathlib import Path

# Cache em memória para DataFrames (evita re-leitura a cada consulta)
_dataframe_cache: dict[str, dict[str, pd.DataFrame]] = {}

# Limite de tamanho de arquivo: 50MB
MAX_FILE_SIZE = 50 * 1024 * 1024

# Extensões permitidas
ALLOWED_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".xlsb"}


def validate_file(filename: str, file_size: int) -> tuple[bool, str]:
    """
    Valida extensão e tamanho do arquivo antes do processamento.
    Retorna (válido, mensagem_erro).
    """
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return False, f"Extensão '{ext}' não suportada. Use: {', '.join(ALLOWED_EXTENSIONS)}"
    if file_size > MAX_FILE_SIZE:
        return False, f"Arquivo muito grande ({file_size / 1024 / 1024:.1f}MB). Limite: 50MB"
    return True, ""


def load_spreadsheet(file_path: str, spreadsheet_id: int) -> dict:
    """
    Carrega todas as abas de uma planilha Excel em DataFrames.
    Armazena no cache e retorna metadados das abas e colunas.
    """
    try:
        xl = pd.ExcelFile(file_path)
        sheet_names = xl.sheet_names
        dfs = {}

        for sheet in sheet_names:
            df = pd.read_excel(file_path, sheet_name=sheet, engine="openpyxl")
            df = _clean_dataframe(df)
            dfs[sheet] = df

        # Armazena no cache indexado pelo ID da planilha
        cache_key = str(spreadsheet_id)
        _dataframe_cache[cache_key] = dfs

        # Monta metadados da primeira aba por padrão
        first_sheet = sheet_names[0]
        columns_info = _get_columns_info(dfs[first_sheet])

        return {
            "sheet_names": sheet_names,
            "active_sheet": first_sheet,
            "row_count": len(dfs[first_sheet]),
            "columns_info": columns_info,
            "success": True,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def _clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Limpa e normaliza um DataFrame:
    - Remove linhas completamente vazias
    - Normaliza nomes de colunas (minúsculas, sem espaços extras)
    - Tenta inferir tipos numéricos em colunas string
    """
    # Remove linhas totalmente vazias
    df = df.dropna(how="all").reset_index(drop=True)

    # Normaliza nomes de colunas
    df.columns = [
        str(col).strip().lower()
        .replace(" ", "_")
        .replace("/", "_")
        .replace("-", "_")
        .replace("(", "")
        .replace(")", "")
        for col in df.columns
    ]

    # Tenta converter colunas object para numérico quando possível
    for col in df.select_dtypes(include=["object"]).columns:
        try:
            converted = pd.to_numeric(df[col].str.replace(",", "."), errors="coerce")
            if converted.notna().sum() / len(df) > 0.7:  # 70% de valores numéricos válidos
                df[col] = converted
        except Exception:
            pass

    return df


def _get_columns_info(df: pd.DataFrame) -> list[dict]:
    """
    Gera metadados de cada coluna: nome, tipo, valores nulos, exemplos.
    """
    info = []
    for col in df.columns:
        dtype = str(df[col].dtype)
        col_type = "numeric" if df[col].dtype in [np.float64, np.int64, np.float32, np.int32] else "text"
        if "datetime" in dtype:
            col_type = "datetime"
        elif "bool" in dtype:
            col_type = "boolean"

        sample = df[col].dropna().head(3).tolist()
        sample = [str(s) for s in sample]

        null_count = int(df[col].isna().sum())
        unique_count = int(df[col].nunique())

        col_info = {
            "name": col,
            "type": col_type,
            "dtype": dtype,
            "null_count": null_count,
            "unique_count": unique_count,
            "sample_values": sample,
        }

        # Estatísticas extras para colunas numéricas
        if col_type == "numeric":
            col_info.update({
                "min": float(df[col].min()) if df[col].notna().any() else None,
                "max": float(df[col].max()) if df[col].notna().any() else None,
                "mean": float(df[col].mean()) if df[col].notna().any() else None,
            })

        info.append(col_info)
    return info


def get_dataframe(spreadsheet_id: int, sheet_name: Optional[str] = None) -> Optional[pd.DataFrame]:
    """
    Recupera um DataFrame do cache pelo ID da planilha e nome da aba.
    Retorna None se não encontrado.
    """
    cache_key = str(spreadsheet_id)
    if cache_key not in _dataframe_cache:
        return None

    dfs = _dataframe_cache[cache_key]
    if sheet_name and sheet_name in dfs:
        return dfs[sheet_name]

    # Retorna a primeira aba disponível
    return next(iter(dfs.values()))


def get_all_sheets(spreadsheet_id: int) -> dict[str, pd.DataFrame]:
    """Retorna todas as abas de uma planilha do cache."""
    cache_key = str(spreadsheet_id)
    return _dataframe_cache.get(cache_key, {})


def reload_from_disk(file_path: str, spreadsheet_id: int) -> bool:
    """
    Recarrega uma planilha do disco para o cache.
    Útil quando o servidor reinicia e o cache é perdido.
    """
    result = load_spreadsheet(file_path, spreadsheet_id)
    return result.get("success", False)


def get_descriptive_stats(df: pd.DataFrame) -> dict:
    """
    Gera estatísticas descritivas completas para colunas numéricas.
    """
    numeric_cols = df.select_dtypes(include=[np.number]).columns
    if len(numeric_cols) == 0:
        return {}

    stats = df[numeric_cols].describe().to_dict()

    # Converte numpy types para Python nativo (necessário para JSON)
    def convert(obj):
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        return obj

    return {col: {k: convert(v) for k, v in vals.items()} for col, vals in stats.items()}


def dataframe_to_json(df: pd.DataFrame, max_rows: int = 500) -> list[dict]:
    """
    Converte um DataFrame para lista de dicionários (serializável em JSON).
    Limita a max_rows para não sobrecarregar a interface.
    """
    if len(df) > max_rows:
        df = df.head(max_rows)

    # Converte tipos numpy para Python nativo
    result = []
    for _, row in df.iterrows():
        record = {}
        for col, val in row.items():
            if pd.isna(val) if not isinstance(val, (list, dict)) else False:
                record[col] = None
            elif isinstance(val, (np.integer,)):
                record[col] = int(val)
            elif isinstance(val, (np.floating,)):
                record[col] = float(val)
            else:
                record[col] = str(val) if not isinstance(val, (int, float, bool, str, type(None))) else val
        result.append(record)
    return result
