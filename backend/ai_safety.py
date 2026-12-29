import os
import re
from typing import Dict, List, Optional, Tuple
from pydantic import BaseModel, Field

# Import opzionali per LLM strutturato (Instructor + OpenAI/Groq)
try:
    import instructor
    from openai import OpenAI
    HAS_LLM_DEPS = True
except ImportError:
    HAS_LLM_DEPS = False


# Normalizzazione allergeni (allineata a users_service.py e solver.py)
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

ALIAS_INGREDIENTI_USDA: Dict[str, str] = {
    "latte": "latte parzialmente scremato",
    "pollo": "petto di pollo",
    "tacchino": "fesa di tacchino",
    "manzo": "controfiletto di manzo",
    "salmone": "filetto di salmone",
    "merluzzo": "filetto di merluzzo",
    "orata": "filetto di orata",
    "sgombro": "filetto di sgombro",
    "tonno": "tonno al naturale",
    "olio evo": "olio extravergine di oliva",
    "olio d'oliva": "olio extravergine di oliva",
    "olio": "olio extravergine di oliva",
    "pasta": "pasta integrale",
    "spaghetti": "spaghetti integrali",
    "penne": "penne integrali",
    "fusilli": "fusilli integrali",
    "riso": "riso basmati",
    "avena": "fiocchi di avena",
    "yogurt greco": "yogurt greco 0%",
    "yogurt di soia": "yogurt di soia al naturale",
    "ricotta": "ricotta vaccina",
    "mozzarella": "mozzarella vaccina",
    "parmigiano": "parmigiano reggiano",
    "grana": "grana padano",
    "pecorino": "pecorino romano",
    "ceci": "ceci cotti",
    "lenticchie": "lenticchie cotte",
    "fagioli": "fagioli cannellini cotti",
    "fagioli neri": "fagioli neri cotti",
    "fagioli cannellini": "fagioli cannellini cotti",
    "spinaci": "spinaci freschi",
    "pomodori": "pomodori ramati",
    "gamberi": "gamberetti sgusciati",
    "gamberetti": "gamberetti sgusciati",
    "calamari": "calamari puliti",
    "seppie": "seppie pulite",
    "albume": "albume d'uovo",
    "albumi": "albume d'uovo",
    "uovo": "uova",
    "cacao": "cacao amaro in polvere",
    "cacao amaro": "cacao amaro in polvere",
    "curry": "curry in polvere",
    "pane": "pane integrale",
    "limone": "succo di limone",
    "marmellata": "confettura di fragole",
    "muesli": "muesli con avena e nocciole",
    "edamame": "edamame sgusciati",
    "vongole": "vongole con guscio",
    "broccoletti": "broccoli",
}


def normalizza_allergene(allergene: str) -> str:
    clean = allergene.strip().lower().replace(" ", "_")
    return ALIAS_ALLERGENI.get(clean, clean)


def normalizza_lista_allergeni(allergeni: List[str]) -> List[str]:
    risultato: List[str] = []
    for a in allergeni:
        if not a or not a.strip():
            continue
        norm = normalizza_allergene(a)
        if norm not in risultato:
            risultato.append(norm)
    return sorted(risultato)


class AllergenSafetyViolationException(Exception):
    """Sollevata quando un ingrediente o il testo LLM viola gli allergeni della famiglia."""
    def __init__(self, message: str, allergeni_rilevati: List[str]):
        super().__init__(message)
        self.message = message
        self.allergeni_rilevati = allergeni_rilevati


class SostituzioneLLMProposal(BaseModel):
    """Schema JSON per la risposta LLM (senza dosi numeriche o kcal)."""
    ingrediente_sostituto: str = Field(
        ...,
        description="Nome semplice e normalizzato del singolo ingrediente sostituto (es. 'olio extravergine di oliva', 'ceci cotti').",
    )
    motivazione_culinaria: str = Field(
        ...,
        description="Breve spiegazione tecnica sul perché funziona nella ricetta, senza inserire grammature e senza nominare allergeni vietati.",
    )
    istruzioni_adattate: str = Field(
        ...,
        description="Istruzioni operative aggiornate per usare il nuovo ingrediente, senza menzionare l'ingrediente originale né allergeni vietati.",
    )


class SostituzioneRequest(BaseModel):
    ingrediente_originale: str
    grammi_originali: float = Field(..., gt=0)
    allergeni_famiglia: List[str] = Field(default_factory=list)
    contesto_ricetta: Optional[str] = Field(default="Preparazione gastronomica generica")


class SostituzioneResponse(BaseModel):
    stato: str  # "APPROVED" oppure "BLOCKED"
    from_cache: bool = False
    ingrediente_originale: str
    grammi_originali: float
    ingrediente_sostituto: Optional[str] = None
    grammi_equivalenti: Optional[float] = None
    kcal_target: Optional[float] = None
    scostamento_macro_percentuale: Optional[float] = None
    richiede_riallineamento_milp: bool = False
    motivazione_culinaria: Optional[str] = None
    istruzioni_adattate: Optional[str] = None
    allergeni_verificati: List[str] = Field(default_factory=list)
    motivo_blocco: Optional[str] = None


