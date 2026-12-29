import json
import os
from typing import Any, Dict, Optional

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