import math
import time
from datetime import date
from typing import Any, Dict, List, Optional, Set, Tuple

from ortools.sat.python import cp_model

# Alias allergeni allineati a users_service.py, ai_safety.py e seed_recipes.json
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

# Normalizzazione nomi tra dispensa (es. "Latte Intero", "Petto di Pollo") e seed_recipes.json
ALIAS_INGREDIENTI: Dict[str, str] = {
    "latte intero": "latte parzialmente scremato",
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
    "tofu": "tofu al naturale",
    "spinaci": "spinaci freschi",
    "pomodori": "pomodori ramati",
    "pomodoro": "pomodori ramati",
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
    "pita integrale": "pane integrale",
    "limone": "succo di limone",
    "limoni": "succo di limone",
    "marmellata": "confettura di fragole",
    "muesli": "muesli con avena e nocciole",
    "edamame": "edamame sgusciati",
    "vongole": "vongole con guscio",
    "broccoletti": "broccoli",
    "banane": "banana",
    "mele": "mela",
    "pere": "pera",
    "arance": "arancia",
    "cipolle": "cipolla",
    "zucchina": "zucchine",
    "carota": "carote",
    "patata": "patate",
    "peperone": "peperoni",
    "melanzana": "melanzane",
    "finocchio": "finocchi",
    "cetriolo": "cetrioli",
}

# Peso/volume medio per singola unità ("pz"): (valore, unita_base)
PESO_MEDIO_PER_PEZZO: Dict[str, Tuple[float, str]] = {
    "uova": (60.0, "g"),
    "banana": (120.0, "g"),
    "mela": (150.0, "g"),
    "pera": (150.0, "g"),
    "arancia": (150.0, "g"),
    "kiwi": (75.0, "g"),
    "avocado": (150.0, "g"),
    "mango": (250.0, "g"),
    "succo di limone": (30.0, "ml"),
    "patate": (150.0, "g"),
    "carote": (80.0, "g"),
    "zucchine": (180.0, "g"),
    "pomodori ramati": (120.0, "g"),
    "pomodorini": (20.0, "g"),
    "cipolla": (100.0, "g"),
    "peperoni": (180.0, "g"),
    "melanzane": (250.0, "g"),
    "finocchi": (200.0, "g"),
    "cetrioli": (200.0, "g"),
    "mozzarella vaccina": (125.0, "g"),
    "yogurt greco 0%": (170.0, "g"),
    "tonno al naturale": (80.0, "g"),
    "tonno sott'olio sgocciolato": (80.0, "g"),
    "piadina integrale": (100.0, "g"),
    "fette biscottate integrali": (10.0, "g"),
    "gallette di riso": (9.0, "g"),
    "gallette di mais": (9.0, "g"),
}

