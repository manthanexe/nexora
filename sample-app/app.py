from __future__ import annotations

import os
import socket
from datetime import datetime, timezone

from flask import Flask, jsonify, request
from markupsafe import escape

app = Flask(__name__)


def _metadata() -> dict[str, str]:
    return {
        "app_name": os.getenv("APP_NAME", "Nexora Sample App"),
        "version": os.getenv("APP_VERSION", "0.1.0-dev"),
        "environment": os.getenv("DEPLOY_ENV", "local"),
        "target": os.getenv("DEPLOY_TARGET", "local"),
        "hostname": socket.gethostname(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health")
def health():
    return jsonify({"status": "ok"}), 200


@app.get("/")
def index():
    meta = _metadata()
    wants_json = request.args.get("format") == "json" or (
        request.accept_mimetypes.best_match(["application/json", "text/html"]) == "application/json"
        and request.accept_mimetypes["application/json"] > request.accept_mimetypes["text/html"]
    )
    if wants_json:
        return jsonify(meta), 200

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{escape(meta["app_name"])}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #09090b; color: #f5f5f7; margin: 0; padding: 2rem; }}
    .card {{ max-width: 620px; margin: 2rem auto; background: #141418; border: 1px solid #27272f; border-radius: 12px; padding: 1.5rem; }}
    h1 {{ margin-top: 0; color: #ff6a00; font-size: 1.5rem; }}
    dl {{ display: grid; grid-template-columns: 150px 1fr; gap: 0.5rem 1rem; }}
    dt {{ color: #9898a6; font-weight: 600; }}
    dd {{ margin: 0; font-family: ui-monospace, monospace; }}
    a {{ color: #ff6a00; }}
  </style>
</head>
<body>
  <main class="card">
    <h1>{escape(meta["app_name"])}</h1>
    <p>Deployed and managed by Nexora.</p>
    <dl>
      <dt>Release Version</dt><dd>{escape(meta["version"])}</dd>
      <dt>Environment</dt><dd>{escape(meta["environment"])}</dd>
      <dt>Target</dt><dd>{escape(meta["target"])}</dd>
      <dt>Host</dt><dd>{escape(meta["hostname"])}</dd>
      <dt>Timestamp (UTC)</dt><dd>{escape(meta["timestamp"])}</dd>
    </dl>
    <p><a href="/health">/health</a> | <a href="/?format=json">JSON metadata</a></p>
  </main>
</body>
</html>"""
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    app.run(host="0.0.0.0", port=port)
