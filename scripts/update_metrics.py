"""Publish only aggregate GitHub profile metrics, in light and dark SVGs."""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import category
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://api.github.com/graphql"
PROFILE_QUERY = """query ProfileMetrics($from: DateTime!, $to: DateTime!) {
  viewer {
    login
    createdAt
    repositories(first: 1, privacy: PUBLIC, ownerAffiliations: [OWNER]) { totalCount }
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount contributionLevel } }
      }
      totalCommitContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      restrictedContributionsCount
    }
  }
}"""
HISTORY_QUERY = """query HistoricalMetrics($from: DateTime!, $to: DateTime!) {
  viewer {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { totalContributions }
    }
  }
}"""
PALETTES = ("light", "dark")
LEVELS = ("NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE")
ONE_SECOND = timedelta(seconds=1)


class MetricsError(RuntimeError):
    """An error whose message is safe to print in Actions logs."""


THEME_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
TOKEN = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
METRIC_KEYS = ("lifetime", "annual", "commits", "active_days", "pull_requests",
               "reviews", "public_repos", "created_year")
COLOR_KEYS = {"background", "border", "primary", "muted", "accent", "glow",
              "highlight", "banner_background", "banner_primary", "banner_muted", "banner_decor"}
PROFILE_TOKENS = {"NAME", "TITLE", "EYEBROW", "TAGLINE", "SPECIALTIES"}
STACK_TOKENS = {f"GROUP{i}" for i in range(1, 4)} | {f"LINE{i}{suffix}" for i in range(1, 4) for suffix in ("A", "B")}
ACTIVITY_BLOCKS = {"ANIMATION_STYLE", "TITLE_BLOCK", "METRICS_BLOCK",
                   "CALENDAR_BLOCK", "HISTORY_BLOCK", "FOOTER_BLOCK"}
COLOR_TOKENS = {key.upper() for key in COLOR_KEYS}
SVG_NAMESPACE = "http://www.w3.org/2000/svg"
SVG_TAGS = {"svg", "g", "rect", "circle", "ellipse", "line", "polyline", "polygon",
            "path", "text", "tspan", "title", "desc", "defs", "clipPath", "mask",
            "linearGradient", "radialGradient", "stop", "pattern", "use"}


def numeric(value, low, high):
    """Accept finite, bounded JSON numbers; reject booleans."""
    return type(value) in (int, float) and low <= value <= high


def validate_template(source, allowed_tokens, required_tokens=()):
    """Accept local, declarative SVG markup only; generated animation is separate."""
    if len(source) > 250_000 or re.search(r"<!DOCTYPE|<!ENTITY|<\?", source, re.I):
        raise ValueError("Unsafe SVG template.")
    root = ElementTree.fromstring(source)
    if root.tag != f"{{{SVG_NAMESPACE}}}svg":
        raise ValueError("Expected an SVG template.")
    seen = TOKEN.findall(source)
    if set(seen) - allowed_tokens or any(seen.count(key) != 1 for key in required_tokens):
        raise ValueError("Invalid SVG template placeholders.")
    block_text = [key for node in root.iter() for text in (node.text, node.tail)
                  if text for key in TOKEN.findall(text)]
    if any(block_text.count(key) != 1 for key in required_tokens):
        raise ValueError("Activity blocks must be in SVG text positions.")
    safe_attributes = COLOR_TOKENS | {"HEIGHT", "FRAME_HEIGHT"}
    for node in root.iter():
        if not node.tag.startswith(f"{{{SVG_NAMESPACE}}}") or node.tag.split("}", 1)[1] not in SVG_TAGS:
            raise ValueError("Unsupported SVG template element.")
        for attr, value in node.attrib.items():
            local = attr.rsplit("}", 1)[-1].lower()
            if local.startswith("on") or local in {"style", "base", "src"} or "\\" in value:
                raise ValueError("Unsafe SVG template attribute.")
            if set(TOKEN.findall(value)) - safe_attributes:
                raise ValueError("Only visual placeholders may appear in attributes.")
            if local == "href" and not re.fullmatch(r"#[A-Za-z_][\w.:-]*", value):
                raise ValueError("External SVG reference is not allowed.")
            if re.search(r"url\s*\(", value, re.I):
                if not re.fullmatch(r"url\(#[A-Za-z_][\w.:-]*\)", value):
                    raise ValueError("External SVG reference is not allowed.")
    return source


