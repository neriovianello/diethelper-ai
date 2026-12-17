import os
import re
from typing import List, Tuple, Optional
from pydantic import BaseModel, Field

# Import opzionali per LLM strutturato (Instructor + OpenAI/Groq)
try:
    import instructor
    from openai import OpenAI
    HAS_LLM_DEPS = True
except ImportError:
    HAS_LLM_DEPS = False


# ==============================================================================
# 1. ECCEZIONI DI SICUREZZA (Requisito RS2)
# ==============================================================================
class AllergenSafetyViolationException(Exception):
    """Sollevata quando un ingrediente o il testo LLM viola gli allergeni della famiglia."""
    def __init__(self, message: str, allergeni_rilevati: List[str]):
        super().__init__(message)
        self.message = message
        self.allergeni_rilevati = allergeni_rilevati


# ==============================================================================
# 2. SCHEMI PYDANTIC (Structured Output - RNF1)
# ==============================================================================
class SostituzioneLLMProposal(BaseModel):
    """
    Contratto JSON rigoroso per l'LLM.
    NOTA: Nessun campo numerico (grammi, kcal, macro) è presente qui:
    l'LLM NON può inventare dosi o valori nutrizionali.
    """
    ingrediente_sostituto: str = Field(
        ...,
        description="Nome semplice e normalizzato del singolo ingrediente sostituto (es. 'olio extravergine di oliva', 'ceci lessi')."
    )
    motivazione_culinaria: str = Field(
        ...,
        description="Breve spiegazione tecnica sul perché funziona nella ricetta, senza inserire grammature."
    )
    istruzioni_adattate: str = Field(
        ...,
        description="Istruzioni operative aggiornate per usare il nuovo ingrediente, senza menzionare allergeni vietati."
    )


class SostituzioneRequest(BaseModel):
    ingrediente_originale: str = Field(..., example="burro")
    grammi_originali: float = Field(..., gt=0, example=50.0)
    allergeni_famiglia: List[str] = Field(
        default=[],
        example=["latte", "frutta_a_guscio"],
        description="Unione A_house degli allergeni di tutti i membri della famiglia."
    )
    contesto_ricetta: Optional[str] = Field(
        default="Preparazione gastronomica generica",
        example="Torta morbida da colazione"
    )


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
    allergeni_verificati: List[str] = []
    motivo_blocco: Optional[str] = None


# ==============================================================================
# 3. DATABASE NUTRIZIONALE CERTIFICATO (USDA / Spoonacular) & ONTOLOGIA FOODON
# ==============================================================================
# Valori certificati per 100g: (kcal, proteine_g, carboidrati_g, lipidi_g)
USDA_NUTRITION_DB = {
    "burro": {"kcal": 717.0, "proteine": 0.9, "carboidrati": 0.1, "lipidi": 81.0},
    "margarina": {"kcal": 717.0, "proteine": 0.2, "carboidrati": 0.7, "lipidi": 80.0},
    "olio extravergine di oliva": {"kcal": 884.0, "proteine": 0.0, "carboidrati": 0.0, "lipidi": 100.0},
    "olio di semi di girasole": {"kcal": 884.0, "proteine": 0.0, "carboidrati": 0.0, "lipidi": 100.0},
    "olio di cocco": {"kcal": 862.0, "proteine": 0.0, "carboidrati": 0.0, "lipidi": 99.0},
    "latte intero": {"kcal": 61.0, "proteine": 3.2, "carboidrati": 4.8, "lipidi": 3.3},
    "bevanda di soia": {"kcal": 43.0, "proteine": 3.3, "carboidrati": 2.5, "lipidi": 1.8},
    "bevanda di avena": {"kcal": 47.0, "proteine": 1.0, "carboidrati": 7.5, "lipidi": 1.5},
    "bevanda di mandorla": {"kcal": 24.0, "proteine": 0.5, "carboidrati": 3.0, "lipidi": 1.1},
    "parmigiano reggiano": {"kcal": 392.0, "proteine": 33.0, "carboidrati": 0.0, "lipidi": 28.0},
    "lievito alimentare": {"kcal": 325.0, "proteine": 45.0, "carboidrati": 35.0, "lipidi": 5.0},
    "petto di pollo": {"kcal": 110.0, "proteine": 23.1, "carboidrati": 0.0, "lipidi": 1.2},
    "tofu": {"kcal": 76.0, "proteine": 8.0, "carboidrati": 1.9, "lipidi": 4.8},
    "ceci lessi": {"kcal": 164.0, "proteine": 8.9, "carboidrati": 27.4, "lipidi": 2.6},
    "lenticchie lesse": {"kcal": 116.0, "proteine": 9.0, "carboidrati": 20.1, "lipidi": 0.4},
    "farina 00": {"kcal": 364.0, "proteine": 10.3, "carboidrati": 76.3, "lipidi": 1.0},
    "farina di riso": {"kcal": 366.0, "proteine": 6.0, "carboidrati": 80.0, "lipidi": 1.4},
    "farina di mandorle": {"kcal": 579.0, "proteine": 21.2, "carboidrati": 21.6, "lipidi": 49.9},
    "uova": {"kcal": 143.0, "proteine": 12.6, "carboidrati": 0.7, "lipidi": 9.5},
    "semi di lino macinati": {"kcal": 534.0, "proteine": 18.3, "carboidrati": 28.9, "lipidi": 42.2},
    "panna fresca": {"kcal": 337.0, "proteine": 2.1, "carboidrati": 2.8, "lipidi": 35.0},
    "crema di anacardi": {"kcal": 553.0, "proteine": 18.2, "carboidrati": 30.2, "lipidi": 43.8},
}

