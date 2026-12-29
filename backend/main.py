import hashlib
import random
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

import models
from ai_safety import (
    SostituzioneRequest,
    SostituzioneResponse,
    esegui_safety_loop_sostituzione,
    normalizza_lista_allergeni,
)
from database import engine, get_db
from redis_cache import (
    get_sostituzione_cache,
    salva_sostituzione_cache,
    verifica_connessione_redis,
)
from seed_db import popola_ricette_da_json
from solver import (
    _scala_ricetta,
    calcola_lista_spesa_differenziale,
    converti_unita,
    genera_piano_settimanale,
    normalizza_allergeni,
    normalizza_nome_ingrediente,
)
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
    target_kcal_giornaliero: Optional[float] = Field(default=None, gt=500, le=15000)


class SostituisciRicettaPianoRequest(BaseModel):
    giorno_numero: int = Field(..., ge=1, le=7)
    categoria: str = Field(..., pattern="^(colazione|pranzo|cena)$")


class IngredienteDaScalare(BaseModel):
    nome: str
    quantita: float
    unita: str = "g"


class CucinaPastoRequest(BaseModel):
    num_persone: int = Field(default=1, ge=1, le=20)
    ingredienti: Optional[List[IngredienteDaScalare]] = Field(default=None)


class ArticoloAcquistato(BaseModel):
    ingrediente: str = Field(..., min_length=1, max_length=150)
    quantita_da_acquistare: float = Field(..., gt=0)
    unita: str = Field(default="g")
    giorni_scadenza: int = Field(default=7, ge=1, le=365)


class SpesaCompletaRequest(BaseModel):
    articoli: Optional[List[ArticoloAcquistato]] = Field(default=None)
    giorni_scadenza_default: int = Field(default=7, ge=1, le=365)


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


def _estrai_allergeni_utenti(utenti_db: List[models.User]) -> List[str]:
    raccolti: List[str] = []
    for u in utenti_db:
        if u.allergeni:
            raccolti.extend(str(a) for a in u.allergeni if a)
    return normalizza_lista_allergeni(raccolti)


def _get_allergeni_famiglia_db(db: Session) -> List[str]:
    utenti_db = db.query(models.User).all()
    return _estrai_allergeni_utenti(utenti_db)


def _invalida_piano_obsoleto(db: Session) -> None:
    """Scarta il piano se è comparso un allergene non considerato quando fu generato."""
    attuali = set(_get_allergeni_famiglia_db(db))
    if not attuali <= set(ULTIMO_PIANO_CACHE.get("allergeni", [])):
        ULTIMO_PIANO_CACHE.clear()


def _prepara_contesto_db(db: Session) -> Dict[str, Any]:
    """Estrae ricette, dispensa (con scadenza PAO) e profili famiglia da PostgreSQL."""
    # Ricette dal DB 
    ricette_db = db.query(models.Recipe).order_by(models.Recipe.id.asc()).all()
    ricette_formattate: List[Dict[str, Any]] = [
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
            "allergeni": r.allergeni or [],
            "ingredienti": r.ingredienti or [],
        }
        for r in ricette_db
    ]

    # Dispensa ordinata per scadenza effettiva
    items_db = (
        db.query(models.InventoryItem)
        .order_by(models.InventoryItem.scadenza_effettiva.asc(), models.InventoryItem.id.asc())
        .all()
    )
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

    # Profili famiglia (somma TDEE e unione allergeni)
    utenti_db = db.query(models.User).all()
    num_persone = len(utenti_db) if utenti_db else 1
    if utenti_db:
        target_kcal = round(sum(float(u.tdee_kcal) for u in utenti_db), 1)
    else:
        target_kcal = 1800.0

    allergeni_famiglia = _estrai_allergeni_utenti(utenti_db)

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