def load_theme(name="infinitum"):
    """Load a versioned, local theme package before collecting any metrics."""
    if not isinstance(name, str) or not THEME_NAME.fullmatch(name):
        raise ValueError("Invalid theme name.")
    base = (ROOT / "themes").resolve()
    directory = (base / name).resolve()
    if directory.parent != base:
        raise ValueError("Theme must be inside the themes directory.")

    def read(filename):
        path = (directory / filename).resolve()
        if path.parent != directory or path.stat().st_size > 250_000:
            raise ValueError("Invalid theme file.")
        return path.read_text(encoding="utf-8")

    spec = json.loads(read("theme.json"))
    if set(spec) != {"schema_version", "name", "colors", "calendar", "display", "animation"} or type(spec["schema_version"]) is not int or spec["schema_version"] != 1:
        raise ValueError("Unsupported theme schema.")
    if not isinstance(spec["name"], str) or not 1 <= len(spec["name"]) <= 60:
        raise ValueError("Invalid theme display name.")
    if set(spec["colors"]) != {"light", "dark"}:
        raise ValueError("Both theme variants are required.")
    for palette in spec["colors"].values():
        if set(palette) != COLOR_KEYS | {"heat"} or type(palette["heat"]) is not list or len(palette["heat"]) != 5:
            raise ValueError("Invalid theme palette.")
        for value in [palette[key] for key in COLOR_KEYS] + palette["heat"]:
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValueError("Theme colors must be six-digit hex values.")
    cell = spec["calendar"]
    if set(cell) != {"cell_width", "cell_height", "column_step", "row_step", "radius"}:
        raise ValueError("Invalid calendar geometry.")
    if not (numeric(cell["cell_width"], 2, 16) and numeric(cell["cell_height"], 2, 12)
            and numeric(cell["column_step"], cell["cell_width"] + 1, 17)
            and numeric(cell["row_step"], cell["cell_height"] + 1, 13)
            and numeric(cell["radius"], 0, min(cell["cell_width"], cell["cell_height"]) / 2)
            and 28 + 52 * cell["column_step"] + cell["cell_width"] <= 932
            and 223 + 6 * cell["row_step"] + cell["cell_height"] <= 313):
        raise ValueError("Calendar geometry exceeds the activity layout.")
    display = spec["display"]
    if set(display) != {"metrics", "show_history"} or type(display["show_history"]) is not bool:
        raise ValueError("Invalid theme display settings.")
    selected = display["metrics"]
    if not isinstance(selected, list) or any(not isinstance(key, str) or key not in METRIC_KEYS for key in selected) or len(set(selected)) != len(selected):
        raise ValueError("Invalid theme metric selection.")
    animation = spec["animation"]
    if set(animation) != {"intensity", "speed"} or not numeric(animation["intensity"], 0, 1) or not numeric(animation["speed"], 0.75, 1.25):
        raise ValueError("Invalid theme animation settings.")

    templates = {"activity": validate_template(read("activity.svg"), COLOR_TOKENS | {"HEIGHT", "FRAME_HEIGHT"} | ACTIVITY_BLOCKS, ACTIVITY_BLOCKS)}
    for variant in ("light", "dark"):
        for kind, tokens in (("banner", PROFILE_TOKENS), ("stack", STACK_TOKENS)):
            filename = f"{kind}-{variant}.svg"
            templates[filename] = validate_template(read(filename), COLOR_TOKENS | tokens)
    spec["templates"] = templates
    return spec


def visual_tokens(palette):
    return {key.upper(): palette[key] for key in COLOR_KEYS}


def substitute(source, values):
    """Resolve only known tokens in a single pass."""
    return TOKEN.sub(lambda match: values[match[1]], source)


def count(value):
    """Reject missing or invalid numbers instead of publishing invented zeros."""
    if type(value) is not int or value < 0:
        raise ValueError("Invalid contribution count.")
    return value


