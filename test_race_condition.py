"""
test_race_condition.py

Demonstrates the check-then-act (TOCTOU) race condition that existed in
the original shorten_form()/shorten_api() logic, and proves that
get_or_create_short_code()'s lock fixes it.

How it works:
  - We fire N threads at the SAME original_url at the same time.
  - "unsafe" version: reproduces the ORIGINAL logic with no lock.
  - "safe" version: uses the actual fixed get_or_create_short_code().
  - We then check how many DISTINCT short codes got created for that
    one URL. Correct behavior = exactly 1. A race condition shows up
    as > 1.

Run:  python test_race_condition.py
"""

import os
import sqlite3
import threading
from contextlib import closing

import app as shortener  # the actual application module

N_THREADS = 25
TEST_URL = "https://www.example.com/race-condition-test"


def reset_db():
    if os.path.exists(shortener.DB_PATH):
        os.remove(shortener.DB_PATH)
    shortener.init_db()


# ---- Unsafe version: reproduces the ORIGINAL (pre-fix) logic exactly ----
def unsafe_get_or_create(original_url: str) -> str:
    existing_code = shortener.get_existing_code(original_url)   # check
    short_code = existing_code or shortener.create_unique_code()
    if not existing_code:
        shortener.insert_link(original_url, short_code)         # act
    return short_code


def run_concurrent(target_fn, url: str, n_threads: int) -> set[str]:
    results: list[str] = []
    results_lock = threading.Lock()

    def worker():
        code = target_fn(url)
        with results_lock:
            results.append(code)

    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    return set(results)


def count_rows_for_url(original_url: str) -> int:
    with closing(sqlite3.connect(shortener.DB_PATH)) as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM links WHERE original_url = ?",
            (original_url,),
        ).fetchone()
        return row[0]


if __name__ == "__main__":
    print(f"Firing {N_THREADS} concurrent requests for the SAME url...\n")

    # --- Test 1: original, unsafe logic ---
    reset_db()
    unsafe_codes = run_concurrent(unsafe_get_or_create, TEST_URL, N_THREADS)
    unsafe_rows = count_rows_for_url(TEST_URL)
    print("[UNSAFE - original logic, no lock]")
    print(f"  Distinct short codes returned: {len(unsafe_codes)} -> {unsafe_codes}")
    print(f"  Rows inserted for this one URL: {unsafe_rows}")
    print(f"  {'RACE CONDITION REPRODUCED' if unsafe_rows > 1 else 'no race this run (timing-dependent, try again)'}\n")

    # --- Test 2: fixed logic with url_lock ---
    reset_db()
    def safe_wrapper(url: str) -> str:
        code, _ = shortener.get_or_create_short_code(url)
        return code

    safe_codes = run_concurrent(safe_wrapper, TEST_URL, N_THREADS)
    safe_rows = count_rows_for_url(TEST_URL)
    print("[SAFE - fixed logic with url_lock]")
    print(f"  Distinct short codes returned: {len(safe_codes)} -> {safe_codes}")
    print(f"  Rows inserted for this one URL: {safe_rows}")
    print(f"  {'PASS: exactly one code/row, as expected' if safe_rows == 1 else 'FAIL: unexpected duplicate'}\n")