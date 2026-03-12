from __future__ import annotations

import os
import re
import sqlite3
import string
import random
from contextlib import closing
from typing import Optional
from urllib.parse import urlparse

from flask import Flask, jsonify, redirect, render_template_string, request

app = Flask(__name__)
DB_PATH = os.path.join(os.path.dirname(__file__), "links.db")
BASE_URL = "http://127.0.0.1:5000"
SHORT_CODE_LENGTH = 6

HTML_PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Mini URL Shortener</title>
  <style>
    body { font-family: Arial, sans-serif; max-width: 760px; margin: 40px auto; padding: 0 16px; }
    h1 { margin-bottom: 8px; }
    p { color: #444; }
    form { display: flex; gap: 8px; margin: 20px 0; }
    input[type=text] { flex: 1; padding: 12px; font-size: 16px; }
    button { padding: 12px 16px; font-size: 16px; cursor: pointer; }
    .card { border: 1px solid #ddd; border-radius: 10px; padding: 16px; margin-top: 20px; }
    code { background: #f4f4f4; padding: 2px 6px; border-radius: 6px; }
  </style>
</head>
<body>
  <h1>Mini URL Shortener</h1>
  <p>Create short links and track click counts.</p>

  <form method="post" action="/shorten">
    <input name="url" type="text" placeholder="Enter a URL like https://www.example.com" required>
    <button type="submit">Shorten</button>
  </form>

  {% if short_url %}
  <div class="card">
    <p><strong>Original URL:</strong> {{ original_url }}</p>
    <p><strong>Short URL:</strong> <a href="{{ short_url }}">{{ short_url }}</a></p>
    <p><strong>Clicks:</strong> {{ clicks }}</p>
  </div>
  {% endif %}
</body>
</html>
"""


def init_db() -> None:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_url TEXT NOT NULL,
                short_code TEXT NOT NULL UNIQUE,
                clicks INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def is_valid_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False


def generate_short_code(length: int = SHORT_CODE_LENGTH) -> str:
    chars = string.ascii_letters + string.digits
    return "".join(random.choices(chars, k=length))


def get_existing_code(original_url: str) -> Optional[str]:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT short_code FROM links WHERE original_url = ?",
            (original_url,),
        ).fetchone()
        return row[0] if row else None


def create_unique_code() -> str:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        while True:
            code = generate_short_code()
            row = conn.execute(
                "SELECT 1 FROM links WHERE short_code = ?",
                (code,),
            ).fetchone()
            if not row:
                return code


def insert_link(original_url: str, short_code: str) -> None:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "INSERT INTO links (original_url, short_code) VALUES (?, ?)",
            (original_url, short_code),
        )
        conn.commit()


def get_link(short_code: str) -> Optional[tuple[str, int]]:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT original_url, clicks FROM links WHERE short_code = ?",
            (short_code,),
        ).fetchone()
        return row if row else None


def increment_clicks(short_code: str) -> None:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "UPDATE links SET clicks = clicks + 1 WHERE short_code = ?",
            (short_code,),
        )
        conn.commit()


@app.get("/")
def home():
    return render_template_string(HTML_PAGE)


@app.post("/shorten")
def shorten_form():
    original_url = request.form.get("url", "").strip()
    if not is_valid_url(original_url):
        return render_template_string(HTML_PAGE, short_url=None, original_url=None, clicks=None), 400

    existing_code = get_existing_code(original_url)
    short_code = existing_code or create_unique_code()

    if not existing_code:
        insert_link(original_url, short_code)

    row = get_link(short_code)
    clicks = row[1] if row else 0
    short_url = f"{BASE_URL}/{short_code}"
    return render_template_string(
        HTML_PAGE,
        short_url=short_url,
        original_url=original_url,
        clicks=clicks,
    )


@app.post("/api/shorten")
def shorten_api():
    data = request.get_json(silent=True) or {}
    original_url = str(data.get("url", "")).strip()

    if not is_valid_url(original_url):
        return jsonify({"error": "Invalid URL"}), 400

    existing_code = get_existing_code(original_url)
    short_code = existing_code or create_unique_code()

    if not existing_code:
        insert_link(original_url, short_code)

    return jsonify(
        {
            "original_url": original_url,
            "short_code": short_code,
            "short_url": f"{BASE_URL}/{short_code}",
        }
    ), 201


@app.get("/api/stats/<short_code>")
def stats(short_code: str):
    if not re.fullmatch(r"[A-Za-z0-9]{6}", short_code):
        return jsonify({"error": "Invalid short code format"}), 400

    row = get_link(short_code)
    if not row:
        return jsonify({"error": "Short code not found"}), 404

    original_url, clicks = row
    return jsonify(
        {
            "original_url": original_url,
            "short_code": short_code,
            "clicks": clicks,
        }
    )


@app.get("/<short_code>")
def go(short_code: str):
    row = get_link(short_code)
    if not row:
        return jsonify({"error": "Short URL not found"}), 404

    original_url, _ = row
    increment_clicks(short_code)
    return redirect(original_url)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
