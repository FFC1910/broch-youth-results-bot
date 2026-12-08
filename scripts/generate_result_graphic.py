import json
import os
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from bs4 import BeautifulSoup
from curl_cffi import requests

RESULTS_URL = "https://www.thebroch.online/results/1011#pg=results&pd=1011&sort=sdate&order=desc"
BASE_RESULTS_URL = "https://www.thebroch.online/results/1011"
POSTED_FILE = "data/posted_results.json"


def normalize_match_url(href: str | None) -> str:
    if not href:
        return RESULTS_URL
    cleaned = href.strip()
    if not cleaned:
        return RESULTS_URL
    if cleaned.startswith("#"):
        return f"{BASE_RESULTS_URL}{cleaned}"
    joined = urljoin(BASE_RESULTS_URL + "/", cleaned)
    parts = urlsplit(joined)
    clean_path = parts.path.replace("/results/results/", "/results/")
    return urlunsplit((parts.scheme, parts.netloc, clean_path, parts.query, parts.fragment))


def is_youth_team(text: str) -> str | None:
    t = (text or "").lower()
    if any(k in t for k in ("under 18", "under 18's", "under 18s", "u18", "18s")):
        return "Under 18's"
    if any(k in t for k in ("under 21", "under 21's", "under 21s", "u21", "21s")):
        return "Under 21's"
    return None


def parse_score_text(score_str: str) -> tuple[int, int] | None:
    m = re.search(r"\b(\d+)\s*[-–—]\s*(\d+)\b", score_str or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def build_match_key(match: dict) -> str:
    return f"{match.get('date', '')}|{match.get('team', '')}|{match.get('opponent', '')}|{match.get('broch_goals', '')}-{match.get('opp_goals', '')}"


def load_posted_results(path: str = POSTED_FILE) -> set[str]:
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return {str(item) for item in data}
    return set()


def fetch_html(url: str = RESULTS_URL) -> str:
    resp = requests.get(
        url,
        impersonate="chrome120",
        timeout=30,
        headers={"Accept-Language": "en-GB,en;q=0.9"},
    )
    resp.raise_for_status()
    return resp.text


def parse_matches(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    matches: list[dict] = []

    for row in soup.select("table tr, .fixture-row, .match-row, .result-row, article, li"):
        row_text = " ".join(row.get_text(" ", strip=True).split())
        if not row_text:
            continue

        team = is_youth_team(row_text)
        if not team:
            continue

        score = parse_score_text(row_text)
        if not score:
            continue

        cells = [ " ".join(c.get_text(" ", strip=True).split()) for c in row.find_all(["td", "th"]) ]
        link_el = row.find("a", href=True)
        match_url = normalize_match_url(link_el["href"] if link_el else None)

        date_match = re.search(r"\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\b", row_text)
        match_date = date_match.group(0) if date_match else (cells[0] if cells else "")

        venue_code = "A" if re.search(r"\b(away|\(a\)|@)\b", row_text, re.I) else "H"
        venue_name = "Bellslea Park" if venue_code == "H" else ""

        # Extract opponent name if present alongside Fraserburgh / Broch
        opponent = "Opponent"
        opp_match = re.search(
            r"(?:Fraserburgh|The Broch|FFC)\s*(?:\(\s*[HA]\s*\))?\s*(?:\d+\s*[-–—]\s*\d+\s*)?(?:vs\.?|v|-)?\s*([A-Za-z0-9'&.\- ]+?)(?=\s+(?:Highland|North|Youth|League|Cup|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|$))",
            row_text,
            re.I,
        )
        if opp_match:
            cand = opp_match.group(1).strip(" -–—")
            if cand and "fraserburgh" not in cand.lower():
                opponent = cand

        left_goals, right_goals = score
        if venue_code == "A":
            opp_goals, broch_goals = left_goals, right_goals
        else:
            broch_goals, opp_goals = left_goals, right_goals

        entry = {
            "team": team,
            "date": match_date,
            "opponent": opponent,
            "venue_code": venue_code,
            "venue_name": venue_name,
            "broch_goals": broch_goals,
            "opp_goals": opp_goals,
            "competition": "Highland Youth League",
            "url": match_url,
        }
        entry["key"] = build_match_key(entry)
        matches.append(entry)

    return matches


def main() -> None:
    html = fetch_html(RESULTS_URL)
    matches = parse_matches(html)
    posted = load_posted_results()
    unposted = [m for m in matches if m["key"] not in posted]

    output = {
        "source_url": RESULTS_URL,
        "total_found": len(matches),
        "unposted_count": len(unposted),
        "matches": unposted,
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
