import io
import os
import re
from datetime import datetime
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_PATH = "assets/Montserrat-ExtraBold.ttf"
BADGES_DIR = "assets/badges"
MAPPING_PATH = "assets/club_mapping.txt"

# Design settings - kept in step with broch-matches-bot's fixture graphics
TEXT_WHITE = (255, 255, 255)
TEXT_GREY = (255, 255, 255)    # secondary lines: competition, scorers (white for readability)
TEXT_OUTLINE = 2               # subtle dark outline (px) on text over the background
TEXT_OUTLINE_GREY = 2          # outline on the smaller lines (scorers, competition)
OUTLINE_COLOUR = (17, 17, 17)
PILL_FILL = (255, 255, 255)
PILL_TEXT = (11, 11, 11)
BADGE_Y = 595
BADGE_X_LEFT, BADGE_X_RIGHT = 360, 720
BADGE_WEIGHT = 232             # badges are scaled to the same visual weight (by opaque area)
BADGE_MAX = 290                # ...but never larger than this in either direction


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


ALIASES_PATH = "assets/badge_aliases.txt"


def _words(text):
    """Lower-case words, ignoring apostrophes and treating United/Utd alike."""
    text = re.sub(r"['\u2019`]", "", (text or "").lower())
    words = re.findall(r"[a-z0-9]+", text)
    return ["utd" if w == "united" else w for w in words]


def _normalize(text):
    return "".join(_words(text))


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


def _load_aliases(path=ALIASES_PATH):
    """'Site name = badge file' lines, for names the automatic matching gets wrong."""
    aliases = {}
    if not os.path.exists(path):
        return aliases
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                name, fname = (x.strip() for x in line.split("=", 1))
                if name and fname:
                    aliases[_normalize(name)] = fname
    return aliases


CLUB_ID_ENTRIES = _load_club_ids()
BADGE_ALIASES = _load_aliases()


def _all_badge_files():
    matches = []
    if not os.path.isdir(BADGES_DIR):
        return matches
    for root, _, files in os.walk(BADGES_DIR):
        for fname in files:
            if os.path.splitext(fname)[1].lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                matches.append(os.path.join(root, fname))
    return sorted(matches)


def _badge_for_id(club_id, all_files):
    tag = f"tcm1{club_id}"
    for path in all_files:
        if _normalize(os.path.splitext(os.path.basename(path))[0]) == tag:
            return path
    return None


def find_badge(name):
    target = _normalize(name)
    if not target:
        return None
    all_files = _all_badge_files()

    # 1. Manual alias
    alias = BADGE_ALIASES.get(target)
    if alias:
        path = os.path.join(BADGES_DIR, alias)
        if os.path.exists(path):
            return path
        print(f"Warning: alias for '{name}' points to missing file {alias}")

    # 2. Exact club name in club_mapping.txt
    for norm_club, club_id, _ in CLUB_ID_ENTRIES:
        if norm_club == target:
            path = _badge_for_id(club_id, all_files)
            if path:
                return path

    # 3. Badge file named after the club (e.g. HallRussellUtd.png)
    for path in all_files:
        if _normalize(os.path.splitext(os.path.basename(path))[0]) == target:
            return path

    # 4. Every word of a mapped name appears as a whole word in the site name
    #    ("Buckie" -> "Buckie Thistle"), but never part of a word ("Inver" must not match "Inverurie").
    target_words = set(_words(name))
    candidates = []
    for _, club_id, club_name in CLUB_ID_ENTRIES:
        words = _words(club_name)
        if words and set(words) <= target_words:
            candidates.append((len(words), club_id))
    for _, club_id in sorted(candidates, key=lambda c: -c[0]):
        path = _badge_for_id(club_id, all_files)
        if path:
            return path

    return None