# Formati commerciali minimi al supermercato: (quantita_confezione, unita)
CONFEZIONI_MINIME_COMMERCIALI: Dict[str, Tuple[float, str]] = {
    "pasta integrale": (500, "g"),
    "spaghetti integrali": (500, "g"),
    "penne integrali": (500, "g"),
    "fusilli integrali": (500, "g"),
    "rigatoni di semola": (500, "g"),
    "pasta corta di semola": (500, "g"),
    "spaghetti di semola": (500, "g"),
    "pasta di mais senza glutine": (400, "g"),
    "gnocchi di patate": (500, "g"),
    "riso basmati": (500, "g"),
    "riso carnaroli": (500, "g"),
    "riso integrale": (500, "g"),
    "riso venere": (500, "g"),
    "farro perlato": (500, "g"),
    "orzo perlato": (500, "g"),
    "quinoa": (400, "g"),
    "cous cous": (500, "g"),
    "fiocchi di avena": (500, "g"),
    "fiocchi di mais": (375, "g"),
    "muesli con avena e nocciole": (375, "g"),
    "farina di riso": (500, "g"),
    "farina di grano saraceno": (500, "g"),
    "farina di mais per polenta": (500, "g"),
    "pangrattato": (250, "g"),
    "pane integrale": (400, "g"),
    "pane di segale": (400, "g"),
    "pane senza glutine": (300, "g"),
    "piadina integrale": (300, "g"),
    "fette biscottate integrali": (300, "g"),
    "gallette di riso": (130, "g"),
    "gallette di mais": (130, "g"),
    "uova": (360, "g"),
    "albume d'uovo": (500, "g"),
    "latte parzialmente scremato": (1000, "ml"),
    "bevanda di soia": (1000, "ml"),
    "bevanda al cocco": (1000, "ml"),
    "yogurt greco 0%": (170, "g"),
    "yogurt di soia al naturale": (250, "g"),
    "ricotta vaccina": (250, "g"),
    "mozzarella vaccina": (125, "g"),
    "parmigiano reggiano": (100, "g"),
    "grana padano": (100, "g"),
    "pecorino romano": (100, "g"),
    "feta": (150, "g"),
    "petto di pollo": (300, "g"),
    "fesa di tacchino": (300, "g"),
    "controfiletto di manzo": (250, "g"),
    "manzo magro": (300, "g"),
    "arista di maiale": (300, "g"),
    "bresaola": (90, "g"),
    "prosciutto cotto magro": (100, "g"),
    "filetto di salmone": (250, "g"),
    "salmone affumicato": (100, "g"),
    "filetto di merluzzo": (300, "g"),
    "filetto di orata": (300, "g"),
    "filetto di sgombro": (250, "g"),
    "tonno al naturale": (80, "g"),
    "tonno sott'olio sgocciolato": (80, "g"),
    "gamberetti sgusciati": (250, "g"),
    "calamari puliti": (300, "g"),
    "seppie pulite": (300, "g"),
    "vongole con guscio": (500, "g"),
    "ceci cotti": (240, "g"),
    "lenticchie cotte": (240, "g"),
    "lenticchie rosse decorticate": (400, "g"),
    "fagioli neri cotti": (240, "g"),
    "fagioli cannellini cotti": (240, "g"),
    "tofu al naturale": (200, "g"),
    "tempeh": (200, "g"),
    "edamame sgusciati": (300, "g"),
    "passata di pomodoro": (700, "g"),
    "pomodori pelati": (400, "g"),
    "olio extravergine di oliva": (750, "g"),
    "olio di sesamo": (250, "g"),
    "salsa di soia": (150, "ml"),
    "miele": (250, "g"),
    "confettura di fragole": (250, "g"),
    "burro di arachidi": (250, "g"),
    "crema spalmabile alle nocciole": (200, "g"),
    "tahina": (200, "g"),
    "sciroppo d'acero": (250, "g"),
    "cacao amaro in polvere": (75, "g"),
    "curry in polvere": (40, "g"),
    "mandorle": (100, "g"),
    "noci": (100, "g"),
    "pinoli": (50, "g"),
    "semi di zucca": (100, "g"),
    "semi di chia": (150, "g"),
    "semi di lino": (150, "g"),
    "semi di sesamo": (100, "g"),
    "olive nere": (150, "g"),
    "capperi": (90, "g"),
    "patate": (1000, "g"),
    "carote": (500, "g"),
    "zucchine": (500, "g"),
    "pomodorini": (300, "g"),
    "pomodori ramati": (500, "g"),
    "broccoli": (400, "g"),
    "spinaci freschi": (250, "g"),
    "lattuga": (200, "g"),
    "rucola": (100, "g"),
    "peperoni": (400, "g"),
    "melanzane": (400, "g"),
    "finocchi": (400, "g"),
    "asparagi": (350, "g"),
    "fagiolini": (400, "g"),
    "funghi champignon": (300, "g"),
    "piselli": (300, "g"),
    "zucca": (500, "g"),
    "cavolo nero": (300, "g"),
    "sedano": (300, "g"),
    "cipolla": (500, "g"),
    "cetrioli": (300, "g"),
    "mais dolce": (150, "g"),
    "basilico": (30, "g"),
    "prezzemolo": (30, "g"),
    "banana": (500, "g"),
    "mela": (500, "g"),
    "pera": (500, "g"),
    "arancia": (500, "g"),
    "kiwi": (300, "g"),
    "fragole": (250, "g"),
    "frutti di bosco": (125, "g"),
    "avocado": (200, "g"),
    "mango": (300, "g"),
    "succo di limone": (200, "ml"),
}

