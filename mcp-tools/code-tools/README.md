# 02 — MCP Code Tools Server

A minimal Model Context Protocol server over stdio (JSON-RPC 2.0), zero
dependencies. Three narrow tools for the code-review agent:

- `read_file(path)` — read a repo file, output capped at 20KB
- `search_code(query)` — literal search, `file:line` matches, max 50
- `list_files(pattern)` — glob listing, max 50

Safety: path traversal outside the repo root is rejected; tool errors are
returned as data (`isError`), never crash the server.

## Run
```bash
AGENTFORGE_REPO=/path/to/repo python3 server.py
```
Then speak JSON-RPC on stdin: `initialize`, `tools/list`, `tools/call`.

## Lesson
Tool design is API design. Three sharply-described tools beat fifteen
overlapping ones — selection accuracy and context budget both win.
