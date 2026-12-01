from datetime import date, timedelta
from typing import List
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import models
from database import engine, get_db
from users_service import router as users_router

# Crea automaticamente tutte le tabelle su PostgreSQL se non esistono ancora
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="DietHelper AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Schemi Pydantic per validazione Input/Output ---
class DispensaCreate(BaseModel):
    nome: str = Field(..., min_length=1, max_length=150)
    quantita: float = Field(..., gt=0)
    unita: str = Field(..., pattern="^(g|ml|pz)$")
    scadenza: date
    pao_giorni: int = Field(default=5, ge=1, le=365)


class DispensaResponse(BaseModel):
    id: int
    nome: str
    quantita: float
    unita: str
    scadenza: str
    aperta: bool
    pao_giorni: int
    version: int


class WasteLogResponse(BaseModel):
    id: int
    nome: str
    quantita: float
    unita: str
    scadenza_effettiva: str
    data_spreco: str
    motivo: str


def _item_to_response(item: models.InventoryItem) -> DispensaResponse:
    return DispensaResponse(
        id=item.id,
        nome=item.nome,
        quantita=item.quantita,
        unita=item.unita,
        scadenza=item.scadenza_effettiva.isoformat(),
        aperta=item.aperta,
        pao_giorni=item.pao_giorni,
        version=item.version,
    )


@app.get("/")
def home():
    return {"stato": "Online", "progetto": "DietHelper AI", "database": "PostgreSQL Connected"}


@app.get("/dispensa", response_model=List[DispensaResponse])
def get_dispensa(db: Session = Depends(get_db)):
    """Restituisce gli alimenti in dispensa ordinati per data di scadenza effettiva."""
    items = (
        db.query(models.InventoryItem)
        .order_by(models.InventoryItem.scadenza_effettiva.asc(), models.InventoryItem.id.asc())
        .all()
    )
    return [_item_to_response(item) for item in items]


@app.post("/dispensa", response_model=DispensaResponse, status_code=status.HTTP_200_OK)
def aggiungi_alimento(payload: DispensaCreate, db: Session = Depends(get_db)):
    """Inserisce un nuovo alimento sigillato nella dispensa."""
    nuovo_item = models.InventoryItem(
        nome=payload.nome.strip(),
        quantita=payload.quantita,
        unita=payload.unita,
        scadenza_sigillata=payload.scadenza,
        scadenza_effettiva=payload.scadenza,
        pao_giorni=payload.pao_giorni,
        aperta=False,
        opened_date=None,
        version=1,
    )
    db.add(nuovo_item)
    db.commit()
    db.refresh(nuovo_item)
    return _item_to_response(nuovo_item)


@app.patch("/dispensa/{item_id}/apri", response_model=DispensaResponse, status_code=status.HTTP_200_OK)
def apri_confezione(item_id: int, db: Session = Depends(get_db)):
    """
    Segna la confezione come aperta oggi, ricalcola E_eff = min(E_sealed, opened_date + PAO)
    e incrementa la versione per l'Optimistic Locking.
    """
    item = db.query(models.InventoryItem).filter(models.InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alimento con id={item_id} non trovato in dispensa",
        )

    if not item.aperta:
        item.aperta = True
        item.opened_date = date.today()
        item.scadenza_effettiva = item.calcola_scadenza_effettiva()
        item.version += 1
        db.commit()
        db.refresh(item)

    return _item_to_response(item)


@app.delete("/dispensa/{item_id}/spreco", status_code=status.HTTP_200_OK)
def registra_spreco(item_id: int, db: Session = Depends(get_db)):
    """
    Sposta un alimento scaduto dalla dispensa alla tabella WasteLog (registro sprechi).
    """
    item = db.query(models.InventoryItem).filter(models.InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alimento con id={item_id} non trovato in dispensa",
        )

    spreco = models.WasteLog(
        nome=item.nome,
        quantita=item.quantita,
        unita=item.unita,
        scadenza_effettiva=item.scadenza_effettiva,
        data_spreco=date.today(),
        motivo="Alimento scaduto / Spreco segnalato",
    )
    db.add(spreco)
    db.delete(item)
    db.commit()

    return {"messaggio": f"'{spreco.nome}' spostato nel WasteLog", "waste_id": spreco.id}


@app.get("/sprechi", response_model=List[WasteLogResponse])
def lista_sprechi(db: Session = Depends(get_db)):
    """Restituisce lo storico degli alimenti sprecati (tabella WasteLog)."""
    logs = db.query(models.WasteLog).order_by(models.WasteLog.id.desc()).all()
    return [
        WasteLogResponse(
            id=log.id,
            nome=log.nome,
            quantita=log.quantita,
            unita=log.unita,
            scadenza_effettiva=log.scadenza_effettiva.isoformat(),
            data_spreco=log.data_spreco.isoformat(),
            motivo=log.motivo,
        )
        for log in logs
    ]


# Rotte Membro 2: Profilo Famiglia & Calcolo TDEE
app.include_router(users_router)