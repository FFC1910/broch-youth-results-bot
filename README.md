# broch-youth-results-bot

Automated full-time results bot for Fraserburgh FC (`FFC1910`) **Under 18's** and **Under 21's** teams. It polls `https://www.thebroch.online/results/1011?sort=sdate&order=desc` as soon as completed results are posted, builds a `FULL TIME` graphic in Home - Away order (with Fraserburgh's goalscorers if the match page has them), publishes to Facebook and Instagram, and adds a first comment linking to the match page.

## What It Does

* **Immediate Result Detection (`scripts/fetch_results.py`)**: Checks `/results/1011` for completed **Under 18's** and **Under 21's** results (`W`, `D`, `L`) without waiting on goalscorers or next-day updates. For each new result it also reads the match page for Fraserburgh's scorers. If Fraserburgh scored but not all their goals have scorers yet, the post is held and checked again each run, for up to 2 hours (`SCORERS_WAIT_HOURS`) after the result was first seen; after that it posts with whatever is there. Held results are tracked in `data/waiting_for_scorers.json`.
* **Home - Away Graphic (`scripts/generate_result_graphic.py`)**: Renders a `1080×1350` `FULL TIME` graphic over `assets/Youth_Results.png` (shared by U18 and U21; the bot draws the "FULL TIME" title and team tag) using `assets/Montserrat-ExtraBold.ttf` and club badges from `assets/badges/`, ordering teams and scores Home - Away with the scoreline centred on the card. Scorers go on a line under the score. If a team gets the wrong badge or none, add a line to `assets/badge_aliases.txt`.
* **Facebook & Instagram Publishing (`scripts/publish_posts.py`)**:
  * Posts a clean caption in Home - Away order without `(H)`/`(A)` tags (e.g., `Fraserburgh 3-0 Banks O' Dee` or `Buckie Thistle 0-6 Fraserburgh`), plus a `⚽` scorers line when available.
  * Posts a first comment on Facebook reading `More details available here: <match_url>`.
  * Uploads the image temporarily to Cloudflare R2 (`boto3`) for Instagram publishing and deletes the temporary object afterward.
* **Duplicate Prevention (`data/posted_results.json`)**: Tracks already-posted match IDs (the match page slug, e.g. `20261207-banks-o-dee`; older `date_team_opponent` entries are still recognised). A result is recorded as soon as Facebook succeeds, so an Instagram failure never causes a repost, and only one run can post at a time.

## Repository Structure

* **`.github/workflows/post_youth_results.yml`**: Scheduled and manual (`workflow_dispatch`) GitHub Actions workflow checking for new results and committing updates to `data/posted_results.json`.
* **`scripts/fetch_results.py`**: Scrapes completed Under 18 and Under 21 results from `thebroch.online`.
* **`scripts/generate_result_graphic.py`**: Generates the `FULL TIME` result graphic centred on `-`.
* **`scripts/publish_posts.py`**: Handles `DRY_RUN`, Facebook photo upload + first comment, temporary R2 hosting, Instagram publishing, and `data/posted_results.json` persistence.
* **`assets/`**: Contains the U18/U21 result templates, `Montserrat-ExtraBold.ttf`, `badges/`, `club_mapping.txt` and `badge_aliases.txt`.
* **`data/posted_results.json`**: JSON list of published match IDs.
* **`requirements.txt`**: Python dependencies (`requests`, `beautifulsoup4`, `Pillow`, `boto3`, `curl_cffi`).

## Setup & Usage

1. Install dependencies:
   ```bash
   pip install -r requirements.txt

## Test run

Actions → Post Youth Results → Run workflow → tick **Dry run**. It builds the graphics for any unposted results and attaches them to the run as `youth-result-previews`, without posting anything.

To check a past result, fill in **Preview match** instead (e.g. `20261207-banks-o-dee`, or just `banks`). It builds that result's graphic and caption from the live site, scorers included, and attaches the graphic to the run. Nothing is posted and nothing is recorded. If nothing matches, the log lists the IDs of the results on the page.