# Valori nutrizionali per 100g (stile USDA) e mappatura allergeni
# Valori di riferimento per 100g: kcal, proteine_g, carboidrati_g, lipidi_g
USDA_NUTRITION_DB: Dict[str, Dict[str, float]] = {
    # --- Oli, grassi e condimenti ---
    "burro": {"kcal": 717.0, "proteine": 0.9, "carboidrati": 0.1, "lipidi": 81.0},
    "margarina": {"kcal": 717.0, "proteine": 0.2, "carboidrati": 0.7, "lipidi": 80.0},
    "panna fresca": {"kcal": 337.0, "proteine": 2.1, "carboidrati": 2.8, "lipidi": 35.0},
    "olio extravergine di oliva": {"kcal": 884.0, "proteine": 0.0, "carboidrati": 0.0, "lipidi": 100.0},
    "olio di semi di girasole": {"kcal": 884.0, "proteine": 0.0, "carboidrati": 0.0, "lipidi": 100.0},
    "olio di cocco": {"kcal": 862.0, "proteine": 0.0, "carboidrati": 0.0, "lipidi": 99.0},
    "olio di sesamo": {"kcal": 884.0, "proteine": 0.0, "carboidrati": 0.0, "lipidi": 100.0},
    "salsa di soia": {"kcal": 53.0, "proteine": 8.1, "carboidrati": 4.9, "lipidi": 0.6},
    "tahina": {"kcal": 595.0, "proteine": 17.0, "carboidrati": 21.2, "lipidi": 53.8},
    "olive nere": {"kcal": 115.0, "proteine": 0.8, "carboidrati": 6.3, "lipidi": 10.7},
    "capperi": {"kcal": 23.0, "proteine": 2.4, "carboidrati": 4.9, "lipidi": 0.9},
    "passata di pomodoro": {"kcal": 32.0, "proteine": 1.6, "carboidrati": 5.2, "lipidi": 0.2},
    "pomodori pelati": {"kcal": 24.0, "proteine": 1.3, "carboidrati": 3.5, "lipidi": 0.2},
    "lievito alimentare": {"kcal": 325.0, "proteine": 45.0, "carboidrati": 35.0, "lipidi": 5.0},
    "curry in polvere": {"kcal": 325.0, "proteine": 14.3, "carboidrati": 55.8, "lipidi": 14.0},
    "cacao amaro in polvere": {"kcal": 228.0, "proteine": 19.6, "carboidrati": 57.9, "lipidi": 13.7},
    "miele": {"kcal": 304.0, "proteine": 0.3, "carboidrati": 82.4, "lipidi": 0.0},
    "confettura di fragole": {"kcal": 250.0, "proteine": 0.4, "carboidrati": 60.0, "lipidi": 0.2},
    "sciroppo d'acero": {"kcal": 260.0, "proteine": 0.0, "carboidrati": 67.0, "lipidi": 0.1},
    "burro di arachidi": {"kcal": 588.0, "proteine": 25.0, "carboidrati": 20.0, "lipidi": 50.0},
    "crema spalmabile alle nocciole": {"kcal": 539.0, "proteine": 6.3, "carboidrati": 57.5, "lipidi": 30.9},
    "crema di anacardi": {"kcal": 553.0, "proteine": 18.2, "carboidrati": 30.2, "lipidi": 43.8},
    # --- Latte, latticini e bevande vegetali ---
    "latte intero": {"kcal": 61.0, "proteine": 3.2, "carboidrati": 4.8, "lipidi": 3.3},
    "latte parzialmente scremato": {"kcal": 46.0, "proteine": 3.3, "carboidrati": 4.9, "lipidi": 1.6},
    "bevanda di soia": {"kcal": 43.0, "proteine": 3.3, "carboidrati": 2.5, "lipidi": 1.8},
    "bevanda di avena": {"kcal": 47.0, "proteine": 1.0, "carboidrati": 7.5, "lipidi": 1.5},
    "bevanda di riso": {"kcal": 47.0, "proteine": 0.3, "carboidrati": 9.2, "lipidi": 1.0},
    "bevanda di mandorla": {"kcal": 24.0, "proteine": 0.5, "carboidrati": 3.0, "lipidi": 1.1},
    "bevanda al cocco": {"kcal": 20.0, "proteine": 0.1, "carboidrati": 2.5, "lipidi": 1.0},
    "yogurt greco 0%": {"kcal": 59.0, "proteine": 10.3, "carboidrati": 3.6, "lipidi": 0.4},
    "yogurt di soia al naturale": {"kcal": 46.0, "proteine": 4.0, "carboidrati": 2.1, "lipidi": 2.3},
    "ricotta vaccina": {"kcal": 146.0, "proteine": 8.8, "carboidrati": 3.5, "lipidi": 10.9},
    "mozzarella vaccina": {"kcal": 253.0, "proteine": 18.7, "carboidrati": 0.7, "lipidi": 19.5},
    "parmigiano reggiano": {"kcal": 392.0, "proteine": 33.0, "carboidrati": 0.0, "lipidi": 28.0},
    "grana padano": {"kcal": 384.0, "proteine": 33.0, "carboidrati": 0.0, "lipidi": 28.0},
    "pecorino romano": {"kcal": 387.0, "proteine": 31.8, "carboidrati": 0.0, "lipidi": 26.9},
    "feta": {"kcal": 265.0, "proteine": 14.2, "carboidrati": 4.1, "lipidi": 21.3},
    # --- Uova, carni, pesce, crostacei, molluschi ---
    "uova": {"kcal": 143.0, "proteine": 12.6, "carboidrati": 0.7, "lipidi": 9.5},
    "albume d'uovo": {"kcal": 52.0, "proteine": 10.9, "carboidrati": 0.7, "lipidi": 0.2},
    "petto di pollo": {"kcal": 110.0, "proteine": 23.1, "carboidrati": 0.0, "lipidi": 1.2},
    "fesa di tacchino": {"kcal": 107.0, "proteine": 24.0, "carboidrati": 0.0, "lipidi": 1.0},
    "controfiletto di manzo": {"kcal": 142.0, "proteine": 21.3, "carboidrati": 0.0, "lipidi": 6.0},
    "manzo magro": {"kcal": 135.0, "proteine": 21.5, "carboidrati": 0.0, "lipidi": 5.0},
    "arista di maiale": {"kcal": 143.0, "proteine": 21.0, "carboidrati": 0.0, "lipidi": 6.2},
    "bresaola": {"kcal": 151.0, "proteine": 32.0, "carboidrati": 0.0, "lipidi": 2.6},
    "prosciutto cotto magro": {"kcal": 132.0, "proteine": 19.8, "carboidrati": 0.9, "lipidi": 5.4},
    "filetto di salmone": {"kcal": 208.0, "proteine": 20.4, "carboidrati": 0.0, "lipidi": 13.4},
    "salmone affumicato": {"kcal": 117.0, "proteine": 18.3, "carboidrati": 0.0, "lipidi": 4.3},
    "filetto di merluzzo": {"kcal": 82.0, "proteine": 17.8, "carboidrati": 0.0, "lipidi": 0.7},
    "filetto di orata": {"kcal": 115.0, "proteine": 19.8, "carboidrati": 0.0, "lipidi": 3.8},
    "filetto di sgombro": {"kcal": 205.0, "proteine": 18.6, "carboidrati": 0.0, "lipidi": 13.9},
    "tonno al naturale": {"kcal": 103.0, "proteine": 24.0, "carboidrati": 0.0, "lipidi": 0.8},
    "tonno sott'olio sgocciolato": {"kcal": 192.0, "proteine": 25.2, "carboidrati": 0.0, "lipidi": 10.1},
    "gamberetti sgusciati": {"kcal": 85.0, "proteine": 18.0, "carboidrati": 0.0, "lipidi": 1.0},
    "calamari puliti": {"kcal": 92.0, "proteine": 15.6, "carboidrati": 3.1, "lipidi": 1.4},
    "seppie pulite": {"kcal": 79.0, "proteine": 16.2, "carboidrati": 0.8, "lipidi": 0.7},
    "vongole con guscio": {"kcal": 45.0, "proteine": 7.5, "carboidrati": 1.8, "lipidi": 0.8},
    # --- Legumi e proteine vegetali ---
    "tofu": {"kcal": 76.0, "proteine": 8.0, "carboidrati": 1.9, "lipidi": 4.8},
    "tofu al naturale": {"kcal": 76.0, "proteine": 8.0, "carboidrati": 1.9, "lipidi": 4.8},
    "tempeh": {"kcal": 193.0, "proteine": 19.0, "carboidrati": 9.4, "lipidi": 10.8},
    "edamame sgusciati": {"kcal": 121.0, "proteine": 11.9, "carboidrati": 8.9, "lipidi": 5.2},
    "ceci cotti": {"kcal": 164.0, "proteine": 8.9, "carboidrati": 27.4, "lipidi": 2.6},
    "ceci lessi": {"kcal": 164.0, "proteine": 8.9, "carboidrati": 27.4, "lipidi": 2.6},
    "lenticchie cotte": {"kcal": 116.0, "proteine": 9.0, "carboidrati": 20.1, "lipidi": 0.4},
    "lenticchie lesse": {"kcal": 116.0, "proteine": 9.0, "carboidrati": 20.1, "lipidi": 0.4},
    "lenticchie rosse decorticate": {"kcal": 325.0, "proteine": 24.0, "carboidrati": 54.0, "lipidi": 1.3},
    "fagioli cannellini cotti": {"kcal": 139.0, "proteine": 9.7, "carboidrati": 25.0, "lipidi": 0.5},
    "fagioli neri cotti": {"kcal": 132.0, "proteine": 8.9, "carboidrati": 23.7, "lipidi": 0.5},
    # --- Cereali, pane, pasta, farine ---
    "farina 00": {"kcal": 364.0, "proteine": 10.3, "carboidrati": 76.3, "lipidi": 1.0},
    "farina di riso": {"kcal": 366.0, "proteine": 6.0, "carboidrati": 80.0, "lipidi": 1.4},
    "farina di grano saraceno": {"kcal": 335.0, "proteine": 12.6, "carboidrati": 70.6, "lipidi": 3.1},
    "farina di mais per polenta": {"kcal": 362.0, "proteine": 8.0, "carboidrati": 77.0, "lipidi": 1.5},
    "farina di mandorle": {"kcal": 579.0, "proteine": 21.2, "carboidrati": 21.6, "lipidi": 49.9},
    "fiocchi di avena": {"kcal": 389.0, "proteine": 16.9, "carboidrati": 66.3, "lipidi": 6.9},
    "fiocchi di mais": {"kcal": 357.0, "proteine": 7.5, "carboidrati": 84.0, "lipidi": 0.9},
    "muesli con avena e nocciole": {"kcal": 410.0, "proteine": 10.5, "carboidrati": 63.0, "lipidi": 12.0},
    "pangrattato": {"kcal": 395.0, "proteine": 13.0, "carboidrati": 72.0, "lipidi": 5.3},
    "pane integrale": {"kcal": 252.0, "proteine": 12.5, "carboidrati": 42.7, "lipidi": 3.5},
    "pane di segale": {"kcal": 259.0, "proteine": 8.5, "carboidrati": 48.3, "lipidi": 3.3},
    "pane senza glutine": {"kcal": 265.0, "proteine": 3.5, "carboidrati": 52.0, "lipidi": 4.5},
    "piadina integrale": {"kcal": 315.0, "proteine": 9.0, "carboidrati": 52.0, "lipidi": 7.5},
    "fette biscottate integrali": {"kcal": 408.0, "proteine": 12.0, "carboidrati": 72.0, "lipidi": 7.0},
    "gallette di riso": {"kcal": 387.0, "proteine": 8.0, "carboidrati": 81.0, "lipidi": 2.8},
    "gallette di mais": {"kcal": 385.0, "proteine": 7.5, "carboidrati": 82.0, "lipidi": 2.0},
    "pasta integrale": {"kcal": 350.0, "proteine": 13.0, "carboidrati": 66.0, "lipidi": 2.5},
    "spaghetti integrali": {"kcal": 350.0, "proteine": 13.0, "carboidrati": 66.0, "lipidi": 2.5},
    "penne integrali": {"kcal": 350.0, "proteine": 13.0, "carboidrati": 66.0, "lipidi": 2.5},
    "fusilli integrali": {"kcal": 350.0, "proteine": 13.0, "carboidrati": 66.0, "lipidi": 2.5},
    "pasta corta di semola": {"kcal": 360.0, "proteine": 12.5, "carboidrati": 72.0, "lipidi": 1.5},
    "spaghetti di semola": {"kcal": 360.0, "proteine": 12.5, "carboidrati": 72.0, "lipidi": 1.5},
    "rigatoni di semola": {"kcal": 360.0, "proteine": 12.5, "carboidrati": 72.0, "lipidi": 1.5},
    "pasta di mais senza glutine": {"kcal": 360.0, "proteine": 7.0, "carboidrati": 79.0, "lipidi": 1.5},
    "gnocchi di patate": {"kcal": 155.0, "proteine": 4.5, "carboidrati": 32.0, "lipidi": 0.5},
    "riso basmati": {"kcal": 356.0, "proteine": 8.5, "carboidrati": 77.0, "lipidi": 0.8},
    "riso carnaroli": {"kcal": 358.0, "proteine": 7.0, "carboidrati": 79.0, "lipidi": 0.6},
    "riso integrale": {"kcal": 362.0, "proteine": 7.5, "carboidrati": 76.0, "lipidi": 2.7},
    "riso venere": {"kcal": 356.0, "proteine": 8.8, "carboidrati": 75.0, "lipidi": 2.5},
    "farro perlato": {"kcal": 340.0, "proteine": 14.5, "carboidrati": 67.0, "lipidi": 2.5},
    "orzo perlato": {"kcal": 352.0, "proteine": 9.9, "carboidrati": 77.7, "lipidi": 1.2},
    "quinoa": {"kcal": 368.0, "proteine": 14.1, "carboidrati": 64.2, "lipidi": 6.1},
    "cous cous": {"kcal": 376.0, "proteine": 12.8, "carboidrati": 77.4, "lipidi": 0.6},
    # --- Frutta a guscio e semi ---
    "mandorle": {"kcal": 579.0, "proteine": 21.2, "carboidrati": 21.6, "lipidi": 49.9},
    "noci": {"kcal": 654.0, "proteine": 15.2, "carboidrati": 13.7, "lipidi": 65.2},
    "pinoli": {"kcal": 673.0, "proteine": 13.7, "carboidrati": 13.1, "lipidi": 68.4},
    "semi di chia": {"kcal": 486.0, "proteine": 16.5, "carboidrati": 42.1, "lipidi": 30.7},
    "semi di lino": {"kcal": 534.0, "proteine": 18.3, "carboidrati": 28.9, "lipidi": 42.2},
    "semi di lino macinati": {"kcal": 534.0, "proteine": 18.3, "carboidrati": 28.9, "lipidi": 42.2},
    "semi di sesamo": {"kcal": 573.0, "proteine": 17.7, "carboidrati": 23.4, "lipidi": 49.7},
    "semi di zucca": {"kcal": 559.0, "proteine": 30.2, "carboidrati": 10.7, "lipidi": 49.1},
    # --- Verdure, ortaggi e aromatiche ---
    "patate": {"kcal": 77.0, "proteine": 2.0, "carboidrati": 17.5, "lipidi": 0.1},
    "carote": {"kcal": 41.0, "proteine": 0.9, "carboidrati": 9.6, "lipidi": 0.2},
    "zucchine": {"kcal": 17.0, "proteine": 1.2, "carboidrati": 3.1, "lipidi": 0.3},
    "pomodori ramati": {"kcal": 18.0, "proteine": 0.9, "carboidrati": 3.9, "lipidi": 0.2},
    "pomodorini": {"kcal": 18.0, "proteine": 0.9, "carboidrati": 3.9, "lipidi": 0.2},
    "broccoli": {"kcal": 34.0, "proteine": 2.8, "carboidrati": 6.6, "lipidi": 0.4},
    "spinaci freschi": {"kcal": 23.0, "proteine": 2.9, "carboidrati": 3.6, "lipidi": 0.4},
    "lattuga": {"kcal": 15.0, "proteine": 1.4, "carboidrati": 2.9, "lipidi": 0.2},
    "rucola": {"kcal": 25.0, "proteine": 2.6, "carboidrati": 3.7, "lipidi": 0.7},
    "peperoni": {"kcal": 26.0, "proteine": 1.0, "carboidrati": 6.0, "lipidi": 0.3},
    "melanzane": {"kcal": 25.0, "proteine": 1.0, "carboidrati": 5.9, "lipidi": 0.2},
    "finocchi": {"kcal": 31.0, "proteine": 1.2, "carboidrati": 7.3, "lipidi": 0.2},
    "asparagi": {"kcal": 20.0, "proteine": 2.2, "carboidrati": 3.9, "lipidi": 0.1},
    "fagiolini": {"kcal": 31.0, "proteine": 1.8, "carboidrati": 7.0, "lipidi": 0.2},
    "funghi champignon": {"kcal": 22.0, "proteine": 3.1, "carboidrati": 3.3, "lipidi": 0.3},
    "piselli": {"kcal": 81.0, "proteine": 5.4, "carboidrati": 14.5, "lipidi": 0.4},
    "zucca": {"kcal": 26.0, "proteine": 1.0, "carboidrati": 6.5, "lipidi": 0.1},
    "cavolo nero": {"kcal": 49.0, "proteine": 4.3, "carboidrati": 8.8, "lipidi": 0.9},
    "sedano": {"kcal": 16.0, "proteine": 0.7, "carboidrati": 3.0, "lipidi": 0.2},
    "cipolla": {"kcal": 40.0, "proteine": 1.1, "carboidrati": 9.3, "lipidi": 0.1},
    "cetrioli": {"kcal": 15.0, "proteine": 0.7, "carboidrati": 3.6, "lipidi": 0.1},
    "mais dolce": {"kcal": 86.0, "proteine": 3.3, "carboidrati": 19.0, "lipidi": 1.2},
    "basilico": {"kcal": 23.0, "proteine": 3.2, "carboidrati": 2.7, "lipidi": 0.6},
    "prezzemolo": {"kcal": 36.0, "proteine": 3.0, "carboidrati": 6.3, "lipidi": 0.8},
    # --- Frutta ---
    "banana": {"kcal": 89.0, "proteine": 1.1, "carboidrati": 22.8, "lipidi": 0.3},
    "mela": {"kcal": 52.0, "proteine": 0.3, "carboidrati": 13.8, "lipidi": 0.2},
    "pera": {"kcal": 57.0, "proteine": 0.4, "carboidrati": 15.2, "lipidi": 0.1},
    "arancia": {"kcal": 47.0, "proteine": 0.9, "carboidrati": 11.8, "lipidi": 0.1},
    "kiwi": {"kcal": 61.0, "proteine": 1.1, "carboidrati": 14.7, "lipidi": 0.5},
    "fragole": {"kcal": 32.0, "proteine": 0.7, "carboidrati": 7.7, "lipidi": 0.3},
    "frutti di bosco": {"kcal": 45.0, "proteine": 1.0, "carboidrati": 10.5, "lipidi": 0.3},
    "mango": {"kcal": 60.0, "proteine": 0.8, "carboidrati": 15.0, "lipidi": 0.4},
    "avocado": {"kcal": 160.0, "proteine": 2.0, "carboidrati": 8.5, "lipidi": 14.7},
    "succo di limone": {"kcal": 22.0, "proteine": 0.4, "carboidrati": 6.9, "lipidi": 0.2},
}

