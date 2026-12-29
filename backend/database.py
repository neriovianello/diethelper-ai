import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Usa DATABASE_URL se definita nell'ambiente, altrimenti il DB locale su Docker.
# "postgresql+psycopg://" dice esplicitamente a SQLAlchemy di usare il driver psycopg v3.
SQLALCHEMY_DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://diethelper:diethelper_pwd@localhost:5432/diethelper_db",
)

# pool_pre_ping=True controlla che la connessione sia ancora attiva prima di usarla
engine = create_engine(SQLALCHEMY_DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """
    Apre una sessione verso il database quando arriva una richiesta da Flutter
    e garantisce con il blocco finally che la connessione venga sempre chiusa.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()