GIORNI_SETTIMANA = [
    "Lunedì",
    "Martedì",
    "Mercoledì",
    "Giovedì",
    "Venerdì",
    "Sabato",
    "Domenica",
]
CATEGORIE_PASTO = ["colazione", "pranzo", "cena"]


def normalizza_nome_ingrediente(nome: str) -> str:
    clean = nome.strip().lower()
    return ALIAS_INGREDIENTI.get(clean, clean)


def normalizza_allergeni(allergeni: Optional[List[str]]) -> Set[str]:
    if not allergeni:
        return set()
    risultato = set()
    for a in allergeni:
        clean = a.strip().lower().replace(" ", "_")
        risultato.add(ALIAS_ALLERGENI.get(clean, clean))
    return risultato


def parse_data_scadenza(valore: Any) -> Optional[date]:
    if valore is None:
        return None
    if isinstance(valore, date):
        return valore
    if isinstance(valore, str) and valore.strip():
        try:
            return date.fromisoformat(valore.strip()[:10])
        except ValueError:
            return None
    return None


def _info_peso_pezzo(nome_ingrediente: Optional[str]) -> Tuple[float, str]:
    if not nome_ingrediente:
        return (100.0, "g")
    nome_norm = normalizza_nome_ingrediente(nome_ingrediente)
    return PESO_MEDIO_PER_PEZZO.get(nome_norm, (100.0, "g"))


def converti_unita(
    quantita: float,
    unita_da: str,
    unita_a: str,
    nome_ingrediente: Optional[str] = None,
) -> float:
    u_da = unita_da.strip().lower()
    u_a = unita_a.strip().lower()
    if u_da == u_a:
        return quantita

    if u_da == "pz" and u_a in ("g", "kg", "ml", "l"):
        peso_pz, _ = _info_peso_pezzo(nome_ingrediente)
        val_base = quantita * peso_pz
        return val_base / 1000.0 if u_a in ("kg", "l") else val_base

    if u_a == "pz" and u_da in ("g", "kg", "ml", "l"):
        peso_pz, _ = _info_peso_pezzo(nome_ingrediente)
        val_base = quantita * 1000.0 if u_da in ("kg", "l") else quantita
        return val_base / peso_pz if peso_pz > 0 else quantita

    if u_da in ("kg", "l") and u_a in ("g", "ml"):
        return quantita * 1000.0
    if u_da in ("g", "ml") and u_a in ("kg", "l"):
        return quantita / 1000.0
    return quantita


def prepara_dispensa(
    dispensa_grezza: Optional[List[Any]],
    data_riferimento: date,
) -> Dict[str, Dict[str, Any]]:
    """
    Aggrega gli ingredienti disponibili in dispensa (escludendo quelli già scaduti),
    normalizzando kg->g, l->ml e pz->g/ml, e assegna un peso di urgenza inversamente
    proporzionale ai giorni alla scadenza.
    """
    stock: Dict[str, Dict[str, Any]] = {}
    if not dispensa_grezza:
        return stock

    for item in dispensa_grezza:
        nome_raw = item.get("nome", "")
        if not nome_raw:
            continue
        nome_norm = normalizza_nome_ingrediente(str(nome_raw))
        qta = float(item.get("quantita", 0) or 0)
        unita = str(item.get("unita", "g") or "g").strip().lower()

        if qta <= 0:
            continue

        if unita == "kg":
            qta *= 1000.0
            unita = "g"
        elif unita == "l":
            qta *= 1000.0
            unita = "ml"
        elif unita == "pz":
            peso_pz, unita_base = _info_peso_pezzo(nome_norm)
            qta *= peso_pz
            unita = unita_base

        scadenza = parse_data_scadenza(item.get("scadenza"))
        if scadenza is not None:
            giorni_residui = (scadenza - data_riferimento).days
            if giorni_residui < 0:
                continue
        else:
            giorni_residui = 30

        if giorni_residui <= 2:
            urgenza = 10
        elif giorni_residui <= 5:
            urgenza = 7
        elif giorni_residui <= 10:
            urgenza = 4
        else:
            urgenza = 2

        if nome_norm not in stock:
            stock[nome_norm] = {
                "quantita": qta,
                "unita": unita,
                "giorni_min_scadenza": giorni_residui,
                "urgenza": urgenza,
            }
        else:
            stock[nome_norm]["quantita"] += converti_unita(
                qta, unita, stock[nome_norm]["unita"], nome_ingrediente=nome_norm
            )
            stock[nome_norm]["giorni_min_scadenza"] = min(
                stock[nome_norm]["giorni_min_scadenza"], giorni_residui
            )
            stock[nome_norm]["urgenza"] = max(stock[nome_norm]["urgenza"], urgenza)

    return stock


