"""
database.py - Configuração do banco de dados SQLite com SQLAlchemy async.
Gerencia a conexão, sessões e inicialização das tabelas.
"""

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
import os

# Caminho absoluto do banco de dados SQLite
# No Render.com usa /data (disco persistente); localmente usa pasta do projeto
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.exists("/data"):
    DB_PATH = "/data/excel_agent.db"
else:
    DB_PATH = os.path.join(BASE_DIR, "excel_agent.db")
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

# Engine assíncrona
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)

# Factory de sessões assíncronas
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Classe base para todos os modelos ORM."""
    pass


async def init_db():
    """Cria todas as tabelas no banco de dados se não existirem."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    """Dependency injector que fornece uma sessão de banco de dados."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
