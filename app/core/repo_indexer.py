"""Walks a repo's Python files and builds a searchable CodeIndex — this is what lets
the agent catch cross-file breakage a diff-only reviewer can't see (e.g. a changed
function signature breaking a caller three files away that isn't in the diff at all)."""
from __future__ import annotations
import os

from app.core.code_chunker import chunk_python_file, CodeChunk
from app.core.vector_store import CodeIndex

SKIP_DIRS = {".git", "venv", "env", "__pycache__", "node_modules", ".venv", "site-packages", "dist", "build"}


def find_python_files(repo_path: str) -> list[str]:
    matches = []
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if f.endswith(".py"):
                matches.append(os.path.join(root, f))
    return matches


def index_repo(repo_path: str, collection_name: str) -> tuple[CodeIndex, list[CodeChunk]]:
    all_chunks: list[CodeChunk] = []
    for file_path in find_python_files(repo_path):
        rel_path = os.path.relpath(file_path, repo_path)
        try:
            with open(file_path, encoding="utf-8", errors="ignore") as f:
                source = f.read()
        except OSError:
            continue
        if not source.strip():
            continue
        all_chunks.extend(chunk_python_file(rel_path, source))

    index = CodeIndex(collection_name=collection_name)
    index.add_chunks(all_chunks)
    return index, all_chunks


def find_callers(repo_path: str, function_name: str) -> list[dict]:
    """Cheap, precise (not LLM-guessed) check: does any file actually reference this
    name? Used to confirm a suspected cross-file breakage is real before it's reported —
    grep-based, so it can't hallucinate a caller that doesn't exist."""
    callers = []
    for file_path in find_python_files(repo_path):
        try:
            with open(file_path, encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
        except OSError:
            continue
        for i, line in enumerate(lines):
            if function_name in line and not line.strip().startswith(("#", "def ", "class ")):
                callers.append({
                    "file": os.path.relpath(file_path, repo_path),
                    "line": i + 1,
                    "text": line.strip(),
                })
    return callers
