import io
import os
import re
from PIL import Image, ImageDraw, ImageFont

FONT_PATH = "assets/Montserrat-ExtraBold.ttf"
BADGES_DIR = "assets/badges"
MAPPING_PATH = "assets/club_mapping.txt"


def load_font(size):
    if os.path.exists(FONT_PATH):
        return ImageFont.truetype(FONT_PATH, size)
    return ImageFont.load_default()


def get_template_path(team):
    team_lower = (team or "").lower()
    candidate = "assets/U18 Result.png" if "18" in team_lower else "assets/U21 Result.png"
    if os.path.exists(candidate):
        return candidate
    for fallback in ("assets/Result_blank.png", "assets/Matchday_blank.png", "assets/NextMatch_blank.png"):
        if os.path.exists(fallback):
            return fallback
    raise FileNotFoundError("No result template found in assets/")


def _normalize(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _load_club_ids(mapping_path=MAPPING_PATH):
    entries = []
    if not os.path.exists(mapping_path):
        return entries
    with open(mapping_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            m = re.match(r"^[A-Z]+\s+(\d+)\s+(.+)$", line)
            if m:
                club_id, club_name = m.group(1), m.group(2).strip()
                entries.append((_normalize(club_name), club_id, club_name))
    return entries


CLUB_ID_ENTRIES = _load_club_ids()


def _all_badge_files():
    matches = []
    if not os.path.isdir(BADGES_DIR):
        return matches
    for root, _, files in os.walk(BADGES_DIR):
        for fname in files:
            if os.path.splitext(fname)[1].lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                matches.append(os.path.join(root, fname))
    return matches


def find_badge(name):
    target = _normalize(name)
    if not target:
        return None
    all_files = _all_badge_files()

    matched_ids = []
    for norm_club, club_id, _ in CLUB_ID_ENTRIES:
        if norm_club == target:
            matched_ids.append(club_id)
    if not matched_ids:
        for norm_club, club_id, _ in CLUB_ID_ENTRIES:
            if target in norm_club or norm_club in target:
                matched_ids.append(club_id)

    for club_id in matched_ids:
        id_tag = _normalize(f"tcm1{club_id}")
        for path in all_files:
            base = _normalize(os.path.splitext(os.path.basename(path))[0])
            if base == id_tag or id_tag in base:
                return path

    for path in all_files:
        base = _normalize(os.path.splitext(os.path.basename(path))[0])
        if base == target:
            return path

    for path in all_files:
        base = _normalize(os.path.splitext(os.path.basename(path))[0])
        if target in base or base in target:
            return path

    return None


def draw_centered(draw, text, y, max_w, start_size, fill=(255, 255, 255), stroke_w=0):
    size = start_size
    font = load_font(size)
    while size > 20:
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            break
        size -= 2
        font = load_font(size)
    bbox = draw.textbbox((0, 0), text, font=font)
    x = (1080 - (bbox[2] - bbox[0])) // 2 - bbox[0]
    draw.text(
        (x, y),
        text,
        font=font,
        fill=fill,
        stroke_width=stroke_w,
        stroke_fill=(20, 22, 26) if stroke_w else None,
    )


def draw_scoreline_centered_on_dash(
    draw,
    left_team,
    broch_goals,
    opp_goals,
    right_team,
    y,
    max_total_w=980,
    start_size=50,
    fill=(255, 255, 255),
    center_x=540,
):
    size = start_size

    def parts_for_font(f):
        prefix = f"{left_team.upper()} {broch_goals} "
        dash = "-"
        suffix = f" {opp_goals} {right_team.upper()}"

        p_bbox = draw.textbbox((0, 0), prefix, font=f)
        d_bbox = draw.textbbox((0, 0), dash, font=f)
        s_bbox = draw.textbbox((0, 0), suffix, font=f)

        prefix_w = p_bbox[2] - p_bbox[0]
        dash_w = d_bbox[2] - d_bbox[0]
        suffix_w = s_bbox[2] - s_bbox[0]

        dash_left = center_x - (dash_w / 2.0)
        prefix_left = dash_left - prefix_w
        suffix_left = dash_left + dash_w
        total_w = prefix_w + dash_w + suffix_w
        return total_w, prefix, prefix_left, p_bbox, dash, dash_left, d_bbox, suffix, suffix_left, s_bbox

    while size > 20:
        font = load_font(size)
        total_w, *_ = parts_for_font(font)
        if total_w <= max_total_w:
            break
        size -= 2

    font = load_font(size)
    _, prefix, prefix_left, p_bbox, dash, dash_left, d_bbox, suffix, suffix_left, s_bbox = parts_for_font(font)

    y_offset = max(10, int(size * 0.28))
    dash_y = y + y_offset

    draw.text((prefix_left - p_bbox[0], y - p_bbox[1]), prefix, font=font, fill=fill)
    draw.text((dash_left - d_bbox[0], dash_y - d_bbox[1]), dash, font=font, fill=fill)
    draw.text((suffix_left - s_bbox[0], y - s_bbox[1]), suffix, font=font, fill=fill)


def _prep_badge(path, target_max_dim):
    img = Image.open(path).convert("RGBA")
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    w, h = img.size
    if w > 0 and h > 0:
        scale = target_max_dim / max(w, h)
        new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        img = img.resize(new_size, Image.Resampling.LANCZOS)
    return img


def build_result_graphic(match):
    template_path = get_template_path(match.get("team"))
    card = Image.open(template_path).convert("RGBA").resize((1080, 1350), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(card)

    is_away = match["venue_code"] == "A"
    if is_away:
        left_team = match["opponent"]
        left_goals = match["opp_goals"]
        right_team = "FRASERBURGH"
        right_goals = match["broch_goals"]
        left_badge_path = find_badge(match["opponent"])
        right_badge_path = find_badge("Fraserburgh")
    else:
        left_team = "FRASERBURGH"
        left_goals = match["broch_goals"]
        right_team = match["opponent"]
        right_goals = match["opp_goals"]
        left_badge_path = find_badge("Fraserburgh")
        right_badge_path = find_badge(match["opponent"])

    if not left_badge_path:
        print(f"Warning: no badge found for '{left_team}'")
    if not right_badge_path:
        print(f"Warning: no badge found for '{right_team}'")

    target_badge_dim = 280
    badge_center_y = 595
    if left_badge_path and os.path.exists(left_badge_path):
        left_badge = _prep_badge(left_badge_path, target_badge_dim)
        card.paste(
            left_badge,
            (350 - left_badge.width // 2, badge_center_y - left_badge.height // 2),
            left_badge,
        )

    if right_badge_path and os.path.exists(right_badge_path):
        right_badge = _prep_badge(right_badge_path, target_badge_dim)
        card.paste(
            right_badge,
            (745 - right_badge.width // 2, badge_center_y - right_badge.height // 2),
            right_badge,
        )

    draw_scoreline_centered_on_dash(
        draw,
        left_team=left_team,
        broch_goals=left_goals,
        opp_goals=right_goals,
        right_team=right_team,
        y=805,
        max_total_w=980,
        start_size=50,
        fill=(255, 255, 255),
        center_x=540,
    )

    venue_upper = match["venue_name"].upper()
    if match["venue_code"] == "H" and venue_upper and "FRASERBURGH" not in venue_upper:
        venue_full = f"{venue_upper}, FRASERBURGH"
    else:
        venue_full = venue_upper

    draw_centered(draw, match["competition"].upper(), y=905, max_w=920, start_size=36, fill=(255, 255, 255))
    draw_centered(draw, match["date"].upper(), y=958, max_w=920, start_size=36, fill=(255, 255, 255))
    if venue_full:
        draw_centered(draw, venue_full, y=1011, max_w=920, start_size=36, fill=(255, 255, 255))

    out = io.BytesIO()
    card.convert("RGB").save(out, format="JPEG", quality=92)
    return out.getvalue()