def draw_centered(draw, text, y, max_w, start_size, fill=TEXT_WHITE, stroke_w=TEXT_OUTLINE):
    """Draw text centred across the card with its top at y, shrinking it to fit max_w."""
    size = start_size
    font = load_font(size)
    while size > 20:
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
        if (bbox[2] - bbox[0]) <= max_w:
            break
        size -= 2
        font = load_font(size)
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    x = (1080 - (bbox[2] - bbox[0])) // 2 - bbox[0]
    draw.text(
        (x, y),
        text,
        font=font,
        fill=fill,
        stroke_width=stroke_w,
        stroke_fill=OUTLINE_COLOUR if stroke_w else None,
    )


def draw_pill(card, text, y, max_w=860, start_size=40):
    """White rounded box with dark text (same as the fixture graphics), top at y.
    Returns the box height."""
    draw = ImageDraw.Draw(card)
    size = start_size
    font = load_font(size)
    while size > 24:
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            break
        size -= 2
        font = load_font(size)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 34, 18
    x0 = (1080 - tw) // 2 - pad_x
    x1, y1 = x0 + tw + 2 * pad_x, y + th + 2 * pad_y
    draw.rounded_rectangle((x0, y, x1, y1), radius=(y1 - y) // 2, fill=PILL_FILL)
    draw.text((x0 + pad_x - bbox[0], y + pad_y - bbox[1]), text, font=font, fill=PILL_TEXT)
    return y1 - y


def _ordinal(n):
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def format_date_line(date_text):
    """'07 Dec 2026' -> 'MONDAY 7TH DECEMBER', as on the fixture graphics."""
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            dt = datetime.strptime((date_text or "").strip(), fmt)
        except ValueError:
            continue
        return f"{dt.strftime('%A').upper()} {_ordinal(dt.day).upper()} {dt.strftime('%B').upper()}"
    return (date_text or "").upper()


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

        p_bbox = draw.textbbox((0, 0), prefix, font=f, stroke_width=TEXT_OUTLINE)
        d_bbox = draw.textbbox((0, 0), dash, font=f, stroke_width=TEXT_OUTLINE)
        s_bbox = draw.textbbox((0, 0), suffix, font=f, stroke_width=TEXT_OUTLINE)

        prefix_w = p_bbox[2] - p_bbox[0]
        dash_w = d_bbox[2] - d_bbox[0]
        suffix_w = s_bbox[2] - s_bbox[0]

        total_w = prefix_w + dash_w + suffix_w
        # Centre the whole line on the card
        prefix_left = center_x - (total_w / 2.0)
        dash_left = prefix_left + prefix_w
        suffix_left = dash_left + dash_w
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

    draw.text((prefix_left - p_bbox[0], y - p_bbox[1]), prefix, font=font, fill=fill, stroke_width=TEXT_OUTLINE, stroke_fill=OUTLINE_COLOUR)
    draw.text((dash_left - d_bbox[0], dash_y - d_bbox[1]), dash, font=font, fill=fill, stroke_width=TEXT_OUTLINE, stroke_fill=OUTLINE_COLOUR)
    draw.text((suffix_left - s_bbox[0], y - s_bbox[1]), suffix, font=font, fill=fill, stroke_width=TEXT_OUTLINE, stroke_fill=OUTLINE_COLOUR)


def short_name(full_name):
    """'Matthew Mahoney' -> 'M Mahoney'; single names are left alone."""
    parts = (full_name or "").split()
    if len(parts) < 2:
        return full_name or ""
    return f"{parts[0][0]} {' '.join(parts[1:])}"


def scorer_items(scorers):
    """[('Matthew Mahoney', "32'")] -> ["M MAHONEY 32'"]"""
    items = []
    for name, detail in scorers or []:
        text = short_name(name).upper()
        if detail:
            text = f"{text} {detail.upper()}"
        items.append(text)
    return items


def draw_wrapped_items(draw, items, y, max_w=920, size=30, line_gap=40, max_lines=2,
                       fill=(255, 255, 255), stroke_w=TEXT_OUTLINE):
    """Draw items centred, separated by a dot, breaking lines only between items.
    Shrinks the font if they won't fit in max_lines. Returns the height used."""
    if not items:
        return 0
    while True:
        font = load_font(size)
        lines, current = [], ""
        for item in items:
            trial = f"{current}  •  {item}" if current else item
            bbox = draw.textbbox((0, 0), trial, font=font)
            if current and (bbox[2] - bbox[0]) > max_w:
                lines.append(current)
                current = item
            else:
                current = trial
        lines.append(current)
        widest = max(draw.textbbox((0, 0), ln, font=font)[2] - draw.textbbox((0, 0), ln, font=font)[0]
                     for ln in lines)
        if (len(lines) <= max_lines and widest <= max_w) or size <= 18:
            break
        size -= 2
        line_gap = int(size * 1.33)
    for i, ln in enumerate(lines):
        draw_centered(draw, ln, y + i * line_gap, max_w, size, fill=fill, stroke_w=stroke_w)
    return len(lines) * line_gap


def paste_badge(card, path, center_x, center_y):
    """Paste a badge scaled to a consistent visual weight, with a soft drop shadow so
    pale badges stand out (same as the fixture graphics)."""
    if not path or not os.path.exists(path):
        return
    badge = Image.open(path).convert("RGBA")
    bbox = badge.getchannel("A").getbbox()
    if bbox:
        badge = badge.crop(bbox)

    # Scale by opaque area rather than bounding box, so a round badge and a shield look the same size.
    opaque = sum(1 for a in badge.getchannel("A").getdata() if a > 40) or 1
    scale = min(BADGE_WEIGHT / (opaque ** 0.5), BADGE_MAX / max(badge.width, badge.height))
    badge = badge.resize(
        (max(1, round(badge.width * scale)), max(1, round(badge.height * scale))),
        Image.Resampling.LANCZOS,
    )

    pad = 40
    shadow_alpha = Image.new("L", (badge.width + pad * 2, badge.height + pad * 2), 0)
    shadow_alpha.paste(badge.getchannel("A").point(lambda a: int(a * 0.75)), (pad, pad + 8))
    shadow = Image.new("RGBA", shadow_alpha.size, (0, 0, 0, 0))
    shadow.putalpha(shadow_alpha.filter(ImageFilter.GaussianBlur(14)))
    card.alpha_composite(shadow, (center_x - shadow.width // 2, center_y - shadow.height // 2))
    card.alpha_composite(badge, (center_x - badge.width // 2, center_y - badge.height // 2))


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

    paste_badge(card, left_badge_path, BADGE_X_LEFT, BADGE_Y)
    paste_badge(card, right_badge_path, BADGE_X_RIGHT, BADGE_Y)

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

    # Fraserburgh goalscorers (grey), if the match page has them yet
    y = 872
    scorers_h = draw_wrapped_items(draw, scorer_items(match.get("scorers")), y=y, fill=TEXT_GREY,
                                   stroke_w=TEXT_OUTLINE_GREY)
    y += scorers_h + 22 if scorers_h else 18

    venue_upper = match["venue_name"].upper()
    if match["venue_code"] == "H" and venue_upper and "FRASERBURGH" not in venue_upper:
        venue_full = f"{venue_upper}, FRASERBURGH"
    else:
        venue_full = venue_upper

    # Details: competition (grey), date (white pill), venue (white)
    draw_centered(draw, match["competition"].upper(), y=y, max_w=940, start_size=34, fill=TEXT_GREY,
                  stroke_w=TEXT_OUTLINE_GREY)
    y += 56
    y += draw_pill(card, format_date_line(match["date"]), y=y) + 22
    if venue_full:
        draw_centered(draw, venue_full, y=y, max_w=960, start_size=36)

    out = io.BytesIO()
    card.convert("RGB").save(out, format="JPEG", quality=92)
    return out.getvalue()
