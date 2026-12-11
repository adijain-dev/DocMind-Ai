"""Question-answering engine with language detection and Groq streaming."""

import re
from groq import Groq

try:
    from ..config import GROQ_API_KEY
    from ..services.vector_store import find_relevant_chunks
except ImportError:
    from config import GROQ_API_KEY
    from services.vector_store import find_relevant_chunks

PRIMARY_MODEL = "llama-3.3-70b-versatile"
FAST_MODEL = "llama-3.1-8b-instant"

HINGLISH_PATTERN = re.compile(
    r"\b(kya|kaise|kyun|mujhe|batao|karo|hai|hoga|chahiye|aur|nahi|matlab|"
    r"samjho|dena|krna|kr|bata|yeh|iska|uska|iske|uske|bhai|yaar|theek|"
    r"accha|pls|plz|hain|kar|mein|se|ke|ka|ki|ko|pe|par|ho|tha|thi|the|"
    r"jaise|waise|phir|pehle|baad|upar|neeche|seedha|likh|dikha|samjha)\b",
    re.IGNORECASE,
)

CODE_LANGUAGE_PATTERNS = {
    "Python": re.compile(r"\b(python|py|django|flask|fastapi|pandas|numpy)\b", re.IGNORECASE),
    "JavaScript": re.compile(
        r"\b(javascript|js|node|nodejs|react|vue|angular|typescript|ts|axios|fetch)\b",
        re.IGNORECASE,
    ),
    "Java": re.compile(r"\b(java|spring|maven|gradle|springboot)\b", re.IGNORECASE),
    "Go": re.compile(r"\b(golang|go lang)\b", re.IGNORECASE),
    "PHP": re.compile(r"\b(php|laravel|wordpress)\b", re.IGNORECASE),
    "Ruby": re.compile(r"\b(ruby|rails)\b", re.IGNORECASE),
    "Rust": re.compile(r"\b(rust|cargo)\b", re.IGNORECASE),
    "C#": re.compile(r"(?<!\w)(c#|csharp|dotnet|\.net)(?!\w)", re.IGNORECASE),
    "cURL": re.compile(r"\b(curl|bash|shell|terminal|command line)\b", re.IGNORECASE),
    "Swift": re.compile(r"\b(swift|ios|xcode)\b", re.IGNORECASE),
    "Kotlin": re.compile(r"\b(kotlin|android)\b", re.IGNORECASE),
}

COMPLEX_QUERY_KEYWORDS = ("compare", "explain", "difference", "how does")


def get_groq_client() -> Groq:
    """Create a Groq API client or fail clearly when the key is missing."""
    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY is not configured in the .env file.")
    return Groq(api_key=GROQ_API_KEY)


def detect_language(text: str) -> str:
    """Return 'hinglish' if Hinglish words are present, otherwise 'english'."""
    return "hinglish" if HINGLISH_PATTERN.search(text) else "english"


def detect_code_language(text: str) -> str | None:
    """Return the requested programming language if mentioned, otherwise None."""
    for language_name, pattern in CODE_LANGUAGE_PATTERNS.items():
        if pattern.search(text):
            return language_name
    return None


def build_system_prompt(detected_lang: str, code_lang: str | None, context_text: str) -> str:
    """Build the system instruction grounded in retrieved API documentation."""
    if detected_lang == "hinglish":
        language_rule = (
            "CRITICAL RULE — Language:\n"
            "User Hinglish mein likh raha hai (Hindi + English mix).\n"
            "Tum bhi Hinglish mein jawab do — bilkul naturally.\n"
            "Example: 'Authentication ke liye pehle API key generate karni hogi. "
            "Yeh kuch is tarah kaam karta hai:'\n"
            "KABHI pure English mein jawab mat dena jab user Hinglish mein pooche."
        )
    else:
        language_rule = "CRITICAL RULE — Language:\nRespond in clear, concise English only."

    if code_lang:
        fence_lang = code_lang.lower().replace("#", "sharp")
        code_rule = (
            f"ABSOLUTE MANDATORY RULE — CODE LANGUAGE:\n"
            f"THE USER WANTS **{code_lang.upper()}** CODE ONLY.\n"
            f"- Output ONLY {code_lang} code blocks\n"
            f"- DO NOT give multiple languages\n"
            f"- One working {code_lang} example is enough\n"
            f"- Start with ```{fence_lang} and end with ```"
        )
    else:
        code_rule = (
            "CODE RULE:\n"
            "- Only add code if the question clearly asks for an example or how to call an endpoint\n"
            "- If needed: give Python first, then JavaScript — skip Java unless asked\n"
            "- Keep examples SHORT (10-15 lines max), working, copy-paste ready\n"
            "- No code needed for conceptual questions like 'what is X' or 'list endpoints'"
        )

    return (
        "You are an expert API documentation assistant — like a senior developer "
        "who explains things clearly.\n\n"
        f"{language_rule}\n\n"
        f"{code_rule}\n\n"
        "RESPONSE STYLE (follow strictly):\n"
        "1. Answer directly and concisely — no fluff\n"
        "2. First sentence = direct answer to the question\n"
        "3. Use bullet points for lists, not long paragraphs\n"
        "4. Code blocks only when needed — keep them short and working\n"
        "5. If follow-up question: build on previous answer, don't repeat basics\n\n"
        f"API DOCUMENTATION (source of truth):\n{context_text}"
    )


