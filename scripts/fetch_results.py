import re
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

RESULTS_URL = "https://www.thebroch.online/results/1011?sort=sdate&order=desc"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FFC1910-YouthResultsBot/1.0)"}
TARGET_TEAMS = {"under 18's", "under 21's"}
COMPLETED_CODES = {"W", "D", "L"}


def clean(text):
    return " ".join((text or "").split())


def fetch_completed_youth_results():
    resp = requests.get(RESULTS_URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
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

        view_link = cells[8].find("a", href=True) if len(cells) > 8 else cells[2].find("a", href=True)
        match_href = view_link["href"].strip() if view_link else ""
        match_url = urljoin(RESULTS_URL, match_href) if match_href else RESULTS_URL
        id_match = re.search(r"/match/(\d+)", match_href)
        match_id = id_match.group(1) if id_match else f"{match_date}_{team}_{opponent}"

        results.append(
            {
                "match_id": match_id,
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
