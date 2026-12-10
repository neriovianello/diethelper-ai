import json
from pathlib import Path
from sqlalchemy.orm import Session
import models


def popola_ricette_da_json(db: Session) -> int:
    
    ricette_esistenti = db.query(models.Recipe).count()
    if ricette_esistenti > 0:
        return 0

    base_dir = Path(__file__).resolve().parent
    possibili_percorsi = [
        base_dir / "seed_recipes.json",
        base_dir / "seed_recipe.json",
    ]

    file_json = next((p for p in possibili_percorsi if p.exists()), None)
    if file_json is None:
        print("ATTENZIONE: Nessun file seed_recipes.json / seed_recipe.json trovato in backend/.")
        return 0

    with open(file_json, "r", encoding="utf-8") as f:
        dati = json.load(f)

    elenco_ricette = dati.get("ricette", [])
    nuove_ricette = []

    for r in elenco_ricette:
        macro = r.get("macro", {})
        ricetta_db = models.Recipe(
            titolo=r["nome"],
            categoria=r["categoria"],
            calorie=float(r["kcal"]),
            proteine_g=float(macro.get("proteine_g", 0.0)),
            carboidrati_g=float(macro.get("carboidrati_g", 0.0)),
            grassi_g=float(macro.get("grassi_g", 0.0)),
            ingredienti=r.get("ingredienti", []),
            allergeni=r.get("allergeni", []),
        )
        nuove_ricette.append(ricetta_db)

    db.add_all(nuove_ricette)
    db.commit()
    print(f"Database popolato con successo: inserite {len(nuove_ricette)} ricette.")
    return len(nuove_ricette)