def timestamp(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def midnight(day):
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


class NoRedirect(HTTPRedirectHandler):
    """Never forward credentials to a redirect destination."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def graphql(token, query, start, end, login, private):
    """Request numeric aggregates only. Never log API responses or credentials."""
    variables = {"from": timestamp(start), "to": timestamp(end)}
    field = "viewer" if private else "user"
    if not private:
        query = query.replace("($from:", "($login: String!, $from:").replace("viewer {", "user(login: $login) {")
        variables["login"] = login
    request = Request(
        ENDPOINT,
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json",
                 "User-Agent": "github-profile-studio"},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=45) as response:
            if private:
                scopes = {scope.strip() for scope in response.headers.get("X-OAuth-Scopes", "").split(",")
                          if scope.strip()}
                if scopes != {"read:user"}:
                    raise MetricsError("GitHub did not confirm a classic PAT with only read:user scope.")
            payload = json.load(response)
    except HTTPError as error:
        raise MetricsError(f"GitHub API HTTP {error.code}. Check token expiry and permissions.") from None
    except URLError:
        raise MetricsError("GitHub API connection failed.") from None
    except (ValueError, TimeoutError):
        raise MetricsError("GitHub API returned an unreadable response.") from None
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or payload.get("errors") or not isinstance(data.get(field), dict):
        raise MetricsError("GitHub GraphQL returned incomplete data.")
    return data[field]


def fetch_metrics(token, now, login, private):
    """Collect one rolling 365-day range and non-overlapping calendar years."""
    today = now.date()
    first_day = today - timedelta(days=364)
    viewer = graphql(token, PROFILE_QUERY, midnight(first_day), now, login, private)
    if viewer["login"].casefold() != login.casefold():
        raise MetricsError("GitHub returned an unexpected account.")
    created = datetime.fromisoformat(viewer["createdAt"].replace("Z", "+00:00"))
    if created.tzinfo is None:
        raise MetricsError("Unexpected GitHub account creation timestamp.")
    created = created.astimezone(timezone.utc)
    if created.year < 2007 or created > now:
        raise MetricsError("Unexpected GitHub account creation timestamp.")
    collection = viewer["contributionsCollection"]
    calendar = collection["contributionCalendar"]
    annual = count(calendar["totalContributions"])
    days = {}
    for week in calendar["weeks"]:
        for entry in week["contributionDays"]:
            day = date.fromisoformat(entry["date"])
            if not first_day <= day <= today:
                continue
            value = count(entry["contributionCount"])
            level = entry["contributionLevel"]
            if day in days or level not in LEVELS or (value == 0) != (level == "NONE"):
                raise MetricsError("Invalid contribution calendar.")
            days[day] = (value, LEVELS.index(level))
    required_start = max(first_day, created.date())
    if any(required_start + timedelta(days=offset) not in days
           for offset in range((today - required_start).days + 1)):
        raise MetricsError("GitHub returned an incomplete contribution calendar.")
    if sum(value for value, _ in days.values()) != annual:
        raise MetricsError("Calendar totals disagree. Previous SVGs retained.")
    rolling_by_year = {}
    for day, (value, _) in days.items():
        rolling_by_year[day.year] = rolling_by_year.get(day.year, 0) + value
    years = {}
    # GitHub's bounds are inclusive. Limit requests to 365 dates, even in leap years.
    for year in range(created.year, today.year + 1):
        start = max(midnight(date(year, 1, 1)), created)
        end = now if year == today.year else midnight(date(year + 1, 1, 1)) - ONE_SECOND
        total = 0
        while start <= end:
            last = min(end, midnight(start.date() + timedelta(days=365)) - ONE_SECOND)
            history = graphql(token, HISTORY_QUERY, start, last, login, private)
            total += count(history["contributionsCollection"]["contributionCalendar"]["totalContributions"])
            start = last + ONE_SECOND
        if total < rolling_by_year.get(year, 0):
            raise MetricsError("Historical totals disagree. Previous SVGs retained.")
        years[year] = total
    if not years or sum(years.values()) < annual:
        raise MetricsError("Historical totals disagree. Previous SVGs retained.")
    return {
        "created_year": created.year,
        "private_mode": private,
        "annual": annual,
        "commits": count(collection["totalCommitContributions"]),
        "pull_requests": count(collection["totalPullRequestContributions"]),
        "reviews": count(collection["totalPullRequestReviewContributions"]),
        # Restricted means inaccessible to this token, not all private activity.
        "restricted": count(collection["restrictedContributionsCount"]),
        "public_repos": count(viewer["repositories"]["totalCount"]),
        "active_days": sum(value > 0 for value, _ in days.values()),
        "first_day": first_day,
        "today": today,
        "days": days,
        "years": years,
    }


def fit_text(value, width, size, spacing=0, monospace=False):
    """Constrain long text to its SVG slot without stretching short labels."""
    units = 0
    for char in value:
        if category(char)[0] == "M":
            continue
        if char in " ilI.,'!|:;":
            units += .4
        elif not char.isascii() or char in "MWmw@%":
            units += 1.1
        else:
            units += .8 if char.isupper() else .65
    if monospace:
        units = max(units, len(value) * .65)
    estimated = units * size + max(0, spacing) * len(value)
    return f' textLength="{width:g}" lengthAdjust="spacingAndGlyphs"' if estimated > width else ""


# Hide only the animated overlay when reduced motion is requested.
TWINKLE_STYLE = (
    '<style>@media (prefers-reduced-motion: reduce) '
    '{ .activity-twinkle { display: none; } }</style>'
)


def twinkle_overlay(day, contributions, level, theme, x, y, theme_data=None):
    """Render a self-contained SVG highlight for an active calendar cell."""
    if contributions == 0 or level == 0:
        return ""

    # Stable date-derived timing avoids synchronized animations and keeps both
    # themes in phase without exposing the exact daily contribution count.
    digest = hashlib.sha256(day.isoformat().encode("ascii")).digest()

    def unit(index):
        return int.from_bytes(digest[index:index+2], "big") / 65535

    # Count bands (1, 2-3, 4-7, 8-15, 16-31, 32+) complement GitHub's
    # contribution levels. Do not encode exact daily counts in the public SVG.
    volume = min(contributions.bit_length(), 6) / 6
    strength = 0.65 * (level / 4) + 0.35 * volume
    theme_data = theme_data if theme_data is not None else load_theme()
    cell = theme_data["calendar"]
    animation = theme_data["animation"]
    palette = theme_data["colors"][theme]
    peak = (0.15 + 0.55 * strength) * animation["intensity"]
    duration = (5.5 + 5.5 * unit(0) - 1.5 * strength) / animation["speed"]
    phase = duration * unit(2)
    accent = palette["glow"]
    highlight = palette["highlight"]

    # Uneven keyframes and smooth interpolation create a gentle shimmer.
    rise = 0.16 + 0.12 * unit(4)
    echo = 0.61 + 0.12 * unit(6)
    middle = 0.18 + 0.35 * unit(8)
    values = f"0;{peak:.3f};{peak * middle:.3f};{peak * 0.68:.3f};0;0"
    times = f"0;{rise:.4f};0.46;{echo:.4f};0.87;1"
    return (
        f'<rect class="activity-twinkle" aria-hidden="true" x="{x}" y="{y}" '
        f'width="{cell["cell_width"]:g}" height="{cell["cell_height"]:g}" rx="{cell["radius"]:g}" fill="{highlight}" stroke="{accent}" '
        'stroke-width="0.8" opacity="0">'
        f'<animate attributeName="opacity" values="{values}" keyTimes="{times}" '
        'calcMode="spline" keySplines="0.42 0 0.58 1;0.42 0 0.58 1;'
        '0.42 0 0.58 1;0.42 0 0.58 1;0.42 0 0.58 1" '
        f'dur="{duration:.4f}s" begin="-{phase:.4f}s" repeatCount="indefinite"/>'
        '</rect>'
    )


def render(data, theme, now, animate_activity=False, theme_data=None):
    """Render only validated counts, dates, and fixed labels; no repository details."""
    theme_data = theme_data if theme_data is not None else load_theme()
    palette = theme_data["colors"][theme]
    border, primary, muted, heat, accent = (palette[key] for key in ("border", "primary", "muted", "heat", "accent"))
    cell = theme_data["calendar"]
    display = theme_data["display"]
    years = data["years"]
    height = 500 if display["show_history"] else 365
    parts = []
    blocks = {}
    monospace = "monospace" in theme_data["templates"]["activity"].lower()

    def finish_block(key):
        blocks[key] = "\n".join(parts) + "\n" if parts else ""
        parts.clear()

    def text(x, y, value, size=12, color=muted, weight=400, anchor="start", width=None):
        value = str(value)
        fit = fit_text(value, width, size, monospace=monospace) if width is not None else ""
        parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}"{fit}>{escape(value)}</text>')

    text(28, 43, "Engineering activity", 22, primary, 600)
    text(28, 62, "Public + private activity available through GitHub" if data["private_mode"] else "Activity visible to the workflow token", 12)
    finish_block("TITLE_BLOCK")
    metrics = [
        (sum(years.values()), "LIFETIME CONTRIBUTIONS"),
        (data["annual"], "CONTRIBUTIONS / 365 DAYS"),
        (data["commits"], "COMMIT CONTRIBUTIONS / 365D"),
        (data["active_days"], "ACTIVE DAYS / 365 DAYS"),
        (data["pull_requests"], "PULL REQUESTS / 365 DAYS"),
        (data["reviews"], "PR REVIEWS / 365 DAYS"),
        (data["public_repos"], "PUBLIC REPOSITORIES"),
        (data["created_year"], "GITHUB MEMBER SINCE"),
    ]
    selected = [dict(zip(METRIC_KEYS, metrics))[key] for key in display["metrics"]]
    for i, (value, label) in enumerate(selected):
        x, y = 28 + (i % 4) * 228, 97 + (i // 4) * 65
        if i % 4:
            parts.append(f'<path d="M{x-10} {y-24}V{y+23}" stroke="{border}"/>')
        text(x, y, str(value) if display["metrics"][i] == "created_year" else f"{value:,}", 25, primary, 700)
        text(x, y+20, label, 10)
    finish_block("METRICS_BLOCK")
    text(28, 211, "Contribution calendar / last 365 days (UTC)")
    # Align columns to Sundays and leave dates before account creation blank if omitted by GitHub.
    first = data["first_day"]
    sunday = first - timedelta(days=(first.weekday()+1) % 7)
    for offset in range((data["today"]-first).days+1):
        day = first + timedelta(days=offset)
        column, row = divmod((day-sunday).days, 7)
        if day not in data["days"]:
            continue
        contributions, level = data["days"][day]
        x, y = f"{28+column*cell['column_step']:.1f}", f"{223+row*cell['row_step']:g}"
        parts.append(f'<rect x="{x}" y="{y}" width="{cell["cell_width"]:g}" height="{cell["cell_height"]:g}" rx="{cell["radius"]:g}" fill="{heat[level]}"/>')
        if animate_activity and contributions > 0:
            parts.append(twinkle_overlay(day, contributions, level, theme, x, y, theme_data))
    finish_block("CALENDAR_BLOCK")
    if display["show_history"]:
        text(28, 331, "Contributions by calendar year", 15, primary, 600)
        max_count = max(1, max(years.values()))
        slot = 904 / len(years)
        for i, (year, value) in enumerate(sorted(years.items())):
            center = 28 + (i + 0.5) * slot
            base = 421
            bar = 60 * value / max_count
            parts.append(f'<rect x="{center-min(17, slot * .32):.1f}" y="{base-bar:.1f}" width="{min(34, slot * .64):.1f}" height="{bar:.1f}" rx="2" fill="{accent}"/>')
            text(f"{center:.1f}", f"{base-bar-6:.1f}", f"{value:,}", 10, primary, 600, "middle", width=slot-4)
            text(f"{center:.1f}", base+15, year, 10, muted, 400, "middle")
    finish_block("HISTORY_BLOCK")
    footer_y = height - 26
    text(28, footer_y-16, "Totals follow GitHub contribution rules; inaccessible activity may be anonymized or excluded.", 11)
    text(28, footer_y, "Updated " + now.strftime("%Y-%m-%d %H:%M UTC"), 11)
    if data["restricted"]:
        text(932, footer_y, f'{data["restricted"]:,} restricted contributions reported / 365D', 10, muted, 400, "end")
    finish_block("FOOTER_BLOCK")
    values = visual_tokens(palette)
    values.update(blocks)
    values.update(HEIGHT=str(height), FRAME_HEIGHT=str(height-2),
                  ANIMATION_STYLE=TWINKLE_STYLE + "\n" if animate_activity else "")
    return substitute(theme_data["templates"]["activity"], values)


def read_config():
    """Validate public configuration before rendering; secrets never belong here."""
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    profile = config["profile"]
    limits = {"name": 40, "title": 70, "eyebrow": 60, "tagline": 85, "specialties": 90}
    required = {"profile", "stack", "include_private"}
    if not required <= set(config) <= required | {"animate_activity", "theme"} or set(profile) != set(limits):
        raise ValueError("Invalid configuration keys.")
    if type(config["include_private"]) is not bool:
        raise ValueError("include_private must be boolean.")
    if type(config.get("animate_activity", False)) is not bool:
        raise ValueError("animate_activity must be boolean.")
    if not isinstance(config.get("theme", "infinitum"), str) or not THEME_NAME.fullmatch(config.get("theme", "infinitum")):
        raise ValueError("Invalid theme name.")
    def check(value, limit):
        if not isinstance(value, str) or len(value) > limit or any(
            ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF or c in "\ufffe\uffff" for c in value
        ):
            raise ValueError("Invalid display text.")
    for key, limit in limits.items():
        check(profile[key], limit)
    if len(config["stack"]) != 3:
        raise ValueError("Exactly three stack groups are required.")
    for group in config["stack"]:
        if set(group) != {"label", "line1", "line2"}:
            raise ValueError("Invalid stack group.")
        for key, limit in (("label", 32), ("line1", 32), ("line2", 32)):
            check(group[key], limit)
    return config


def render_static(config, theme, theme_data=None):
    """Render themed banner and stack; preserve legacy templates for old configs."""
    theme_data = theme_data if theme_data is not None else load_theme(config.get("theme", "infinitum"))
    values = {key.upper(): value for key, value in config["profile"].items()}
    for i, group in enumerate(config["stack"], 1):
        values.update({f"GROUP{i}": group["label"], f"LINE{i}A": group["line1"], f"LINE{i}B": group["line2"]})
    result = {}
    for name in ("banner", "stack"):
        filename = f"{name}-{theme}.svg"
        legacy = ROOT / "templates" / filename
        if "theme" not in config and legacy.is_file():
            source = validate_template(legacy.read_text(encoding="utf-8"), PROFILE_TOKENS if name == "banner" else STACK_TOKENS)
        else:
            source = theme_data["templates"][filename]
            colors = visual_tokens(theme_data["colors"][theme])
            source = TOKEN.sub(lambda match: colors.get(match[1], match[0]), source)
        monospace = "monospace" in source.lower()

        def fit_line(match):
            tag, key, bare_key = match.groups()
            if tag is None:
                return escape(values[bare_key])
            if name == "banner":
                x_match = re.search(r' x="(\d+(?:\.\d+)?)"', tag)
                size_match = re.search(r' font-size="(\d+(?:\.\d+)?)"', tag)
                if not x_match or not size_match:
                    return f'{tag}>{escape(values[key])}</text>'
                x, size = float(x_match[1]), float(size_match[1])
                spacing = re.search(r' letter-spacing="([^"]+)"', tag)
                fit = fit_text(values[key], max(1, 916 - x), size, float(spacing[1]) if spacing else 0, monospace=monospace)
            else:
                fit = fit_text(values[key], 270, 12 if key.startswith("GROUP") else 16, monospace=monospace)
            return f'{tag}{fit}>{escape(values[key])}</text>'

        result[f"{name}-{theme}.svg"] = re.sub(
            r'(<text [^>]+)>\{\{([A-Z0-9]+)\}\}</text>|\{\{([A-Z0-9]+)\}\}', fit_line, source
        )
    return result


def write_assets(variants):
    """Validate and stage all SVGs before any file is replaced."""
    for svg in variants.values():
        ElementTree.fromstring(svg)
    assets = ROOT / "assets"
    with TemporaryDirectory(dir=assets, prefix=".profile-studio-") as directory:
        staging = Path(directory)
        for name, svg in variants.items():
            (staging / name).write_text(svg, encoding="utf-8", newline="\n")
        for name in variants:
            (staging / name).replace(assets / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--static-only", action="store_true", help="Render banner and stack without API calls.")
    parser.add_argument("--login", default=os.environ.get("GITHUB_REPOSITORY_OWNER", ""), help="GitHub account login for local runs.")
    args = parser.parse_args()
    config = read_config()
    try:
        theme_data = load_theme(config.get("theme", "infinitum"))
    except (OSError, ValueError, TypeError, KeyError, ElementTree.ParseError):
        raise MetricsError("Invalid or missing theme. Check the theme folder and schema.") from None
    variants = {}
    for theme in PALETTES:
        variants.update(render_static(config, theme, theme_data))
    if not args.static_only:
        login = args.login.strip()
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", login):
            raise MetricsError("A valid GitHub login is required.")
        private = config["include_private"]
        token = os.environ.get("PROFILE_METRICS_TOKEN" if private else "GITHUB_TOKEN", "").strip()
        if not token:
            raise MetricsError("Missing required token. Previous SVGs retained.")
        if private and not token.startswith("ghp_"):
            raise MetricsError("Expected a classic PAT with only read:user scope.")
        now = datetime.now(timezone.utc).replace(microsecond=0)
        data = fetch_metrics(token, now, login, private)
        variants.update({
            f"activity-{theme}.svg": render(data, theme, now, config.get("animate_activity", False), theme_data)
            for theme in PALETTES
        })
    write_assets(variants)
    print("Profile SVGs generated successfully.")


if __name__ == "__main__":
    try:
        main()
    except MetricsError as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Profile generation failed. No updated SVGs will be committed.")
