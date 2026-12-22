import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from contextlib import contextmanager
import boto3
from curl_cffi import CurlMime, requests as cffi_requests

from fetch_results import fetch_completed_youth_results, fetch_scorers
from generate_result_graphic import build_result_graphic, display_name

GRAPH_API_VERSION = "v21.0"
POSTED_FILE = "data/posted_results.json"
WAITING_FILE = "data/waiting_for_scorers.json"
# How long to hold a result while waiting for Fraserburgh's scorers to be entered on the site.
SCORERS_WAIT_HOURS = float(os.environ.get("SCORERS_WAIT_HOURS", "2"))
FULL_RESULTS_URL = "https://www.thebroch.online/results/1011#pg=results&pd=1011&sort=sdate&order=desc"


def load_posted_ids(path=POSTED_FILE):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return [str(x) for x in data]
    if isinstance(data, dict):
        return [str(k) for k in data.keys()]
    return []


def save_posted_ids(posted_ids, path=POSTED_FILE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(posted_ids, f, indent=2)
        f.write("\n")


def load_waiting(path=WAITING_FILE):
    """{match_id: ISO time the result was first seen without (all) its scorers}"""
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def save_waiting(waiting, path=WAITING_FILE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(waiting, f, indent=2, sort_keys=True)
        f.write("\n")


def goals_listed(scorers):
    """Number of goals the scorers list accounts for: each minute counts as one goal."""
    total = 0
    for _, detail in scorers or []:
        total += len(re.findall(r"\d+\s*'", detail or "")) or 1
    return total


def should_wait_for_scorers(match, waiting, now):
    """True to hold this post for now. Waits while Fraserburgh scored but the site doesn't
    list all their goals yet, up to SCORERS_WAIT_HOURS after the result was first seen."""
    mid = str(match["match_id"])
    if match["broch_goals"] == 0 or goals_listed(match.get("scorers")) >= match["broch_goals"]:
        return False
    first_seen = waiting.get(mid)
    if not first_seen:
        waiting[mid] = now.isoformat(timespec="minutes")
        print(f"Waiting for scorers: {mid} (first seen {waiting[mid]})")
        return True
    waited_h = (now - datetime.fromisoformat(first_seen)).total_seconds() / 3600
    if waited_h < SCORERS_WAIT_HOURS:
        print(f"Still waiting for scorers: {mid} ({waited_h:.1f}h of {SCORERS_WAIT_HOURS:g}h)")
        return True
    print(f"Scorers not complete after {waited_h:.1f}h - posting {mid} with what's there")
    return False


def build_caption(match):
    broch_g = match["broch_goals"]
    opp_g = match["opp_goals"]
    opponent = display_name(match["opponent"])

    if match["venue_code"] == "A":
        score_line = f"{opponent} {opp_g}-{broch_g} Fraserburgh"
    else:
        score_line = f"Fraserburgh {broch_g}-{opp_g} {opponent}"

    lines = [
        f"FULL TIME • {match['team'].upper()}",
        score_line,
    ]
    scorers = match.get("scorers") or []
    if scorers:
        lines.append("⚽ " + " • ".join(f"{name} {mins}".strip() for name, mins in scorers))
    lines.append(f"{match['competition']} • {match['date']}")
    if match.get("venue_name"):
        lines.append(match["venue_name"])
    return "\n".join(lines)


def build_first_comment(details_url=FULL_RESULTS_URL):
    url = (details_url or "").strip() or FULL_RESULTS_URL
    return f"More details available here: {url}"


@contextmanager
def _temporary_r2_jpeg_url(image_bytes, object_key):
    account_id = os.environ.get("R2_ACCOUNT_ID", "").strip()
    access_key_id = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    secret_access_key = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    bucket_name = os.environ.get("R2_BUCKET_NAME", "").strip()
    public_base_url = os.environ.get("R2_PUBLIC_BASE_URL", "").strip().rstrip("/")

    if not all([account_id, access_key_id, secret_access_key, bucket_name, public_base_url]):
        raise RuntimeError("Missing R2 environment variables.")

    clean_key = object_key.lstrip("/")
    s3 = boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        region_name="auto",
    )
    s3.put_object(
        Bucket=bucket_name,
        Key=clean_key,
        Body=image_bytes,
        ContentType="image/jpeg",
    )
    try:
        yield f"{public_base_url}/{clean_key}"
    finally:
        try:
            s3.delete_object(Bucket=bucket_name, Key=clean_key)
        except Exception as err:
            print(f"Warning: failed to delete R2 object {clean_key}: {err}")


def _wait_for_ig_container(container_id, access_token, max_attempts=15, delay=2.0):
    ig_host = ".".join(["graph", "facebook", "com"])
    status_url = "/".join(["https:/", ig_host, GRAPH_API_VERSION, container_id])
    for _ in range(max_attempts):
        resp = cffi_requests.get(
            status_url,
            params={"fields": "status_code", "access_token": access_token},
            timeout=30,
        )
        data = resp.json()
        if resp.status_code != 200 or "error" in data:
            raise RuntimeError(f"Instagram container error ({resp.status_code}): {data}")
        if data.get("status_code") == "FINISHED":
            return
        if data.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram container failed: {data}")
        time.sleep(delay)
    raise TimeoutError("Timed out waiting for Instagram media container")


def _explain_facebook_token(fb_host, page_id, page_token):
    """After a failed post, log who the token belongs to and what FACEBOOK_PAGE_ID points at
    (names only - never the secrets), so a wrong token or page ID is easy to spot."""
    def lookup(node):
        url = "/".join(["https:/", fb_host, GRAPH_API_VERSION, node])
        try:
            r = cffi_requests.get(url, params={"fields": "id,name", "access_token": page_token}, timeout=30)
            return r.json()
        except Exception as err:
            return {"error": str(err)}

    me = lookup("me")
    target = lookup(page_id)
    print("--- Facebook token check ---")
    if "error" in me:
        print(f"Token lookup failed: {me['error']}")
    else:
        kind = "the page itself (good)" if me.get("id") == page_id else "a person or a different page (wrong token)"
        print(f"FACEBOOK_PAGE_TOKEN belongs to: {me.get('name')} -> {kind}")
    if "error" in target:
        print(f"FACEBOOK_PAGE_ID lookup failed: {target['error']}")
    else:
        print(f"FACEBOOK_PAGE_ID points to: {target.get('name')}")
    print("Expected both to be: Fraserburgh Football Club")


def publish_facebook_with_comment(caption, image_bytes, details_url):
    page_id = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
    page_token = os.environ.get("FACEBOOK_PAGE_TOKEN", "").strip()
    if not page_id or not page_token:
        raise RuntimeError("Missing FACEBOOK_PAGE_ID or FACEBOOK_PAGE_TOKEN.")

    fb_host = ".".join(["graph", "facebook", "com"])
    url = "/".join(["https:/", fb_host, GRAPH_API_VERSION, page_id, "photos"])

    mp = CurlMime()
    mp.addpart(
        name="source",
        content_type="image/jpeg",
        filename="result.jpg",
        data=image_bytes,
    )
    mp.addpart(name="caption", data=caption.encode("utf-8"))
    mp.addpart(name="access_token", data=page_token.encode("utf-8"))

    resp = cffi_requests.post(url, multipart=mp, timeout=30)
    mp.close()

    data = resp.json()
    if resp.status_code != 200 or "error" in data:
        _explain_facebook_token(fb_host, page_id, page_token)
        raise RuntimeError(f"Facebook photo post failed ({resp.status_code}): {data}")

    post_id = data.get("post_id") or data.get("id")
    print(f"Published to Facebook (post_id={post_id})")

    comment_text = build_first_comment(details_url)
    if post_id and comment_text:
        comment_url = "/".join(["https:/", fb_host, GRAPH_API_VERSION, post_id, "comments"])
        c_resp = cffi_requests.post(
            comment_url,
            data={
                "message": comment_text,
                "access_token": page_token,
            },
            timeout=30,
        )
        if c_resp.status_code == 200:
            print("Posted first comment with result link.")
        else:
            print(f"Warning: first comment failed ({c_resp.status_code}): {c_resp.text}")


def publish_instagram(caption, image_bytes, object_key):
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    page_token = (
        os.environ.get("META_ACCESS_TOKEN")
        or os.environ.get("FACEBOOK_PAGE_TOKEN")
        or ""
    ).strip()
    if not ig_user_id or not page_token:
        raise RuntimeError("Missing IG_USER_ID or META_ACCESS_TOKEN / FACEBOOK_PAGE_TOKEN.")

    ig_host = ".".join(["graph", "facebook", "com"])
    with _temporary_r2_jpeg_url(image_bytes, object_key) as public_url:
        create_url = "/".join(["https:/", ig_host, GRAPH_API_VERSION, ig_user_id, "media"])
        c_resp = cffi_requests.post(
            create_url,
            data={
                "image_url": public_url,
                "caption": caption[:2200],
                "access_token": page_token,
            },
            timeout=30,
        )
        c_data = c_resp.json()
        if c_resp.status_code != 200 or "error" in c_data:
            raise RuntimeError(f"Instagram container error ({c_resp.status_code}): {c_data}")

        creation_id = c_data["id"]
        _wait_for_ig_container(creation_id, page_token)

        pub_url = "/".join(["https:/", ig_host, GRAPH_API_VERSION, ig_user_id, "media_publish"])
        p_resp = cffi_requests.post(
            pub_url,
            data={"creation_id": creation_id, "access_token": page_token},
            timeout=30,
        )
        p_data = p_resp.json()
        if p_resp.status_code != 200 or "error" in p_data:
            raise RuntimeError(f"Instagram publish error ({p_resp.status_code}): {p_data}")

        print(f"Published to Instagram (media_id={p_data.get('id')})")


def main():
    dry_run = os.environ.get("DRY_RUN", "false").lower() == "true"
    enable_ig = os.environ.get("ENABLE_INSTAGRAM", "true").lower() in ("1", "true", "yes")

    posted_ids = load_posted_ids()
    posted_set = set(posted_ids)

    matches = fetch_completed_youth_results()

    # Preview a past result: always a dry run, ignores the posted list.
    preview = os.environ.get("PREVIEW_MATCH", "").strip().lower()
    if preview:
        found = [
            m for m in matches
            if preview in str(m["match_id"]).lower() or preview in str(m["legacy_id"]).lower()
        ]
        if not found:
            print(f"No completed U18/U21 result matching '{preview}'. Results on the page:")
            for m in matches:
                print(f"  {m['match_id']}  ({m['date']}, {m['team']} v {m['opponent']})")
            sys.exit(1)
        for match in found:
            match["scorers"] = fetch_scorers(match.get("match_url"))
            print(f"\n--- PREVIEW: {match['match_id']} (not posted) ---")
            print(build_caption(match))
            print(f"Comment: {build_first_comment(match.get('match_url') or FULL_RESULTS_URL)}")
            print(f"Scorers listed for {goals_listed(match['scorers'])} of {match['broch_goals']} Fraserburgh goals")
            name = f"preview_result_{match['match_id']}.jpg"
            with open(name, "wb") as f:
                f.write(build_result_graphic(match))
            print(f"Saved {name}")
        return
    # Match either the new page-based ID or the old date_team_opponent ID, so nothing is reposted.
    new_matches = [
        m for m in matches
        if str(m["match_id"]) not in posted_set and str(m["legacy_id"]) not in posted_set
    ]
    new_matches.reverse()

    if not new_matches:
        print("No new completed U18/U21 results to post.")
        return

    waiting = load_waiting()
    now = datetime.now(timezone.utc)

    failures = 0
    for match in new_matches:
        mid = str(match["match_id"])
        match["scorers"] = fetch_scorers(match.get("match_url"))
        if not dry_run and should_wait_for_scorers(match, waiting, now):
            save_waiting(waiting)
            continue
        caption = build_caption(match)
        img_bytes = build_result_graphic(match)
        details_url = match.get("match_url") or FULL_RESULTS_URL

        print("\n--- RESULT POST ---")
        print(caption)
        print(f"Comment: {build_first_comment(details_url)}")

        if dry_run:
            preview_name = f"preview_result_{mid}.jpg"
            with open(preview_name, "wb") as f:
                f.write(img_bytes)
            print(f"[DRY_RUN] Saved {preview_name}")
            continue

        try:
            publish_facebook_with_comment(caption, img_bytes, details_url)
        except Exception as err:
            # Nothing went out, so leave it unrecorded and try again next run.
            print(f"ERROR: Facebook post failed for {mid}: {err}")
            failures += 1
            continue

        # Facebook is live: record it now so a later failure can never cause a repost.
        posted_ids.append(mid)
        posted_set.add(mid)
        save_posted_ids(posted_ids)
        if waiting.pop(mid, None) is not None:
            save_waiting(waiting)

        if enable_ig:
            try:
                publish_instagram(caption, img_bytes, f"temp/youth_result_{mid}.jpg")
            except Exception as err:
                print(f"ERROR: Instagram post failed for {mid} (Facebook post is live): {err}")
                failures += 1

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
