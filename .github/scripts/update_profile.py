"""Auto-update live GitHub telemetry SVG and dynamic repository feed in README.md."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
README_PATH = ROOT_DIR / "README.md"
TELEMETRY_SVG_PATH = ROOT_DIR / "assets" / "github-telemetry.svg"

USERNAME = os.environ.get("GITHUB_USERNAME", "yashmogal2611")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()

REPOS_START = "<!-- DYNAMIC:REPOS:START -->"
REPOS_END = "<!-- DYNAMIC:REPOS:END -->"

LANG_COLORS: dict[str, str] = {
    "Python": "#22d3ee",
    "Jupyter Notebook": "#fb923c",
    "TypeScript": "#c2a4ff",
    "JavaScript": "#facc15",
    "CSS": "#fb8dff",
    "HTML": "#f472b6",
    "Shell": "#34d399",
    "Dockerfile": "#38bdf8",
    "Batchfile": "#94a3b8",
    "C++": "#60a5fa",
    "SQL": "#a78bfa",
}

REPO_FOCUS_FALLBACK: dict[str, str] = {
    "ProcureAI": "AI Construction BOQ Forecasting, IndiaMART Scraper & MCDA Vendor Platform",
    "CrediWise-Personalized-Loan-Recommendation-System": "Calibrated XGBoost PD Underwriting, SHAP & Gemini GenAI Loan System",
    "Regenerative-Crop-Rotation-Recommender": "99.55% Random Forest Crop Prediction, SHAP & 4-Season Rotation Planner",
    "Deepfake-Detector": "3-Model CNN/ViT Deepfake Ensemble with MTCNN & Grad-CAM Explainability",
    "Portfolio": "Interactive 3D WebGL (Three.js + GSAP) AI/ML Engineering Portfolio",
}


def github_request(url: str, method: str = "GET", payload: dict[str, Any] | None = None) -> Any:
    """Execute a GitHub API request with optional bearer authentication."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-updater",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_contribution_count(username: str, repos: list[dict[str, Any]]) -> tuple[str, str]:
    """Return (metric_label, metric_value) using GraphQL when authenticated or REST fallback."""
    if GITHUB_TOKEN:
        query = """
        query($login: String!) {
          user(login: $login) {
            contributionsCollection {
              contributionCalendar { totalContributions }
              totalCommitContributions
            }
          }
        }
        """
        try:
            res = github_request(
                "https://api.github.com/graphql",
                method="POST",
                payload={"query": query, "variables": {"login": username}},
            )
            col = res["data"]["user"]["contributionsCollection"]
            total = col["contributionCalendar"]["totalContributions"]
            return ("YEARLY CONTR.", str(total))
        except Exception:
            pass

    try:
        events = github_request(f"https://api.github.com/users/{username}/events/public?per_page=100")
        push_commits = sum(
            len(ev.get("payload", {}).get("commits", []))
            for ev in events
            if ev.get("type") == "PushEvent"
        )
        if push_commits > 0:
            return ("RECENT PUSHES", str(push_commits))
    except Exception:
        pass

    active_repos = sum(1 for r in repos if r.get("name", "").lower() != username.lower())
    return ("ACTIVE PROJECTS", str(active_repos))


