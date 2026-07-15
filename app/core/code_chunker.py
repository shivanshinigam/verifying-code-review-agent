"""Splits Python source files into function/class-level chunks using the AST,
so retrieval returns whole, coherent units of code (a full function) instead of an
arbitrary character-count slice that might cut a function in half. Falls back to
whole-file chunking for files that fail to parse (syntax errors, non-Python)."""
from __future__ import annotations
import ast
from dataclasses import dataclass


@dataclass
class CodeChunk:
    chunk_id: str
    file_path: str
    start_line: int
    end_line: int
    text: str
    kind: str  # "function" | "class" | "file"


def chunk_python_file(file_path: str, source: str) -> list[CodeChunk]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [CodeChunk(
            chunk_id=f"{file_path}::whole",
            file_path=file_path, start_line=1, end_line=len(source.splitlines()),
            text=source, kind="file",
        )]

    lines = source.splitlines()
    chunks = []
    top_level_covered = set()

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", start)
            text = "\n".join(lines[start - 1 : end])
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            chunks.append(CodeChunk(
                chunk_id=f"{file_path}::{node.name}:{start}",
                file_path=file_path, start_line=start, end_line=end, text=text, kind=kind,
            ))
            top_level_covered.update(range(start, end + 1))

    # Anything not covered by a top-level def/class (imports, module-level constants,
    # decorators-with-comments above a def) still needs to be searchable.
    uncovered_lines = [i + 1 for i in range(len(lines)) if (i + 1) not in top_level_covered]
    if uncovered_lines and len("\n".join(lines[i - 1] for i in uncovered_lines).strip()) > 0:
        module_text = "\n".join(lines[i - 1] for i in uncovered_lines)
        chunks.append(CodeChunk(
            chunk_id=f"{file_path}::module_level",
            file_path=file_path, start_line=min(uncovered_lines), end_line=max(uncovered_lines),
            text=module_text, kind="file",
        ))

    return chunks if chunks else [CodeChunk(
        chunk_id=f"{file_path}::whole", file_path=file_path,
        start_line=1, end_line=len(lines), text=source, kind="file",
    )]
