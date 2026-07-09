from __future__ import annotations

import os
import re
import sqlite3
import string
import random
import threading
from contextlib import closing
from typing import Optional
from urllib.parse import urlparse

from flask import Flask, jsonify, redirect, render_template_string, request

app = Flask(__name__)
DB_PATH = os.path.join(os.path.dirname(__file__), "links.db")
BASE_URL = "http://127.0.0.1:5001"
SHORT_CODE_LENGTH = 6

# --------------------------------------------------------------------------
# Concurrency note:
# Flask's dev server can handle multiple requests concurrently on separate
# threads (see app.run(threaded=True) below). That means two requests for
# the SAME original_url can interleave inside shorten_form()/shorten_api():
#
#   Thread A: get_existing_code(url) -> None
#   Thread B: get_existing_code(url) -> None   (A hasn't inserted yet)
#   Thread A: create_unique_code() + insert_link()
#   Thread B: create_unique_code() + insert_link()
#
# Result: two different short codes get created for the same URL - a
# classic check-then-act (TOCTOU) race condition. url_lock below makes the
# "check for existing code, else create + insert" sequence atomic across
# threads so this can't happen.
# --------------------------------------------------------------------------
url_lock = threading.Lock()

HTML_PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Mini URL Shortener</title>
  <style>
    body { font-family: Arial, sans-serif; max-width: 760px; margin: 40px auto; padding: 0 16px; background: #fff5f8; color: #4a2540; }
    h1 { margin-bottom: 8px; color: #d6336c; }
    p { color: #7a4a63; }
    form { display: flex; gap: 8px; margin: 20px 0; }
    input[type=text] { flex: 1; padding: 12px; font-size: 16px; border: 1px solid #f3b6cf; border-radius: 8px; outline: none; }
    input[type=text]:focus { border-color: #d6336c; }
    button { padding: 12px 16px; font-size: 16px; cursor: pointer; background: #d6336c; color: white; border: none; border-radius: 8px; }
    button:hover { background: #b02555; }
    .card { border: 1px solid #f3b6cf; background: #ffe3ee; border-radius: 10px; padding: 16px; margin-top: 20px; }
    code { background: #ffd6e7; padding: 2px 6px; border-radius: 6px; }
    a { color: #d6336c; }
  </style>
</head>
<body>
  <h1>💗 Abigail's Mini URL Shortener</h1>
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


def get_or_create_short_code(original_url: str) -> tuple[str, bool]:
    """
    Atomically returns (short_code, was_created) for original_url.

    Wrapped in url_lock so the "check for an existing code, else create
    and insert one" sequence runs as a single unit across threads. Without
    the lock, two concurrent requests for the same URL could both pass the
    existing-code check before either inserts, producing two different
    short codes for one URL (see the concurrency note near the top of
    this file).
    """
    with url_lock:
        existing_code = get_existing_code(original_url)
        if existing_code:
            return existing_code, False
        short_code = create_unique_code()
        insert_link(original_url, short_code)
        return short_code, True


def get_link(short_code: str) -> Optional[tuple[str, int]]:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT original_url, clicks FROM links WHERE short_code = ?",
            (short_code,),
        ).fetchone()
        return row if row else None


def increment_clicks(short_code: str) -> None:
    # Note: this UPDATE is safe under concurrent requests without a Python
    # lock, because "clicks = clicks + 1" is a single SQL statement that
    # SQLite executes atomically inside one transaction - the read and
    # write of `clicks` happen together at the database level, so two
    # threads calling this at once still can't lose an increment.
    # (Contrast with get_or_create_short_code above, where the read and
    # write are two *separate* Python statements with a gap between them -
    # that gap is exactly what needed the explicit url_lock.)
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

    short_code, _ = get_or_create_short_code(original_url)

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

    short_code, _ = get_or_create_short_code(original_url)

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
    # threaded=True lets Flask's dev server handle multiple requests
    # concurrently on separate threads (instead of one at a time), which
    # is what makes the race condition in get_or_create_short_code
    # possible in the first place - and what url_lock protects against.
    app.run(debug=True, threaded=True, port=5001)