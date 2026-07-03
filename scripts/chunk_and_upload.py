#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = BASE_DIR / ".env"
DEFAULT_SOURCE = BASE_DIR / "docs" / "source" / "posid_recruitment_notice.md"


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env(ENV_PATH)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def require_env(names: list[str]) -> None:
    missing = [name for name in names if not env(name)]
    if missing:
        raise SystemExit("Missing environment values: " + ", ".join(missing))


@dataclass
class Chunk:
    id: int
    content: str
    metadata: dict[str, Any]


def approx_tokens(text: str) -> int:
    # Korean text does not split cleanly on spaces; this is a stable approximation.
    return max(1, len(text) // 4)


def clean_heading(text: str) -> str:
    text = text.replace("\\.", ".").replace("\\_", "_")
    return re.sub(r"\s+", " ", text).strip("# ").strip()


def document_title(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return clean_heading(line)
    return "우체국금융개발원 2026년 6차 공개채용 공고"


def split_blocks(text: str) -> list[str]:
    blocks: list[str] = []
    current: list[str] = []
    in_table = False

    for line in text.splitlines():
        stripped = line.strip()
        is_table = stripped.startswith("|")
        if not stripped and not in_table:
            if current:
                blocks.append("\n".join(current).strip())
                current = []
            continue
        if current and is_table != in_table and in_table:
            blocks.append("\n".join(current).strip())
            current = []
        if stripped:
            current.append(line.rstrip())
        in_table = is_table

    if current:
        blocks.append("\n".join(current).strip())
    return [block for block in blocks if block]


def semantic_chunks(text: str, max_chars: int = 900) -> list[Chunk]:
    """Paragraph-oriented chunks that keep nearby semantic blocks together."""
    title = document_title(text)
    chunks: list[Chunk] = []
    buffer: list[str] = []

    for block in split_blocks(text):
        candidate = "\n\n".join(buffer + [block]).strip()
        if buffer and len(candidate) > max_chars:
            content = "\n\n".join(buffer).strip()
            chunks.append(
                Chunk(
                    id=len(chunks) + 1,
                    content=content,
                    metadata={
                        "source": "우체국금융개발원_채용공고문",
                        "chunk_id": len(chunks),
                        "rag_type": "advanced",
                        "chunking_type": "semantic",
                        "document_title": title,
                        "token_count": approx_tokens(content),
                    },
                )
            )
            buffer = [block]
        else:
            buffer.append(block)

    if buffer:
        content = "\n\n".join(buffer).strip()
        chunks.append(
            Chunk(
                id=len(chunks) + 1,
                content=content,
                metadata={
                    "source": "우체국금융개발원_채용공고문",
                    "chunk_id": len(chunks),
                    "rag_type": "advanced",
                    "chunking_type": "semantic",
                    "document_title": title,
                    "token_count": approx_tokens(content),
                },
            )
        )
    return chunks


HEADING_RE = re.compile(r"^(#{2,4})\s+(.+)$")


def heading_parts(heading: str) -> tuple[str | None, str | None, str | None, int | None]:
    match = re.match(r"^(\d+(?:\.\d+)*)\.?\s*(.+)$", heading)
    if not match:
        return None, None, heading, None
    number, title = match.groups()
    level = number.count(".") + 1
    return number, number, title.strip(), level


def hierarchical_chunks(text: str) -> list[Chunk]:
    """Heading-aware chunks that preserve chapter/section context."""
    title = document_title(text)
    chunks: list[Chunk] = []
    current_heading = ""
    current_level = 0
    current_body: list[str] = []
    chapter = ""

    def flush() -> None:
        nonlocal current_body, current_heading, current_level, chapter
        content = "\n".join(line for line in current_body).strip()
        if not current_heading or not content:
            current_body = []
            return

        heading_no, article_no, article_title, _ = heading_parts(current_heading)
        source_path_parts = [title]
        if chapter:
            source_path_parts.append(chapter)
        if current_heading and current_heading != chapter:
            source_path_parts.append(current_heading)

        chunks.append(
            Chunk(
                id=len(chunks) + 1,
                content=content,
                metadata={
                    "source": "우체국금융개발원_채용공고",
                    "chunk_id": len(chunks) + 1,
                    "chunking_type": "hierarchical",
                    "document_title": title,
                    "chapter": chapter or current_heading,
                    "section": None if current_heading == chapter else current_heading,
                    "heading_no": heading_no,
                    "article_no": article_no,
                    "article_title": article_title,
                    "heading_level": current_level,
                    "heading_title": article_title,
                    "source_path": " > ".join(source_path_parts),
                    "detail_section": None,
                    "token_count": approx_tokens(content),
                },
            )
        )
        current_body = []

    for line in text.splitlines():
        match = HEADING_RE.match(line.strip())
        if match:
            level = len(match.group(1))
            heading = clean_heading(match.group(2))
            if heading.startswith("문서명:"):
                continue
            if level <= 3:
                flush()
                current_heading = heading
                current_level = level
                if level == 2:
                    chapter = heading
                current_body = []
                continue
        if current_heading:
            current_body.append(line.rstrip())

    flush()
    return chunks


def request_json(url: str, payload: Any, headers: dict[str, str], method: str = "POST") -> Any:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=120) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed: {exc.code} {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"{method} {url} failed: {exc.reason}") from exc


def openai_embeddings(texts: list[str]) -> list[list[float]]:
    require_env(["OPENAI_API_KEY"])
    url = "https://api.openai.com/v1/embeddings"
    payload = {"model": env("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"), "input": texts}
    headers = {
        "Authorization": f"Bearer {env('OPENAI_API_KEY')}",
        "Content-Type": "application/json",
    }
    data = request_json(url, payload, headers)
    return [item["embedding"] for item in data["data"]]


def supabase_headers(prefer: str = "return=minimal") -> dict[str, str]:
    key = env("SUPABASE_SERVICE_ROLE_KEY") or env("SUPABASE_ANON_KEY")
    schema = env("SUPABASE_SCHEMA", "public")
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept-Profile": schema,
        "Content-Profile": schema,
        "Prefer": prefer,
    }


