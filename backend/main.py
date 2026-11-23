from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from users_service import router as users_router

app = FastAPI(title="DietHelper AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def home():
    return {"stato": "Online", "progetto": "DietHelper AI"}

@app.get("/dispensa")
def get_dispensa():
    return [
        {"id": 1, "nome": "Latte Intero", "quantita": 1000, "unita": "ml", "scadenza": "2026-11-25"},
        {"id": 2, "nome": "Petto di Pollo", "quantita": 500, "unita": "g", "scadenza": "2026-11-22"},
    ]

# Rotte Membro 2: Profilo Famiglia & Calcolo TDEE
app.include_router(users_router)