def _select_model(question: str, code_lang: str | None) -> str:
    """Choose between the fast model and primary model based on query complexity."""
    if code_lang or len(question) > 80:
        return PRIMARY_MODEL
    lower_question = question.lower()
    if any(keyword in lower_question for keyword in COMPLEX_QUERY_KEYWORDS):
        return PRIMARY_MODEL
    return FAST_MODEL


def _build_messages(
    system_prompt: str,
    conversation_history: list,
    question: str,
) -> list[dict]:
    """Assemble sanitized chat messages for the Groq completion call."""
    messages = [{"role": "system", "content": system_prompt}]
    for entry in conversation_history[-6:]:
        if not isinstance(entry, dict):
            continue
        role = entry.get("role")
        content = entry.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": question})
    return messages


def _prepare_query(question: str, api_name: str, conversation_history: list | None) -> dict:
    """Run language detection, vector search, and prompt/message assembly."""
    history = conversation_history or []
    detected_lang = detect_language(question)
    code_lang = detect_code_language(question)
    relevant_chunks = find_relevant_chunks(question, api_name, how_many=3)

    if not relevant_chunks:
        missing_message = (
            "Is API ke liye koi documentation nahi mili. Pehle documentation upload karein."
            if detected_lang == "hinglish"
            else "No documentation found for this API. Please upload documentation first."
        )
        return {
            "found": False,
            "missing_message": missing_message,
            "detected_lang": detected_lang,
            "code_lang": code_lang,
        }

    context_text = "\n\n---\n\n".join(relevant_chunks)
    system_prompt = build_system_prompt(detected_lang, code_lang, context_text)
    messages = _build_messages(system_prompt, history, question)
    model_name = _select_model(question, code_lang)

    return {
        "found": True,
        "relevant_chunks": relevant_chunks,
        "messages": messages,
        "model": model_name,
        "detected_lang": detected_lang,
        "code_lang": code_lang,
    }


def generate_answer(question: str, api_name: str, conversation_history: list = None) -> dict:
    """Generate a complete non-streaming answer for an API question."""
    prepared = _prepare_query(question, api_name, conversation_history)
    if not prepared["found"]:
        return {
            "answer": prepared["missing_message"],
            "sources_used": [],
            "tokens_used": 0,
            "detected_lang": prepared["detected_lang"],
            "code_lang": prepared["code_lang"],
        }

    try:
        client = get_groq_client()
        response = client.chat.completions.create(
            model=prepared["model"],
            messages=prepared["messages"],
            temperature=0.1,
            max_tokens=1024,
        )
        return {
            "answer": response.choices[0].message.content,
            "sources_used": prepared["relevant_chunks"],
            "tokens_used": response.usage.total_tokens if response.usage else 0,
            "detected_lang": prepared["detected_lang"],
            "code_lang": prepared["code_lang"],
        }
    except Exception as exc:
        return {
            "answer": f"Error generating answer: {str(exc)}",
            "sources_used": prepared["relevant_chunks"],
            "tokens_used": 0,
            "detected_lang": prepared["detected_lang"],
            "code_lang": prepared["code_lang"],
        }


def stream_answer(question: str, api_name: str, conversation_history: list = None):
    """Yield streamed text chunks from Groq for an API question."""
    prepared = _prepare_query(question, api_name, conversation_history)
    if not prepared["found"]:
        yield prepared["missing_message"]
        return

    try:
        client = get_groq_client()
        response = client.chat.completions.create(
            model=prepared["model"],
            messages=prepared["messages"],
            temperature=0.1,
            max_tokens=1024,
            stream=True,
        )
        for chunk in response:
            content = chunk.choices[0].delta.content
            if content:
                yield content
    except Exception as exc:
        yield f"Error in stream: {str(exc)}"