def calcola_punteggio_dispensa_ricetta(
    ricetta: Dict[str, Any],
    stock_dispensa: Dict[str, Dict[str, Any]],
) -> int:
    """Premia le ricette che consumano alimenti presenti in dispensa vicini alla scadenza."""
    if not stock_dispensa:
        return 0

    score = 0
    for ing in ricetta.get("ingredienti", []):
        nome_norm = normalizza_nome_ingrediente(ing["nome"])
        if nome_norm == "acqua":
            continue
        if nome_norm in stock_dispensa:
            info = stock_dispensa[nome_norm]
            qta_disp = info["quantita"]
            qta_richiesta = converti_unita(
                float(ing.get("quantita", 0)),
                str(ing.get("unita", "g")),
                info["unita"],
                nome_ingrediente=nome_norm,
            )
            if qta_disp > 0 and qta_richiesta > 0:
                rapporto_copertura = min(1.0, qta_disp / qta_richiesta)
                score += int(round(info["urgenza"] * 10 * rapporto_copertura))
    return score


def _risolvi_modello_cpsat(
    ricette_per_cat: Dict[str, List[Dict[str, Any]]],
    punteggi_dispensa: Dict[str, int],
    target_kcal: int,
    tolleranza_kcal_pct: Optional[float],
    max_ripetizioni_settimana: int,
    min_pasti_con_dispensa: int,
    timeout_sec: float = 0.22,
    stock_dispensa: Optional[Dict[str, Dict[str, Any]]] = None,
    fattore_scala_stima: float = 1.0,
    stop_on_first: bool = False,
) -> Optional[Dict[int, Dict[str, Dict[str, Any]]]]:
    """
    Costruisce e risolve il modello CP-SAT su 21 pasti (7 giorni x 3 pasti)
    usando 1 worker e step di copertura dispensa al 5%.
    """
    model = cp_model.CpModel()

    x: Dict[Tuple[int, str, int], cp_model.IntVar] = {}
    kcal_cache: Dict[Tuple[str, int], int] = {}

    for cat in CATEGORIE_PASTO:
        for idx, rec in enumerate(ricette_per_cat[cat]):
            kcal_cache[(cat, idx)] = int(round(rec["kcal"]))

    for d in range(7):
        for cat in CATEGORIE_PASTO:
            for idx in range(len(ricette_per_cat[cat])):
                x[(d, cat, idx)] = model.NewBoolVar(f"x_d{d}_{cat}_{idx}")

    # 1. Esattamente 1 colazione, 1 pranzo e 1 cena al giorno (21 pasti totali)
    for d in range(7):
        for cat in CATEGORIE_PASTO:
            model.add(
                sum(x[(d, cat, idx)] for idx in range(len(ricette_per_cat[cat]))) == 1
            )

    # 2. Varietà settimanale: limite ripetizioni ed evitamento giorni consecutivi
    for cat in CATEGORIE_PASTO:
        num_rec = len(ricette_per_cat[cat])
        eff_max_rep = max(max_ripetizioni_settimana, math.ceil(7 / max(1, num_rec)))
        for idx in range(num_rec):
            model.add(sum(x[(d, cat, idx)] for d in range(7)) <= eff_max_rep)
            if num_rec >= 2:
                for d in range(6):
                    model.add(x[(d, cat, idx)] + x[(d + 1, cat, idx)] <= 1)

    # 3. Utilizzo minimo della dispensa (attivo solo in modalità strict)
    if min_pasti_con_dispensa > 0:
        pasti_con_dispensa = [
            x[(d, cat, idx)]
            for d in range(7)
            for cat in CATEGORIE_PASTO
            for idx, rec in enumerate(ricette_per_cat[cat])
            if punteggi_dispensa.get(rec["id"], 0) > 0
        ]
        model.add(sum(pasti_con_dispensa) >= min_pasti_con_dispensa)

    # 4. Vincoli calorici e scostamento giornaliero
    deviazioni_giornaliere: List[cp_model.IntVar] = []
    min_kcal = (
        int(round(target_kcal * (1.0 - tolleranza_kcal_pct)))
        if tolleranza_kcal_pct is not None
        else 0
    )
    max_kcal = (
        int(round(target_kcal * (1.0 + tolleranza_kcal_pct)))
        if tolleranza_kcal_pct is not None
        else 20000
    )

    for d in range(7):
        kcal_giorno = sum(
            kcal_cache[(cat, idx)] * x[(d, cat, idx)]
            for cat in CATEGORIE_PASTO
            for idx in range(len(ricette_per_cat[cat]))
        )

        if tolleranza_kcal_pct is not None:
            model.add(kcal_giorno >= min_kcal)
            model.add(kcal_giorno <= max_kcal)

        dev = model.NewIntVar(0, 10000, f"dev_kcal_d{d}")
        model.add(dev >= kcal_giorno - target_kcal)
        model.add(dev >= target_kcal - kcal_giorno)
        deviazioni_giornaliere.append(dev)

    # Obiettivo: minimizza scostamento calorico + massimizza copertura dispensa (limitata allo stock)
    tot_dev_kcal = sum(deviazioni_giornaliere)

    if stock_dispensa:
        scala = max(0.25, fattore_scala_stima)
        ing_per_ricetta: Dict[Tuple[str, int], List[Tuple[str, int]]] = {}
        for cat in CATEGORIE_PASTO:
            for idx, rec in enumerate(ricette_per_cat[cat]):
                lista_ing: List[Tuple[str, int]] = []
                for ing in rec.get("ingredienti", []):
                    nome_norm = normalizza_nome_ingrediente(ing["nome"])
                    if nome_norm == "acqua" or nome_norm not in stock_dispensa:
                        continue
                    info = stock_dispensa[nome_norm]
                    qta_rich = (
                        converti_unita(
                            float(ing.get("quantita", 0)),
                            str(ing.get("unita", "g")),
                            info["unita"],
                            nome_ingrediente=nome_norm,
                        )
                        * scala
                    )
                    qta_rich_int = int(round(qta_rich))
                    if qta_rich_int > 0:
                        lista_ing.append((nome_norm, qta_rich_int))
                if lista_ing:
                    ing_per_ricetta[(cat, idx)] = lista_ing

        usi_per_ing: Dict[str, List[Tuple[cp_model.IntVar, int]]] = {}
        for (cat, idx), lista_ing in ing_per_ricetta.items():
            for d in range(7):
                var = x[(d, cat, idx)]
                for nome_norm, qta_rich_int in lista_ing:
                    usi_per_ing.setdefault(nome_norm, []).append((var, qta_rich_int))

        bonus_terms = []
        for ing_idx, (nome_norm, usi) in enumerate(usi_per_ing.items()):
            info = stock_dispensa[nome_norm]
            qta_disp_int = max(1, int(round(info["quantita"])))
            # Step al 5% (0..20): dominio e coefficienti 5x più compatti
            cop_step = model.NewIntVar(0, 20, f"cop_{ing_idx}")
            tot_usato = sum(q * var for var, q in usi)
            model.add(cop_step * qta_disp_int <= 20 * tot_usato)
            bonus_terms.append(info["urgenza"] * 5 * cop_step)

        tot_bonus_dispensa = sum(bonus_terms) if bonus_terms else 0
        model.minimize(10 * tot_dev_kcal - tot_bonus_dispensa)
    else:
        model.minimize(10 * tot_dev_kcal)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.05, timeout_sec)
    solver.parameters.num_search_workers = 1
    if stop_on_first:
        solver.parameters.stop_after_first_solution = True
    else:
        solver.parameters.relative_gap_limit = 0.05

    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None

    piano: Dict[int, Dict[str, Dict[str, Any]]] = {}
    for d in range(7):
        piano[d] = {}
        for cat in CATEGORIE_PASTO:
            for idx, rec in enumerate(ricette_per_cat[cat]):
                if solver.value(x[(d, cat, idx)]) == 1:
                    piano[d][cat] = rec
                    break
    return piano


