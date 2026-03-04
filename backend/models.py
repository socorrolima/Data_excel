"""
models.py - Modelos ORM do SQLAlchemy.
Define as entidades persistidas: planilhas enviadas e histórico de consultas.
"""

from sqlalchemy import String, Integer, DateTime, Text, Float, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from backend.database import Base


class Spreadsheet(Base):
    """
    Representa uma planilha Excel enviada pelo usuário.
    Armazena metadados: nome, caminho, colunas detectadas, etc.
    """
    __tablename__ = "spreadsheets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sheet_names: Mapped[str] = mapped_column(Text, nullable=True)       # JSON string com nomes das abas
    columns_info: Mapped[str] = mapped_column(Text, nullable=True)      # JSON com info das colunas
    row_count: Mapped[int] = mapped_column(Integer, nullable=True)
    active_sheet: Mapped[str] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relacionamento com histórico de consultas
    queries: Mapped[list["QueryHistory"]] = relationship("QueryHistory", back_populates="spreadsheet", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Spreadsheet id={self.id} name={self.original_name}>"


class QueryHistory(Base):
    """
    Registra cada pergunta feita pelo usuário e a resposta gerada.
    Permite auditoria e histórico de interações.
    """
    __tablename__ = "query_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    spreadsheet_id: Mapped[int] = mapped_column(Integer, ForeignKey("spreadsheets.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    interpreted_intent: Mapped[str] = mapped_column(String(100), nullable=True)  # ex: COUNT, MEAN, FILTER
    generated_code: Mapped[str] = mapped_column(Text, nullable=True)             # código pandas gerado
    answer_text: Mapped[str] = mapped_column(Text, nullable=True)                # resposta em linguagem natural
    answer_data: Mapped[str] = mapped_column(Text, nullable=True)                # JSON com dados tabulares
    chart_data: Mapped[str] = mapped_column(Text, nullable=True)                 # JSON com dados do gráfico
    has_chart: Mapped[bool] = mapped_column(default=False)
    execution_time_ms: Mapped[float] = mapped_column(Float, nullable=True)
    error: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relacionamento inverso
    spreadsheet: Mapped["Spreadsheet"] = relationship("Spreadsheet", back_populates="queries")

    def __repr__(self):
        return f"<QueryHistory id={self.id} intent={self.interpreted_intent}>"
