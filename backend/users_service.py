from enum import Enum
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from database import SessionLocal, get_db
from models import User

router = APIRouter(prefix="/utenti", tags=["Utenti & Profilo Famiglia"])

# Vocabolario allergeni standard (identico a backend/seed_recipes.json)
ALLERGENI_VALIDI = {
    "glutine",
    "crostacei",
    "uova",
    "pesce",
    "arachidi",
    "soia",
    "latte",
    "frutta_a_guscio",
    "sedano",
    "senape",
    "sesamo",
    "anidride_solforosa",
    "lupini",
    "molluschi",
}

ALIAS_ALLERGENI: Dict[str, str] = {
    "lattosio": "latte",
    "latticini": "latte",
    "noci": "frutta_a_guscio",
    "mandorle": "frutta_a_guscio",
    "nocciole": "frutta_a_guscio",
    "frutta_secca": "frutta_a_guscio",
    "solfiti": "anidride_solforosa",
    "gamberi": "crostacei",
    "frumento": "glutine",
    "grano": "glutine",
}


class SessoEnum(str, Enum):
    M = "M"
    F = "F"


class LivelloAttivitaEnum(str, Enum):
    SEDENTARIO = "sedentario"        # PAL = 1.2
    LEGGERO = "leggero"              # PAL = 1.375
    MODERATO = "moderato"            # PAL = 1.55
    ATTIVO = "attivo"                # PAL = 1.725
    MOLTO_ATTIVO = "molto_attivo"    # PAL = 1.9


PAL_MULTIPLIERS: Dict[LivelloAttivitaEnum, float] = {
    LivelloAttivitaEnum.SEDENTARIO: 1.2,
    LivelloAttivitaEnum.LEGGERO: 1.375,
    LivelloAttivitaEnum.MODERATO: 1.55,
    LivelloAttivitaEnum.ATTIVO: 1.725,
    LivelloAttivitaEnum.MOLTO_ATTIVO: 1.9,
}


class UtenteCreate(BaseModel):
    nome: str = Field(..., min_length=1, max_length=100, examples=["Luca"])
    sesso: SessoEnum = Field(..., examples=["M"])
    peso_kg: float = Field(..., gt=20, lt=350, examples=[75.0])
    altezza_cm: float = Field(..., gt=80, lt=250, examples=[178.0])
    eta: int = Field(..., ge=1, le=120, examples=[23])
    livello_attivita: LivelloAttivitaEnum = Field(
        default=LivelloAttivitaEnum.MODERATO,
        examples=["moderato"],
    )
    pal_personalizzato: Optional[float] = Field(
        default=None,
        ge=1.0,
        le=2.5,
    )
    allergeni: List[str] = Field(default_factory=list, examples=[["glutine", "lattosio"]])

    @field_validator("sesso", mode="before")
    @classmethod
    def normalizza_sesso(cls, valore: str) -> str:
        if isinstance(valore, str):
            v = valore.strip().upper()
            if v in {"UOMO", "MASCHIO", "MALE"}:
                return "M"
            if v in {"DONNA", "FEMMINA", "FEMALE"}:
                return "F"
            return v
        return valore

    @field_validator("livello_attivita", mode="before")
    @classmethod
    def normalizza_attivita(cls, valore: str) -> str:
        if isinstance(valore, str):
            return valore.strip().lower().replace(" ", "_")
        return valore

    @field_validator("allergeni")
    @classmethod
    def normalizza_e_valida_allergeni(cls, valori: List[str]) -> List[str]:
        normalizzati: List[str] = []
        for item in valori:
            clean = item.strip().lower().replace(" ", "_")
            clean = ALIAS_ALLERGENI.get(clean, clean)

            if clean not in ALLERGENI_VALIDI:
                raise ValueError(
                    f"Allergene non valido: '{item}'. "
                    f"Valori ammessi: {sorted(ALLERGENI_VALIDI)}"
                )
            if clean not in normalizzati:
                normalizzati.append(clean)
        return normalizzati


class MacroTarget(BaseModel):
    proteine_g: float
    carboidrati_g: float
    grassi_g: float


class UtenteResponse(BaseModel):
    id: int
    nome: str
    sesso: SessoEnum
    peso_kg: float
    altezza_cm: float
    eta: int
    livello_attivita: LivelloAttivitaEnum
    pal: float
    bmr_kcal: float
    tdee_kcal: float
    macro_giornalieri: MacroTarget
    allergeni: List[str]


