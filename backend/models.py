from datetime import date, timedelta
from sqlalchemy import Boolean, Column, Date, Float, Integer, JSON, String
from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(100), nullable=False)
    sesso = Column(String(1), nullable=False)
    peso_kg = Column(Float, nullable=False)
    altezza_cm = Column(Float, nullable=False)
    eta = Column(Integer, nullable=False)
    livello_attivita = Column(String(30), nullable=False)
    pal = Column(Float, nullable=False)
    bmr_kcal = Column(Float, nullable=False)
    tdee_kcal = Column(Float, nullable=False)
    proteine_g = Column(Float, nullable=False)
    carboidrati_g = Column(Float, nullable=False)
    grassi_g = Column(Float, nullable=False)
    allergeni = Column(JSON, nullable=False)


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(150), nullable=False)
    quantita = Column(Float, nullable=False)
    unita = Column(String(20), nullable=False)
    scadenza_sigillata = Column(Date, nullable=False)
    scadenza_effettiva = Column(Date, nullable=False)
    pao_giorni = Column(Integer, default=5, nullable=False)
    aperta = Column(Boolean, default=False, nullable=False)
    opened_date = Column(Date, nullable=True)
    version = Column(Integer, default=1, nullable=False)

    # Optimistic Locking reale su PostgreSQL tramite la colonna 'version'
    __mapper_args__ = {"version_id_col": version}

    def calcola_scadenza_effettiva(self) -> date:
        if not self.aperta or self.opened_date is None:
            return self.scadenza_sigillata
        scadenza_pao = self.opened_date + timedelta(days=self.pao_giorni)
        return min(self.scadenza_sigillata, scadenza_pao)


class WasteLog(Base):
    __tablename__ = "waste_logs"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(150), nullable=False)
    quantita = Column(Float, nullable=False)
    unita = Column(String(20), nullable=False)
    scadenza_effettiva = Column(Date, nullable=False)
    data_spreco = Column(Date, default=date.today, nullable=False)
    motivo = Column(
        String(150),
        default="Alimento scaduto / Spreco segnalato",
        nullable=False,
    )


class Recipe(Base):
    __tablename__ = "recipes"

    id = Column(Integer, primary_key=True, index=True)
    titolo = Column(String(200), nullable=False)
    categoria = Column(String(50), nullable=False)
    calorie = Column(Float, nullable=False)
    proteine_g = Column(Float, nullable=False)
    carboidrati_g = Column(Float, nullable=False)
    grassi_g = Column(Float, nullable=False)
    ingredienti = Column(JSON, default=list, nullable=False)
    allergeni = Column(JSON, default=list, nullable=False)