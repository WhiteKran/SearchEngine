"""Generate an Obsidian-style interactive graph from a vault map JSON.

Supports a live --serve mode that streams agent exploration rounds over SSE
so the graph can highlight the path as the planner walks it.
"""

from __future__ import annotations

import argparse
import json
import queue
import re
import threading
import webbrowser
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
TEMPLATE_PATH = ROOT / "vault_graph_template.html"


def strip_sources(answer: str | None) -> str | None:
    """Remove trailing Sources: citation block from a composed answer."""
    if not answer:
        return answer
    marker = "\nSources:"
    if marker in answer:
        return answer.rsplit(marker, 1)[0].rstrip()
    if answer.startswith("Sources:"):
        return ""
    return answer


_GRAPH_ANSWER_HEADINGS = {
    "Retrieved lore passages",
    "Retrieved rules excerpts",
    "Partially supporting passages (low confidence)",
    "Names from vault folders and filenames",
}


def format_graph_answer(answer: str | None) -> str | None:
    """Trim vault-graph answer noise: Sources footer, retrieve headings, inline cites.

    Path-trace already shows which notes were visited, so the answer panel should
    only show the passage text (or LLM prose) without citation clutter.
    """
    text = strip_sources(answer)
    if not text:
        return text
    out: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if stripped in _GRAPH_ANSWER_HEADINGS:
            continue
        if stripped.startswith("Count from vault folders/filenames:"):
            # Keep the count itself, drop the label prefix noise if desired — keep.
            out.append(line)
            continue
        if line.startswith("- "):
            match = re.match(r"^(-\s+.*)\s+\((.+)\)\s*$", line)
            if match:
                cite = match.group(2).lower()
                if (
                    ".md" in cite
                    or "filename" in cite
                    or "folder:" in cite
                    or ", line " in cite
                ):
                    line = match.group(1).rstrip()
        out.append(line)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out)


def build_graph(data: dict) -> dict:
    """Turn map documents/hyperlinks into force-graph nodes and links."""
    documents = data.get("documents") or {}
    hyperlinks = data.get("hyperlinks") or []

    degree = defaultdict(int)
    links = []
    seen = set()
    for edge in hyperlinks:
        source = edge.get("source")
        target = edge.get("indexed_target")
        if not source or not target:
            continue
        if source not in documents or target not in documents:
            continue
        key = tuple(sorted((source, target)))
        if key in seen:
            continue
        seen.add(key)
        links.append({"source": source, "target": target})
        degree[source] += 1
        degree[target] += 1

    nodes = []
    for name, info in documents.items():
        folder = info.get("folder") or Path(name).parent.as_posix()
        top = name.split("/", 1)[0] if "/" in name else folder or "root"
        nodes.append(
            {
                "id": name,
                "name": Path(name).stem,
                "path": name,
                "folder": folder,
                "group": top,
                "visits": int(info.get("visits") or 0),
                "degree": degree[name],
            }
        )

    return {
        "corpus": data.get("corpus", ""),
        "nodes": nodes,
        "links": links,
    }


def render_html(graph: dict, live: bool = False, live_config: dict | None = None) -> str:
    payload = json.dumps(graph, ensure_ascii=False)
    config = json.dumps(live_config or {}, ensure_ascii=False)
    body = TEMPLATE_PATH.read_text(encoding="utf-8")
    if not body.lstrip().startswith("<!DOCTYPE"):
        body = "<!DOCTYPE html>\n<html lang=\"en\">\n" + body
    html = (
        body.replace("@@DATA@@", payload)
        .replace("@@LIVE@@", "true" if live else "false")
        .replace("@@LIVE_DISPLAY@@", "block" if live else "none")
        .replace("@@LIVE_CONFIG@@", config)
    )
    return html


