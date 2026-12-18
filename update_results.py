#!/usr/bin/env python3
"""
Auto-updater & 2-month backfill script for Sri Lanka NLB & DLB lottery results.
Updates results.json safely without deleting existing history.

How it works:
- Loads existing draws from results.json (keyed by gameId + drawNo)
- Finds the latest draw number for each NLB and DLB lottery
- Walks back up to BACKFILL_DAYS (default: 65 days / ~2 months)
- Skips any draw already saved in results.json so daily runs stay very fast
- Validates every parsed draw before saving
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
RESULTS_FILE = ROOT / "results.json"

BACKFILL_DAYS = int(os.environ.get("BACKFILL_DAYS", "65"))
REQUEST_DELAY_SEC = 0.25  # Be polite to websites

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; SriLankaLotteryScannerBot/1.0; "
        "+https://github.com/)"
    )
}

VALID_ZODIACS = {
    "aries", "taurus", "gemini", "cancer", "leo", "virgo",
    "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces",
}

NLB_PAGES = {
    "mahajana_sampatha": ("https://www.nlb.lk/results/mahajana-sampatha", "letter_digits", 6),
    "govisetha": ("https://www.nlb.lk/results/govisetha", "letter_pool", 4),
    "handahana": ("https://www.nlb.lk/results/handahana", "zodiac_pool", 4),
    "dhana_nidhanaya": ("https://www.nlb.lk/results/dhana-nidhanaya", "letter_pool", 4),
}

DLB_GAMES = {
    "lagna_wasana": ("https://www.dlb.lk/result/2/", "lagna-wasana", "zodiac_pool", 4),
    "ada_kotipathi": ("https://www.dlb.lk/result/11/", "ada-kotipathi", "letter_pool", 4),
    "super_ball": ("https://www.dlb.lk/result/3/", "super-ball", "letter_pool", 4),
    "shanida": ("https://www.dlb.lk/result/1/", "shanida", "letter_pool", 4),
    "sasiri": ("https://www.dlb.lk/result/13/", "sasiri", "none_pool", 3),
}

MONTH_MAP = {
    "jan": "01", "january": "01",
    "feb": "02", "february": "02",
    "mar": "03", "march": "03",
    "apr": "04", "april": "04",
    "may": "05",
    "jun": "06", "june": "06",
    "jul": "07", "july": "07",
    "aug": "08", "august": "08",
    "sep": "09", "sept": "09", "september": "09",
    "oct": "10", "october": "10",
    "nov": "11", "november": "11",
    "dec": "12", "december": "12",
}


def normalize_draw_no(val: str | int) -> str:
    digits = re.sub(r"\D", "", str(val or ""))
    return digits.lstrip("0") or "0"


def parse_english_date(text: str) -> str | None:
    """Parse common English/ISO date strings into YYYY-MM-DD."""
    s = re.sub(r"\s+", " ", text.strip())

    m = re.search(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

    m = re.search(r"\b(\d{4})[-\s]([A-Za-z]{3,9})[-\s](\d{1,2})\b", s)
    if m and m.group(2).lower() in MONTH_MAP:
        return f"{m.group(1)}-{MONTH_MAP[m.group(2).lower()]}-{int(m.group(3)):02d}"

    m = re.search(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b", s)
    if m and m.group(1).lower() in MONTH_MAP:
        return f"{m.group(3)}-{MONTH_MAP[m.group(1).lower()]}-{int(m.group(2)):02d}"

    m = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\b", s)
    if m and m.group(2).lower() in MONTH_MAP:
        return f"{m.group(3)}-{MONTH_MAP[m.group(2).lower()]}-{int(m.group(1)):02d}"

    return None


def validate_record(rec: dict[str, Any], game_type: str, expected_count: int) -> bool:
    if not rec.get("gameId") or not rec.get("drawNo") or not rec.get("date"):
        return False
    try:
        datetime.strptime(rec["date"], "%Y-%m-%d")
    except ValueError:
        return False

    if game_type == "letter_digits":
        digits = str(rec.get("digits", ""))
        sym = str(rec.get("symbol", "")).upper()
        return len(digits) == 6 and digits.isdigit() and len(sym) == 1 and sym.isalpha()

    nums = rec.get("numbers", [])
    if not isinstance(nums, list) or len(nums) != expected_count:
        return False
    if not all(isinstance(n, int) and 0 <= n <= 99 for n in nums):
        return False

    if game_type == "zodiac_pool":
        return str(rec.get("symbol", "")).lower() in VALID_ZODIACS
    if game_type == "letter_pool":
        sym = str(rec.get("symbol", "")).upper()
        return len(sym) == 1 and sym.isalpha()
    return True


def fetch_html(url: str) -> str | None:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.text
    except requests.RequestException as exc:
        print(f"[WARN] Could not fetch {url}: {exc}")
        return None


def parse_nlb_single_draw(game_id: str, html: str, draw_no: str, game_type: str, count: int) -> dict[str, Any] | None:
    """Parse an individual NLB draw page (e.g. /results/govisetha/4646)."""
    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())

    date_str = parse_english_date(text)
    if not date_str:
        return None

    # Look for the main result list items on the NLB detail page
    items = [el.get_text(strip=True) for el in soup.select(".lottery-numbers li, ol.B li, ul.B li, .result li")]
    if not items:
        m = re.search(r"Draw\s*No\.?:\s*\d+.*?Date:\s*[A-Za-z]+\s+[A-Za-z]+\s+\d{1,2},?\s+\d{4}\s+(.*?)(?:Prize Structure|Quick Links|More|$)", text, re.I)
        if m:
            items = [t.strip(".,;:") for t in m.group(1).split() if t.strip(".,;:")]

    symbol = ""
    nums: list[int] = []
    digits = ""

    if game_type == "letter_digits":
        for tok in items:
            if not symbol and re.fullmatch(r"[A-Za-z]", tok):
                symbol = tok.upper()
            elif re.fullmatch(r"\d", tok):
                digits += tok
        rec = {
            "gameId": game_id,
            "drawNo": str(draw_no),
            "date": date_str,
            "symbol": symbol,
            "digits": digits[:6],
            "jackpot": 20000000 if game_id == "mahajana_sampatha" else None,
        }
    elif game_type == "zodiac_pool":
        for tok in items:
            low = tok.lower()
            if not symbol and low in VALID_ZODIACS:
                symbol = low
            elif re.fullmatch(r"\d{1,2}", tok):
                nums.append(int(tok))
        rec = {
            "gameId": game_id,
            "drawNo": str(draw_no),
            "date": date_str,
            "symbol": symbol,
            "numbers": nums[:count],
            "jackpot": None,
        }
    else:
        for tok in items:
            if not symbol and re.fullmatch(r"[A-Za-z]", tok):
                symbol = tok.upper()
            elif re.fullmatch(r"\d{1,2}", tok):
                nums.append(int(tok))
        rec = {
            "gameId": game_id,
            "drawNo": str(draw_no),
            "date": date_str,
            "symbol": symbol,
            "numbers": nums[:count],
            "jackpot": None,
        }

    return rec if validate_record(rec, game_type, count) else None


def parse_nlb_index_and_backfill(
    game_id: str, url: str, game_type: str, count: int, existing_keys: set[tuple[str, str]]
) -> list[dict[str, Any]]:
    html = fetch_html(url)
    if not html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    found: list[dict[str, Any]] = []
    max_draw = 0

    for row in soup.select("table tr"):
        text = " ".join(row.get_text(" ", strip=True).split())
        date_str = parse_english_date(text)
        if not date_str:
            continue
        draw_match = re.match(r"^(\d{2,6})\b", text)
        if not draw_match:
            continue
        draw_no = draw_match.group(1)
        max_draw = max(max_draw, int(normalize_draw_no(draw_no)))

        items = [el.get_text(strip=True) for el in row.select("ol li, ul li")]
        if not items:
            after_year = re.sub(r"^.*?\b20\d{2}\b", "", text, count=1)
            items = [t for t in after_year.replace("More", "").split() if t]

        symbol = ""
        nums: list[int] = []
        digits = ""
        if game_type == "letter_digits":
            for tok in items:
                if not symbol and re.fullmatch(r"[A-Za-z]", tok):
                    symbol = tok.upper()
                elif re.fullmatch(r"\d", tok):
                    digits += tok
            rec = {
                "gameId": game_id,
                "drawNo": draw_no,
                "date": date_str,
                "symbol": symbol,
                "digits": digits[:6],
                "jackpot": 20000000 if game_id == "mahajana_sampatha" else None,
            }
        elif game_type == "zodiac_pool":
            for tok in items:
                low = tok.lower()
                if not symbol and low in VALID_ZODIACS:
                    symbol = low
                elif re.fullmatch(r"\d{1,2}", tok):
                    nums.append(int(tok))
            rec = {
                "gameId": game_id,
                "drawNo": draw_no,
                "date": date_str,
                "symbol": symbol,
                "numbers": nums[:count],
                "jackpot": None,
            }
        else:
            for tok in items:
                if not symbol and re.fullmatch(r"[A-Za-z]", tok):
                    symbol = tok.upper()
                elif re.fullmatch(r"\d{1,2}", tok):
                    nums.append(int(tok))
            rec = {
                "gameId": game_id,
                "drawNo": draw_no,
                "date": date_str,
                "symbol": symbol,
                "numbers": nums[:count],
                "jackpot": None,
            }

        if validate_record(rec, game_type, count):
            found.append(rec)
            existing_keys.add((game_id, normalize_draw_no(draw_no)))

    # Fallback: determine latest draw from already saved draws if index didn't match
    if max_draw == 0:
        saved_nums = [int(d) for (g, d) in existing_keys if g == game_id and d.isdigit()]
        if saved_nums:
            max_draw = max(saved_nums)

    # Backfill missing draws going back BACKFILL_DAYS (approx 1 draw per day)
    if max_draw > 0 and BACKFILL_DAYS > 0:
        for dnum in range(max_draw, max(0, max_draw - BACKFILL_DAYS), -1):
            norm = str(dnum)
            if (game_id, norm) in existing_keys:
                continue
            detail_url = f"{url}/{dnum}"
            d_html = fetch_html(detail_url)
            if d_html:
                rec = parse_nlb_single_draw(game_id, d_html, norm, game_type, count)
                if rec:
                    found.append(rec)
                    existing_keys.add((game_id, norm))
            time.sleep(REQUEST_DELAY_SEC)

    print(f"[NLB] {game_id}: {len(found)} new valid draw(s) parsed")
    return found


def parse_dlb_fallback_single(game_id: str, slug: str, draw_no: int, game_type: str, count: int) -> dict[str, Any] | None:
    """Fetch a historical DLB draw from lotteryresults.lk when missing on dlb.lk."""
    url = f"https://lotteryresults.lk/results/{slug}/draw-{draw_no}/"
    html = fetch_html(url)
    if not html:
        return None

    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())
    date_str = parse_english_date(text)
    if not date_str:
        return None

    # Look for compact pattern like: "Wed 16 Dec 2026 32 40 52 62 Libra" or "Wed 16 Dec 2026 C 06 49 50 73"
    m = re.search(
        rf"draw\s+{draw_no}\s*[·•-]\s*[A-Za-z]{{3}}\s+\d{{1,2}}\s+[A-Za-z]{{3}}\s+\d{{4}}\s+([A-Za-z0-9\s]{{6,45}}?)(?:Full result|Saved|DLB|$)",
        text,
        re.I,
    )
    if not m:
        return None

    tokens = [t.strip(".,;:") for t in m.group(1).split() if t.strip(".,;:")]
    symbol = ""
    nums: list[int] = []

    for tok in tokens:
        low = tok.lower()
        if game_type == "zodiac_pool" and not symbol and low in VALID_ZODIACS:
            symbol = low
        elif game_type == "letter_pool" and not symbol and re.fullmatch(r"[A-Za-z]", tok):
            symbol = tok.upper()
        elif re.fullmatch(r"\d{1,2}", tok):
            nums.append(int(tok))

    rec = {
        "gameId": game_id,
        "drawNo": str(draw_no),
        "date": date_str,
        "symbol": symbol,
        "numbers": nums[:count],
        "jackpot": None,
    }
    return rec if validate_record(rec, game_type, count) else None


def parse_dlb_and_backfill(
    game_id: str, url: str, slug: str, game_type: str, count: int, existing_keys: set[tuple[str, str]]
) -> list[dict[str, Any]]:
    html = fetch_html(url)
    found: list[dict[str, Any]] = []
    max_draw = 0

    if html:
        soup = BeautifulSoup(html, "html.parser")
        for row in soup.select("table tr, .result_box, .lottery_n_box"):
            text = " ".join(row.get_text(" ", strip=True).split())
            date_str = parse_english_date(text)
            if not date_str:
                continue

            draw_match = re.search(r"\b(\d{2,6})\s*\|", text) or re.search(
                r"Draw\s*(?:Number|No\.?)?\s*[-:]?\s*(\d{2,6})", text, re.I
            )
            if not draw_match:
                continue
            draw_no = draw_match.group(1)
            max_draw = max(max_draw, int(normalize_draw_no(draw_no)))

            after_date = re.sub(r"^.*?\b20\d{2}\b", "", text, count=1)
            tokens = [t.strip(".,;:") for t in after_date.split() if t.strip(".,;:")]

            symbol = ""
            nums: list[int] = []

            if game_type == "zodiac_pool":
                for img in row.select("img"):
                    alt = (img.get("alt") or img.get("title") or img.get("src") or "").lower()
                    for z in VALID_ZODIACS:
                        if z in alt:
                            symbol = z
                            break
                    if symbol:
                        break

            for tok in tokens:
                low = tok.lower()
                if game_type == "zodiac_pool" and not symbol and low in VALID_ZODIACS:
                    symbol = low
                elif game_type == "letter_pool" and not symbol and re.fullmatch(r"[A-Za-z]", tok):
                    symbol = tok.upper()
                elif re.fullmatch(r"\d{1,2}", tok):
                    nums.append(int(tok))

            rec = {
                "gameId": game_id,
                "drawNo": draw_no,
                "date": date_str,
                "symbol": symbol,
                "numbers": nums[:count],
                "jackpot": None,
            }

            if validate_record(rec, game_type, count):
                found.append(rec)
                existing_keys.add((game_id, normalize_draw_no(draw_no)))

    if max_draw == 0:
        saved_nums = [int(d) for (g, d) in existing_keys if g == game_id and d.isdigit()]
        if saved_nums:
            max_draw = max(saved_nums)

    # Backfill missing draws for the last BACKFILL_DAYS (2+ months)
    if max_draw > 0 and BACKFILL_DAYS > 0:
        for dnum in range(max_draw, max(0, max_draw - BACKFILL_DAYS), -1):
            norm = str(dnum)
            if (game_id, norm) in existing_keys:
                continue
            rec = parse_dlb_fallback_single(game_id, slug, dnum, game_type, count)
            if rec:
                found.append(rec)
                existing_keys.add((game_id, norm))
            time.sleep(REQUEST_DELAY_SEC)

    print(f"[DLB] {game_id}: {len(found)} new valid draw(s) parsed")
    return found


def load_existing() -> list[dict[str, Any]]:
    if not RESULTS_FILE.exists():
        return []
    try:
        data = json.loads(RESULTS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError as exc:
        print(f"[ERROR] Existing results.json is invalid JSON: {exc}", file=sys.stderr)
        sys.exit(1)


def main() -> int:
    existing = load_existing()
    merged: dict[tuple[str, str], dict[str, Any]] = {}

    for rec in existing:
        if rec.get("gameId") and rec.get("drawNo"):
            key = (rec["gameId"], normalize_draw_no(rec["drawNo"]))
            merged[key] = rec

    existing_keys = set(merged.keys())
    new_count = 0
    incoming: list[dict[str, Any]] = []

    print(f"[START] Existing records: {len(merged)} | Backfill window: {BACKFILL_DAYS} draws (~2 months)")

    for game_id, (url, gtype, count) in NLB_PAGES.items():
        incoming.extend(parse_nlb_index_and_backfill(game_id, url, gtype, count, existing_keys))

    for game_id, (url, slug, gtype, count) in DLB_GAMES.items():
        incoming.extend(parse_dlb_and_backfill(game_id, url, slug, gtype, count, existing_keys))

    for rec in incoming:
        key = (rec["gameId"], normalize_draw_no(rec["drawNo"]))
        if key not in merged:
            merged[key] = rec
            new_count += 1

    output = sorted(
        merged.values(),
        key=lambda d: (d.get("date", ""), int(normalize_draw_no(d.get("drawNo", "0")))),
        reverse=True,
    )

    if new_count > 0:
        RESULTS_FILE.write_text(
            json.dumps(output, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"[DONE] Added {new_count} new draw(s). Total records: {len(output)}")
    else:
        print(f"[DONE] No new draws added. Total records: {len(output)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
