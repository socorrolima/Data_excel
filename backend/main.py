"""
main.py - Aplicação principal FastAPI do Excel Data Agent.
Define todas as rotas REST, gerencia uploads, consultas e histórico.
"""

import os
import sys
import json
import time
import uuid
import shutil
from pathlib import Path
from typing import Optional
from datetime import datetime

# Adiciona o diretório raiz ao path para imports relativos
ROOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT_DIR))

from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from backend.database import init_db, get_db, AsyncSessionLocal
from backend.models import Spreadsheet, QueryHistory
from backend.excel_service import (
    validate_file, load_spreadsheet, get_dataframe,
    get_all_sheets, reload_from_disk, dataframe_to_json, get_descriptive_stats
)
from backend.ai_agent import process_question, process_with_llm

# ─── Configuração da Aplicação ───────────────────────────────────────────────

BASE_DIR = ROOT_DIR
FRONTEND_DIR = BASE_DIR / "frontend"

# No Render.com usa /data (disco persistente); localmente usa pasta do projeto
if os.path.exists("/data"):
    UPLOADS_DIR = Path("/data/uploads")
    RESULTS_DIR = Path("/data/results")
else:
    UPLOADS_DIR = BASE_DIR / "uploads"
    RESULTS_DIR = BASE_DIR / "results"

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

app = FastAPI(
    title="Excel Data Agent",
    description="Plataforma inteligente de análise de planilhas Excel via linguagem natural.",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# CORS para desenvolvimento
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve arquivos estáticos do frontend
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ─── Schemas Pydantic ────────────────────────────────────────────────────────

class QuestionRequest(BaseModel):
    question: str
    sheet_name: Optional[str] = None
    use_ai: bool = True  # True = usa API Anthropic se disponível


class SheetChangeRequest(BaseModel):
    sheet_name: str


# ─── Eventos de Startup ──────────────────────────────────────────────────────

@app.on_event("startup")
async def startup_event():
    """Inicializa o banco de dados e recarrega planilhas em cache."""
    await init_db()
    print("✅ Banco de dados inicializado")

    # Recarrega planilhas do disco para o cache em memória
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Spreadsheet))
        spreadsheets = result.scalars().all()
        for s in spreadsheets:
            if os.path.exists(s.file_path):
                ok = reload_from_disk(s.file_path, s.id)
                if ok:
                    print(f"  Planilha recarregada: {s.original_name}")


# ─── Rotas de Interface ──────────────────────────────────────────────────────

@app.get("/")
async def serve_index():
    """Serve a página principal do frontend."""
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "Excel Data Agent API v1.0 - Acesse /api/docs para a documentação"}


@app.get("/chat")
async def serve_chat():
    """Serve a página de chat."""
    chat_path = FRONTEND_DIR / "chat.html"
    if chat_path.exists():
        return FileResponse(str(chat_path))
    return {"message": "Página de chat não encontrada"}


# ─── Rotas de Planilhas ──────────────────────────────────────────────────────