def serve_live(
    graph: dict,
    map_path: Path,
    corpus: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    step_delay: float = 0.45,
    rebuild: bool = False,
    open_browser: bool = True,
    model: str | None = None,
    llm_timeout: int = 300,
) -> None:
    """Serve the graph and stream explore events over Server-Sent Events."""
    from lore.agent import run_agent
    from lore.explorer import Explorer
    from lore.llm import default_backend, llm_settings

    corpus = Path(corpus).resolve()
    map_path = Path(map_path)
    # Explorer refuses maps stamped for another corpus root; rebuild when needed
    # so --serve works against an older vault-map.json without extra flags.
    previous = {}
    if map_path.is_file():
        try:
            previous = json.loads(map_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = {}
    if previous.get("corpus") != str(corpus):
        print(f"Map corpus mismatch ({previous.get('corpus')!r} != {str(corpus)!r}); rebuilding.")
        rebuild = True
    if rebuild:
        Explorer(corpus, map_path, rebuild=True).save()
        graph = build_graph(json.loads(map_path.read_text(encoding="utf-8")))

    backend = default_backend()
    try:
        settings = llm_settings(backend)
        backend_label = settings.get("label") or backend
    except ValueError:
        backend_label = backend
    live_config = {
        "default_model": model or "",
        "default_use_llm": bool(model),
        "backend": backend,
        "backend_label": backend_label,
        "llm_timeout": llm_timeout,
    }
    html = render_html(graph, live=True, live_config=live_config)
    state = {
        "html": html.encode("utf-8"),
        "map_path": map_path,
        "corpus": corpus,
        "step_delay": step_delay,
        "rebuild": False,  # already aligned above; keep explore turns cheap
        "default_model": model,
        "llm_timeout": llm_timeout,
        "busy": False,
        "lock": threading.Lock(),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            print(f"[vault-graph] {self.address_string()} {fmt % args}")

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path in {"/", "/index.html"}:
                self._send(200, state["html"], "text/html; charset=utf-8")
                return
            if parsed.path == "/api/explore":
                self._explore_sse(parse_qs(parsed.query))
                return
            self._send(404, b"not found", "text/plain; charset=utf-8")

        def _explore_sse(self, params: dict) -> None:
            question = (params.get("q") or [""])[0].strip()
            if not question:
                self._send(400, b"missing q", "text/plain; charset=utf-8")
                return
            use_llm = (params.get("llm") or ["0"])[0].strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
            req_model = (params.get("model") or [""])[0].strip()
            model = (req_model or state["default_model"]) if use_llm else None
            if use_llm and not model:
                self._send(
                    400,
                    b"llm requested but no model (pass model= or start with --model)",
                    "text/plain; charset=utf-8",
                )
                return
            with state["lock"]:
                if state["busy"]:
                    self._send(409, b"explore already running", "text/plain; charset=utf-8")
                    return
                state["busy"] = True

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            events: queue.Queue = queue.Queue()

            def on_round(event: dict) -> None:
                events.put(event)

            def worker() -> None:
                try:
                    if model:
                        events.put(
                            {
                                "event": "status",
                                "message": f"Exploring, then composing with {model}…",
                            }
                        )
                    payload = run_agent(
                        question,
                        corpus=state["corpus"],
                        map_path=state["map_path"],
                        rebuild=state["rebuild"],
                        weighted=True,
                        model=model,
                        compose_answer=True,
                        llm_timeout=state["llm_timeout"],
                        on_round=on_round,
                        step_delay=state["step_delay"],
                    )
                    events.put(
                        {
                            "event": "done",
                            "status": payload["status"],
                            "answer": format_graph_answer(payload.get("answer")),
                            "answer_mode": payload.get("answer_mode"),
                            "model": model,
                            "inspected": payload.get("inspected") or [],
                            "top_files": [
                                row["file"] for row in (payload.get("results") or [])[:5]
                            ],
                            "searched": (payload.get("inspected") or [])[:1],
                            "from_files": [],
                            "next_files": [],
                            "decision": (
                                payload["rounds"][-1]["decision"]
                                if payload.get("rounds")
                                else "done"
                            ),
                            "round": (
                                payload["rounds"][-1]["round"] if payload.get("rounds") else 0
                            ),
                            "path_edges": [],
                        }
                    )
                except Exception as exc:  # noqa: BLE001 - surface to the browser
                    events.put({"event": "error", "message": str(exc)})
                finally:
                    events.put(None)

            threading.Thread(target=worker, daemon=True).start()
            try:
                while True:
                    item = events.get()
                    if item is None:
                        break
                    data = json.dumps(item, ensure_ascii=False)
                    self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                with state["lock"]:
                    state["busy"] = False

    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"Live vault graph at {url}")
    print(f"corpus={corpus} map={map_path} step_delay={step_delay}s")
    if model:
        print(f"LLM default on · model={model} · backend={backend_label}")
    else:
        print("LLM default off · enable in the UI or pass --model")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Load simple KEY=VALUE pairs from .env into os.environ if unset."""
    import os

    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def main() -> None:
    from lore.llm import (
        default_model_name,
        default_timeout_seconds,
        set_llm_backend,
    )

    _load_dotenv()
    parser = argparse.ArgumentParser(
        description="Build an Obsidian-style interactive graph from a vault map JSON."
    )
    parser.add_argument(
        "map_path",
        nargs="?",
        default="vault-map.json",
        help="Path to vault map JSON (default: vault-map.json)",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="vault-graph.html",
        help="Output HTML path (default: vault-graph.html)",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Write the HTML without opening a browser",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Serve a live graph that traces agent exploration in real time",
    )
    parser.add_argument(
        "--corpus",
        default="sample",
        help="Corpus directory for live explore (default: sample)",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host for --serve (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Bind port for --serve (default: 8765)",
    )
    parser.add_argument(
        "--step-delay",
        type=float,
        default=0.45,
        help="Seconds to pause after each explore round while serving (default: 0.45)",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Rebuild the map from the corpus before live explore runs",
    )
    parser.add_argument(
        "--backend",
        choices=("openai", "ollama"),
        default=None,
        help="LLM backend for live compose (same as main.py)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="LLM model for live compose (default: .env model for the backend)",
    )
    parser.add_argument(
        "--llm-timeout",
        type=int,
        default=default_timeout_seconds(300),
        help="Seconds to wait for each LLM compose call",
    )
    parser.add_argument(
        "--compiled",
        action="store_true",
        help="Force deterministic answers (ignore .env / --model)",
    )
    args = parser.parse_args()

    map_path = Path(args.map_path)
    if not map_path.is_file():
        raise SystemExit(f"Map not found: {map_path}")
    if not TEMPLATE_PATH.is_file():
        raise SystemExit(f"Missing graph template: {TEMPLATE_PATH}")

    data = json.loads(map_path.read_text(encoding="utf-8"))
    graph = build_graph(data)

    if args.serve:
        corpus = Path(args.corpus)
        if not corpus.is_dir():
            raise SystemExit(f"Corpus not found: {corpus}")
        if args.backend:
            try:
                set_llm_backend(args.backend)
            except ValueError as exc:
                raise SystemExit(f"Error: {exc}") from exc
        if args.compiled:
            model = None
        elif args.model is None:
            model = default_model_name()
        else:
            model = args.model
        serve_live(
            graph,
            map_path=map_path,
            corpus=corpus,
            host=args.host,
            port=args.port,
            step_delay=args.step_delay,
            rebuild=args.rebuild,
            open_browser=not args.no_open,
            model=model,
            llm_timeout=args.llm_timeout,
        )
        return

    out = Path(args.output)
    out.write_text(render_html(graph, live=False), encoding="utf-8")
    print(f"Wrote {out.resolve()} ({len(graph['nodes'])} nodes, {len(graph['links'])} links)")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()