# Ontologia degli Allergeni (Reg. UE 1169/2011 + relazioni tassonomiche stile FoodOn)
FOODON_ALLERGEN_ONTOLOGY: Dict[str, List[str]] = {
    "burro": ["latte"],
    "margarina": ["latte", "soia"],  # Ereditarietà: possibili grassi del latte o lecitina di soia
    "latte intero": ["latte"],
    "latte parzialmente scremato": ["latte"],
    "panna fresca": ["latte"],
    "parmigiano reggiano": ["latte"],
    "grana padano": ["latte"],
    "pecorino romano": ["latte"],
    "feta": ["latte"],
    "ricotta vaccina": ["latte"],
    "mozzarella vaccina": ["latte"],
    "yogurt": ["latte"],
    "yogurt greco 0%": ["latte"],
    "crema spalmabile alle nocciole": ["frutta_a_guscio", "latte"],
    "bevanda di soia": ["soia"],
    "yogurt di soia al naturale": ["soia"],
    "tofu": ["soia"],
    "tofu al naturale": ["soia"],
    "tempeh": ["soia"],
    "edamame sgusciati": ["soia"],
    "salsa di soia": ["soia", "glutine"],
    "bevanda di mandorla": ["frutta_a_guscio"],
    "farina di mandorle": ["frutta_a_guscio"],
    "crema di anacardi": ["frutta_a_guscio"],
    "mandorle": ["frutta_a_guscio"],
    "noci": ["frutta_a_guscio"],
    "nocciole": ["frutta_a_guscio"],
    "pinoli": ["frutta_a_guscio"],
    "muesli con avena e nocciole": ["glutine", "frutta_a_guscio"],
    "arachidi": ["arachidi"],
    "burro di arachidi": ["arachidi"],
    "farina 00": ["glutine"],
    "fiocchi di avena": ["glutine"],
    "bevanda di avena": ["glutine"],
    "pasta": ["glutine"],
    "pasta integrale": ["glutine"],
    "spaghetti integrali": ["glutine"],
    "penne integrali": ["glutine"],
    "fusilli integrali": ["glutine"],
    "pasta corta di semola": ["glutine"],
    "spaghetti di semola": ["glutine"],
    "rigatoni di semola": ["glutine"],
    "gnocchi di patate": ["glutine"],
    "farro perlato": ["glutine"],
    "orzo perlato": ["glutine"],
    "cous cous": ["glutine"],
    "pane integrale": ["glutine"],
    "pane di segale": ["glutine"],
    "piadina integrale": ["glutine"],
    "fette biscottate integrali": ["glutine"],
    "pangrattato": ["glutine"],
    "pane senza glutine": [],
    "pasta di mais senza glutine": [],
    "farina di grano saraceno": [],
    "uova": ["uova"],
    "albume d'uovo": ["uova"],
    "gamberi": ["crostacei"],
    "gamberetti sgusciati": ["crostacei"],
    "salmone": ["pesce"],
    "filetto di salmone": ["pesce"],
    "salmone affumicato": ["pesce"],
    "filetto di merluzzo": ["pesce"],
    "filetto di orata": ["pesce"],
    "filetto di sgombro": ["pesce"],
    "tonno al naturale": ["pesce"],
    "tonno sott'olio sgocciolato": ["pesce"],
    "calamari puliti": ["molluschi"],
    "seppie pulite": ["molluschi"],
    "vongole con guscio": ["molluschi"],
    "sedano": ["sedano"],
    "senape": ["senape"],
    "semi di sesamo": ["sesamo"],
    "olio di sesamo": ["sesamo"],
    "tahina": ["sesamo"],
}