PRODOTTI_SFUSI_FRESCHI = {
    "mela", "mele", "pera", "pere", "banana", "banane", "arancia", "arance",
    "limone", "limoni", "kiwi", "fragole", "mango", "avocado", "frutti di bosco",
    "zucchina", "zucchine", "melanzana", "melanzane", "peperone", "peperoni",
    "pomodoro", "pomodori", "pomodorini", "pomodori ramati", "carota", "carote",
    "patata", "patate", "cipolla", "cipolle", "cetriolo", "cetrioli",
    "broccoli", "cavolo nero", "finocchio", "finocchi", "asparagi",
    "zucca", "fagiolini", "lattuga", "rucola", "spinaci freschi", "prezzemolo",
    "basilico", "funghi champignon",
}

_ESCLUSIONI_SFUSO = (
    "passata", "salsa", "succo", "surgelat", "in scatola", "conserv",
    "cotto", "cotti", "secco", "secchi", "essiccat", "disidratat",
    "confettura", "marmellata", "gnocchi", "pelati", "purea", "crema",
    "spalmabile", "sciroppo", "farina", "olio", "latte", "bevanda",
    "yogurt", "pasta", "pane", "gallette", "biscotti", "torta",
    "pesto", "semi", "in polvere", "vellutata", "zuppa", "minestra",
)


def e_prodotto_sfuso(nome: str) -> bool:
    n = normalizza_nome_ingrediente(nome)
    if any(exc in n for exc in _ESCLUSIONI_SFUSO):
        return False
    if n in PRODOTTI_SFUSI_FRESCHI:
        return True
    return any(re.search(rf"\b{re.escape(p)}\b", n) for p in PRODOTTI_SFUSI_FRESCHI)


