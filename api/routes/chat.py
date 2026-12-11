"""Chat routes: Q&A, SSE streaming, API comparison, API listing, and PDF export."""

import asyncio
import io
import json
import re
import threading
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

try:
    from ..services.qna_engine import generate_answer, stream_answer
    from ..services.vector_store import get_all_api_names
except ImportError:
    from services.qna_engine import generate_answer, stream_answer
    from services.vector_store import get_all_api_names

router = APIRouter()

LATIN1_REPLACEMENTS = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "--",
    "\u2026": "...",
    "\u2022": "*",
}


class ChatMessage(BaseModel):
    role: str
    content: str
    timestamp: Optional[str] = None


class AskQuestionRequest(BaseModel):
    question: str
    api_name: str
    conversation_history: Optional[List[Dict]] = []


class CompareRequest(BaseModel):
    question: str
    api1: str
    api2: str
    conversation_history: Optional[List[Dict]] = []


class ExportPDFRequest(BaseModel):
    api_name: str
    messages: List[ChatMessage]


def _safe_filename_stem(name: str) -> str:
    """Sanitize a string so it is safe to embed in a Content-Disposition filename."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", name.strip())
    return cleaned or "docmind"


@router.post("/chat")
async def ask_question(request: AskQuestionRequest):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if not request.api_name.strip():
        raise HTTPException(status_code=400, detail="Please select an API")

    try:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            generate_answer,
            request.question,
            request.api_name,
            request.conversation_history or [],
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed: {str(exc)}")


@router.post("/chat/stream")
async def ask_question_stream(request: AskQuestionRequest):
    """Stream Groq LLM tokens as Server-Sent Events using a thread-to-asyncio bridge."""
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if not request.api_name.strip():
        raise HTTPException(status_code=400, detail="Please select an API")

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    cancel_event = threading.Event()
    stream_done = object()

    def producer():
        try:
            for chunk in stream_answer(
                request.question,
                request.api_name,
                request.conversation_history or [],
            ):
                if cancel_event.is_set():
                    break
                loop.call_soon_threadsafe(queue.put_nowait, chunk)
        except Exception as exc:
            if not cancel_event.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, Exception(str(exc)))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, stream_done)

    threading.Thread(target=producer, daemon=True).start()

    async def event_stream():
        try:
            while True:
                item = await queue.get()
                if item is stream_done:
                    break
                if isinstance(item, Exception):
                    yield f"data: {json.dumps({'error': str(item), 'done': True})}\n\n"
                    return
                yield f"data: {json.dumps({'text': item, 'done': False})}\n\n"

            yield f"data: {json.dumps({'text': '', 'done': True})}\n\n"
        finally:
            cancel_event.set()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/compare")
async def compare_apis(request: CompareRequest):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if not request.api1.strip() or not request.api2.strip():
        raise HTTPException(status_code=400, detail="Please select both APIs")
    if request.api1.strip() == request.api2.strip():
        raise HTTPException(status_code=400, detail="Please select two different APIs")

    try:
        loop = asyncio.get_running_loop()
        history = request.conversation_history or []
        first_result, second_result = await asyncio.gather(
            loop.run_in_executor(None, generate_answer, request.question, request.api1, history),
            loop.run_in_executor(None, generate_answer, request.question, request.api2, history),
        )
        return {
            "question": request.question,
            "api1": request.api1,
            "api2": request.api2,
            "answer1": first_result.get("answer", ""),
            "answer2": second_result.get("answer", ""),
            "tokens1": first_result.get("tokens_used", 0),
            "tokens2": second_result.get("tokens_used", 0),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Compare failed: {str(exc)}")


@router.get("/apis")
async def list_available_apis():
    try:
        return {"apis": get_all_api_names()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/export-pdf")
async def export_chat_pdf(request: ExportPDFRequest):
    try:
        from fpdf import FPDF
    except ImportError:
        raise HTTPException(status_code=500, detail="fpdf2 is not installed. Run `pip install fpdf2`.")

    if not request.api_name.strip():
        raise HTTPException(status_code=400, detail="API name cannot be empty")
    if not request.messages:
        raise HTTPException(status_code=400, detail="No messages to export")

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.set_fill_color(20, 20, 50)
    pdf.set_text_color(255, 255, 255)
    header_title = f"  {request.api_name} - Chat Export".encode("latin-1", errors="replace").decode("latin-1")
    pdf.cell(0, 13, header_title, fill=True, ln=True)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(
        0,
        6,
        f"  {datetime.now().strftime('%d %b %Y, %I:%M %p')}  |  {len(request.messages)} messages",
        ln=True,
    )
    pdf.ln(3)

    for message in request.messages:
        is_user = message.role == "user"
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(60, 100, 200 if is_user else 30)
        pdf.cell(0, 7, "  You" if is_user else "  Assistant", ln=True)

        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(30, 30, 30)
        content = message.content
        for source_char, replacement in LATIN1_REPLACEMENTS.items():
            content = content.replace(source_char, replacement)
        safe_text = content.encode("latin-1", errors="replace").decode("latin-1")

        pdf.multi_cell(0, 6, safe_text)
        if message.timestamp:
            pdf.set_font("Helvetica", "I", 7)
            pdf.set_text_color(160, 160, 160)
            pdf.cell(0, 5, f"  {message.timestamp}", ln=True)
        pdf.set_draw_color(220, 220, 220)
        pdf.line(10, pdf.get_y() + 2, 200, pdf.get_y() + 2)
        pdf.ln(4)

    pdf.set_y(-12)
    pdf.set_font("Helvetica", "I", 7)
    pdf.set_text_color(160, 160, 160)
    pdf.cell(0, 8, f"DocMind AI  |  Page {pdf.page_no()}", align="C")

    safe_stem = _safe_filename_stem(request.api_name)
    filename = f"{safe_stem}_chat_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    return StreamingResponse(
        io.BytesIO(bytes(pdf.output())),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