# Ontologia degli Allergeni (Reg. UE 1169/2011 + relazioni tassonomiche stile FoodOn)
FOODON_ALLERGEN_ONTOLOGY = {
    "burro": ["latte"],
    "margarina": ["latte", "soia"],  # Ereditarietà ontologica: tracce grassi del latte o lecitina di soia
    "latte intero": ["latte"],
    "panna fresca": ["latte"],
    "parmigiano reggiano": ["latte"],
    "yogurt": ["latte"],
    "bevanda di soia": ["soia"],
    "tofu": ["soia"],
    "salsa di soia": ["soia", "glutine"],
    "bevanda di mandorla": ["frutta_a_guscio"],
    "farina di mandorle": ["frutta_a_guscio"],
    "crema di anacardi": ["frutta_a_guscio"],
    "noci": ["frutta_a_guscio"],
    "nocciole": ["frutta_a_guscio"],
    "arachidi": ["arachidi"],
    "farina 00": ["glutine"],
    "pasta": ["glutine"],
    "pangrattato": ["glutine"],
    "uova": ["uova"],
    "gamberi": ["crostacei"],
    "salmone": ["pesce"],
    "sedano": ["sedano"],
    "senape": ["senape"],
    "semi di sesamo": ["sesamo"],
}

# Parole chiave per il Guardrail NLP sul testo libero (Requisito RS2)
ALLERGEN_KEYWORDS_NLP = {
    "latte": ["latte", "burro", "panna", "formaggio", "parmigiano", "ricotta", "mozzarella", "yogurt", "margarina", "latticini"],
    "glutine": ["farina 00", "frumento", "grano", "orzo", "segale", "pangrattato", "pasta", "pane", "glutine"],
    "frutta_a_guscio": ["mandorle", "mandorla", "noci", "noce", "nocciole", "nocciola", "anacardi", "pistacchi", "pinoli", "granella"],
    "arachidi": ["arachidi", "arachide", "burro d'arachidi"],
    "soia": ["soia", "tofu", "edamame", "miso", "lecitina"],
    "uova": ["uovo", "uova", "albume", "tuorlo", "maionese"],
    "pesce": ["pesce", "salmone", "tonno", "merluzzo", "acciughe"],
    "crostacei": ["gamberi", "gamberetti", "granchio", "aragosta", "scampi"],
    "sesamo": ["sesamo", "tahin", "tahina"],
    "sedano": ["sedano"],
    "senape": ["senape"],
    "solfiti": ["solfiti", "vino"],
    "lupini": ["lupini", "lupino"],
    "molluschi": ["cozze", "vongole", "calamari", "polpo"],
}


