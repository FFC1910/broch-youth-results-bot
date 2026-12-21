import re
import time
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

SITE_ROOT = "https://www.thebroch.online/"  # pages use <base href="https://www.thebroch.online/">
RESULTS_URL = "https://www.thebroch.online/results/1011?sort=sdate&order=desc"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FFC1910-YouthResultsBot/1.0)"}
TARGET_TEAMS = {"under 18's", "under 21's"}
COMPLETED_CODES = {"W", "D", "L"}


def clean(text):
    return " ".join((text or "").split())


def _get(url, attempts=2, delay=10):
    """GET with one retry, to ride out the site's occasional SSL/connection blips."""
    last_err = None
    for i in range(attempts):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            return resp
        except requests.RequestException as err:
            last_err = err
            if i < attempts - 1:
                print(f"Fetch failed ({err}); retrying in {delay}s")
                time.sleep(delay)
    raise last_err


def _absolute(href):
    href = (href or "").strip()
    if not href:
        return ""
    return urljoin(SITE_ROOT, href)


def match_slug(match_url):
    """Stable ID from the match page URL, e.g. results/1011/20261207-banks-o-dee -> 20261207-banks-o-dee."""
    m = re.search(r"/results/\d+/([^/?#]+)", match_url or "")
    if m:
        return m.group(1)
    m = re.search(r"/match/(\d+)", match_url or "")
    return m.group(1) if m else ""


def fetch_completed_youth_results():
    resp = _get(RESULTS_URL)
    soup = BeautifulSoup(resp.text, "html.parser")

    results = []
    for tr in soup.select("table tr"):
        cells = tr.find_all("td")
        if len(cells) < 8:
            continue

        date_lines = [clean(x) for x in cells[0].stripped_strings]
        match_date = date_lines[0] if date_lines else clean(cells[0].get_text())
        day_time = date_lines[1] if len(date_lines) > 1 else ""

        team = clean(cells[1].get_text())
        if team.lower() not in TARGET_TEAMS:
            continue

        score_text = clean(cells[2].get_text())
        rt_code = clean(cells[3].get_text()).upper()
        if rt_code not in COMPLETED_CODES or "-" not in score_text:
            continue

        parts = [p.strip() for p in score_text.split("-", 1)]
        if len(parts) != 2 or not (parts[0].isdigit() and parts[1].isdigit()):
            continue

        broch_goals, opp_goals = int(parts[0]), int(parts[1])
        opponent = clean(cells[4].get_text())
        venue_code = clean(cells[5].get_text()).upper()
        venue_name = clean(cells[6].get_text())
        competition = clean(cells[7].get_text())

        view_link = None
        for cell in ([cells[8]] if len(cells) > 8 else []) + [cells[2]] + list(cells):
            view_link = cell.find("a", href=re.compile(r"(results/\d+/|/match/)"))
            if view_link:
                break
        # Drop the list's ?sort=...&order=... so the link people see is just the match page
        match_url = _absolute(view_link["href"]).split("?", 1)[0].split("#", 1)[0] if view_link else ""

        # The ID format used before Dec 2026 - kept so already-posted matches are still recognised.
        legacy_id = f"{match_date}_{team}_{opponent}"
        match_id = match_slug(match_url) or legacy_id

        results.append(
            {
                "match_id": match_id,
                "legacy_id": legacy_id,
                "date": match_date,
                "day_time": day_time,
                "team": "Under 18" if "18" in team else "Under 21",
                "broch_goals": broch_goals,
                "opp_goals": opp_goals,
                "score": f"{broch_goals} - {opp_goals}",
                "result": rt_code,
                "opponent": opponent,
                "venue_code": venue_code,
                "venue_name": venue_name,
                "competition": competition,
                "match_url": match_url,
            }
        )

    return results


def _parse_scorer_div(div):
    """One scorer entry, e.g. 'Matthew Mahoney 32'' -> ('Matthew Mahoney', "32'")."""
    full = div.find(class_="ItemFullName1")
    name = clean(full.get_text()) if full else ""
    rest = []
    for node in div.children:
        if getattr(node, "name", None) == "a":
            if not name:
                name = clean(node.get_text())
            continue
        rest.append(node.get_text() if hasattr(node, "get_text") else str(node))
    detail = clean(" ".join(rest))
    if not name:
        name = detail
        detail = ""
    return name, detail


def parse_scorers(html):
    """Return Fraserburgh's scorers from a match page as a list of (name, detail) tuples.

    The site lists each side's scorers under .matchhomeclub / .matchawayclub, so we use
    whichever side is headed 'Fraserburgh'. Returns [] if none are recorded yet.
    """
    soup = BeautifulSoup(html, "html.parser")
    for side in soup.select(".matchhomeclub, .matchawayclub"):
        heading = side.find("h2")
        if not heading or "fraserburgh" not in heading.get_text().lower():
            continue
        box = side.find(class_="scorerstext")
        if not box:
            return []
        scorers = []
        for div in box.find_all("div", recursive=False):
            name, detail = _parse_scorer_div(div)
            if name:
                scorers.append((name, detail))
        return scorers
    return []


def group_scorers(scorers):
    """[('A Gibb', "10'"), ('A Gibb', "55'")] -> [('A Gibb', "10', 55'")], keeping first-goal order."""
    order, minutes = [], {}
    for name, detail in scorers:
        if name not in minutes:
            order.append(name)
            minutes[name] = []
        if detail:
            minutes[name].append(detail)
    return [(n, ", ".join(minutes[n])) for n in order]


def fetch_scorers(match_url):
    """Fraserburgh scorers for a match, or [] if none recorded or the page can't be read."""
    if not match_url or not match_slug(match_url):
        return []
    try:
        return group_scorers(parse_scorers(_get(match_url).text))
    except Exception as err:
        print(f"Warning: could not read scorers from {match_url}: {err}")
        return []
