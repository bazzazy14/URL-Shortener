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
- HTML
- CSS
- Git

## API Endpoints
- `POST /api/shorten` to create a short URL
- `GET /api/stats/<short_code>` to retrieve click statistics
- `GET /<short_code>` to redirect to the original URL

## How to Run
1. Create and activate a virtual environment
2. Install dependencies with `pip install -r requirements.txt`
3. Run the app with `python app.py`
4. Open `http://127.0.0.1:5000` in your browser

## Architecture
The application uses a simple backend architecture:
Client (browser)
↓
Flask server
↓
SQLite database

Flask handles HTTP requests, generates short codes, stores mappings in SQLite, and redirects users to the original URL.