# Pattern regex per evitare falsi positivi (es. "burro di arachidi" != latte, "grano saraceno" != glutine)
ALLERGEN_PATTERNS_NLP: Dict[str, List[str]] = {
    "latte": [
        r"\blatte\b(?!\s+(?:di|d')\s*(?:soia|mandorl[ae]|avena|riso|cocco|nocciole?|anacardi))",
        r"\bburro\b(?!\s+(?:di|d')\s*(?:arachidi|mandorl[ae]|nocciole?|anacardi|cacao|sesamo|pistacchi))",
        r"\byogurt\b(?!\s+(?:di|d'|al)\s*(?:soia|cocco|mandorl[ae]|avena|riso))",
        r"\bpanna\b",
        r"\bformaggio\b",
        r"\bparmigiano\b",
        r"\bgrana\b",
        r"\bpecorino\b",
        r"\bfeta\b",
        r"\bricotta\b",
        r"\bmozzarella\b",
        r"\bmargarina\b",
        r"\blatticini\b",
        r"\blattosio\b",
        r"\bcaseina\b",
        r"\bsiero di latte\b",
    ],
    "glutine": [
        r"\bfarina 00\b",
        r"\bfarina integrale\b",
        r"\bfrumento\b",
        r"\bgrano\b(?!\s+saraceno)",
        r"\borzo\b",
        r"\bfarro\b",
        r"\bsegale\b",
        r"\bavena\b",
        r"\bcous\s*cous\b",
        r"\bsemola\b",
        r"\bpangrattato\b",
        r"\bpasta\b",
        r"\bspaghetti\b",
        r"\bpenne\b",
        r"\bfusilli\b",
        r"\brigatoni\b",
        r"\bpiadina\b",
        r"\bgnocchi\b",
        r"\bpane\b",
        r"\bfette biscottate\b",
        r"\bmuesli\b",
        r"\bsalsa di soia\b",
        r"\bseitan\b",
        r"\bglutine\b",
    ],
    "frutta_a_guscio": [
        r"\bmandorl[ae]\b",
        r"\bnoce\b",
        r"\bnoci\b",
        r"\bnocciol[ae]\b",
        r"\banacard[io]\b",
        r"\bpistacch[io]\b",
        r"\bpinol[io]\b",
        r"\bpesto\b",
        r"\bgranella\b",
        r"\bfrutta a guscio\b",
        r"\bfrutta secca\b",
    ],
    "arachidi": [
        r"\barachid[ei]\b",
        r"\bburro (?:di|d') arachidi\b",
    ],
    "soia": [
        r"\bsoia\b",
        r"\btofu\b",
        r"\btempeh\b",
        r"\bedamame\b",
        r"\bmiso\b",
        r"\blecitina\b",
        r"\bmargarina\b",
    ],
    "uova": [
        r"\buov[oa]\b",
        r"\balbum[ei]\b",
        r"\btuorl[oi]\b",
        r"\bmaionese\b",
        r"\bfrittata\b",
    ],
    "pesce": [
        r"\bpesce\b",
        r"\bsalmone\b",
        r"\btonno\b",
        r"\bmerluzzo\b",
        r"\borata\b",
        r"\bsgombro\b",
        r"\bacciug[ah]e?\b",
        r"\balici\b",
        r"\bbranzino\b",
        r"\bsogliola\b",
        r"\btrota\b",
    ],
    "crostacei": [
        r"\bgamber[oi]\b",
        r"\bgamberett[oi]\b",
        r"\bgranchio\b",
        r"\baragosta\b",
        r"\bscamp[oi]\b",
        r"\bcrostacei\b",
    ],
    "sesamo": [
        r"\bsesamo\b",
        r"\btahina?\b",
    ],
    "sedano": [
        r"\bsedano\b",
    ],
    "senape": [
        r"\bsenape\b",
        r"\bmostarda\b",
    ],
    "anidride_solforosa": [
        r"\bsolfit[oi]\b",
        r"\banidride solforosa\b",
        r"\bvino\b",
        r"\baceto di vino\b",
    ],
    "lupini": [
        r"\blupin[oi]\b",
    ],
    "molluschi": [
        r"\bcozz[ae]\b",
        r"\bvongol[ae]\b",
        r"\bcalamar[oi]\b",
        r"\bseppi[ae]\b",
        r"\bpolpo\b",
        r"\bostric[ah]e?\b",
        r"\bmolluschi\b",
    ],
}

