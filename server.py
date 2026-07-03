#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import sqrt
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
ENV_PATH = BASE_DIR / ".env"


def load_env(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env(ENV_PATH)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def env_int(name: str, default: int) -> int:
    value = env(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Candidate:
    label: str
    table: str
    rpc: str
    chunking: str


class ExternalAPIError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, payload: Any = None):
        super().__init__(message)
        self.status = status
        self.payload = payload

    def to_dict(self) -> dict[str, Any]:
        return {"message": str(self), "status": self.status, "payload": self.payload}


def config() -> dict[str, Any]:
    candidates = [
        Candidate("A", env("TABLE_A", "posid_test"), env("RPC_A", "match_posid_test"), env("CHUNKING_A", "Semantic")),
        Candidate("B", env("TABLE_B", "posid_test2"), env("RPC_B", "match_posid_test2"), env("CHUNKING_B", "Hierarchical")),
    ]

    supabase_key_present = bool(env("SUPABASE_SERVICE_ROLE_KEY") or env("SUPABASE_ANON_KEY"))
    return {
        "host": env("HOST", "127.0.0.1"),
        "port": env_int("PORT", 8787),
        "openai": {
            "api_key_present": bool(env("OPENAI_API_KEY")),
            "chat_model": env("OPENAI_CHAT_MODEL", "gpt-5-mini"),
            "embedding_model": env("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
            "api_style": env("OPENAI_API_STYLE", "responses"),
        },
        "openrouter": {
            "api_key_present": bool(env("OPENROUTER_API_KEY")),
            "model": env("OPENROUTER_MODEL", "openai/gpt-5-mini"),
        },
        "cohere": {
            "api_key_present": bool(env("COHERE_API_KEY")),
            "rerank_model": env("COHERE_RERANK_MODEL", "rerank-v3.5"),
        },
        "chat": {
            "provider": active_chat_provider(),
            "configured_provider": env("CHAT_PROVIDER", "auto"),
        },
        "supabase": {
            "url_present": bool(env("SUPABASE_URL")),
            "key_present": supabase_key_present,
            "schema": env("SUPABASE_SCHEMA", "public"),
        },
        "retrieval": {
            "mode": env("RETRIEVAL_MODE", "auto").lower(),
            "default_rag_mode": env("DEFAULT_RAG_MODE", "naive"),
            "top_k": env_int("TOP_K", 5),
            "rerank_candidate_count": env_int("RERANK_CANDIDATE_COUNT", 12),
            "max_context_chars": env_int("MAX_CONTEXT_CHARS", 14000),
            "max_table_rows": env_int("MAX_TABLE_ROWS", 1000),
        },
        "candidates": [
            {
                "label": candidate.label,
                "table": candidate.table,
                "rpc": candidate.rpc,
                "chunking": candidate.chunking,
            }
            for candidate in candidates
        ],
    }


def json_request(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 90) -> Any:
    body = json.dumps(payload).encode("utf-8")
    request = Request(url, data=body, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        raw_error = exc.read().decode("utf-8", errors="replace")
        parsed: Any
        try:
            parsed = json.loads(raw_error)
        except json.JSONDecodeError:
            parsed = raw_error
        raise ExternalAPIError(f"HTTP {exc.code} from {url}", status=exc.code, payload=parsed) from exc
    except URLError as exc:
        raise ExternalAPIError(f"Network error while calling {url}: {exc.reason}") from exc


def json_get(url: str, headers: dict[str, str], timeout: int = 90) -> Any:
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        raw_error = exc.read().decode("utf-8", errors="replace")
        parsed: Any
        try:
            parsed = json.loads(raw_error)
        except json.JSONDecodeError:
            parsed = raw_error
        raise ExternalAPIError(f"HTTP {exc.code} from {url}", status=exc.code, payload=parsed) from exc
    except URLError as exc:
        raise ExternalAPIError(f"Network error while calling {url}: {exc.reason}") from exc


def active_chat_provider() -> str:
    provider = env("CHAT_PROVIDER", "auto").lower()
    if provider == "auto":
        if env("OPENROUTER_API_KEY"):
            return "openrouter"
        return "openai"
    return provider


def require_env(rag_mode: str = "naive") -> None:
    missing = []
    if not env("OPENAI_API_KEY"):
        missing.append("OPENAI_API_KEY")
    if not env("SUPABASE_URL"):
        missing.append("SUPABASE_URL")
    if not (env("SUPABASE_SERVICE_ROLE_KEY") or env("SUPABASE_ANON_KEY")):
        missing.append("SUPABASE_SERVICE_ROLE_KEY or SUPABASE_ANON_KEY")
    if active_chat_provider() == "openrouter" and not env("OPENROUTER_API_KEY"):
        missing.append("OPENROUTER_API_KEY")
    if rag_mode == "advanced" and not env("COHERE_API_KEY"):
        missing.append("COHERE_API_KEY")
    if missing:
        raise ExternalAPIError("Missing environment values: " + ", ".join(missing), status=400)


def openai_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {env('OPENAI_API_KEY')}",
        "Content-Type": "application/json",
    }


def openrouter_headers() -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {env('OPENROUTER_API_KEY')}",
        "Content-Type": "application/json",
    }
    site_url = env("OPENROUTER_SITE_URL")
    app_name = env("OPENROUTER_APP_NAME", "Supabase RAG Compare")
    if site_url:
        headers["HTTP-Referer"] = site_url
    if app_name:
        headers["X-Title"] = app_name
    return headers


def cohere_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {env('COHERE_API_KEY')}",
        "Content-Type": "application/json",
        "X-Client-Name": env("COHERE_CLIENT_NAME", "supabase-rag-compare"),
    }