def collect_metrics(username: str) -> dict[str, Any]:
    """Fetch user profile, repositories, language distribution, and contribution metrics."""
    user = github_request(f"https://api.github.com/users/{username}")
    repos = github_request(f"https://api.github.com/users/{username}/repos?per_page=100&sort=pushed")

    lang_bytes: dict[str, int] = {}
    total_stars = 0
    total_forks = 0
    total_kb = 0

    for repo in repos:
        if repo.get("fork"):
            continue
        total_stars += int(repo.get("stargazers_count", 0))
        total_forks += int(repo.get("forks_count", 0))
        total_kb += int(repo.get("size", 0))
        langs = github_request(repo["languages_url"])
        for lang, byte_count in langs.items():
            lang_bytes[lang] = lang_bytes.get(lang, 0) + int(byte_count)

    total_lang_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)

    top_langs: list[dict[str, Any]] = []
    other_bytes = 0
    for idx, (lang, byte_count) in enumerate(sorted_langs):
        if idx < 5:
            top_langs.append({
                "name": lang,
                "bytes": byte_count,
                "pct": (byte_count / total_lang_bytes) * 100.0,
                "color": LANG_COLORS.get(lang, "#9a8cb3"),
            })
        else:
            other_bytes += byte_count

    if other_bytes > 0:
        top_langs.append({
            "name": "Other",
            "bytes": other_bytes,
            "pct": (other_bytes / total_lang_bytes) * 100.0,
            "color": "#6b5c85",
        })

    contrib_label, contrib_value = fetch_contribution_count(username, repos)
    code_mb = total_lang_bytes / (1024 * 1024)

    return {
        "username": username,
        "public_repos": int(user.get("public_repos", len(repos))),
        "followers": int(user.get("followers", 0)),
        "total_stars": total_stars,
        "total_forks": total_forks,
        "code_mb": f"{code_mb:.2f} MB",
        "contrib_label": contrib_label,
        "contrib_value": contrib_value,
        "top_langs": top_langs,
        "repos": repos,
        "synced_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "synced_date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }


