# broch-youth-results-bot

Automated full-time results bot for Fraserburgh FC (`FFC1910`) **Under 18's** and **Under 21's** teams. It polls `https://www.thebroch.online/results/1011?sort=sdate&order=desc` as soon as completed results are posted, builds a `FULL TIME` graphic in Home - Away order, publishes to Facebook and Instagram, and adds a first comment linking to the match page.

## What It Does

* **Immediate Result Detection (`scripts/fetch_results.py`)**: Checks `/results/1011` for completed **Under 18's** and **Under 21's** results (`W`, `D`, `L`) without waiting on goalscorers or next-day updates.
* **Home - Away Graphic (`scripts/generate_result_graphic.py`)**: Renders a `1080×1350` `FULL TIME` graphic over `assets/Result_blank.png` using `assets/Montserrat-ExtraBold.ttf` and club badges from `assets/badges/`, ordering teams and scores Home - Away with the `-` centred on the card.
* **Facebook & Instagram Publishing (`scripts/publish_posts.py`)**:
  * Posts a clean caption in Home - Away order without `(H)`/`(A)` tags (e.g., `Fraserburgh 3-0 Banks O' Dee` or `Buckie Thistle 0-6 Fraserburgh`).
  * Posts a first comment on Facebook reading `More details available here: <match_url>`.
  * Uploads the image temporarily to Cloudflare R2 (`boto3`) for Instagram publishing and deletes the temporary object afterward.
* **Duplicate Prevention (`data/posted_results.json`)**: Tracks already-posted match IDs and commits updates back to the repository via GitHub Actions.

## Repository Structure

* **`.github/workflows/post_youth_results.yml`**: Scheduled and manual (`workflow_dispatch`) GitHub Actions workflow checking for new results and committing updates to `data/posted_results.json`.
* **`scripts/fetch_results.py`**: Scrapes completed Under 18 and Under 21 results from `thebroch.online`.
* **`scripts/generate_result_graphic.py`**: Generates the `FULL TIME` result graphic centred on `-`.
* **`scripts/publish_posts.py`**: Handles `DRY_RUN`, Facebook photo upload + first comment, temporary R2 hosting, Instagram publishing, and `data/posted_results.json` persistence.
* **`assets/`**: Contains `Result_blank.png`, `Montserrat-ExtraBold.ttf`, and `badges/`.
* **`data/posted_results.json`**: JSON list of published match IDs.
* **`requirements.txt`**: Python dependencies (`requests`, `beautifulsoup4`, `Pillow`, `boto3`, `curl_cffi`).

## Setup & Usage

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
