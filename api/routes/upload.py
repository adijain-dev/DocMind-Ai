"""Upload route: validate, save, parse, and index API documentation files."""

import asyncio
import os
import shutil
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

try:
    from ..config import UPLOAD_FOLDER
    from ..services.document_parser import parse_document
    from ..services.vector_store import store_document_chunks
except ImportError:
    from config import UPLOAD_FOLDER
    from services.document_parser import parse_document
    from services.vector_store import store_document_chunks

router = APIRouter()

ALLOWED_EXTENSIONS = (".pdf", ".md", ".markdown", ".txt", ".yaml", ".yml", ".json")


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    api_name: str = Form(...),
):
    """Save an uploaded documentation file, parse it, and store its chunks in ChromaDB."""
    safe_filename = os.path.basename(file.filename or "").strip()
    if not safe_filename:
        raise HTTPException(status_code=400, detail="Filename cannot be empty")

    file_extension = os.path.splitext(safe_filename)[1].lower()
    if file_extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"File type '{file_extension}' not supported. Allowed: {', '.join(ALLOWED_EXTENSIONS)}",
        )

    cleaned_api_name = api_name.strip()
    if not cleaned_api_name:
        raise HTTPException(status_code=400, detail="API name cannot be empty")

    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    saved_file_path = os.path.join(UPLOAD_FOLDER, safe_filename)

    try:
        with open(saved_file_path, "wb") as destination:
            shutil.copyfileobj(file.file, destination)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"File save failed: {str(exc)}")

    loop = asyncio.get_running_loop()

    try:
        text_chunks = await loop.run_in_executor(None, parse_document, saved_file_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Parsing failed: {str(exc)}")

    if not text_chunks:
        raise HTTPException(status_code=400, detail="Empty or unreadable document")

    try:
        chunks_stored = await loop.run_in_executor(
            None,
            store_document_chunks,
            text_chunks,
            cleaned_api_name,
            safe_filename,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Vector DB error: {str(exc)}")

    return {
        "success": True,
        "message": "Document processed successfully 🚀",
        "file_name": safe_filename,
        "api_name": cleaned_api_name,
        "chunks_stored": chunks_stored,
    }