def reset_table(table: str) -> None:
    require_env(["SUPABASE_URL"])
    base_url = env("SUPABASE_URL").rstrip("/")
    url = f"{base_url}/rest/v1/{table}?id=gte.0"
    request_json(url, None, supabase_headers("return=minimal"), method="DELETE")


def upload_chunks(table: str, chunks: list[Chunk], batch_size: int = 32) -> None:
    require_env(["SUPABASE_URL"])
    base_url = env("SUPABASE_URL").rstrip("/")
    url = f"{base_url}/rest/v1/{table}?{urlencode({'on_conflict': 'id'})}"
    headers = supabase_headers("resolution=merge-duplicates,return=minimal")

    for offset in range(0, len(chunks), batch_size):
        batch = chunks[offset : offset + batch_size]
        embeddings = openai_embeddings([chunk.content for chunk in batch])
        rows = [
            {
                "id": chunk.id,
                "content": chunk.content,
                "metadata": chunk.metadata,
                "embedding": embedding,
            }
            for chunk, embedding in zip(batch, embeddings)
        ]
        request_json(url, rows, headers)
        print(f"uploaded {table}: {offset + len(batch)}/{len(chunks)}")
        time.sleep(0.2)


def build_chunks(source: Path, mode: str) -> dict[str, list[Chunk]]:
    text = source.read_text(encoding="utf-8")
    result: dict[str, list[Chunk]] = {}
    if mode in {"semantic", "both"}:
        result[env("TABLE_A", "posid_test")] = semantic_chunks(text)
    if mode in {"hierarchical", "both"}:
        result[env("TABLE_B", "posid_test2")] = hierarchical_chunks(text)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Chunk and upload the PoSID recruitment notice to Supabase.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--mode", choices=["semantic", "hierarchical", "both"], default="both")
    parser.add_argument("--upload", action="store_true", help="Write chunks and embeddings to Supabase.")
    parser.add_argument("--reset", action="store_true", help="Delete existing rows in target tables before upload.")
    args = parser.parse_args()

    if not args.source.exists():
        raise SystemExit(f"Source file not found: {args.source}")

    chunks_by_table = build_chunks(args.source, args.mode)
    for table, chunks in chunks_by_table.items():
        print(f"{table}: {len(chunks)} chunks")
        for sample in chunks[:2]:
            preview = sample.content.replace("\n", " ")[:180]
            print(f"  - id={sample.id} {sample.metadata.get('chunking_type')} {preview}")

    if not args.upload:
        print("dry-run only. Add --upload to write to Supabase.")
        return

    require_env(["OPENAI_API_KEY", "SUPABASE_URL"])
    if not (env("SUPABASE_SERVICE_ROLE_KEY") or env("SUPABASE_ANON_KEY")):
        raise SystemExit("Missing SUPABASE_SERVICE_ROLE_KEY or SUPABASE_ANON_KEY")

    for table, chunks in chunks_by_table.items():
        if args.reset:
            reset_table(table)
        upload_chunks(table, chunks)


if __name__ == "__main__":
    main()
