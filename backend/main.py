from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from backend.infra.api.routes import (
    router as predict_router,
    warm_up_catalog_cache,
    is_catalog_cache_loaded,
)
from backend.infra.db.database import (
    get_last_db_mode,
    trigger_background_snapshot,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Pre-cargar catálogo en memoria RAM y refrescar snapshot de respaldo SQLite al arrancar
    try:
        warm_up_catalog_cache()
        trigger_background_snapshot(force=True)
    except Exception as e:
        print("Aviso durante inicialización:", e)
    yield


app = FastAPI(
    title="Camino Vocacional API",
    description="API for the Camino Vocacional application",
    version="1.1.0",
    lifespan=lifespan,
)

# Compresión GZip automática para respuestas JSON mayores a 1 KB (Software Verde)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(predict_router)


@app.get("/")
def health_check():
    return {
        "status": "ok",
        "message": "Camino Vocacional API is running",
        "db_mode": get_last_db_mode(),
        "cache_loaded": is_catalog_cache_loaded(),
        "gzip_enabled": True,
    }
