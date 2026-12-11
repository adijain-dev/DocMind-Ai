"""Generation routes: AI-generated client SDKs, READMEs, and file downloads."""

import asyncio
import io
import re
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from groq import Groq
from pydantic import BaseModel

try:
    from ..config import GROQ_API_KEY
    from ..services.vector_store import find_relevant_chunks
except ImportError:
    from config import GROQ_API_KEY
    from services.vector_store import find_relevant_chunks

router = APIRouter()

GENERATION_MODEL = "llama-3.3-70b-versatile"

LANGUAGE_INSTRUCTIONS = {
    "python": "Generate a complete Python SDK class with methods, error handling, and example. Output ONLY code.",
    "javascript": "Generate a complete Node.js SDK with async/await and fetch. Output ONLY code.",
    "java": "Generate a complete Java SDK using HttpURLConnection. Output ONLY code.",
    "curl": "Generate full cURL commands for endpoints. Output ONLY commands.",
}

SDK_FILE_EXTENSIONS = {
    "python": ".py",
    "javascript": ".js",
    "java": ".java",
    "curl": ".sh",
    "all": ".txt",
}


def get_groq_client() -> Groq:
    if not GROQ_API_KEY:
        raise HTTPException(status_code=500, detail="GROQ_API_KEY is not configured in .env file.")
    return Groq(api_key=GROQ_API_KEY)


def _safe_filename_stem(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", name.strip())
    return cleaned or "api"


def _run_groq_completion(prompt: str, temperature: float) -> str:
    client = get_groq_client()
    response = client.chat.completions.create(
        model=GENERATION_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=4096,
    )
    return response.choices[0].message.content


class GenerateRequest(BaseModel):
    api_name: str
    language: Optional[str] = "all"


class ReadmeRequest(BaseModel):
    api_name: str
    readme: Optional[str] = None


class SdkDownloadRequest(BaseModel):
    api_name: str
    language: str
    code: str


@router.post("/generate-sdk")
async def generate_sdk(request: GenerateRequest):
    if not request.api_name.strip():
        raise HTTPException(status_code=400, detail="API name required")

    loop = asyncio.get_running_loop()
    chunks = await loop.run_in_executor(
        None,
        find_relevant_chunks,
        "endpoints authentication parameters request response",
        request.api_name,
        8,
    )

    if not chunks:
        raise HTTPException(
            status_code=404,
            detail="No documentation found. Please upload docs first.",
        )

    context = "\n\n---\n\n".join(chunks)
    selected_language = (request.language or "all").lower()
    lang_instruction = LANGUAGE_INSTRUCTIONS.get(
        selected_language,
        "Generate SDKs in Python, JavaScript, and cURL with proper sections.",
    )

    prompt = (
        "You are an expert SDK generator.\n\n"
        f"API DOCUMENTATION:\n{context}\n\n"
        f"TASK:\n{lang_instruction}\n\n"
        "Rules:\n"
        "- Use placeholders like YOUR_API_KEY\n"
        "- Make it runnable\n"
        "- Keep it clean\n"
    )

    try:
        code = await loop.run_in_executor(None, _run_groq_completion, prompt, 0.1)
        return {
            "success": True,
            "language": selected_language,
            "api_name": request.api_name,
            "code": code,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/generate-readme")
async def generate_readme(request: ReadmeRequest):
    if not request.api_name.strip():
        raise HTTPException(status_code=400, detail="API name required")

    loop = asyncio.get_running_loop()
    chunks = await loop.run_in_executor(
        None,
        find_relevant_chunks,
        "overview authentication endpoints parameters response errors",
        request.api_name,
        8,
    )

    if not chunks:
        raise HTTPException(
            status_code=404,
            detail="No documentation found. Please upload docs first.",
        )

    context = "\n\n---\n\n".join(chunks)
    prompt = (
        "Generate a professional README.md.\n\n"
        f"API NAME: {request.api_name}\n\n"
        f"DOCUMENTATION:\n{context}\n\n"
        "Include:\n"
        "- Overview\n"
        "- Base URL\n"
        "- Auth\n"
        "- Endpoints\n"
        "- Examples\n"
        "- Errors\n\n"
        "Output ONLY markdown.\n"
    )

    try:
        readme = await loop.run_in_executor(None, _run_groq_completion, prompt, 0.2)
        return {
            "success": True,
            "api_name": request.api_name,
            "readme": readme,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/download-sdk")
async def download_sdk_file(request: SdkDownloadRequest):
    if not request.code.strip():
        raise HTTPException(status_code=400, detail="No SDK code provided")

    extension = SDK_FILE_EXTENSIONS.get(request.language.lower(), ".txt")
    filename = f"{_safe_filename_stem(request.api_name)}_sdk{extension}"

    return StreamingResponse(
        io.BytesIO(request.code.encode("utf-8")),
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/download-readme")
async def download_readme_file(request: ReadmeRequest):
    if not request.readme or not request.readme.strip():
        raise HTTPException(status_code=400, detail="No README content provided")

    filename = f"{_safe_filename_stem(request.api_name)}_README.md"

    return StreamingResponse(
        io.BytesIO(request.readme.encode("utf-8")),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
