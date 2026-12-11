"""Live HTTP API tester route."""

import json
import time
from typing import Any, Dict, Optional

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()

SUPPORTED_HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
MIN_TIMEOUT_SECONDS = 1
MAX_TIMEOUT_SECONDS = 60


class TestAPIRequest(BaseModel):
    url: str
    method: str = "GET"
    headers: Optional[Dict[str, str]] = {}
    body: Optional[str] = None
    timeout: Optional[int] = 10


class TestAPIResponse(BaseModel):
    status_code: int
    response_time_ms: float
    headers: Dict[str, str]
    body: Any
    success: bool


@router.post("/test", response_model=TestAPIResponse)
async def test_api_endpoint(request: TestAPIRequest):
    """Execute an HTTP request against a target endpoint and return timing and response details."""
    method = request.method.upper()
    if method not in SUPPORTED_HTTP_METHODS:
        raise HTTPException(status_code=400, detail=f"Method '{method}' is not supported")

    target_url = request.url.strip()
    if not target_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL must start with http:// or https://")

    raw_timeout = 10 if request.timeout is None else request.timeout
    timeout_seconds = max(MIN_TIMEOUT_SECONDS, min(MAX_TIMEOUT_SECONDS, raw_timeout))

    parsed_json = None
    raw_content = None

    if request.body and request.body.strip():
        try:
            parsed_data = json.loads(request.body)
            if isinstance(parsed_data, (dict, list)):
                parsed_json = parsed_data
            else:
                raw_content = request.body.encode("utf-8")
        except json.JSONDecodeError:
            raw_content = request.body.encode("utf-8")

    try:
        start_time = time.monotonic()

        async with httpx.AsyncClient(
            timeout=timeout_seconds,
            follow_redirects=True,
        ) as client:
            response = await client.request(
                method=method,
                url=target_url,
                headers=request.headers or {},
                json=parsed_json,
                content=raw_content,
            )

        elapsed_ms = (time.monotonic() - start_time) * 1000

        try:
            response_body = response.json()
        except Exception:
            response_body = response.text

        return TestAPIResponse(
            status_code=response.status_code,
            response_time_ms=round(elapsed_ms, 2),
            headers=dict(response.headers),
            body=response_body,
            success=response.is_success,
        )

    except httpx.InvalidURL as exc:
        raise HTTPException(status_code=400, detail=f"Invalid URL: {str(exc)}")
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=408,
            detail=f"Request timed out after {timeout_seconds}s",
        )
    except httpx.ConnectError:
        raise HTTPException(
            status_code=503,
            detail="Failed to connect to the target server. Please check the URL.",
        )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Request error: {str(exc)}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Request failed: {str(exc)}")