_SAFE_GLUTEN_FREE_RE = re.compile(
    r"\b(?:pane|pasta|spaghetti|penne|fusilli|farina)(?:\s+di\s+(?:mais|riso|legumi|ceci|lenticchie))?\s+senza\s+glutine\b|\bsenza\s+glutine\b"
)


def _prepara_testo_per_allergene(testo_norm: str, allergene: str) -> str:
    if allergene == "glutine":
        return _SAFE_GLUTEN_FREE_RE.sub(" ", testo_norm)
    return testo_norm


# Validatore allergeni e controllo testo generato
class AllergenValidator:
    """Verifica deterministica degli allergeni su un ingrediente."""

    @staticmethod
    def normalizza(testo: str) -> str:
        return testo.strip().lower()

    @classmethod
    def get_allergeni_ingrediente(cls, ingrediente: str) -> List[str]:
        ing_norm = cls.normalizza(ingrediente)
        trovati = set(FOODON_ALLERGEN_ONTOLOGY.get(ing_norm, []))

        for allergene, patterns in ALLERGEN_PATTERNS_NLP.items():
            testo_check = _prepara_testo_per_allergene(ing_norm, allergene)
            for pattern in patterns:
                if re.search(pattern, testo_check):
                    trovati.add(allergene)

        return sorted(trovati)

    @classmethod
    def verifica_ingrediente(
        cls, ingrediente: str, allergeni_famiglia: List[str]
    ) -> Tuple[bool, List[str]]:
        """Restituisce (is_safe, allergeni_violati)."""
        a_house = set(normalizza_lista_allergeni(allergeni_famiglia))
        allergeni_ing = set(cls.get_allergeni_ingrediente(ingrediente))
        violazioni = sorted(a_house.intersection(allergeni_ing))
        return (len(violazioni) == 0, violazioni)