def _user_to_response(user_db: User) -> UtenteResponse:
    return UtenteResponse(
        id=user_db.id,
        nome=user_db.nome,
        sesso=SessoEnum(user_db.sesso),
        peso_kg=user_db.peso_kg,
        altezza_cm=user_db.altezza_cm,
        eta=user_db.eta,
        livello_attivita=LivelloAttivitaEnum(user_db.livello_attivita),
        pal=user_db.pal,
        bmr_kcal=user_db.bmr_kcal,
        tdee_kcal=user_db.tdee_kcal,
        macro_giornalieri=MacroTarget(
            proteine_g=user_db.proteine_g,
            carboidrati_g=user_db.carboidrati_g,
            grassi_g=user_db.grassi_g,
        ),
        allergeni=user_db.allergeni or [],
    )


def calcola_bmr_harris_benedict(sesso: SessoEnum, peso_kg: float, altezza_cm: float, eta: int) -> float:
    if sesso == SessoEnum.M:
        bmr = 88.362 + (13.397 * peso_kg) + (4.799 * altezza_cm) - (5.677 * eta)
    else:
        bmr = 447.593 + (9.247 * peso_kg) + (3.098 * altezza_cm) - (4.330 * eta)
    return round(bmr, 2)


def calcola_tdee_e_macro(
    sesso: SessoEnum,
    peso_kg: float,
    altezza_cm: float,
    eta: int,
    livello_attivita: LivelloAttivitaEnum,
    pal_personalizzato: Optional[float] = None,
) -> tuple[float, float, float, MacroTarget]:
    bmr = calcola_bmr_harris_benedict(sesso, peso_kg, altezza_cm, eta)
    pal = pal_personalizzato if pal_personalizzato is not None else PAL_MULTIPLIERS[livello_attivita]
    tdee = round(bmr * pal, 2)

    macro = MacroTarget(
        proteine_g=round((tdee * 0.20) / 4, 1),
        carboidrati_g=round((tdee * 0.50) / 4, 1),
        grassi_g=round((tdee * 0.30) / 9, 1),
    )
    return pal, bmr, tdee, macro


# Funzioni di utilità pronte per il futuro solutore OR-Tools (backend/solver.py)
def get_allergeni_famiglia(db: Optional[Session] = None) -> List[str]:
    """Restituisce l'unione di tutti gli allergeni dei membri della famiglia salvati su PostgreSQL."""
    chiudi_sessione = False
    if db is None:
        db = SessionLocal()
        chiudi_sessione = True
    try:
        utenti = db.query(User).all()
        allergeni_totali = set()
        for u in utenti:
            if u.allergeni:
                allergeni_totali.update(u.allergeni)
        return sorted(allergeni_totali)
    finally:
        if chiudi_sessione:
            db.close()


def get_utenti_registrati(db: Optional[Session] = None) -> List[UtenteResponse]:
    """Restituisce la lista completa dei profili salvati su PostgreSQL."""
    chiudi_sessione = False
    if db is None:
        db = SessionLocal()
        chiudi_sessione = True
    try:
        utenti = db.query(User).order_by(User.id.asc()).all()
        return [_user_to_response(u) for u in utenti]
    finally:
        if chiudi_sessione:
            db.close()


@router.post("", response_model=UtenteResponse, status_code=status.HTTP_201_CREATED)
def crea_utente(payload: UtenteCreate, db: Session = Depends(get_db)):
    pal, bmr, tdee, macro = calcola_tdee_e_macro(
        sesso=payload.sesso,
        peso_kg=payload.peso_kg,
        altezza_cm=payload.altezza_cm,
        eta=payload.eta,
        livello_attivita=payload.livello_attivita,
        pal_personalizzato=payload.pal_personalizzato,
    )

    nuovo_utente = User(
        nome=payload.nome,
        sesso=payload.sesso.value,
        peso_kg=payload.peso_kg,
        altezza_cm=payload.altezza_cm,
        eta=payload.eta,
        livello_attivita=payload.livello_attivita.value,
        pal=pal,
        bmr_kcal=bmr,
        tdee_kcal=tdee,
        proteine_g=macro.proteine_g,
        carboidrati_g=macro.carboidrati_g,
        grassi_g=macro.grassi_g,
        allergeni=payload.allergeni,
    )

    db.add(nuovo_utente)
    db.commit()
    db.refresh(nuovo_utente)
    return _user_to_response(nuovo_utente)


@router.get("", response_model=List[UtenteResponse])
def lista_utenti(db: Session = Depends(get_db)):
    utenti = db.query(User).order_by(User.id.asc()).all()
    return [_user_to_response(u) for u in utenti]


@router.delete("/{utente_id}", status_code=status.HTTP_204_NO_CONTENT)
def elimina_utente(utente_id: int, db: Session = Depends(get_db)):
    utente = db.query(User).filter(User.id == utente_id).first()
    if not utente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Utente con id={utente_id} non trovato",
        )
    db.delete(utente)
    db.commit()
    return