"""
02 — MCP tool server: code tools for the review agent.

A minimal Model Context Protocol server over stdio (JSON-RPC 2.0),
no external dependencies. It exposes exactly three narrow tools —
the tool-design lesson from module 01 applied:

  read_file(path)        -> file contents (capped)
  search_code(query)     -> matching lines with file:line
  list_files(pattern)    -> paths matching a glob

Design rules enforced here:
- Narrow inputs, predictable outputs, no overlapping responsibilities.
- Path traversal is rejected: tools only see the repo root.
- Output is capped so one tool call cannot blow the context window.
"""

import fnmatch
import json
import os
import sys

REPO_ROOT = os.path.abspath(os.environ.get("AGENTFORGE_REPO", os.getcwd()))
MAX_BYTES = 20_000
MAX_RESULTS = 50

TOOLS = [
    {
        "name": "read_file",
        "description": "Read a text file from the repository. Path is relative to repo root.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "search_code",
        "description": "Search repository text files for a literal string. Returns file:line matches.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "list_files",
        "description": "List repository files matching a glob pattern, e.g. '**/*.py'.",
        "inputSchema": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}},
            "required": ["pattern"],
        },
    },
]


def safe_path(rel: str) -> str:
    path = os.path.abspath(os.path.join(REPO_ROOT, rel))
    if not path.startswith(REPO_ROOT + os.sep) and path != REPO_ROOT:
        raise ValueError(f"path escapes repository: {rel}")
    return path


def read_file(path: str) -> str:
    with open(safe_path(path), encoding="utf-8", errors="replace") as f:
        return f.read(MAX_BYTES)


def iter_files():
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in {".git", "__pycache__", "node_modules"}]
        for name in files:
            yield os.path.relpath(os.path.join(root, name), REPO_ROOT)


def search_code(query: str) -> str:
    hits = []
    for rel in iter_files():
        try:
            with open(safe_path(rel), encoding="utf-8", errors="strict") as f:
                for i, line in enumerate(f, 1):
                    if query in line:
                        hits.append(f"{rel}:{i}: {line.strip()[:160]}")
                        if len(hits) >= MAX_RESULTS:
                            return "\n".join(hits)
        except (UnicodeDecodeError, OSError):
            continue
    return "\n".join(hits) or "no matches"


def list_files(pattern: str) -> str:
    matches = [rel for rel in iter_files() if fnmatch.fnmatch(rel, pattern)]
    return "\n".join(matches[:MAX_RESULTS]) or "no matches"


HANDLERS = {"read_file": read_file, "search_code": search_code, "list_files": list_files}


def handle(request: dict) -> dict | None:
    method, req_id = request.get("method"), request.get("id")
    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "agentforge-code-tools", "version": "0.1.0"},
        }
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = request.get("params", {})
        name, args = params.get("name"), params.get("arguments", {})
        try:
            text = HANDLERS[name](**args)
            result = {"content": [{"type": "text", "text": text}], "isError": False}
        except Exception as exc:  # tool errors are data, not crashes
            result = {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True}
    elif method == "notifications/initialized":
        return None
    else:
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32601, "message": f"unknown method {method}"}}
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def main() -> None:
    for line in sys.stdin:
        if line.strip():
            response = handle(json.loads(line))
            if response is not None:
                print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