class NLPTextSafetyGuardrail:
    """Controlla il testo generato dall'LLM per bloccare riferimenti ad allergeni vietati."""

    @staticmethod
    def valida_testo(testo: str, allergeni_famiglia: List[str]) -> None:
        testo_norm = testo.lower()
        violazioni: List[str] = []

        for allergene in normalizza_lista_allergeni(allergeni_famiglia):
            testo_check = _prepara_testo_per_allergene(testo_norm, allergene)
            patterns = ALLERGEN_PATTERNS_NLP.get(allergene, [rf"\b{re.escape(allergene)}\b"])
            for pattern in patterns:
                match = re.search(pattern, testo_check)
                if match:
                    violazioni.append(f"{allergene} (rilevato: '{match.group(0)}')")
                    break

        if violazioni:
            raise AllergenSafetyViolationException(
                message=f"Allergene nascosto rilevato nel testo LLM: {', '.join(violazioni)}",
                allergeni_rilevati=violazioni,
            )


def _lookup_usda(nome: str) -> Optional[Dict[str, float]]:
    chiave = nome.strip().lower()
    if chiave in USDA_NUTRITION_DB:
        return USDA_NUTRITION_DB[chiave]
    alias = ALIAS_INGREDIENTI_USDA.get(chiave)
    if alias and alias in USDA_NUTRITION_DB:
        return USDA_NUTRITION_DB[alias]
    return None


def ricalcola_grammi_equivalenti(
    ingrediente_orig: str,
    grammi_orig: float,
    ingrediente_sost: str,
) -> Tuple[float, float, float, bool]:
    """
    Calcola la grammatura equivalente del sostituto basandosi sul DB locale.
    Restituisce: (grammi_sostituto, kcal_target, scostamento_macro_pct, richiede_riallineamento_milp)
    """
    dati_orig = _lookup_usda(ingrediente_orig)
    dati_sost = _lookup_usda(ingrediente_sost)

    # Se manca uno dei due ingredienti nel DB locale, segnala il riallineamento MILP
    if not dati_orig or not dati_sost or dati_sost["kcal"] <= 0:
        kcal_stimate = (dati_orig["kcal"] * grammi_orig / 100.0) if dati_orig else 0.0
        return round(grammi_orig, 1), round(kcal_stimate, 1), 0.0, True

    kcal_target = (dati_orig["kcal"] / 100.0) * grammi_orig
    grammi_sost = (kcal_target / dati_sost["kcal"]) * 100.0

    # Verifica scostamento proteico rispetto alle kcal target (soglia ±5%)
    prot_orig = (dati_orig["proteine"] / 100.0) * grammi_orig
    prot_sost = (dati_sost["proteine"] / 100.0) * grammi_sost
    denom = max(kcal_target, 1.0)
    scostamento_pct = abs((prot_sost - prot_orig) * 4.0) / denom * 100.0
    richiede_milp = scostamento_pct > 5.0

    return round(grammi_sost, 1), round(kcal_target, 1), round(scostamento_pct, 2), richiede_milp