def calcola_lista_spesa_differenziale(
    piano_settimanale: List[Dict[str, Any]],
    dispensa: Optional[List[Any]] = None,
    num_persone: int = 1,
    data_riferimento: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """
    Calcola la Lista della Spesa Differenziale:
    - Aggrega tutti gli ingredienti richiesti dai 21 pasti (moltiplicati per num_persone).
    - Sottrae gli ingredienti non scaduti già presenti in dispensa.
    - Arrotonda per eccesso alle confezioni commerciali minime.
    """
    ref_date = data_riferimento or date.today()
    stock_dispensa = prepara_dispensa(dispensa, ref_date)

    fabbisogno: Dict[str, Dict[str, Any]] = {}
    for giorno in piano_settimanale:
        pasti = giorno.get("pasti", {})
        for cat in CATEGORIE_PASTO:
            ricetta = pasti.get(cat)
            if not ricetta:
                continue
            for ing in ricetta.get("ingredienti", []):
                nome_norm = normalizza_nome_ingrediente(ing["nome"])
                if nome_norm == "acqua":
                    continue
                qta = float(ing.get("quantita", 0)) * max(1, num_persone)
                unita = str(ing.get("unita", "g")).strip().lower()

                if nome_norm not in fabbisogno:
                    fabbisogno[nome_norm] = {"quantita": qta, "unita": unita}
                else:
                    fabbisogno[nome_norm]["quantita"] += converti_unita(
                        qta,
                        unita,
                        fabbisogno[nome_norm]["unita"],
                        nome_ingrediente=nome_norm,
                    )

    lista_spesa: List[Dict[str, Any]] = []
    for nome_ing in sorted(fabbisogno.keys()):
        req_qta = fabbisogno[nome_ing]["quantita"]
        req_unita = fabbisogno[nome_ing]["unita"]

        disp_qta = 0.0
        if nome_ing in stock_dispensa:
            disp_info = stock_dispensa[nome_ing]
            disp_qta = converti_unita(
                disp_info["quantita"],
                disp_info["unita"],
                req_unita,
                nome_ingrediente=nome_ing,
            )

        mancante_netto = max(0.0, req_qta - disp_qta)
        if mancante_netto <= 1e-6:
            continue

        formato_conf, unita_conf = CONFEZIONI_MINIME_COMMERCIALI.get(
            nome_ing,
            (100.0, "g")
            if req_unita == "g"
            else (250.0, "ml")
            if req_unita == "ml"
            else (1.0, req_unita),
        )
        mancante_in_unita_conf = converti_unita(
            mancante_netto,
            req_unita,
            unita_conf,
            nome_ingrediente=nome_ing,
        )
        num_confezioni = max(1, math.ceil(mancante_in_unita_conf / formato_conf))
        qta_commerciale = round(num_confezioni * formato_conf, 1)

        lista_spesa.append(
            {
                "ingrediente": nome_ing,
                "quantita_necessaria": round(req_qta, 1),
                "quantita_in_dispensa": round(min(req_qta, disp_qta), 1),
                "quantita_netta_mancante": round(mancante_netto, 1),
                "unita": unita_conf,
                "formato_confezione_minima": formato_conf,
                "numero_confezioni": num_confezioni,
                "quantita_da_acquistare": qta_commerciale,
            }
        )

    return lista_spesa


def _scala_ricetta(ricetta: Dict[str, Any], fattore: float) -> Dict[str, Any]:
    """Crea una copia della ricetta con calorie, macro e grammature scalate."""
    nuova = dict(ricetta)
    nuova["kcal"] = round(float(ricetta["kcal"]) * fattore, 1)
    nuova["fattore_scala"] = round(fattore, 3)

    macro = ricetta.get("macro", {})
    nuova["macro"] = {
        "proteine_g": round(float(macro.get("proteine_g", 0.0)) * fattore, 1),
        "carboidrati_g": round(float(macro.get("carboidrati_g", 0.0)) * fattore, 1),
        "grassi_g": round(float(macro.get("grassi_g", 0.0)) * fattore, 1),
    }

    nuovi_ing = []
    for ing in ricetta.get("ingredienti", []):
        ing_copia = dict(ing)
        ing_copia["quantita"] = round(float(ing["quantita"]) * fattore, 1)
        nuovi_ing.append(ing_copia)
    nuova["ingredienti"] = nuovi_ing
    return nuova


def genera_piano_settimanale(
    target_kcal_giornaliero: float = 1500.0,
    allergeni_famiglia: Optional[List[str]] = None,
    dispensa: Optional[List[Any]] = None,
    num_persone: int = 1,
    ricette_custom: Optional[List[Dict[str, Any]]] = None,
    data_riferimento: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Genera il piano settimanale (7 giorni x 3 pasti = 21 pasti) tramite Google OR-Tools
    e la Lista della Spesa Differenziale.
    """
    t_start = time.perf_counter()
    deadline = t_start + 0.50

    def _tempo_residuo(budget_max: float) -> float:
        residuo = deadline - time.perf_counter()
        if residuo < 0.04:
            return 0.0
        return min(budget_max, residuo)

    ref_date = data_riferimento or date.today()
    target_kcal = int(round(target_kcal_giornaliero))

    # (1) Scarta a monte le ricette con allergeni della famiglia
    allergeni_set = normalizza_allergeni(allergeni_famiglia)
    tutte_ricette = ricette_custom or []

    ricette_sicure = [
        r
        for r in tutte_ricette
        if not (normalizza_allergeni(r.get("allergeni", [])) & allergeni_set)
    ]

    ricette_per_cat: Dict[str, List[Dict[str, Any]]] = {
        cat: [r for r in ricette_sicure if r.get("categoria") == cat]
        for cat in CATEGORIE_PASTO
    }

    for cat in CATEGORIE_PASTO:
        if not ricette_per_cat[cat]:
            raise ValueError(
                f"Nessuna ricetta sicura disponibile per '{cat}' con gli allergeni: {sorted(allergeni_set)}"
            )

    # (2) Analisi dispensa e priorità scadenze
    stock_dispensa = prepara_dispensa(dispensa, ref_date)
    punteggi_dispensa = {
        r["id"]: calcola_punteggio_dispensa_ricetta(r, stock_dispensa)
        for r in ricette_sicure
    }
    ricette_con_dispensa = sum(1 for v in punteggi_dispensa.values() if v > 0)
    stock_eff = stock_dispensa if ricette_con_dispensa > 0 else None

    # Target interno compatibile con le ricette base (1 porzione ≈ 1200–1500 kcal)
    media_col = sum(float(r["kcal"]) for r in ricette_per_cat["colazione"]) / len(ricette_per_cat["colazione"])
    media_pra = sum(float(r["kcal"]) for r in ricette_per_cat["pranzo"]) / len(ricette_per_cat["pranzo"])
    media_cen = sum(float(r["kcal"]) for r in ricette_per_cat["cena"]) / len(ricette_per_cat["cena"])
    kcal_base_media = media_col + media_pra + media_cen

    target_solver = int(round(min(target_kcal, kcal_base_media)))
    fattore_scala_stima = target_kcal / kcal_base_media if kcal_base_media > 0 else 1.0

    # (3) Risoluzione a cascata con budget globale condiviso (< 800 ms)
    modalita_risoluzione = "strict"
    piano_grezzo = None

    if ricette_con_dispensa >= 6:
        budget = _tempo_residuo(0.20)
        if budget > 0:
            piano_grezzo = _risolvi_modello_cpsat(
                ricette_per_cat=ricette_per_cat,
                punteggi_dispensa=punteggi_dispensa,
                target_kcal=target_solver,
                tolleranza_kcal_pct=0.10,
                max_ripetizioni_settimana=2,
                min_pasti_con_dispensa=min(7, ricette_con_dispensa),
                timeout_sec=budget,
                stock_dispensa=stock_eff,
                fattore_scala_stima=fattore_scala_stima,
                stop_on_first=False,
            )

    if piano_grezzo is None:
        budget = _tempo_residuo(0.20)
        if budget > 0:
            modalita_risoluzione = "constraint_relaxation_10pct"
            piano_grezzo = _risolvi_modello_cpsat(
                ricette_per_cat=ricette_per_cat,
                punteggi_dispensa=punteggi_dispensa,
                target_kcal=target_solver,
                tolleranza_kcal_pct=0.10,
                max_ripetizioni_settimana=2,
                min_pasti_con_dispensa=0,
                timeout_sec=budget,
                stock_dispensa=stock_eff,
                fattore_scala_stima=fattore_scala_stima,
                stop_on_first=(ricette_con_dispensa == 0),
            )

    if piano_grezzo is None:
        budget = _tempo_residuo(0.10)
        if budget > 0:
            modalita_risoluzione = "constraint_relaxation_best_effort"
            piano_grezzo = _risolvi_modello_cpsat(
                ricette_per_cat=ricette_per_cat,
                punteggi_dispensa=punteggi_dispensa,
                target_kcal=target_solver,
                tolleranza_kcal_pct=None,
                max_ripetizioni_settimana=3,
                min_pasti_con_dispensa=0,
                timeout_sec=budget,
                stock_dispensa=stock_eff,
                fattore_scala_stima=fattore_scala_stima,
                stop_on_first=True,
            )

    # Livello 4: fallback euristico se il solver non trova soluzione in tempo
    if piano_grezzo is None:
        modalita_risoluzione = "constraint_relaxation_fallback"
        piano_grezzo = {}
        for d in range(7):
            piano_grezzo[d] = {}
            for cat in CATEGORIE_PASTO:
                lista_cat = sorted(
                    ricette_per_cat[cat],
                    key=lambda r: punteggi_dispensa.get(r["id"], 0),
                    reverse=True,
                )
                piano_grezzo[d][cat] = lista_cat[d % len(lista_cat)]

    giorni_output: List[Dict[str, Any]] = []
    tot_kcal_settimana = 0.0

    for d in range(7):
        pasti_base = piano_grezzo[d]
        kcal_base_g = sum(float(pasti_base[c]["kcal"]) for c in CATEGORIE_PASTO)
        fattore_scala = target_kcal / kcal_base_g if kcal_base_g > 0 else 1.0

        pasti_scalati = {
            c: _scala_ricetta(pasti_base[c], fattore_scala)
            for c in CATEGORIE_PASTO
        }

        kcal_g = sum(float(pasti_scalati[c]["kcal"]) for c in CATEGORIE_PASTO)
        prot_g = sum(float(pasti_scalati[c]["macro"]["proteine_g"]) for c in CATEGORIE_PASTO)
        carb_g = sum(float(pasti_scalati[c]["macro"]["carboidrati_g"]) for c in CATEGORIE_PASTO)
        gras_g = sum(float(pasti_scalati[c]["macro"]["grassi_g"]) for c in CATEGORIE_PASTO)
        tot_kcal_settimana += kcal_g

        giorni_output.append(
            {
                "giorno_numero": d + 1,
                "giorno_nome": GIORNI_SETTIMANA[d],
                "kcal_totali": round(kcal_g, 1),
                "scostamento_kcal": round(kcal_g - target_kcal, 1),
                "fattore_scala_giorno": round(fattore_scala, 3),
                "macro_totali": {
                    "proteine_g": round(prot_g, 1),
                    "carboidrati_g": round(carb_g, 1),
                    "grassi_g": round(gras_g, 1),
                },
                "pasti": {
                    "colazione": pasti_scalati["colazione"],
                    "pranzo": pasti_scalati["pranzo"],
                    "cena": pasti_scalati["cena"],
                },
            }
        )

    lista_spesa = calcola_lista_spesa_differenziale(
        piano_settimanale=giorni_output,
        dispensa=dispensa,
        num_persone=1,
        data_riferimento=ref_date,
    )

    elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)

    return {
        "stato": "ok",
        "modalita_risoluzione": modalita_risoluzione,
        "tempo_esecuzione_ms": elapsed_ms,
        "parametri": {
            "target_kcal_giornaliero": target_kcal,
            "allergeni_esclusi": sorted(allergeni_set),
            "num_persone": num_persone,
            "ricette_sicure_disponibili": len(ricette_sicure),
            "ricette_scartate_allergeni": len(tutte_ricette) - len(ricette_sicure),
        },
        "riepilogo_settimanale": {
            "media_kcal_giornaliera": round(tot_kcal_settimana / 7.0, 1),
            "totale_pasti_pianificati": 21,
            "articoli_da_acquistare": len(lista_spesa),
        },
        "piano_settimanale": giorni_output,
        "lista_spesa": lista_spesa,
    }