# Endpoint Dispensa e WasteLog 
@app.get("/dispensa")
def get_dispensa(db: Session = Depends(get_db)):
    items = (
        db.query(models.InventoryItem)
        .order_by(models.InventoryItem.scadenza_effettiva.asc(), models.InventoryItem.id.asc())
        .all()
    )
    return [
        {
            "id": item.id,
            "nome": item.nome,
            "quantita": item.quantita,
            "unita": item.unita,
            "aperta": item.aperta,
            "scadenza": str(item.scadenza_effettiva),
            "pao_giorni": item.pao_giorni,
            "sfuso": e_prodotto_sfuso(item.nome),
            "version": item.version,
        }
        for item in items
    ]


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
    Segna la confezione come aperta oggi e ricalcola la scadenza effettiva con il PAO.
    Il campo 'version' viene gestito automaticamente dall'Optimistic Locking SQLAlchemy.
    """
    item = db.query(models.InventoryItem).filter(models.InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alimento con id={item_id} non trovato in dispensa",
        )

    if not item.aperta and not e_prodotto_sfuso(item.nome):
        item.aperta = True
        item.opened_date = date.today()
        item.scadenza_effettiva = item.calcola_scadenza_effettiva()
        try:
            db.commit()
            db.refresh(item)
        except StaleDataError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Conflitto concorrente: l'alimento è stato modificato nel frattempo. Riprova.",
            )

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
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conflitto concorrente: l'alimento è già stato modificato o rimosso.",
        )

    return {"messaggio": f"'{spreco.nome}' spostato nel WasteLog", "waste_id": spreco.id}


@app.delete("/dispensa/svuota", status_code=status.HTTP_200_OK)
def svuota_dispensa(db: Session = Depends(get_db)):
    """Elimina tutti gli alimenti attualmente presenti in dispensa."""
    eliminati = db.query(models.InventoryItem).delete()
    db.commit()
    return {
        "stato": "ok",
        "messaggio": f"Dispensa svuotata ({eliminati} articoli rimossi).",
        "articoli_rimossi": eliminati,
    }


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


# Endpoint Ricette, Piano Settimanale OR-Tools e Lista Spesa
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
                "allergeni": r.allergeni or [],
            }
            for r in ricette
        ],
    }


@app.post("/piano/genera", tags=["Piano & Spesa"])
def genera_piano(payload: Optional[PianoGeneraRequest] = None, db: Session = Depends(get_db)):
    """
    Genera il menu settimanale (21 pasti) tramite Google OR-Tools leggendo
    ricette, dispensa (con PAO) e allergeni da PostgreSQL.
    """
    ctx = _prepara_contesto_db(db)

    target_kcal = (
        payload.target_kcal_giornaliero
        if (payload and payload.target_kcal_giornaliero is not None)
        else ctx["target_kcal"]
    )
    num_persone = ctx["num_persone"]
    allergeni = ctx["allergeni_famiglia"]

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
    ULTIMO_PIANO_CACHE["allergeni"] = allergeni
    return risultato


@app.get("/spesa", tags=["Piano & Spesa"])
def get_lista_spesa(db: Session = Depends(get_db)):
    """
    Restituisce la Lista della Spesa Differenziale aggiornata rispetto alla
    dispensa attuale su PostgreSQL e arrotondata alle confezioni commerciali.
    """
    ctx = _prepara_contesto_db(db)
    _invalida_piano_obsoleto(db) 
    if "piano_settimanale" not in ULTIMO_PIANO_CACHE:
        try:
            risultato = genera_piano_settimanale(
                target_kcal_giornaliero=ctx["target_kcal"],
                allergeni_famiglia=ctx["allergeni_famiglia"],
                dispensa=ctx["dispensa"],
                num_persone=ctx["num_persone"],
                ricette_custom=ctx["ricette"] if ctx["ricette"] else None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        ULTIMO_PIANO_CACHE["piano_settimanale"] = risultato["piano_settimanale"]
        ULTIMO_PIANO_CACHE["num_persone"] = ctx["num_persone"]
        ULTIMO_PIANO_CACHE["allergeni"] = ctx["allergeni_famiglia"]

    num_persone = ULTIMO_PIANO_CACHE.get("num_persone", ctx["num_persone"])
    lista_spesa = calcola_lista_spesa_differenziale(
        piano_settimanale=ULTIMO_PIANO_CACHE["piano_settimanale"],
        dispensa=ctx["dispensa"],
        num_persone=1,
    )

    return {
        "totale_articoli": len(lista_spesa),
        "num_persone": num_persone,
        "lista_spesa": lista_spesa,
    }


@app.post("/piano/sostituisci-ricetta", tags=["Piano & Spesa"])
def sostituisci_ricetta_nel_piano(
    payload: SostituisciRicettaPianoRequest,
    db: Session = Depends(get_db),
):
    """
    Sostituisce una singola ricetta nel piano settimanale corrente con un'altra
    sicura (senza allergeni della famiglia) della stessa categoria, scalata
    sulle stesse calorie. Aggiorna anche la cache usata da GET /spesa.
    """
    _invalida_piano_obsoleto(db) 
    if "piano_settimanale" not in ULTIMO_PIANO_CACHE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nessun piano attivo. Genera prima il piano settimanale.",
        )

    piano = ULTIMO_PIANO_CACHE["piano_settimanale"]
    idx_giorno = payload.giorno_numero - 1
    if idx_giorno < 0 or idx_giorno >= len(piano):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Giorno {payload.giorno_numero} non presente nel piano corrente.",
        )

    giorno = piano[idx_giorno]
    ricetta_attuale = giorno["pasti"].get(payload.categoria)

    if not ricetta_attuale:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Nessuna ricetta trovata per {payload.categoria} nel giorno {payload.giorno_numero}.",
        )

    ctx = _prepara_contesto_db(db)
    allergeni_set = normalizza_allergeni(ctx["allergeni_famiglia"])
    id_attuale = ricetta_attuale.get("db_id")

    candidate = [
        r for r in ctx["ricette"]
        if r.get("categoria") == payload.categoria
        and r.get("db_id") != id_attuale
        and not (normalizza_allergeni(r.get("allergeni", [])) & allergeni_set)
    ]

    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Nessun'altra ricetta sicura disponibile per '{payload.categoria}'.",
        )

    nuova_base = random.choice(candidate)
    kcal_target_pasto = float(ricetta_attuale.get("kcal", nuova_base["kcal"]))
    kcal_base = float(nuova_base["kcal"])
    fattore = kcal_target_pasto / kcal_base if kcal_base > 0 else 1.0
    nuova_scalata = _scala_ricetta(nuova_base, fattore)

    giorno["pasti"][payload.categoria] = nuova_scalata

    pasti_g = giorno["pasti"]
    kcal_g = sum(float(pasti_g[c]["kcal"]) for c in ("colazione", "pranzo", "cena"))
    prot_g = sum(float(pasti_g[c]["macro"]["proteine_g"]) for c in ("colazione", "pranzo", "cena"))
    carb_g = sum(float(pasti_g[c]["macro"]["carboidrati_g"]) for c in ("colazione", "pranzo", "cena"))
    gras_g = sum(float(pasti_g[c]["macro"]["grassi_g"]) for c in ("colazione", "pranzo", "cena"))

    giorno["kcal_totali"] = round(kcal_g, 1)
    giorno["scostamento_kcal"] = round(kcal_g - float(ctx["target_kcal"]), 1)
    giorno["macro_totali"] = {
        "proteine_g": round(prot_g, 1),
        "carboidrati_g": round(carb_g, 1),
        "grassi_g": round(gras_g, 1),
    }

    return {
        "stato": "ok",
        "giorno_aggiornato": giorno,
        "nuova_ricetta": nuova_scalata,
    }


@app.post("/pasti/{recipe_id}/cucina", tags=["Piano & Spesa"])
def segna_pasto_cucinato(
    recipe_id: int,
    payload: Optional[CucinaPastoRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Scala da PostgreSQL gli ingredienti consumati usando le quantità esatte
    inviate dal frontend (già scalate per la famiglia).
    Apre automaticamente le confezioni sigillate NON sfuse al primo utilizzo (con ricalcolo PAO).
    """
    ricetta = db.query(models.Recipe).filter(models.Recipe.id == recipe_id).first()
    if not ricetta:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ricetta con id={recipe_id} non trovata",
        )

    num_persone = payload.num_persone if payload else 1

    if payload and payload.ingredienti is not None:
        ingredienti_da_scalare = [
            {"nome": ing.nome, "quantita": ing.quantita, "unita": ing.unita}
            for ing in payload.ingredienti
        ]
        moltiplicatore = 1.0  # già scalati per tutta la famiglia
    else:
        ingredienti_da_scalare = ricetta.ingredienti or []
        moltiplicatore = float(num_persone)

    # Ordina per scadenza effettiva crescente (FIFO anti-spreco)
    items_dispensa = (
        db.query(models.InventoryItem)
        .filter(models.InventoryItem.scadenza_effettiva >= date.today())
        .order_by(models.InventoryItem.scadenza_effettiva.asc(), models.InventoryItem.id.asc())
        .all()
    )

    ingredienti_scalati: List[Dict[str, Any]] = []
    ingredienti_mancanti: List[Dict[str, Any]] = []

    for ing in ingredienti_da_scalare:
        nome_raw = str(ing.get("nome", "")).strip()
        nome_norm = normalizza_nome_ingrediente(nome_raw)
        if not nome_norm or nome_norm == "acqua":
            continue

        qta_richiesta = float(ing.get("quantita", 0)) * moltiplicatore
        unita_ricetta = str(ing.get("unita", "g")).strip().lower()
        residuo_da_scalare = qta_richiesta

        for item in list(items_dispensa):
            if residuo_da_scalare <= 1e-6:
                break
            if item.quantita <= 0:
                continue
            if normalizza_nome_ingrediente(item.nome) != nome_norm:
                continue

            residuo_in_unita_item = converti_unita(residuo_da_scalare, unita_ricetta, item.unita, nome_ingrediente=nome_norm)
            if item.quantita <= residuo_in_unita_item + 1e-6:
                consumato_in_unita_ric = converti_unita(item.quantita, item.unita, unita_ricetta, nome_ingrediente=nome_norm)
                residuo_da_scalare = max(0.0, residuo_da_scalare - consumato_in_unita_ric)
                item.quantita = 0.0
                db.delete(item)
            else:
                nuova_qta = round(max(0.0, item.quantita - residuo_in_unita_item), 2)
                if nuova_qta <= 1e-6:
                    item.quantita = 0.0
                    db.delete(item)
                else:
                    item.quantita = nuova_qta
                    # I prodotti sfusi (frutta/verdura fresca) non attivano PAO
                    if not item.aperta and not e_prodotto_sfuso(item.nome):
                        item.aperta = True
                        item.opened_date = date.today()
                        item.scadenza_effettiva = item.calcola_scadenza_effettiva()
                residuo_da_scalare = 0.0

        qta_effettivamente_scalata = round(qta_richiesta - residuo_da_scalare, 2)
        if qta_effettivamente_scalata > 0:
            ingredienti_scalati.append(
                {
                    "ingrediente": nome_raw,
                    "quantita_scalata": qta_effettivamente_scalata,
                    "unita": unita_ricetta,
                }
            )
        if residuo_da_scalare > 1e-3:
            ingredienti_mancanti.append(
                {
                    "ingrediente": nome_raw,
                    "quantita_non_trovata": round(residuo_da_scalare, 2),
                    "unita": unita_ricetta,
                }
            )

    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conflitto concorrente durante l'aggiornamento della dispensa. Riprova.",
        )

    return {
        "stato": "ok",
        "messaggio": f"Pasto '{ricetta.titolo}' segnato come cucinato ({num_persone} pers.)",
        "ricetta_id": ricetta.id,
        "titolo": ricetta.titolo,
        "num_persone": num_persone,
        "ingredienti_scalati": ingredienti_scalati,
        "ingredienti_non_in_dispensa": ingredienti_mancanti,
    }