# Chiamata LLM con output strutturato e fallback locale
FALLBACK_SUBSTITUTIONS: Dict[str, List[str]] = {
    # Grassi e latticini
    "burro": ["margarina", "olio extravergine di oliva", "olio di cocco"],
    "margarina": ["olio extravergine di oliva", "olio di cocco"],
    "panna fresca": ["crema di anacardi", "bevanda di avena", "bevanda di soia"],
    "latte intero": ["bevanda di soia", "bevanda di avena", "bevanda di mandorla"],
    "latte parzialmente scremato": ["bevanda di soia", "bevanda di avena", "bevanda di mandorla"],
    "bevanda di soia": ["bevanda di riso", "bevanda al cocco", "bevanda di avena"],
    "bevanda al cocco": ["bevanda di riso", "bevanda di soia", "bevanda di avena"],
    "yogurt greco 0%": ["yogurt di soia al naturale", "ricotta vaccina", "tofu al naturale"],
    "yogurt di soia al naturale": ["yogurt greco 0%", "ricotta vaccina"],
    "ricotta vaccina": ["tofu al naturale", "yogurt greco 0%"],
    "mozzarella vaccina": ["tofu al naturale", "feta", "ricotta vaccina"],
    "parmigiano reggiano": ["lievito alimentare", "grana padano"],
    "grana padano": ["lievito alimentare", "parmigiano reggiano"],
    "pecorino romano": ["lievito alimentare", "parmigiano reggiano"],
    "feta": ["tofu al naturale", "ricotta vaccina", "mozzarella vaccina"],
    # Uova, carni, pesce, crostacei, molluschi
    "uova": ["semi di lino macinati", "banana", "tofu al naturale"],
    "albume d'uovo": ["tofu al naturale", "ceci cotti"],
    "petto di pollo": ["tofu al naturale", "fesa di tacchino", "ceci cotti"],
    "fesa di tacchino": ["petto di pollo", "tofu al naturale", "ceci cotti"],
    "controfiletto di manzo": ["fesa di tacchino", "petto di pollo", "tempeh"],
    "manzo magro": ["fesa di tacchino", "petto di pollo", "lenticchie cotte"],
    "arista di maiale": ["fesa di tacchino", "petto di pollo", "tofu al naturale"],
    "bresaola": ["prosciutto cotto magro", "fesa di tacchino", "tofu al naturale"],
    "prosciutto cotto magro": ["bresaola", "fesa di tacchino", "tofu al naturale"],
    "filetto di salmone": ["filetto di sgombro", "filetto di orata", "tofu al naturale"],
    "salmone affumicato": ["filetto di sgombro", "tonno al naturale", "tofu al naturale"],
    "filetto di merluzzo": ["filetto di orata", "petto di pollo", "tofu al naturale"],
    "filetto di orata": ["filetto di merluzzo", "petto di pollo", "tofu al naturale"],
    "filetto di sgombro": ["filetto di salmone", "tonno sott'olio sgocciolato", "ceci cotti"],
    "tonno al naturale": ["filetto di merluzzo", "ceci cotti", "fagioli cannellini cotti"],
    "tonno sott'olio sgocciolato": ["tonno al naturale", "ceci cotti", "filetto di sgombro"],
    "gamberetti sgusciati": ["filetto di merluzzo", "petto di pollo", "tofu al naturale"],
    "calamari puliti": ["filetto di merluzzo", "seppie pulite", "tofu al naturale"],
    "seppie pulite": ["filetto di merluzzo", "calamari puliti", "tofu al naturale"],
    "vongole con guscio": ["filetto di merluzzo", "ceci cotti"],
    # Legumi e proteine vegetali
    "ceci cotti": ["fagioli cannellini cotti", "lenticchie cotte", "tofu al naturale"],
    "lenticchie cotte": ["ceci cotti", "fagioli neri cotti", "tofu al naturale"],
    "lenticchie rosse decorticate": ["lenticchie cotte", "ceci cotti", "fagioli cannellini cotti"],
    "fagioli cannellini cotti": ["ceci cotti", "fagioli neri cotti", "lenticchie cotte"],
    "fagioli neri cotti": ["fagioli cannellini cotti", "lenticchie cotte", "ceci cotti"],
    "tofu al naturale": ["ceci cotti", "lenticchie cotte", "petto di pollo"],
    "tempeh": ["ceci cotti", "lenticchie cotte", "petto di pollo"],
    "edamame sgusciati": ["piselli", "ceci cotti", "fagiolini"],
    # Cereali, pane, pasta, farine
    "farina 00": ["farina di mandorle", "farina di riso"],
    "farina di riso": ["farina di grano saraceno", "farina di mais per polenta"],
    "farina di grano saraceno": ["farina di riso", "farina di mais per polenta"],
    "farina di mais per polenta": ["farina di riso", "farina di grano saraceno"],
    "fiocchi di avena": ["fiocchi di mais", "quinoa", "riso basmati"],
    "fiocchi di mais": ["gallette di riso", "gallette di mais", "riso basmati"],
    "muesli con avena e nocciole": ["fiocchi di mais", "semi di zucca"],
    "pangrattato": ["farina di mais per polenta", "farina di riso"],
    "pane integrale": ["pane di segale", "pane senza glutine", "gallette di riso"],
    "pane di segale": ["pane senza glutine", "gallette di riso", "pane integrale"],
    "pane senza glutine": ["gallette di riso", "gallette di mais", "patate"],
    "piadina integrale": ["pane senza glutine", "gallette di mais", "pane integrale"],
    "fette biscottate integrali": ["gallette di riso", "gallette di mais", "pane senza glutine"],
    "gallette di riso": ["gallette di mais", "pane senza glutine", "patate"],
    "gallette di mais": ["gallette di riso", "pane senza glutine", "patate"],
    "pasta integrale": ["pasta di mais senza glutine", "riso integrale", "quinoa"],
    "spaghetti integrali": ["pasta di mais senza glutine", "riso basmati", "quinoa"],
    "penne integrali": ["pasta di mais senza glutine", "riso integrale", "quinoa"],
    "fusilli integrali": ["pasta di mais senza glutine", "riso integrale", "quinoa"],
    "pasta corta di semola": ["pasta di mais senza glutine", "riso carnaroli", "quinoa"],
    "spaghetti di semola": ["pasta di mais senza glutine", "riso basmati", "quinoa"],
    "rigatoni di semola": ["pasta di mais senza glutine", "riso integrale", "quinoa"],
    "pasta di mais senza glutine": ["riso basmati", "quinoa", "patate"],
    "gnocchi di patate": ["patate", "pasta di mais senza glutine", "riso carnaroli"],
    "riso basmati": ["quinoa", "riso integrale", "patate"],
    "riso carnaroli": ["riso basmati", "quinoa", "patate"],
    "riso integrale": ["quinoa", "riso basmati", "riso venere"],
    "riso venere": ["riso integrale", "quinoa", "riso basmati"],
    "farro perlato": ["quinoa", "riso integrale", "orzo perlato"],
    "orzo perlato": ["quinoa", "riso integrale", "farro perlato"],
    "quinoa": ["riso basmati", "riso integrale", "patate"],
    "cous cous": ["quinoa", "riso basmati", "farina di mais per polenta"],
    # Oli, condimenti, dolci e semi
    "olio extravergine di oliva": ["olio di semi di girasole", "olio di cocco", "avocado"],
    "olio di sesamo": ["olio extravergine di oliva", "olio di semi di girasole"],
    "salsa di soia": ["succo di limone", "olio extravergine di oliva"],
    "tahina": ["burro di arachidi", "avocado", "olio extravergine di oliva"],
    "burro di arachidi": ["tahina", "avocado", "semi di zucca"],
    "crema spalmabile alle nocciole": ["confettura di fragole", "miele", "cacao amaro in polvere"],
    "miele": ["sciroppo d'acero", "confettura di fragole", "banana"],
    "confettura di fragole": ["miele", "sciroppo d'acero", "fragole"],
    "sciroppo d'acero": ["miele", "confettura di fragole"],
    "cacao amaro in polvere": ["miele", "banana"],
    "curry in polvere": ["succo di limone", "prezzemolo"],
    "olive nere": ["capperi", "avocado"],
    "capperi": ["olive nere", "succo di limone"],
    "passata di pomodoro": ["pomodori pelati", "pomodorini"],
    "pomodori pelati": ["passata di pomodoro", "pomodori ramati"],
    "mandorle": ["noci", "semi di zucca"],
    "noci": ["mandorle", "semi di zucca", "semi di chia"],
    "pinoli": ["mandorle", "semi di zucca", "semi di sesamo"],
    "semi di chia": ["semi di lino", "semi di zucca"],
    "semi di lino": ["semi di chia", "semi di zucca"],
    "semi di sesamo": ["semi di zucca", "semi di lino"],
    "semi di zucca": ["semi di lino", "semi di chia"],
    # Verdure, erbe e frutta
    "patate": ["zucca", "riso basmati", "carote"],
    "carote": ["zucchine", "finocchi", "zucca"],
    "zucchine": ["melanzane", "peperoni", "carote"],
    "pomodori ramati": ["pomodorini", "cetrioli", "peperoni"],
    "pomodorini": ["pomodori ramati", "peperoni", "cetrioli"],
    "broccoli": ["spinaci freschi", "cavolo nero", "fagiolini"],
    "spinaci freschi": ["broccoli", "rucola", "cavolo nero"],
    "lattuga": ["rucola", "spinaci freschi", "cetrioli"],
    "rucola": ["lattuga", "spinaci freschi", "finocchi"],
    "peperoni": ["zucchine", "melanzane", "pomodorini"],
    "melanzane": ["zucchine", "peperoni", "funghi champignon"],
    "finocchi": ["cetrioli", "carote", "lattuga"],
    "asparagi": ["fagiolini", "broccoli", "zucchine"],
    "fagiolini": ["asparagi", "zucchine", "broccoli"],
    "funghi champignon": ["zucchine", "melanzane", "spinaci freschi"],
    "piselli": ["fagiolini", "mais dolce", "ceci cotti"],
    "zucca": ["carote", "patate", "zucchine"],
    "cavolo nero": ["spinaci freschi", "broccoli", "lattuga"],
    "sedano": ["finocchi", "carote", "cetrioli"],
    "cipolla": ["finocchi", "carote", "zucchine"],
    "cetrioli": ["finocchi", "lattuga", "zucchine"],
    "mais dolce": ["piselli", "carote", "ceci cotti"],
    "basilico": ["prezzemolo", "rucola"],
    "prezzemolo": ["basilico", "rucola"],
    "banana": ["mela", "pera", "mango"],
    "mela": ["pera", "banana", "arancia"],
    "pera": ["mela", "banana", "kiwi"],
    "arancia": ["kiwi", "fragole", "mela"],
    "kiwi": ["fragole", "arancia", "frutti di bosco"],
    "fragole": ["frutti di bosco", "kiwi", "arancia"],
    "frutti di bosco": ["fragole", "kiwi", "mela"],
    "mango": ["banana", "mela", "pera"],
    "avocado": ["olio extravergine di oliva", "olive nere"],
    "succo di limone": ["arancia", "prezzemolo"],
}


