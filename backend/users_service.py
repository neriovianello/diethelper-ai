from enum import Enum
from typing import Dict, List, Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_validator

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

# Alias comuni che potrebbero arrivare dalle checkbox del Frontend Flutter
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
        description="Opzionale: se fornito, sovrascrive il PAL associato a livello_attivita",
    )
    allergeni: List[str] = Field(
        default_factory=list,
        examples=[["glutine", "lattosio"]],
    )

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


def calcola_bmr_harris_benedict(
    sesso: SessoEnum,
    peso_kg: float,
    altezza_cm: float,
    eta: int,
) -> float:
    """Calcola il Metabolismo Basale (BMR) con l'equazione di Harris-Benedict rivista."""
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
    """
    Calcola PAL, BMR, TDEE (= BMR * PAL) e la ripartizione giornaliera dei macronutrienti
    (50% carboidrati, 20% proteine, 30% grassi).
    """
    bmr = calcola_bmr_harris_benedict(sesso, peso_kg, altezza_cm, eta)
    pal = pal_personalizzato if pal_personalizzato is not None else PAL_MULTIPLIERS[livello_attivita]
    tdee = round(bmr * pal, 2)

    macro = MacroTarget(
        proteine_g=round((tdee * 0.20) / 4, 1),
        carboidrati_g=round((tdee * 0.50) / 4, 1),
        grassi_g=round((tdee * 0.30) / 9, 1),
    )
    return pal, bmr, tdee, macro


# Store in memoria (in Fase 2 verrà collegato alla tabella SQLAlchemy Users)
_utenti_db: List[UtenteResponse] = []
_next_user_id: int = 1


# Funzioni di utilità pronte per il futuro solutore OR-Tools (backend/solver.py)
def get_allergeni_famiglia() -> List[str]:
    """Restituisce l'unione di tutti gli allergeni dei membri della famiglia registrati."""
    allergeni_totali = set()
    for u in _utenti_db:
        allergeni_totali.update(u.allergeni)
    return sorted(allergeni_totali)


def get_utenti_registrati() -> List[UtenteResponse]:
    """Restituisce la lista completa dei profili salvati."""
    return _utenti_db


@router.post("", response_model=UtenteResponse, status_code=status.HTTP_201_CREATED)
def crea_utente(payload: UtenteCreate):
    """
    Registra un membro della famiglia, calcola il fabbisogno calorico giornaliero
    (TDEE = BMR Harris-Benedict * PAL) e salva gli allergeni associati.
    """
    global _next_user_id

    pal, bmr, tdee, macro = calcola_tdee_e_macro(
        sesso=payload.sesso,
        peso_kg=payload.peso_kg,
        altezza_cm=payload.altezza_cm,
        eta=payload.eta,
        livello_attivita=payload.livello_attivita,
        pal_personalizzato=payload.pal_personalizzato,
    )

    nuovo_utente = UtenteResponse(
        id=_next_user_id,
        nome=payload.nome,
        sesso=payload.sesso,
        peso_kg=payload.peso_kg,
        altezza_cm=payload.altezza_cm,
        eta=payload.eta,
        livello_attivita=payload.livello_attivita,
        pal=pal,
        bmr_kcal=bmr,
        tdee_kcal=tdee,
        macro_giornalieri=macro,
        allergeni=payload.allergeni,
    )

    _utenti_db.append(nuovo_utente)
    _next_user_id += 1
    return nuovo_utente


@router.get("", response_model=List[UtenteResponse])
def lista_utenti():
    """Restituisce tutti i membri della famiglia registrati."""
    return _utenti_db


@router.delete("/{utente_id}", status_code=status.HTTP_204_NO_CONTENT)
def elimina_utente(utente_id: int):
    """Rimuove un membro della famiglia per ID."""
    for idx, utente in enumerate(_utenti_db):
        if utente.id == utente_id:
            _utenti_db.pop(idx)
            return
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Utente con id={utente_id} non trovato",
    )