def create_embedding(question: str) -> tuple[list[float], int]:
    start = time.perf_counter()
    payload = {
        "model": env("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        "input": question,
    }
    response = json_request("https://api.openai.com/v1/embeddings", payload, openai_headers())
    try:
        embedding = response["data"][0]["embedding"]
    except (TypeError, KeyError, IndexError) as exc:
        raise ExternalAPIError("Unexpected OpenAI embeddings response", payload=response) from exc
    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return embedding, elapsed_ms


def extract_response_text(response: Any) -> str:
    if isinstance(response, dict) and isinstance(response.get("output_text"), str):
        return response["output_text"].strip()

    texts: list[str] = []
    for item in response.get("output", []) if isinstance(response, dict) else []:
        for content in item.get("content", []) if isinstance(item, dict) else []:
            if not isinstance(content, dict):
                continue
            if content.get("type") in {"output_text", "text"} and isinstance(content.get("text"), str):
                texts.append(content["text"])

    if texts:
        return "\n".join(texts).strip()

    try:
        return response["choices"][0]["message"]["content"].strip()
    except (TypeError, KeyError, IndexError, AttributeError):
        return json.dumps(response, ensure_ascii=False, indent=2)


def call_openai_responses(system_prompt: str, user_prompt: str) -> str:
    payload = {
        "model": env("OPENAI_CHAT_MODEL", "gpt-5-mini"),
        "input": [
            {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
            {"role": "user", "content": [{"type": "input_text", "text": user_prompt}]},
        ],
        "max_output_tokens": env_int("MAX_OUTPUT_TOKENS", 1200),
    }
    response = json_request("https://api.openai.com/v1/responses", payload, openai_headers())
    return extract_response_text(response)


def call_openai_chat_completions(system_prompt: str, user_prompt: str) -> str:
    payload = {
        "model": env("OPENAI_CHAT_MODEL", "gpt-5-mini"),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": env_int("MAX_OUTPUT_TOKENS", 1200),
    }
    response = json_request("https://api.openai.com/v1/chat/completions", payload, openai_headers())
    return extract_response_text(response)


def call_openrouter_chat_completions(system_prompt: str, user_prompt: str) -> str:
    payload = {
        "model": env("OPENROUTER_MODEL", "openai/gpt-5-mini"),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": env_int("MAX_OUTPUT_TOKENS", 1200),
        "temperature": 0.2,
    }
    response = json_request("https://openrouter.ai/api/v1/chat/completions", payload, openrouter_headers())
    return extract_response_text(response)


def generate_answer(question: str, table: str, chunks: list[dict[str, Any]], rag_mode: str) -> tuple[str, int, str, str]:
    start = time.perf_counter()
    max_context_chars = env_int("MAX_CONTEXT_CHARS", 14000)
    context = format_context(chunks, max_context_chars)
    rag_description = "Advanced RAG with Cohere reranking" if rag_mode == "advanced" else "Naive RAG"
    system_prompt = (
        "너는 검색 증강 생성(RAG) 답변기다. 제공된 컨텍스트만 근거로 한국어로 답변한다. "
        "근거가 부족하면 부족하다고 말하고 추측하지 않는다. 답변 끝에 사용한 청크 id를 간단히 적는다."
    )
    user_prompt = (
        f"질문:\n{question}\n\n"
        f"RAG 방식:\n{rag_description}\n\n"
        f"검색 테이블:\n{table}\n\n"
        f"컨텍스트:\n{context if context else '검색된 컨텍스트 없음'}"
    )

    chat_provider = active_chat_provider()
    if chat_provider == "openrouter":
        text = call_openrouter_chat_completions(system_prompt, user_prompt)
        used_style = "chat_completions"
    else:
        api_style = env("OPENAI_API_STYLE", "responses").lower()
        if api_style == "chat_completions":
            text = call_openai_chat_completions(system_prompt, user_prompt)
            used_style = "openai_chat_completions"
        elif api_style == "auto":
            try:
                text = call_openai_responses(system_prompt, user_prompt)
                used_style = "openai_responses"
            except ExternalAPIError as exc:
                if exc.status and exc.status >= 500:
                    raise
                text = call_openai_chat_completions(system_prompt, user_prompt)
                used_style = "openai_chat_completions"
        else:
            text = call_openai_responses(system_prompt, user_prompt)
            used_style = "openai_responses"

    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return text, elapsed_ms, used_style, chat_provider


def cohere_rerank(question: str, chunks: list[dict[str, Any]], top_k: int) -> tuple[list[dict[str, Any]], int]:
    start = time.perf_counter()
    if not chunks:
        return [], 0

    documents = [format_rerank_document(chunk) for chunk in chunks]
    payload = {
        "model": env("COHERE_RERANK_MODEL", "rerank-v3.5"),
        "query": question,
        "documents": documents,
        "top_n": min(top_k, len(documents)),
        "max_tokens_per_doc": env_int("COHERE_MAX_TOKENS_PER_DOC", 2048),
    }
    response = json_request("https://api.cohere.com/v2/rerank", payload, cohere_headers())
    results = response.get("results") if isinstance(response, dict) else None
    if not isinstance(results, list):
        raise ExternalAPIError("Unexpected Cohere rerank response", payload=response)

    reranked: list[dict[str, Any]] = []
    for rank, item in enumerate(results, start=1):
        if not isinstance(item, dict):
            continue
        index = item.get("index")
        if not isinstance(index, int) or index < 0 or index >= len(chunks):
            continue
        chunk = dict(chunks[index])
        vector_score = chunk.get("score")
        relevance_score = item.get("relevance_score")
        chunk["rank"] = rank
        chunk["vector_rank"] = chunks[index].get("rank")
        chunk["vector_score"] = vector_score
        if isinstance(relevance_score, (int, float)):
            chunk["score"] = float(relevance_score)
            chunk["rerank_score"] = float(relevance_score)
        reranked.append(chunk)

    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return reranked, elapsed_ms


def format_rerank_document(chunk: dict[str, Any]) -> str:
    metadata = chunk.get("metadata") or {}
    metadata_lines = []
    if isinstance(metadata, dict):
        for key in ("document_title", "source", "chapter", "section", "heading_title", "source_path"):
            value = metadata.get(key)
            if value:
                metadata_lines.append(f"{key}: {value}")
    content = str(chunk.get("content") or "")
    if metadata_lines:
        return "\n".join(metadata_lines) + "\n\n" + content
    return content


def supabase_key() -> str:
    return env("SUPABASE_SERVICE_ROLE_KEY") or env("SUPABASE_ANON_KEY")


def supabase_headers() -> dict[str, str]:
    schema = env("SUPABASE_SCHEMA", "public")
    key = supabase_key()
    return {
        "Content-Type": "application/json",
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Accept-Profile": schema,
        "Content-Profile": schema,
        "Prefer": "return=representation",
    }


def supabase_rpc(candidate: Candidate, embedding: list[float], top_k: int) -> tuple[list[dict[str, Any]], int]:
    start = time.perf_counter()
    base_url = env("SUPABASE_URL").rstrip("/")
    url = f"{base_url}/rest/v1/rpc/{candidate.rpc}"
    payload = {"query_embedding": embedding, "match_count": top_k}
    rows = json_request(url, payload, supabase_headers())
    if not isinstance(rows, list):
        raise ExternalAPIError("Unexpected Supabase RPC response", payload=rows)
    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return normalize_rows(rows), elapsed_ms


def supabase_rest_similarity(candidate: Candidate, query_embedding: list[float], top_k: int) -> tuple[list[dict[str, Any]], int]:
    start = time.perf_counter()
    base_url = env("SUPABASE_URL").rstrip("/")
    limit = max(top_k, env_int("MAX_TABLE_ROWS", 1000))
    query = urlencode({"select": "id,content,metadata,embedding", "limit": str(limit)})
    url = f"{base_url}/rest/v1/{candidate.table}?{query}"
    rows = json_get(url, supabase_headers())
    if not isinstance(rows, list):
        raise ExternalAPIError("Unexpected Supabase table response", payload=rows)

    scored_rows: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_embedding = parse_embedding(row.get("embedding"))
        if not row_embedding:
            continue
        similarity = cosine_similarity(query_embedding, row_embedding)
        clean_row = {
            "id": row.get("id"),
            "content": row.get("content") or row.get("text") or row.get("body") or "",
            "metadata": row.get("metadata") or {},
            "similarity": similarity,
        }
        scored_rows.append(clean_row)

    scored_rows.sort(key=lambda item: item.get("similarity", -1), reverse=True)
    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return normalize_rows(scored_rows[:top_k]), elapsed_ms


def parse_embedding(value: Any) -> list[float]:
    if isinstance(value, list):
        return [float(item) for item in value if isinstance(item, (int, float))]
    if not isinstance(value, str):
        return []
    text = value.strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [float(item) for item in parsed if isinstance(item, (int, float))]
    except json.JSONDecodeError:
        pass
    try:
        return [float(part) for part in text.strip("[]").split(",") if part.strip()]
    except ValueError:
        return []


def cosine_similarity(left: list[float], right: list[float]) -> float:
    length = min(len(left), len(right))
    if length == 0:
        return 0.0
    dot = 0.0
    left_sq = 0.0
    right_sq = 0.0
    for index in range(length):
        a = left[index]
        b = right[index]
        dot += a * b
        left_sq += a * a
        right_sq += b * b
    if left_sq == 0 or right_sq == 0:
        return 0.0
    return dot / (sqrt(left_sq) * sqrt(right_sq))


def normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        score = None
        for key in ("similarity", "score", "cosine_similarity", "rank"):
            if isinstance(row.get(key), (int, float)):
                score = float(row[key])
                break
        distance = row.get("distance")
        if score is None and isinstance(distance, (int, float)):
            score = 1 - float(distance)

        normalized.append(
            {
                "rank": index,
                "id": row.get("id"),
                "content": row.get("content") or row.get("text") or row.get("body") or "",
                "metadata": row.get("metadata") or {},
                "score": score,
                "raw": row,
            }
        )
    return normalized


def format_context(chunks: list[dict[str, Any]], max_chars: int) -> str:
    parts: list[str] = []
    used = 0
    for chunk in chunks:
        metadata = json.dumps(chunk.get("metadata") or {}, ensure_ascii=False)
        content = str(chunk.get("content") or "").strip()
        score = chunk.get("score")
        score_text = f"{score:.4f}" if isinstance(score, (int, float)) else "n/a"
        block = (
            f"[chunk {chunk.get('rank')} | id={chunk.get('id')} | score={score_text}]\n"
            f"metadata: {metadata}\n"
            f"{content}\n"
        )
        if used + len(block) > max_chars:
            remaining = max_chars - used
            if remaining > 200:
                parts.append(block[:remaining] + "\n[context truncated]")
            break
        parts.append(block)
        used += len(block)
    return "\n---\n".join(parts)


def summarize_stats(
    chunks: list[dict[str, Any]],
    retrieval_ms: int,
    generation_ms: int,
    rerank_ms: int = 0,
    candidate_count: int | None = None,
) -> dict[str, Any]:
    scores = [chunk["score"] for chunk in chunks if isinstance(chunk.get("score"), (int, float))]
    return {
        "chunk_count": len(chunks),
        "candidate_count": candidate_count if candidate_count is not None else len(chunks),
        "max_score": max(scores) if scores else None,
        "avg_score": (sum(scores) / len(scores)) if scores else None,
        "retrieval_ms": retrieval_ms,
        "rerank_ms": rerank_ms,
        "generation_ms": generation_ms,
        "total_ms": retrieval_ms + rerank_ms + generation_ms,
        "context_chars": sum(len(str(chunk.get("content") or "")) for chunk in chunks),
    }


def retrieve_candidate_chunks(candidate: Candidate, embedding: list[float], count: int) -> tuple[list[dict[str, Any]], int, str]:
    retrieval_mode = env("RETRIEVAL_MODE", "auto").lower()
    if retrieval_mode == "rpc":
        chunks, retrieval_ms = supabase_rpc(candidate, embedding, count)
        return chunks, retrieval_ms, retrieval_mode
    if retrieval_mode == "rest":
        chunks, retrieval_ms = supabase_rest_similarity(candidate, embedding, count)
        return chunks, retrieval_ms, retrieval_mode

    start = time.perf_counter()
    try:
        chunks, retrieval_ms = supabase_rpc(candidate, embedding, count)
        return chunks, retrieval_ms, "rpc"
    except ExternalAPIError:
        chunks, _ = supabase_rest_similarity(candidate, embedding, count)
        retrieval_ms = round((time.perf_counter() - start) * 1000)
        return chunks, retrieval_ms, "rest_fallback"


def run_candidate(candidate: Candidate, question: str, embedding: list[float], top_k: int, rag_mode: str) -> dict[str, Any]:
    total_start = time.perf_counter()
    try:
        rerank_ms = 0
        retrieval_count = top_k
        if rag_mode == "advanced":
            retrieval_count = max(top_k, env_int("RERANK_CANDIDATE_COUNT", 12))

        chunks, retrieval_ms, retrieval_mode = retrieve_candidate_chunks(candidate, embedding, retrieval_count)

        candidate_count = len(chunks)
        if rag_mode == "advanced":
            chunks, rerank_ms = cohere_rerank(question, chunks, top_k)
        else:
            chunks = chunks[:top_k]

        answer, generation_ms, api_style, chat_provider = generate_answer(question, candidate.table, chunks, rag_mode)
        return {
            "label": candidate.label,
            "table": candidate.table,
            "rpc": candidate.rpc,
            "chunking": candidate.chunking,
            "rag_mode": rag_mode,
            "retrieval_mode": retrieval_mode,
            "chat_provider": chat_provider,
            "answer": answer,
            "chunks": chunks,
            "stats": summarize_stats(chunks, retrieval_ms, generation_ms, rerank_ms, candidate_count),
            "api_style": api_style,
            "ok": True,
            "total_wall_ms": round((time.perf_counter() - total_start) * 1000),
        }
    except ExternalAPIError as exc:
        return {
            "label": candidate.label,
            "table": candidate.table,
            "rpc": candidate.rpc,
            "chunking": candidate.chunking,
            "rag_mode": rag_mode,
            "ok": False,
            "error": exc.to_dict(),
            "chunks": [],
            "stats": summarize_stats([], 0, 0),
            "total_wall_ms": round((time.perf_counter() - total_start) * 1000),
        }


def ask(question: str, top_k: int, rag_mode: str) -> dict[str, Any]:
    rag_mode = rag_mode.lower().strip()
    if rag_mode not in {"naive", "advanced"}:
        rag_mode = env("DEFAULT_RAG_MODE", "naive").lower()
    require_env(rag_mode)
    if not question.strip():
        raise ExternalAPIError("Question is empty", status=400)

    top_k = max(1, min(top_k, 20))
    started = time.perf_counter()
    embedding, embedding_ms = create_embedding(question)
    candidates = [
        Candidate("A", env("TABLE_A", "posid_test"), env("RPC_A", "match_posid_test"), env("CHUNKING_A", "Semantic")),
        Candidate("B", env("TABLE_B", "posid_test2"), env("RPC_B", "match_posid_test2"), env("CHUNKING_B", "Hierarchical")),
    ]

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(run_candidate, candidate, question, embedding, top_k, rag_mode)
            for candidate in candidates
        ]
        for future in as_completed(futures):
            results.append(future.result())

    order = {candidate.label: index for index, candidate in enumerate(candidates)}
    results.sort(key=lambda item: order.get(item["label"], 99))

    return {
        "question": question,
        "rag_mode": rag_mode,
        "top_k": top_k,
        "embedding_ms": embedding_ms,
        "total_ms": round((time.perf_counter() - started) * 1000),
        "config": config(),
        "results": results,
    }


MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "RAGCompare/1.0"

    def do_GET(self) -> None:
        self.handle_get(send_body=True)

    def do_HEAD(self) -> None:
        self.handle_get(send_body=False)

    def handle_get(self, send_body: bool) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/config":
            self.send_json(config(), send_body=send_body)
            return
        if parsed.path in {"/", "/index.html"}:
            self.serve_file(PUBLIC_DIR / "index.html", send_body=send_body)
            return
        static_path = (PUBLIC_DIR / parsed.path.lstrip("/")).resolve()
        if PUBLIC_DIR in static_path.parents and static_path.exists() and static_path.is_file():
            self.serve_file(static_path, send_body=send_body)
            return
        self.send_error(404, "Not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/ask":
            self.send_error(404, "Not found")
            return
        try:
            data = self.read_json()
            question = str(data.get("question", ""))
            top_k = int(data.get("top_k") or env_int("TOP_K", 5))
            rag_mode = str(data.get("rag_mode") or env("DEFAULT_RAG_MODE", "naive"))
            self.send_json(ask(question, top_k, rag_mode))
        except ExternalAPIError as exc:
            self.send_json({"ok": False, "error": exc.to_dict()}, status=exc.status or 500)
        except Exception as exc:
            traceback.print_exc()
            self.send_json({"ok": False, "error": {"message": str(exc)}}, status=500)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        if not raw:
            return {}
        return json.loads(raw)

    def send_json(self, data: Any, status: int = 200, send_body: bool = True) -> None:
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if send_body:
            self.wfile.write(encoded)

    def serve_file(self, path: Path, send_body: bool = True) -> None:
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME_TYPES.get(path.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if send_body:
            self.wfile.write(data)

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"{self.address_string()} - {fmt % args}")


def main() -> None:
    app_config = config()
    host = app_config["host"]
    port = app_config["port"]
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"RAG comparison server running at http://{host}:{port}")
    print(f"Project directory: {BASE_DIR}")
    server.serve_forever()


if __name__ == "__main__":
    main()