def _seleziona_candidato_offline(ingrediente_orig: str, escludi_candidati: List[str]) -> str:
    norm = ingrediente_orig.strip().lower()
    norm_alias = ALIAS_INGREDIENTI_USDA.get(norm, norm)
    candidati = FALLBACK_SUBSTITUTIONS.get(norm) or FALLBACK_SUBSTITUTIONS.get(norm_alias)
    if not candidati:
        candidati = ["ceci cotti", "riso basmati"]
    for c in candidati:
        if c not in escludi_candidati:
            return c
    return candidati[0]


def _chiama_llm_strutturato(
    ingrediente_orig: str,
    contesto_ricetta: str,
    allergeni_famiglia: List[str],
    escludi_candidati: List[str],
) -> SostituzioneLLMProposal:
    """
    Interroga OpenAI o Groq/Llama 3 vincolando la risposta allo schema Pydantic.
    Include un fallback locale se le API key o le dipendenze non sono configurate.
    """
    openai_key = os.getenv("OPENAI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")

    prompt_sistema = (
        "Sei un assistente culinario per DietHelper AI. "
        "Proponi UN SOLO ingrediente sostituto adatto alla ricetta. "
        "REGOLE ASSOLUTE: "
        "1) NON scrivere MAI grammi, calorie o dosi numeriche. "
        "2) Rispetta rigorosamente gli allergeni vietati della famiglia. "
        "3) NON nominare l'ingrediente originale né allergeni vietati nelle spiegazioni. "
        "4) Usa nomi italiani semplici e standard (es. 'olio extravergine di oliva', 'ceci cotti', 'bevanda di avena', 'farina di riso')."
    )
    prompt_utente = (
        f"Ingrediente da sostituire: '{ingrediente_orig}'.\n"
        f"Contesto ricetta: '{contesto_ricetta}'.\n"
        f"Allergeni VIETATI nella famiglia: {allergeni_famiglia}.\n"
        f"Candidati già scartati da NON riproporre: {escludi_candidati}."
    )

    if HAS_LLM_DEPS and (openai_key or groq_key):
        if groq_key:
            raw_client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=groq_key)
            client = instructor.from_openai(raw_client, mode=instructor.Mode.JSON)
            model_name = "llama-3.3-70b-versatile"
        else:
            raw_client = OpenAI(api_key=openai_key)
            client = instructor.from_openai(raw_client)
            model_name = "gpt-4o-mini"

        return client.chat.completions.create(
            model=model_name,
            response_model=SostituzioneLLMProposal,
            messages=[
                {"role": "system", "content": prompt_sistema},
                {"role": "user", "content": prompt_utente},
            ],
            temperature=0.2,
        )

    scelto = _seleziona_candidato_offline(ingrediente_orig, escludi_candidati)
    return SostituzioneLLMProposal(
        ingrediente_sostituto=scelto,
        motivazione_culinaria="Sostituzione equilibrata per mantenere consistenza e bilanciamento nella preparazione.",
        istruzioni_adattate=f"Incorporare {scelto} nella preparazione seguendo i normali tempi di cottura della ricetta.",
    )


def esegui_safety_loop_sostituzione(
    req: SostituzioneRequest, max_tentativi: int = 3
) -> SostituzioneResponse:
    """
    Esegue il ciclo di proposta e validazione per la sostituzione sicura:
    1. Normalizza gli allergeni della famiglia.
    2. Ottiene una proposta dal modello LLM (o dal fallback locale).
    3. Verifica ingrediente e testo generato contro gli allergeni.
    4. Ricalcola i grammi equivalenti dal database locale.
    """
    allergeni_norm = normalizza_lista_allergeni(req.allergeni_famiglia)
    candidati_scartati: List[str] = []
    ultimo_motivo_blocco = "Nessuna sostituzione sicura trovata."

    for _ in range(max_tentativi):
        proposta = _chiama_llm_strutturato(
            ingrediente_orig=req.ingrediente_originale,
            contesto_ricetta=req.contesto_ricetta or "",
            allergeni_famiglia=allergeni_norm,
            escludi_candidati=candidati_scartati,
        )
        sostituto_raw = proposta.ingrediente_sostituto.strip().lower()
        sostituto = ALIAS_INGREDIENTI_USDA.get(sostituto_raw, sostituto_raw)

        # Accetta solo ingredienti presenti nel database locale 
        if sostituto not in USDA_NUTRITION_DB:
            candidati_scartati.append(sostituto_raw)
            ultimo_motivo_blocco = f"BLOCCATO: '{sostituto_raw}' non è nel database nutrizionale."
            continue

        # Verifica allergeni dell'ingrediente
        is_safe, violazioni = AllergenValidator.verifica_ingrediente(
            sostituto, allergeni_norm
        )
        if not is_safe:
            candidati_scartati.append(sostituto)
            if sostituto_raw != sostituto:
                candidati_scartati.append(sostituto_raw)
            ultimo_motivo_blocco = (
                f"BLOCCATO da AllergenValidator: '{sostituto}' contiene/deriva da {violazioni} "
                f"(incompatibile con allergeni={allergeni_norm})."
            )
            continue

        # Verifica allergeni nel testo generato
        try:
            testo_completo = f"{proposta.motivazione_culinaria} {proposta.istruzioni_adattate}"
            NLPTextSafetyGuardrail.valida_testo(testo_completo, allergeni_norm)
        except AllergenSafetyViolationException as exc:
            candidati_scartati.append(sostituto)
            ultimo_motivo_blocco = f"BLOCCATO da NLPTextSafetyGuardrail: {exc.message}"
            continue

        # Ricalcolo deterministico grammi equivalenti dal DB locale
        grammi_eq, kcal_target, scostamento_pct, richiede_milp = ricalcola_grammi_equivalenti(
            req.ingrediente_originale, req.grammi_originali, sostituto
        )

        return SostituzioneResponse(
            stato="APPROVED",
            from_cache=False,
            ingrediente_originale=req.ingrediente_originale,
            grammi_originali=req.grammi_originali,
            ingrediente_sostituto=sostituto,
            grammi_equivalenti=grammi_eq,
            kcal_target=kcal_target,
            scostamento_macro_percentuale=scostamento_pct,
            richiede_riallineamento_milp=richiede_milp,
            motivazione_culinaria=proposta.motivazione_culinaria,
            istruzioni_adattate=proposta.istruzioni_adattate,
            allergeni_verificati=allergeni_norm,
        )

    return SostituzioneResponse(
        stato="BLOCKED",
        from_cache=False,
        ingrediente_originale=req.ingrediente_originale,
        grammi_originali=req.grammi_originali,
        allergeni_verificati=allergeni_norm,
        motivo_blocco=ultimo_motivo_blocco,
    )