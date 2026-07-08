"""Servidor local para Landing_food_court.html con proxy seguro a OpenAI.

Uso:
  python scripts/serve_landing_openai.py

Si OPENAI_API_KEY no esta definida, el servidor la pedira por consola.
El HTML llama a /api/chat. La API key nunca se expone al navegador.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
SYSTEM_PROMPT = (
    "Eres el agente de analisis de aforo del food court de un centro comercial, "
    "usado por el administrador. Respondes SIEMPRE en espanol, breve (2-5 lineas), "
    "concreto y orientado a decisiones operativas: aseo, negociacion de horarios "
    "con locatarios, alertas de aforo maximo y congestion al publico. Usa "
    "exclusivamente los datos agregados entregados. No inventes cifras fuera de "
    "estos datos. Si no puedes responder con los datos disponibles, dilo y sugiere "
    "que dato adicional se necesitaria. No uses encabezados markdown."
)


def _json_response(handler: SimpleHTTPRequestHandler, status: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _openai_chat(api_key: str, model: str, summary: dict, messages: list[dict]) -> str:
    clean_messages = []
    for msg in messages[-12:]:
        role = msg.get("role")
        content = str(msg.get("content", ""))[:2000]
        if role in {"user", "assistant"} and content:
            clean_messages.append({"role": role, "content": content})

    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 500,
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT + "\n\nDATOS:\n" + json.dumps(summary, ensure_ascii=False),
            },
            *clean_messages,
        ],
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenAI HTTP {exc.code}: {detail[:500]}") from exc

    return data["choices"][0]["message"]["content"].strip()


class LandingHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        if path == "/":
            path = "/Landing_food_court.html"
        return str(ROOT / path.lstrip("/"))

    def do_POST(self) -> None:
        if self.path != "/api/chat":
            _json_response(self, 404, {"error": "Ruta no encontrada"})
            return

        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            _json_response(
                self,
                500,
                {
                    "error": (
                        "Falta OPENAI_API_KEY. Define la variable de entorno igual que en "
                        "el notebook antes de iniciar el servidor."
                    )
                },
            )
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            summary = payload.get("summary") or {}
            messages = payload.get("messages") or []
            answer = _openai_chat(api_key, DEFAULT_MODEL, summary, messages)
            _json_response(self, 200, {"answer": answer, "model": DEFAULT_MODEL})
        except Exception as exc:
            _json_response(self, 500, {"error": str(exc)})


def main() -> None:
    parser = argparse.ArgumentParser(description="Sirve Landing_food_court.html con proxy OpenAI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8008)
    args = parser.parse_args()

    if not os.environ.get("OPENAI_API_KEY") and sys.stdin.isatty():
        os.environ["OPENAI_API_KEY"] = getpass.getpass("Introduce tu API Key de OpenAI: ")

    server = ThreadingHTTPServer((args.host, args.port), LandingHandler)
    print(f"Landing disponible en http://{args.host}:{args.port}/")
    print(f"Modelo OpenAI: {DEFAULT_MODEL}")
    if not os.environ.get("OPENAI_API_KEY"):
        print("Aviso: OPENAI_API_KEY no esta definida; inicia el servidor en una consola interactiva o define la variable de entorno.")
    server.serve_forever()


if __name__ == "__main__":
    main()