def render_telemetry_svg(metrics: dict[str, Any]) -> str:
    """Render a 495x195 Obsidian-Violet GitHub telemetry card aligned with streak-stats."""
    bar_x = 22
    bar_y = 48
    bar_w = 451
    bar_h = 10

    segments: list[str] = []
    cursor_x = float(bar_x)
    langs = metrics["top_langs"]
    for i, item in enumerate(langs):
        seg_w = (bar_w - (cursor_x - bar_x)) if i == len(langs) - 1 else max(3.0, bar_w * (item["pct"] / 100.0))
        segments.append(
            f'<rect x="{cursor_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{item["color"]}" />'
        )
        cursor_x += seg_w

    legend_items: list[str] = []
    for i, item in enumerate(langs[:6]):
        col = i % 2
        row = i // 2
        lx = 24 + col * 234
        ly = 80 + row * 22
        name_escaped = html.escape(item["name"])
        legend_items.append(
            f'<circle cx="{lx}" cy="{ly - 4}" r="4.2" fill="{item["color"]}" />'
            f'<text x="{lx + 11}" y="{ly}" fill="#eae5ec" font-size="11.5" font-weight="600" '
            f'font-family="\'Segoe UI\', -apple-system, BlinkMacSystemFont, Roboto, sans-serif">{name_escaped}</text>'
            f'<text x="{lx + 215}" y="{ly}" text-anchor="end" fill="#9a8cb3" font-size="11" '
            f'font-family="\'Cascadia Code\', ui-monospace, monospace">{item["pct"]:.1f}%</text>'
        )

    stat_cells = [
        ("STARS", str(metrics["total_stars"]), "#fb8dff"),
        ("CODE FOOTPRINT", metrics["code_mb"], "#22d3ee"),
        (metrics["contrib_label"], metrics["contrib_value"], "#34d399"),
        ("SYNCED (UTC)", metrics["synced_date"], "#c2a4ff"),
    ]
    stat_svg: list[str] = []
    for idx, (label, value, color) in enumerate(stat_cells):
        cx = 22 + idx * 114
        if idx > 0:
            stat_svg.append(
                f'<line x1="{cx - 7}" y1="142" x2="{cx - 7}" y2="178" stroke="#2a1b3d" stroke-width="1" />'
            )
        stat_svg.append(
            f'<text x="{cx}" y="154" fill="#9a8cb3" font-size="9" font-weight="600" '
            f'font-family="\'Cascadia Code\', ui-monospace, monospace" letter-spacing="0.8">{html.escape(label)}</text>'
            f'<text x="{cx}" y="173" fill="{color}" font-size="14" font-weight="700" '
            f'font-family="\'Segoe UI\', -apple-system, BlinkMacSystemFont, Roboto, sans-serif">{html.escape(value)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 195" width="495px" height="195px" role="img" aria-label="Live GitHub Language and Repository Telemetry">
  <defs>
    <linearGradient id="gh-card-bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b080c" />
      <stop offset="100%" stop-color="#120c1f" />
    </linearGradient>
    <clipPath id="lang-bar-clip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" />
    </clipPath>
  </defs>

  <rect x="1" y="1" width="493" height="193" rx="6" fill="url(#gh-card-bg)" stroke="#2a1b3d" stroke-width="1.2" />

  <!-- Header -->
  <circle cx="24" cy="24" r="3.5" fill="#c2a4ff">
    <animate attributeName="opacity" values="0.4;1;0.4" dur="2.6s" repeatCount="indefinite" />
  </circle>
  <text x="35" y="28" fill="#c2a4ff" font-size="11.5" font-weight="700" font-family="'Cascadia Code', ui-monospace, monospace" letter-spacing="1.1">GITHUB TELEMETRY // CODE MIX</text>
  <text x="473" y="28" text-anchor="end" fill="#22d3ee" font-size="11" font-weight="700" font-family="'Cascadia Code', ui-monospace, monospace">REPOS: {metrics["public_repos"]}</text>

  <!-- Segmented Language Bar -->
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" fill="#181124" />
  <g clip-path="url(#lang-bar-clip)">
    {"".join(segments)}
  </g>

  <!-- Language Breakdown Legend -->
  {"".join(legend_items)}

  <!-- Bottom Telemetry Strip -->
  <line x1="22" y1="136" x2="473" y2="136" stroke="#2a1b3d" stroke-width="1" />
  {"".join(stat_svg)}
</svg>
"""


def render_repos_table(metrics: dict[str, Any]) -> str:
    """Build the dynamic Markdown repository telemetry block."""
    username = metrics["username"]
    project_repos = [
        r for r in metrics["repos"]
        if not r.get("fork") and r.get("name", "").lower() != username.lower()
    ]
    project_repos.sort(key=lambda r: r.get("pushed_at", ""), reverse=True)

    rows = [
        "| Repository | Primary Stack | Focus | Last Activity | Updated (UTC) |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for repo in project_repos[:6]:
        name = repo["name"]
        url = repo["html_url"]
        lang = repo.get("language") or "Markdown"
        desc = (repo.get("description") or "").strip() or REPO_FOCUS_FALLBACK.get(name, "Engineering repository")
        pushed_raw = repo.get("pushed_at", "")
        pushed_date = pushed_raw[:10] if pushed_raw else "—"
        last_commit_badge = (
            f"![Last Commit](https://img.shields.io/github/last-commit/{username}/{name}"
            f"?style=flat-square&label=&color=7f40ff&labelColor=0b080c)"
        )
        rows.append(
            f"| [**`{name}`**]({url}) | `{lang}` | {desc} | {last_commit_badge} | `{pushed_date}` |"
        )

    rows.append("")
    rows.append(
        f"<sub>🔄 Auto-synced daily via GitHub Actions (`{metrics['public_repos']}` public repos • "
        f"`{metrics['code_mb']}` total language footprint • Last sync: `{metrics['synced_utc']}`)</sub>"
    )
    return "\n".join(rows)


def update_readme(dynamic_block: str) -> bool:
    """Replace content between DYNAMIC:REPOS markers in README.md."""
    if not README_PATH.exists():
        return False
    original = README_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"{re.escape(REPOS_START)}.*?{re.escape(REPOS_END)}",
        flags=re.DOTALL,
    )
    replacement = f"{REPOS_START}\n{dynamic_block}\n{REPOS_END}"
    if not pattern.search(original):
        return False
    updated = pattern.sub(replacement, original, count=1)
    if updated != original:
        README_PATH.write_text(updated, encoding="utf-8")
        return True
    return False


def main() -> None:
    metrics = collect_metrics(USERNAME)
    TELEMETRY_SVG_PATH.parent.mkdir(parents=True, exist_ok=True)
    svg_content = render_telemetry_svg(metrics)
    TELEMETRY_SVG_PATH.write_text(svg_content, encoding="utf-8")
    dynamic_block = render_repos_table(metrics)
    readme_changed = update_readme(dynamic_block)
    print(
        f"Updated telemetry for @{USERNAME}: {metrics['public_repos']} public repos, "
        f"{metrics['code_mb']} code footprint, README updated={readme_changed}."
    )


if __name__ == "__main__":
    main()
