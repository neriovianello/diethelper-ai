import hashlib
import json
import os
from typing import Any, Dict, List, Optional

import redis

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
DEFAULT_TTL_SECONDS = 60 * 60 * 24  # 24 ore


def get_redis_client() -> redis.Redis:
    """Crea un client Redis con timeout brevi per non rallentare FastAPI."""
    return redis.Redis.from_url(
        REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )


def verifica_connessione_redis() -> Dict[str, Any]:
    """Controlla se Redis su Docker risponde al comando PING."""
    try:
        client = get_redis_client()
        ok = bool(client.ping())
        return {"stato": "online" if ok else "offline", "url": REDIS_URL}
    except redis.RedisError as exc:
        return {"stato": "errore", "dettaglio": str(exc), "url": REDIS_URL}


def costruisci_chiave_sostituzione(
    ingrediente_originale: str,
    allergeni_famiglia: Optional[List[str]] = None,
    ingrediente_richiesto: Optional[str] = None,
    recipe_id: Optional[int] = None,
) -> str:
    """
    Genera una chiave deterministica per Redis.
    Include sempre gli allergeni ordinati per evitare che una sostituzione approvata
    per un utente senza allergie venga restituita a un utente allergico.
    """
    orig = ingrediente_originale.strip().lower()
    rich = (ingrediente_richiesto or "auto").strip().lower()
    rec = str(recipe_id) if recipe_id is not None else "any"
    allergeni_norm = sorted(
        {a.strip().lower() for a in (allergeni_famiglia or []) if a and a.strip()}
    )
    allergeni_str = ",".join(allergeni_norm) if allergeni_norm else "nessuno"

    payload_chiave = f"rec={rec}|orig={orig}|rich={rich}|all={allergeni_str}"
    digest = hashlib.sha256(payload_chiave.encode("utf-8")).hexdigest()[:16]
    return f"diethelper:sostituzione:{digest}"


def get_sostituzione_cache(chiave: str) -> Optional[Dict[str, Any]]:
    """Legge la sostituzione salvata in cache (HIT) o restituisce None (MISS)."""
    try:
        client = get_redis_client()
        raw = client.get(chiave)
        if not raw:
            return None
        return json.loads(raw)
    except (redis.RedisError, json.JSONDecodeError):
        return None


def salva_sostituzione_cache(
    chiave: str,
    risultato_validato: Dict[str, Any],
    ttl_secondi: int = DEFAULT_TTL_SECONDS,
) -> bool:
    """Salva su Redis una sostituzione già validata dall'AllergenValidator."""
    try:
        client = get_redis_client()
        client.setex(chiave, ttl_secondi, json.dumps(risultato_validato, ensure_ascii=False))
        return True
    except redis.RedisError:
        return False


if __name__ == "__main__":
    print("Check connessione:", verifica_connessione_redis())
    chiave_test = costruisci_chiave_sostituzione(
        ingrediente_originale="Latte Intero",
        allergeni_famiglia=["glutine"],
        recipe_id=1,
    )
    dato_test = {
        "stato": "approvato",
        "sostituto": "bevanda di soia",
        "approvato_da_allergen_validator": True,
    }
    salvato = salva_sostituzione_cache(chiave_test, dato_test, ttl_secondi=60)
    letto = get_sostituzione_cache(chiave_test)
    if salvato:
        get_redis_client().delete(chiave_test)
    print(f"Chiave generata: {chiave_test}")
    print(f"Salvataggio OK: {salvato}")
    print(f"Lettura da cache: {letto}")