@app.post("/api/upload")
async def upload_spreadsheet(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """
    Recebe upload de planilha Excel, valida, salva e processa metadados.
    Retorna ID da planilha e informações das colunas detectadas.
    """
    # Validação
    content = await file.read()
    file_size = len(content)
    valid, error_msg = validate_file(file.filename, file_size)
    if not valid:
        raise HTTPException(status_code=400, detail=error_msg)

    # Gera nome único para evitar colisões
    ext = Path(file.filename).suffix.lower()
    unique_filename = f"{uuid.uuid4().hex}{ext}"
    file_path = UPLOADS_DIR / unique_filename

    # Salva o arquivo
    with open(file_path, "wb") as f:
        f.write(content)

    # Processa o Excel
    result = load_spreadsheet(str(file_path), -1)  # -1 temporário
    if not result["success"]:
        os.remove(file_path)
        raise HTTPException(status_code=422, detail=f"Erro ao processar planilha: {result['error']}")

    # Persiste no banco
    spreadsheet = Spreadsheet(
        filename=unique_filename,
        original_name=file.filename,
        file_path=str(file_path),
        file_size=file_size,
        sheet_names=json.dumps(result["sheet_names"]),
        columns_info=json.dumps(result["columns_info"]),
        row_count=result["row_count"],
        active_sheet=result["active_sheet"],
    )
    db.add(spreadsheet)
    await db.flush()
    await db.refresh(spreadsheet)

    # Recarrega com o ID real
    load_spreadsheet(str(file_path), spreadsheet.id)

    return {
        "id": spreadsheet.id,
        "filename": file.filename,
        "sheet_names": result["sheet_names"],
        "active_sheet": result["active_sheet"],
        "row_count": result["row_count"],
        "columns": result["columns_info"],
        "file_size_kb": round(file_size / 1024, 1),
        "created_at": spreadsheet.created_at.isoformat(),
    }


@app.get("/api/spreadsheets")
async def list_spreadsheets(db: AsyncSession = Depends(get_db)):
    """Lista todas as planilhas enviadas."""
    result = await db.execute(
        select(Spreadsheet).order_by(desc(Spreadsheet.created_at))
    )
    spreadsheets = result.scalars().all()

    return [
        {
            "id": s.id,
            "filename": s.original_name,
            "row_count": s.row_count,
            "active_sheet": s.active_sheet,
            "sheet_names": json.loads(s.sheet_names) if s.sheet_names else [],
            "created_at": s.created_at.isoformat(),
            "file_size_kb": round(s.file_size / 1024, 1),
        }
        for s in spreadsheets
    ]


@app.get("/api/spreadsheets/{spreadsheet_id}")
async def get_spreadsheet(spreadsheet_id: int, db: AsyncSession = Depends(get_db)):
    """Retorna detalhes de uma planilha específica."""
    s = await _get_spreadsheet_or_404(spreadsheet_id, db)

    # Garante que está em cache
    df = get_dataframe(spreadsheet_id, s.active_sheet)
    if df is None:
        reload_from_disk(s.file_path, spreadsheet_id)
        df = get_dataframe(spreadsheet_id, s.active_sheet)

    stats = get_descriptive_stats(df) if df is not None else {}

    return {
        "id": s.id,
        "filename": s.original_name,
        "row_count": s.row_count,
        "active_sheet": s.active_sheet,
        "sheet_names": json.loads(s.sheet_names) if s.sheet_names else [],
        "columns": json.loads(s.columns_info) if s.columns_info else [],
        "stats": stats,
        "created_at": s.created_at.isoformat(),
    }


@app.post("/api/spreadsheets/{spreadsheet_id}/sheet")
async def change_active_sheet(
    spreadsheet_id: int,
    request: SheetChangeRequest,
    db: AsyncSession = Depends(get_db),
):
    """Muda a aba ativa de uma planilha."""
    s = await _get_spreadsheet_or_404(spreadsheet_id, db)
    sheet_names = json.loads(s.sheet_names) if s.sheet_names else []

    if request.sheet_name not in sheet_names:
        raise HTTPException(status_code=400, detail=f"Aba '{request.sheet_name}' não encontrada")

    df = get_dataframe(spreadsheet_id, request.sheet_name)
    if df is None:
        reload_from_disk(s.file_path, spreadsheet_id)
        df = get_dataframe(spreadsheet_id, request.sheet_name)

    from backend.excel_service import _get_columns_info
    cols = _get_columns_info(df)

    s.active_sheet = request.sheet_name
    s.columns_info = json.dumps(cols)
    s.row_count = len(df)

    return {
        "active_sheet": request.sheet_name,
        "row_count": len(df),
        "columns": cols,
    }


@app.delete("/api/spreadsheets/{spreadsheet_id}")
async def delete_spreadsheet(spreadsheet_id: int, db: AsyncSession = Depends(get_db)):
    """Remove uma planilha e todos os seus dados."""
    s = await _get_spreadsheet_or_404(spreadsheet_id, db)

    # Remove arquivo físico
    if os.path.exists(s.file_path):
        os.remove(s.file_path)

    await db.delete(s)
    return {"message": "Planilha removida com sucesso"}


# ─── Rotas de Consulta (Chat) ────────────────────────────────────────────────

@app.post("/api/spreadsheets/{spreadsheet_id}/query")
async def query_spreadsheet(
    spreadsheet_id: int,
    request: QuestionRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Recebe uma pergunta em linguagem natural e retorna a resposta.
    Ponto central do sistema: integra o agente de IA com o query engine.
    """
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Pergunta não pode ser vazia")

    s = await _get_spreadsheet_or_404(spreadsheet_id, db)

    # Carrega DataFrame
    df = get_dataframe(spreadsheet_id, request.sheet_name or s.active_sheet)
    if df is None:
        ok = reload_from_disk(s.file_path, spreadsheet_id)
        if not ok:
            raise HTTPException(status_code=500, detail="Erro ao carregar planilha do disco")
        df = get_dataframe(spreadsheet_id, request.sheet_name or s.active_sheet)

    # Processa pergunta
    start_time = time.time()
    try:
        if request.use_ai and ANTHROPIC_API_KEY:
            result = await process_with_llm(request.question, df, ANTHROPIC_API_KEY)
        else:
            result = await process_question(request.question, df)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao processar pergunta: {str(e)}")

    exec_time = (time.time() - start_time) * 1000  # ms

    # Persiste no histórico
    history_entry = QueryHistory(
        spreadsheet_id=spreadsheet_id,
        question=request.question,
        interpreted_intent=result.intent,
        generated_code=result.code,
        answer_text=result.answer_text,
        answer_data=json.dumps(result.data) if result.data else None,
        chart_data=json.dumps(result.chart_data) if result.chart_data else None,
        has_chart=result.chart_data is not None,
        execution_time_ms=exec_time,
        error=result.error,
    )
    db.add(history_entry)
    await db.flush()

    return {
        "id": history_entry.id,
        "question": request.question,
        "answer_text": result.answer_text,
        "data": result.data,
        "chart_data": result.chart_data,
        "has_chart": result.chart_data is not None,
        "has_table": len(result.data) > 0,
        "intent": result.intent,
        "code": result.code,
        "execution_time_ms": round(exec_time, 1),
        "error": result.error,
        "timestamp": history_entry.created_at.isoformat(),
    }


@app.get("/api/spreadsheets/{spreadsheet_id}/history")
async def get_query_history(
    spreadsheet_id: int,
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Retorna o histórico de consultas de uma planilha."""
    await _get_spreadsheet_or_404(spreadsheet_id, db)

    result = await db.execute(
        select(QueryHistory)
        .where(QueryHistory.spreadsheet_id == spreadsheet_id)
        .order_by(desc(QueryHistory.created_at))
        .limit(limit)
    )
    queries = result.scalars().all()

    return [
        {
            "id": q.id,
            "question": q.question,
            "answer_text": q.answer_text,
            "intent": q.interpreted_intent,
            "has_chart": q.has_chart,
            "has_table": bool(q.answer_data),
            "execution_time_ms": q.execution_time_ms,
            "created_at": q.created_at.isoformat(),
        }
        for q in queries
    ]


@app.get("/api/spreadsheets/{spreadsheet_id}/data")
async def get_spreadsheet_data(
    spreadsheet_id: int,
    sheet: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Retorna dados paginados de uma planilha."""
    s = await _get_spreadsheet_or_404(spreadsheet_id, db)
    df = get_dataframe(spreadsheet_id, sheet or s.active_sheet)

    if df is None:
        raise HTTPException(status_code=404, detail="Dados não encontrados em cache")

    total = len(df)
    start = (page - 1) * page_size
    end = start + page_size
    page_df = df.iloc[start:end]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
        "columns": df.columns.tolist(),
        "data": dataframe_to_json(page_df),
    }


@app.get("/api/spreadsheets/{spreadsheet_id}/export")
async def export_results(
    spreadsheet_id: int,
    query_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
):
    """Exporta resultados de uma consulta como CSV."""
    s = await _get_spreadsheet_or_404(spreadsheet_id, db)

    if query_id:
        result = await db.execute(
            select(QueryHistory).where(
                QueryHistory.id == query_id,
                QueryHistory.spreadsheet_id == spreadsheet_id,
            )
        )
        q = result.scalar_one_or_none()
        if not q or not q.answer_data:
            raise HTTPException(status_code=404, detail="Consulta não encontrada ou sem dados")

        import io
        import pandas as pd
        data = json.loads(q.answer_data)
        df = pd.DataFrame(data)
        csv_content = df.to_csv(index=False)

        from fastapi.responses import Response
        return Response(
            content=csv_content,
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=resultado_{query_id}.csv"},
        )
    else:
        # Exporta planilha completa
        df = get_dataframe(spreadsheet_id, s.active_sheet)
        if df is None:
            raise HTTPException(status_code=404, detail="Dados não disponíveis")

        csv_content = df.to_csv(index=False)
        from fastapi.responses import Response
        return Response(
            content=csv_content,
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={s.original_name.replace('.xlsx', '')}.csv"},
        )


# ─── Rotas de Status ─────────────────────────────────────────────────────────

@app.get("/api/health")
async def health_check():
    """Verifica o status da aplicação."""
    return {
        "status": "ok",
        "version": "1.0.0",
        "ai_mode": "anthropic" if ANTHROPIC_API_KEY else "local",
        "timestamp": datetime.utcnow().isoformat(),
    }


# ─── Helper ──────────────────────────────────────────────────────────────────

async def _get_spreadsheet_or_404(spreadsheet_id: int, db: AsyncSession) -> Spreadsheet:
    """Busca uma planilha ou lança 404."""
    result = await db.execute(select(Spreadsheet).where(Spreadsheet.id == spreadsheet_id))
    s = result.scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail=f"Planilha #{spreadsheet_id} não encontrada")
    return s


# ─── Ponto de Entrada ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
