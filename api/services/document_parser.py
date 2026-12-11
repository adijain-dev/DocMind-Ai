"""Parsers for PDF, Markdown/Text, and OpenAPI/Swagger documentation files."""

import json
import os
import fitz
import yaml

try:
    from ..config import CHUNK_OVERLAP, MAX_CHUNK_SIZE
except ImportError:
    from config import CHUNK_OVERLAP, MAX_CHUNK_SIZE

MIN_CHUNK_LENGTH = 50
MAX_ENDPOINT_CHUNK_LENGTH = 2000
HTTP_METHODS = ("get", "post", "put", "delete", "patch", "options", "head")


def split_text_into_chunks(
    text: str,
    chunk_size: int = MAX_CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[str]:
    """Split long text into overlapping character chunks."""
    stripped = text.strip()
    if not stripped:
        return []

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    step = max(1, chunk_size - max(0, overlap))
    chunks = []
    start = 0

    while start < len(text):
        chunk = text[start : start + chunk_size].strip()
        if len(chunk) > MIN_CHUNK_LENGTH:
            chunks.append(chunk)
        if start + chunk_size >= len(text):
            break
        start += step

    if not chunks:
        return [stripped]

    return chunks


def parse_pdf(file_path: str) -> list[str]:
    """Extract text from all pages of a PDF file and split into chunks."""
    pages_text = []
    with fitz.open(file_path) as pdf_document:
        for page in pdf_document:
            pages_text.append(page.get_text())
    return split_text_into_chunks("\n".join(pages_text))


def parse_markdown(file_path: str) -> list[str]:
    """Read a Markdown or plain text file and split into chunks."""
    with open(file_path, "r", encoding="utf-8", errors="replace") as doc_file:
        content = doc_file.read()
    return split_text_into_chunks(content)


def _extract_base_url(api_spec: dict) -> str:
    """Extract base URL from either OpenAPI 3.x (`servers`) or Swagger 2.0 (`host`)."""
    servers = api_spec.get("servers")
    if isinstance(servers, list) and servers and isinstance(servers[0], dict):
        return servers[0].get("url", "Not specified")

    if "host" in api_spec:
        schemes = api_spec.get("schemes") or ["https"]
        scheme = schemes[0] if isinstance(schemes, list) and schemes else "https"
        base_path = api_spec.get("basePath", "")
        return f"{scheme}://{api_spec['host']}{base_path}"

    return "Not specified"


def parse_swagger(file_path: str) -> list[str]:
    """Parse an OpenAPI/Swagger YAML or JSON spec into per-endpoint chunks."""
    with open(file_path, "r", encoding="utf-8", errors="replace") as spec_file:
        raw_content = spec_file.read()

    api_spec = None
    try:
        api_spec = json.loads(raw_content)
    except json.JSONDecodeError:
        try:
            api_spec = yaml.safe_load(raw_content)
        except yaml.YAMLError:
            api_spec = None

    if not isinstance(api_spec, dict):
        return []

    chunks = []
    api_info = api_spec.get("info") if isinstance(api_spec.get("info"), dict) else {}
    overview_chunk = "\n".join([
        f"API Title: {api_info.get('title', 'Unknown')}",
        f"Description: {api_info.get('description', 'No description')}",
        f"Version: {api_info.get('version', 'Unknown')}",
        f"Base URL: {_extract_base_url(api_spec)}",
    ])
    chunks.append(overview_chunk)

    all_paths = api_spec.get("paths")
    if not isinstance(all_paths, dict):
        return chunks

    for endpoint_path, path_methods in all_paths.items():
        if not isinstance(path_methods, dict):
            continue

        for http_method, details in path_methods.items():
            if http_method.lower() not in HTTP_METHODS or not isinstance(details, dict):
                continue

            tags = details.get("tags", [])
            tags_text = ", ".join(str(tag) for tag in tags) if isinstance(tags, list) else str(tags)

            parameters = details.get("parameters", [])
            request_body = details.get("requestBody", {})
            responses = details.get("responses", {})
            response_codes = list(responses.keys()) if isinstance(responses, dict) else []

            endpoint_text = "\n".join([
                f"Endpoint: {http_method.upper()} {endpoint_path}",
                f"Summary: {details.get('summary', 'No summary')}",
                f"Description: {details.get('description', 'No description')}",
                f"Tags: {tags_text}",
                f"Parameters: {json.dumps(parameters, indent=2) if isinstance(parameters, (list, dict)) else str(parameters)}",
                f"Request Body: {json.dumps(request_body, indent=2) if isinstance(request_body, dict) else str(request_body)}",
                f"Responses: {json.dumps(response_codes, indent=2)}",
            ])

            if len(endpoint_text) > MAX_ENDPOINT_CHUNK_LENGTH:
                chunks.extend(
                    split_text_into_chunks(endpoint_text, chunk_size=1500, overlap=150)
                )
            else:
                chunks.append(endpoint_text)

    return chunks


def parse_document(file_path: str) -> list[str]:
    """Detect document type by extension and return parsed text chunks."""
    extension = os.path.splitext(file_path)[1].lower()

    if extension == ".pdf":
        return parse_pdf(file_path)
    if extension in (".md", ".markdown", ".txt"):
        return parse_markdown(file_path)
    if extension in (".yaml", ".yml", ".json"):
        return parse_swagger(file_path)

    raise ValueError(
        f"File type '{extension}' is not supported. Use PDF, YAML, JSON, or Markdown."
    )
