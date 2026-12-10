import json
from datetime import date
from typing import Any, Dict, List, Optional
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import models
from database import engine, get_db
from seed_db import popola_ricette_da_json
from solver import calcola_lista_spesa_differenziale, genera_piano_settimanale
from users_service import router as users_router

# Crea automaticamente tutte le tabelle su PostgreSQL se non esistono ancora
models.Base.metadata.create_all(bind=engine)

# Popola la tabella 'recipes' da seed_recipes.json se è ancora vuota
with Session(bind=engine) as _db_init:
    popola_ricette_da_json(_db_init)

app = FastAPI(title="DietHelper AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cache in memoria dell'ultimo piano settimanale generato per ricalcolare GET /spesa in tempo reale
ULTIMO_PIANO_CACHE: Dict[str, Any] = {}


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


class PianoGeneraRequest(BaseModel):
    target_kcal_giornaliero: Optional[float] = Field(default=None, gt=500, le=6000)
    allergeni_extra: Optional[List[str]] = Field(default=None)
    num_persone: Optional[int] = Field(default=None, ge=1, le=20)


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


def _prepara_contesto_db(db: Session) -> Dict[str, Any]:
    """Estrae ricette, dispensa (con scadenza PAO) e profili famiglia da PostgreSQL."""
    # 1. Ricette certificate dal DB
    ricette_db = db.query(models.Recipe).order_by(models.Recipe.id.asc()).all()
    ricette_formattate: List[Dict[str, Any]] = []
    for r in ricette_db:
        ing = json.loads(r.ingredienti) if isinstance(r.ingredienti, str) else (r.ingredienti or [])
        allg = json.loads(r.allergeni) if isinstance(r.allergeni, str) else (r.allergeni or [])
        ricette_formattate.append(
            {
                "id": f"rec_{r.id:03d}",
                "db_id": r.id,
                "nome": r.titolo,
                "categoria": r.categoria,
                "kcal": r.calorie,
                "macro": {
                    "proteine_g": r.proteine_g,
                    "carboidrati_g": r.carboidrati_g,
                    "grassi_g": r.grassi_g,
                },
                "allergeni": allg,
                "ingredienti": ing,
            }
        )

    # 2. Dispensa attuale con scadenza effettiva E_eff
    items_db = db.query(models.InventoryItem).all()
    dispensa_formattata = [
        {
            "id": item.id,
            "nome": item.nome,
            "quantita": item.quantita,
            "unita": item.unita,
            "scadenza": item.scadenza_effettiva.isoformat(),
        }
        for item in items_db
    ]

    # 3. Profili famiglia (TDEE medio e unione di tutti gli allergeni)
    utenti_db = db.query(models.User).all()
    num_persone = len(utenti_db) if utenti_db else 1
    if utenti_db:
        tdee_lista = [
            float(
                getattr(u, "tdee", None)
                or getattr(u, "tdee_kcal", None)
                or getattr(u, "fabbisogno_calorico", None)
                or 1800.0
            )
            for u in utenti_db
        ]
        target_kcal = round(sum(tdee_lista) / len(tdee_lista), 1)
    else:
        target_kcal = 1800.0

    allergeni_famiglia: List[str] = []
    for u in utenti_db:
        raw_all = getattr(u, "allergeni", None)
        if isinstance(raw_all, str):
            try:
                raw_all = json.loads(raw_all)
            except Exception:
                raw_all = [a.strip() for a in raw_all.split(",") if a.strip()]
        if isinstance(raw_all, list):
            for a in raw_all:
                if a and a not in allergeni_famiglia:
                    allergeni_famiglia.append(a)

    return {
        "ricette": ricette_formattate,
        "dispensa": dispensa_formattata,
        "target_kcal": target_kcal,
        "allergeni_famiglia": allergeni_famiglia,
        "num_persone": num_persone,
    }


@app.get("/")
def home():
    return {"stato": "Online", "progetto": "DietHelper AI", "database": "PostgreSQL Connected"}


# --- Endpoint Dispensa & WasteLog (Fase 1 & 2) ---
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
    """Sposta un alimento scaduto dalla dispensa alla tabella WasteLog (registro sprechi)."""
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


# --- Endpoint Fase 3: Ricette, Piano Settimanale OR-Tools & Lista Spesa ---
@app.get("/ricette", tags=["Piano & Spesa"])
def lista_ricette(db: Session = Depends(get_db)):
    """Restituisce le ricette certificate salvate su PostgreSQL."""
    ricette = db.query(models.Recipe).order_by(models.Recipe.id.asc()).all()
    return {
        "totale": len(ricette),
        "ricette": [
            {
                "id": r.id,
                "titolo": r.titolo,
                "categoria": r.categoria,
                "calorie": r.calorie,
                "allergeni": json.loads(r.allergeni) if isinstance(r.allergeni, str) else r.allergeni,
            }
            for r in ricette
        ],
    }


@app.post("/piano/genera", tags=["Piano & Spesa"])
def genera_piano(payload: Optional[PianoGeneraRequest] = None, db: Session = Depends(get_db)):
    """
    Genera il menu settimanale (21 pasti) tramite Google OR-Tools leggendo
    ricette, dispensa (con PAO) e allergeni da PostgreSQL. Target tempo: < 800 ms.
    """
    ctx = _prepara_contesto_db(db)

    target_kcal = (
        payload.target_kcal_giornaliero
        if (payload and payload.target_kcal_giornaliero is not None)
        else ctx["target_kcal"]
    )
    num_persone = (
        payload.num_persone
        if (payload and payload.num_persone is not None)
        else ctx["num_persone"]
    )
    allergeni = list(ctx["allergeni_famiglia"])
    if payload and payload.allergeni_extra:
        for a in payload.allergeni_extra:
            if a not in allergeni:
                allergeni.append(a)

    try:
        risultato = genera_piano_settimanale(
            target_kcal_giornaliero=target_kcal,
            allergeni_famiglia=allergeni,
            dispensa=ctx["dispensa"],
            num_persone=num_persone,
            ricette_custom=ctx["ricette"] if ctx["ricette"] else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    ULTIMO_PIANO_CACHE["piano_settimanale"] = risultato["piano_settimanale"]
    ULTIMO_PIANO_CACHE["num_persone"] = num_persone
    return risultato


@app.get("/spesa", tags=["Piano & Spesa"])
def get_lista_spesa(db: Session = Depends(get_db)):
    """
    Restituisce la Lista della Spesa Differenziale aggiornata rispetto alla
    dispensa attuale su PostgreSQL e arrotondata alle confezioni commerciali.
    """
    ctx = _prepara_contesto_db(db)

    if "piano_settimanale" not in ULTIMO_PIANO_CACHE:
        risultato = genera_piano_settimanale(
            target_kcal_giornaliero=ctx["target_kcal"],
            allergeni_famiglia=ctx["allergeni_famiglia"],
            dispensa=ctx["dispensa"],
            num_persone=ctx["num_persone"],
            ricette_custom=ctx["ricette"] if ctx["ricette"] else None,
        )
        ULTIMO_PIANO_CACHE["piano_settimanale"] = risultato["piano_settimanale"]
        ULTIMO_PIANO_CACHE["num_persone"] = ctx["num_persone"]

    num_persone = ULTIMO_PIANO_CACHE.get("num_persone", ctx["num_persone"])
    lista_spesa = calcola_lista_spesa_differenziale(
        piano_settimanale=ULTIMO_PIANO_CACHE["piano_settimanale"],
        dispensa=ctx["dispensa"],
        num_persone=num_persone,
    )

    return {
        "totale_articoli": len(lista_spesa),
        "num_persone": num_persone,
        "lista_spesa": lista_spesa,
    }


# Rotte Membro 2: Profilo Famiglia & Calcolo TDEE
app.include_router(users_router)