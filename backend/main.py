import hashlib
import json
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import random
from solver import (
    _scala_ricetta,
    calcola_lista_spesa_differenziale,
    converti_unita,
    genera_piano_settimanale,
    normalizza_allergeni,
    normalizza_nome_ingrediente,
)


import models
from ai_safety import (
    SostituzioneRequest,
    SostituzioneResponse,
    esegui_safety_loop_sostituzione,
)
from database import engine, get_db
from redis_cache import (
    get_sostituzione_cache,
    salva_sostituzione_cache,
    verifica_connessione_redis,
)
from seed_db import popola_ricette_da_json
from solver import (
    calcola_lista_spesa_differenziale,
    converti_unita,
    genera_piano_settimanale,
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

        # 3. Profili famiglia (TDEE TOTALE della famiglia e unione di tutti gli allergeni)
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
        target_kcal = round(sum(tdee_lista), 1)  # SOMMA reale della famiglia (T*)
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

def e_prodotto_sfuso(nome: str) -> bool:
    n = normalizza_nome_ingrediente(nome)
    # Se contiene parole di confezionamento/trasformazione non è sfuso
    esclusioni = ("passata", "salsa", "succo", "surgelat", "in scatola", "cotto", "cotti", "secco", "secchi")
    if any(exc in n for exc in esclusioni):
        return False
    return n in PRODOTTI_SFUSI_FRESCHI or any(p in n for p in PRODOTTI_SFUSI_FRESCHI)


# --- Endpoint Dispensa & WasteLog (Fase 1 & 2) ---
@app.get("/dispensa")
def get_dispensa(db: Session = Depends(get_db)):
    items = db.query(models.InventoryItem).all()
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
    Segna la confezione come aperta oggi, ricalcola E_eff = min(E_sealed, opened_date + PAO)
    e incrementa la versione per l'Optimistic Locking.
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
        num_persone=1,
    )

    return {
        "totale_articoli": len(lista_spesa),
        "num_persone": num_persone,
        "lista_spesa": lista_spesa,
    }

class SostituisciRicettaPianoRequest(BaseModel):
    giorno_numero: int = Field(..., ge=1, le=7)
    categoria: str = Field(..., pattern="^(colazione|pranzo|cena)$")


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
    if "piano_settimanale" not in ULTIMO_PIANO_CACHE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nessun piano attivo. Genera prima il piano settimanale.",
        )

    piano = ULTIMO_PIANO_CACHE["piano_settimanale"]
    idx_giorno = payload.giorno_numero - 1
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

    # Trova tutte le ricette sicure della stessa categoria diverse da quella attuale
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

    # Sceglie un'alternativa a caso e la scala sulle calorie della ricetta sostituita
    nuova_base = random.choice(candidate)
    kcal_target_pasto = float(ricetta_attuale.get("kcal", nuova_base["kcal"]))
    kcal_base = float(nuova_base["kcal"])
    fattore = kcal_target_pasto / kcal_base if kcal_base > 0 else 1.0
    nuova_scalata = _scala_ricetta(nuova_base, fattore)

    # Aggiorna il giorno nel piano in cache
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


@app.post("/pasti/{recipe_id}/cucina", tags=["Piano & Spesa"])
def segna_pasto_cucinato(
    recipe_id: int,
    payload: Optional[CucinaPastoRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Scala da PostgreSQL gli ingredienti consumati usando le quantità esatte
    inviate dal frontend (già scalate per la famiglia).
    Apre automaticamente le confezioni sigillate al primo utilizzo (con ricalcolo PAO).
    """
    ricetta = db.query(models.Recipe).filter(models.Recipe.id == recipe_id).first()
    if not ricetta:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ricetta con id={recipe_id} non trovata",
        )

    num_persone = payload.num_persone if payload else 1

    # Usa le grammature esatte mostrate a schermo se inviate dal frontend
    if payload and payload.ingredienti is not None:
        ingredienti_da_scalare = [
            {
                "nome": ing.nome,
                "quantita": ing.quantita,
                "unita": ing.unita,
            }
            for ing in payload.ingredienti
        ]
        moltiplicatore = 1.0  # già scalati per tutta la famiglia
    else:
        ingredienti_da_scalare = (
            json.loads(ricetta.ingredienti)
            if isinstance(ricetta.ingredienti, str)
            else (ricetta.ingredienti or [])
        )
        moltiplicatore = float(num_persone)

    # Ordina per scadenza effettiva crescente (FIFO anti-spreco)
    items_dispensa = (
        db.query(models.InventoryItem)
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

            residuo_in_unita_item = converti_unita(residuo_da_scalare, unita_ricetta, item.unita)
            if item.quantita <= residuo_in_unita_item + 1e-6:
                # Confezione esaurita: rimuovi dalla dispensa
                consumato_in_unita_ric = converti_unita(item.quantita, item.unita, unita_ricetta)
                residuo_da_scalare = max(0.0, residuo_da_scalare - consumato_in_unita_ric)
                item.quantita = 0.0
                db.delete(item)
            else:
                # Confezione consumata parzialmente: scala quantità e aprila se era sigillata
                item.quantita = round(item.quantita - residuo_in_unita_item, 2)
                if not item.aperta:
                    item.aperta = True
                    item.opened_date = date.today()
                    item.scadenza_effettiva = item.calcola_scadenza_effettiva()
                item.version += 1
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

    db.commit()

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

# Rotte Membro 2: Profilo Famiglia & Calcolo TDEE
app.include_router(users_router)

# --- Endpoint Fase 5: Sostituzioni Sicure AI + Cache Redis ---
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
def sostituisci_ingrediente_ricetta(recipe_id: int, request: SostituzioneRequest):
    # 1. Chiave deterministica con allergeni ordinati e deduplicati (A_house)
    allergeni_ordinati = ",".join(
        sorted({a.strip().lower() for a in request.allergeni_famiglia if a and a.strip()})
    )
    allergeni_hash = hashlib.sha256(allergeni_ordinati.encode("utf-8")).hexdigest()[:12]
    cache_key = (
        f"sub:r{recipe_id}:{request.ingrediente_originale.strip().lower()}:"
        f"{request.grammi_originali}:a_{allergeni_hash}"
    )

    # 2. Controllo Cache Redis (con fallback locale se Redis è offline)
    cached_data = get_sostituzione_cache(cache_key)
    if cached_data is not None:
        cached_obj = SostituzioneResponse(**cached_data)
        cached_obj.from_cache = True
        return cached_obj
    if cache_key in _local_substitution_cache:
        cached_obj = _local_substitution_cache[cache_key].model_copy()
        cached_obj.from_cache = True
        return cached_obj

    # 3. Cache Miss -> Safety Loop (LLM + AllergenValidator + NLP Guardrail + USDA DB)
    risultato = esegui_safety_loop_sostituzione(request)

    # 4. Se APPROVED, salva in Redis (TTL 24 ore = 86400s)
    if risultato.stato == "APPROVED":
        salvato = salva_sostituzione_cache(
            cache_key, risultato.model_dump(), ttl_secondi=86400
        )
        if not salvato:
            _local_substitution_cache[cache_key] = risultato
    else:
        raise HTTPException(status_code=422, detail=risultato.model_dump())

    return risultato