# Mini URL Shortener

A backend web application built with Flask and SQLite that generates short URLs, redirects users to original links, and tracks click counts.

## Features
- Create shortened URLs from long links
- Redirect users using generated short codes
- Track click counts for each shortened link
- Validate user input and handle invalid URLs
- Provide API endpoints for link creation and usage statistics

## Technologies Used
- Python
- Flask
- SQLite
- Threading
- HTML
- CSS
- Git

## API Endpoints
- `POST /api/shorten` to create a short URL
- `GET /api/stats/<short_code>` to retrieve click statistics
- `GET /<short_code>` to redirect to the original URL

## Concurrency Safety
The original check-then-act logic for creating a short code had a race
condition: if two requests for the *same* URL arrived at nearly the same
time, both could check the database, find no existing code, and each
insert a *different* short code for the same URL - creating duplicate
entries.

This is fixed with a `threading.Lock()` (`url_lock` in `app.py`) that
makes the "check for an existing code, else create and insert one"
sequence atomic across threads. `run_concurrent`-style testing in
`test_race_condition.py` fires 25 simultaneous requests at the same URL
and confirms:
- Without the lock: multiple distinct short codes get created for one URL
  (the bug, reproduced)
- With the lock: exactly one short code is ever created (the fix)

Run the test yourself:
```
python test_race_condition.py
```

Note: the click counter (`increment_clicks`) does *not* need an explicit
lock, since `UPDATE links SET clicks = clicks + 1` is a single SQL
statement that SQLite executes atomically - the read and write happen
together at the database level.

## How to Run
1. Create and activate a virtual environment
2. Install dependencies with `pip install -r requirements.txt`
3. Run the app with `python app.py`
4. Open `http://127.0.0.1:5001` in your browser

## Architecture
The application uses a simple backend architecture:
Client (browser)
↓
Flask server (multi-threaded, with a lock protecting short-code creation)
↓
SQLite database

Flask handles HTTP requests, generates short codes, stores mappings in SQLite, and redirects users to the original URL.
