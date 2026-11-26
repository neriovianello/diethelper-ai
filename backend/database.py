from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

SQLALCHEMY_DATABASE_URL = "postgresql://diethelper:diethelper_pwd@localhost:5432/diethelper_db"

engine = create_engine(SQLALCHEMY_DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

"""get-db: Quando arriva richiesta da Flutter apre una sessione verso il database, la consegna all'endpoint e con il blocco garantisce la connessione venga sempre chiusa """
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