# ==============================================================================
# 4. ALLERGEN VALIDATOR & NLP TEXT SAFETY GUARDRAIL (RS1 & RS2)
# ==============================================================================
class AllergenValidator:
    """Safety Gate deterministico a tolleranza zero (Requisito RS1)."""

    @staticmethod
    def normalizza(testo: str) -> str:
        return testo.strip().lower()

    @classmethod
    def get_allergeni_ingrediente(cls, ingrediente: str) -> List[str]:
        ing_norm = cls.normalizza(ingrediente)
        trovati = set(FOODON_ALLERGEN_ONTOLOGY.get(ing_norm, []))

        # Controllo lessicale aggiuntivo per varianti composte
        for allergene, keywords in ALLERGEN_KEYWORDS_NLP.items():
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", ing_norm):
                    trovati.add(allergene)

        return sorted(list(trovati))

    @classmethod
    def verifica_ingrediente(
        cls, ingrediente: str, allergeni_famiglia: List[str]
    ) -> Tuple[bool, List[str]]:
        """
        Restituisce (is_safe, allergeni_violati).
        """
        a_house = {cls.normalizza(a) for a in allergeni_famiglia}
        allergeni_ing = set(cls.get_allergeni_ingrediente(ingrediente))
        violazioni = sorted(list(a_house.intersection(allergeni_ing)))
        return (len(violazioni) == 0, violazioni)


class NLPTextSafetyGuardrail:
    """
    Parser NLP che ispeziona le istruzioni generate dall'LLM prima di inviarle
    al client, bloccando allergeni nascosti o guarnizioni non richieste (RS2).
    """

    @staticmethod
    def valida_testo(testo: str, allergeni_famiglia: List[str]) -> None:
        testo_norm = testo.lower()
        violazioni = []

        for allergene in allergeni_famiglia:
            all_norm = allergene.strip().lower()
            keywords = ALLERGEN_KEYWORDS_NLP.get(all_norm, [all_norm])
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", testo_norm):
                    violazioni.append(f"{all_norm} (rilevato: '{kw}')")

        if violazioni:
            raise AllergenSafetyViolationException(
                message=f"Allergene nascosto rilevato nel testo LLM: {', '.join(violazioni)}",
                allergeni_rilevati=violazioni
            )


# ==============================================================================
# 5. RICALCOLO DETERMINISTICO GRAMMATURE (RNF1)
# ==============================================================================
def ricalcola_grammi_equivalenti(
    ingrediente_orig: str,
    grammi_orig: float,
    ingrediente_sost: str
) -> Tuple[float, float, float, bool]:
    """
    Calcola la grammatura equivalente del sostituto basandosi sul DB certificato USDA.
    Restituisce: (grammi_sostituto, kcal_target, scostamento_macro_pct, richiede_riallineamento_milp)
    """
    orig_norm = ingrediente_orig.strip().lower()
    sost_norm = ingrediente_sost.strip().lower()

    dati_orig = USDA_NUTRITION_DB.get(orig_norm)
    dati_sost = USDA_NUTRITION_DB.get(sost_norm)

    # Se un ingrediente non è ancora nel dizionario locale, usa una stima prudenziale 1:1
    if not dati_orig or not dati_sost or dati_sost["kcal"] <= 0:
        kcal_stimate = (dati_orig["kcal"] * grammi_orig / 100.0) if dati_orig else 100.0
        return round(grammi_orig, 1), round(kcal_stimate, 1), 0.0, False

    kcal_target = (dati_orig["kcal"] / 100.0) * grammi_orig
    grammi_sost = (kcal_target / dati_sost["kcal"]) * 100.0

    # Verifica scostamento proteico/macronutrizionale (soglia ±5% come da Sezione 5.1)
    prot_orig = (dati_orig["proteine"] / 100.0) * grammi_orig
    prot_sost = (dati_sost["proteine"] / 100.0) * grammi_sost
    denom = max(kcal_target, 1.0)
    # Differenza energetica dovuta allo scostamento proteico (4 kcal/g)
    scostamento_pct = abs((prot_sost - prot_orig) * 4.0) / denom * 100.0
    richiede_milp = scostamento_pct > 5.0

    return round(grammi_sost, 1), round(kcal_target, 1), round(scostamento_pct, 2), richiede_milp


