"""FastAPI application entry point for DocMind AI."""

import os
import sys
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

try:
    from .config import CHROMA_DB_PATH, FRONTEND_DIR, UPLOAD_FOLDER
    from .routes import chat, generate, test_api, upload
except ImportError:
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    if CURRENT_DIR not in sys.path:
        sys.path.insert(0, CURRENT_DIR)
    from config import CHROMA_DB_PATH, FRONTEND_DIR, UPLOAD_FOLDER
    from routes import chat, generate, test_api, upload

app = FastAPI(
    title="DocMind AI — API Documentation Agent",
    description="Interactive Q&A, SDK generation, and API tester powered by Groq and ChromaDB",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(CHROMA_DB_PATH, exist_ok=True)

app.include_router(upload.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(test_api.router, prefix="/api")
app.include_router(generate.router, prefix="/api")


@app.get("/health")
def health_check():
    """Return service health status."""
    return {"status": "ok", "message": "Server is running 🚀"}


if os.path.exists(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        app_dir=os.path.dirname(os.path.abspath(__file__)),
        reload_excludes=["data/*", "*.sqlite3", "*.bin"],
    )