@app.post("/spesa/completa", tags=["Piano & Spesa"])
def completa_spesa(
    payload: Optional[SpesaCompletaRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Carica nella dispensa PostgreSQL i prodotti appena acquistati.
    Se 'articoli' non viene passato nel body, importa automaticamente l'intera
    lista della spesa differenziale calcolata per il piano corrente.
    """
    giorni_default = payload.giorni_scadenza_default if payload else 7
    articoli_da_caricare: List[Dict[str, Any]] = []

    if payload and payload.articoli is not None:
        for art in payload.articoli:
            articoli_da_caricare.append(
                {
                    "nome": art.ingrediente.strip().capitalize(),
                    "quantita": art.quantita_da_acquistare,
                    "unita": art.unita.strip().lower(),
                    "giorni_scadenza": art.giorni_scadenza,
                }
            )
    else:
        ctx = _prepara_contesto_db(db)
        _invalida_piano_obsoleto(db)  
        if "piano_settimanale" not in ULTIMO_PIANO_CACHE:
            try:
                risultato = genera_piano_settimanale(
                    target_kcal_giornaliero=ctx["target_kcal"],
                    allergeni_famiglia=ctx["allergeni_famiglia"],
                    dispensa=ctx["dispensa"],
                    num_persone=ctx["num_persone"],
                    ricette_custom=ctx["ricette"] if ctx["ricette"] else None,
                )
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
            ULTIMO_PIANO_CACHE["piano_settimanale"] = risultato["piano_settimanale"]
            ULTIMO_PIANO_CACHE["num_persone"] = ctx["num_persone"]
            ULTIMO_PIANO_CACHE["allergeni"] = ctx["allergeni_famiglia"]

        lista_spesa = calcola_lista_spesa_differenziale(
            piano_settimanale=ULTIMO_PIANO_CACHE["piano_settimanale"],
            dispensa=ctx["dispensa"],
            num_persone=1,
        )

        for item in lista_spesa:
            articoli_da_caricare.append(
                {
                    "nome": item["ingrediente"].capitalize(),
                    "quantita": item["quantita_da_acquistare"],
                    "unita": item["unita"],
                    "giorni_scadenza": giorni_default,
                }
            )

    inseriti = 0
    for art in articoli_da_caricare:
        qta = float(art["quantita"])
        unita = art["unita"]
        if unita == "kg":
            qta *= 1000.0
            unita = "g"
        elif unita == "l":
            qta *= 1000.0
            unita = "ml"
        elif unita not in ("g", "ml", "pz"):
            unita = "g"

        scadenza = date.today() + timedelta(days=int(art["giorni_scadenza"]))
        nuovo_item = models.InventoryItem(
            nome=art["nome"],
            quantita=round(qta, 2),
            unita=unita,
            scadenza_sigillata=scadenza,
            scadenza_effettiva=scadenza,
            pao_giorni=5,
            aperta=False,
            opened_date=None,
            version=1,
        )
        db.add(nuovo_item)
        inseriti += 1

    db.commit()

    return {
        "stato": "ok",
        "messaggio": f"Caricati {inseriti} articoli nella dispensa",
        "articoli_inseriti": inseriti,
    }


# Rotte profilo famiglia e calcolo TDEE
app.include_router(users_router)

# Endpoint Sostituzioni Sicure AI e Cache Redis
_local_substitution_cache: Dict[str, SostituzioneResponse] = {}


@app.get("/redis/status", tags=["AI & Sostituzioni"])
def redis_status():
    """Verifica lo stato del container Redis."""
    return verifica_connessione_redis()


@app.post(
    "/ricette/{recipe_id}/sostituisci",
    response_model=SostituzioneResponse,
    tags=["AI & Sostituzioni"],
)
def sostituisci_ingrediente_ricetta(
    recipe_id: int,
    request: SostituzioneRequest,
    db: Session = Depends(get_db),
):
    # Verifica esistenza della ricetta su PostgreSQL
    ricetta = db.query(models.Recipe).filter(models.Recipe.id == recipe_id).first()
    if not ricetta:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ricetta con id={recipe_id} non trovata",
        )

    # Unisce allergeni salvati sul DB e quelli ricevuti dal client
    allergeni_db = _get_allergeni_famiglia_db(db)
    allergeni_unione = normalizza_lista_allergeni(
        list(request.allergeni_famiglia) + allergeni_db
    )
    request_verificata = request.model_copy(
        update={
            "allergeni_famiglia": allergeni_unione,
            "contesto_ricetta": request.contesto_ricetta or ricetta.titolo,
        }
    )

    allergeni_ordinati = ",".join(allergeni_unione)
    allergeni_hash = hashlib.sha256(allergeni_ordinati.encode("utf-8")).hexdigest()[:12]
    cache_key = (
        f"sub:r{recipe_id}:{request.ingrediente_originale.strip().lower()}:"
        f"{request.grammi_originali}:a_{allergeni_hash}"
    )

    # Controllo Cache Redis (con fallback locale se Redis è offline)
    cached_data = get_sostituzione_cache(cache_key)
    if cached_data is not None:
        cached_obj = SostituzioneResponse(**cached_data)
        cached_obj.from_cache = True
        return cached_obj
    if cache_key in _local_substitution_cache:
        cached_obj = _local_substitution_cache[cache_key].model_copy()
        cached_obj.from_cache = True
        return cached_obj

    # Cache Miss -> Safety Loop (LLM + AllergenValidator + NLP Guardrail + USDA DB)
    risultato = esegui_safety_loop_sostituzione(request_verificata)

    # Se APPROVED, salva in Redis (TTL 24 ore = 86400s)
    if risultato.stato == "APPROVED":
        salvato = salva_sostituzione_cache(
            cache_key, risultato.model_dump(), ttl_secondi=86400
        )
        if not salvato:
            _local_substitution_cache[cache_key] = risultato
    else:
        raise HTTPException(status_code=422, detail=risultato.model_dump())

    return risultato