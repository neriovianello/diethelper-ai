from datetime import date, timedelta
from sqlalchemy import Boolean, Column, Date, Float, Integer, JSON, String
from database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key = true, index = true)
    nome = Column (String(100), nullable = False)
    sesso = Column (String(1), nullable = False)
    peso_kg = Column (Float, nullable = False)
    altezza_cm = Column (Float, nullable = False)
    eta = Column (Integer , nullable = False)
    livello_attivita = Column (String(30) , nullable = False)
    pal = Column (Float, nullable = False)
    bmr_kcal = Column (Float , nullable = False)
    tdee_kcal = Column (Float, nullable = False)
    proteine_g = Column (Float, nullable = False)
    carboidrati_g = Column (Float, nullable= False)
    grassi_g = Column (Float, nullable = False)
    allergeni = Column (JSON, nullable = False)

    