# ==============================================================================
# 6. CHIAMATA LLM CON STRUCTURED OUTPUT + SAFETY LOOP
# ==============================================================================
def _chiama_llm_strutturato(
    ingrediente_orig: str,
    contesto_ricetta: str,
    allergeni_famiglia: List[str],
    escludi_candidati: List[str]
) -> SostituzioneLLMProposal:
    """
    Interroga OpenAI o Groq/Llama 3 vincolando la risposta allo schema Pydantic.
    Include un fallback deterministico se le API key non sono configurate.
    """
    openai_key = os.getenv("OPENAI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")

    prompt_sistema = (
        "Sei un assistente culinario per DietHelper AI. "
        "Proponi UN SOLO ingrediente sostituto adatto alla ricetta. "
        "REGOLE ASSOLUTE: "
        "1) NON scrivere MAI grammi, calorie o dosi numeriche. "
        "2) Rispetta rigorosamente gli allergeni vietati della famiglia. "
        "3) Usa nomi italiani semplici e standard (es. 'olio extravergine di oliva', 'ceci lessi', 'bevanda di avena', 'farina di riso')."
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

    # Fallback locale (utile in fase di test offline / senza API key)
    fallback_map = {
        "burro": ["margarina", "olio extravergine di oliva", "olio di cocco"],
        "latte intero": ["bevanda di soia", "bevanda di avena", "bevanda di mandorla"],
        "petto di pollo": ["tofu", "ceci lessi", "lenticchie lesse"],
        "farina 00": ["farina di mandorle", "farina di riso"],
        "panna fresca": ["crema di anacardi", "bevanda di avena"],
        "parmigiano reggiano": ["lievito alimentare"],
        "uova": ["semi di lino macinati"],
    }
    candidati = fallback_map.get(ingrediente_orig.strip().lower(), ["olio extravergine di oliva"])
    scelto = next((c for c in candidati if c not in escludi_candidati), candidati[0])

    return SostituzioneLLMProposal(
        ingrediente_sostituto=scelto,
        motivazione_culinaria="Sostituzione equilibrata per rimpiazzare l'ingrediente originale mantenendo la consistenza nella preparazione.",
        istruzioni_adattate=f"Incorporare {scelto} al posto dell'ingrediente originale seguendo i normali tempi di cottura della ricetta."
    )


def esegui_safety_loop_sostituzione(req: SostituzioneRequest, max_tentativi: int = 2) -> SostituzioneResponse:
    """
    Orchestra l'intero Safety Loop della Fase 5:
    1. Chiede una proposta semantica all'LLM (solo nome sostituto + istruzioni).
    2. Valida l'ingrediente contro l'ontologia FoodOn e gli allergeni A_house.
    3. Scansiona il testo generato con NLPTextSafetyGuardrail.
    4. Ricalcola i grammi equivalenti dal database certificato USDA.
    """
    candidati_scartati: List[str] = []
    ultimo_motivo_blocco = "Nessuna sostituzione sicura trovata."

    for _ in range(max_tentativi):
        proposta = _chiama_llm_strutturato(
            ingrediente_orig=req.ingrediente_originale,
            contesto_ricetta=req.contesto_ricetta or "",
            allergeni_famiglia=req.allergeni_famiglia,
            escludi_candidati=candidati_scartati,
        )
        sostituto = proposta.ingrediente_sostituto.strip().lower()

        # Step A: Controllo Hard Constraint sugli allergeni (RS1)
        is_safe, violazioni = AllergenValidator.verifica_ingrediente(
            sostituto, req.allergeni_famiglia
        )
        if not is_safe:
            candidati_scartati.append(sostituto)
            ultimo_motivo_blocco = (
                f"BLOCCATO da AllergenValidator: '{sostituto}' contiene/deriva da {violazioni} "
                f"(incompatibile con A_house={req.allergeni_famiglia})."
            )
            continue

        # Step B: Controllo NLP sul testo delle istruzioni (RS2)
        try:
            testo_completo = f"{proposta.motivazione_culinaria} {proposta.istruzioni_adattate}"
            NLPTextSafetyGuardrail.valida_testo(testo_completo, req.allergeni_famiglia)
        except AllergenSafetyViolationException as exc:
            candidati_scartati.append(sostituto)
            ultimo_motivo_blocco = f"BLOCCATO da NLPTextSafetyGuardrail: {exc.message}"
            continue

        # Step C: Ricalcolo deterministico grammi da DB certificato (RNF1)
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
            allergeni_verificati=req.allergeni_famiglia,
        )

    # Se tutti i tentativi violano i vincoli di sicurezza, blocca in modo sicuro (Fail-Safe)
    return SostituzioneResponse(
        stato="BLOCKED",
        from_cache=False,
        ingrediente_originale=req.ingrediente_originale,
        grammi_originali=req.grammi_originali,
        allergeni_verificati=req.allergeni_famiglia,
        motivo_blocco=ultimo_motivo_blocco,
    )