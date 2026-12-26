#!/usr/bin/env python3
"""GH500 Index: the 500 most-starred repositories on GitHub, ranked daily.

Usage:  GH_TOKEN=... python3 gh500.py [--date YYYY-MM-DD] [--root .] [--n 500] [--from-file latest.json]

Writes, under --root:
  data/YYYY-MM-DD.csv   the day's ranking (CSV)
  data/latest.json      the day's ranking (JSON)
  data/history.csv      one row per day: total stars, cut-off, index level (base 100 on the first day)
  README.md             the ranking table plus what changed since the previous snapshot
  CHANGELOG.md          every entry, exit and rename, newest first (rebuilt from the CSVs)
  post_x.txt            draft post in English; post_x_es.txt in Spanish (a human reviews and posts)

Cost: 5 Search API calls (100 results per page) for the top 500. The API caps one query at 1,000 results.
Runs are idempotent: running twice on the same date overwrites that day and changes nothing else.
Standard library only.
"""
import argparse, csv, datetime, json, os, time, urllib.parse, urllib.request

API = "https://api.github.com/search/repositories"
REPO = os.environ.get("GH500_REPO", "fluyeporlaweb/gh500index")
FLAGSHIP = "fluyeporlaweb/ai-agent-tools"
CSV_COLS = ["rank", "id", "repo", "url", "stars", "forks", "language", "archived", "pushed_at", "created_at", "description"]


def fetch_top(n, token):
    rows = []
    for p in range((n + 99) // 100):
        url = API + "?" + urllib.parse.urlencode({"q": "stars:>20000", "sort": "stars", "order": "desc", "per_page": 100, "page": p + 1})
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "gh500index", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None
        for attempt in range(4):
            try:
                data = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60))
                break
            except Exception:
                time.sleep(5 * (attempt + 1))
        if data is None:
            raise SystemExit("could not fetch page %d" % (p + 1))
        for it in data["items"]:
            rows.append({"id": it["id"], "full_name": it["full_name"], "url": it["html_url"], "stars": it["stargazers_count"],
                         "forks": it["forks_count"], "language": it["language"] or "", "archived": bool(it["archived"]),
                         "description": clip(it["description"] or ""),
                         "pushed_at": (it["pushed_at"] or "")[:10], "created_at": it["created_at"][:10]})
        time.sleep(2)
    return rank(rows)[:n]


TABLE_CLIP = 72  # description kept as the link-title attribute in the README tables (clip() default 140 is for storage)


def clip(text, limit=140):
    text = " ".join(text.replace("|", "/").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def rank(rows):
    rows = sorted(rows, key=lambda r: (-r["stars"], r["full_name"].lower()))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def key(r):
    """Stable identity: the numeric repo id (survives renames); old snapshots without an id fall back to the name."""
    return str(r["id"]) if r.get("id") not in (None, "") else r["full_name"].lower()


def diff(cur, prev):
    """Compare two rankings. Returns entries, exits, renames and moves (with rank and star deltas)."""
    pm = {key(r): r for r in prev}
    cm = {key(r): r for r in cur}
    entries = [r for k, r in cm.items() if k not in pm]
    exits = [r for k, r in pm.items() if k not in cm]
    renames = [(pm[k], cm[k]) for k in cm if k in pm and pm[k]["full_name"].lower() != cm[k]["full_name"].lower()]
    moves = [{**cm[k], "prev_rank": pm[k]["rank"], "d_rank": pm[k]["rank"] - cm[k]["rank"], "d_stars": cm[k]["stars"] - pm[k]["stars"]} for k in cm if k in pm]
    return entries, exits, renames, moves


def read_csv(path):
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out.append({"rank": int(row["rank"]), "id": row.get("id", ""), "full_name": row["repo"], "url": row["url"], "stars": int(row["stars"]),
                        "forks": int(row["forks"] or 0), "language": row["language"], "archived": row["archived"] == "True",
                        "pushed_at": row["pushed_at"], "created_at": row["created_at"], "description": row.get("description", "")})
    return out


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLS)
        for r in rows:
            w.writerow([r["rank"], r["id"], r["full_name"], r["url"], r["stars"], r["forks"], r["language"], r["archived"], r["pushed_at"], r["created_at"], r["description"]])


def snapshots(data_dir):
    return sorted(f[:-4] for f in os.listdir(data_dir) if len(f) == 14 and f.endswith(".csv") and f[4] == "-")


def update_history(data_dir, today, cur):
    path = os.path.join(data_dir, "history.csv")
    rows = []
    if os.path.exists(path):
        with open(path, newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["date"] != today]
    total = sum(r["stars"] for r in cur)
    rows.append({"date": today, "total_stars": total, "cutoff_stars": cur[-1]["stars"], "index": ""})
    rows.sort(key=lambda r: r["date"])
    base = int(rows[0]["total_stars"])
    for r in rows:
        r["index"] = "%.2f" % (100.0 * int(r["total_stars"]) / base)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "total_stars", "cutoff_stars", "index"])
        w.writeheader()
        w.writerows(rows)
    return rows


def fmt(n):
    return f"{int(n):,}"


def arrow(d):
    return ("▲%d" % d) if d > 0 else (("▼%d" % -d) if d < 0 else "–")


def link(r, title=None):
    """Markdown link; an optional title becomes the "title" attribute (kept out of the table cells)."""
    if title:
        safe = title.replace("\\", "\\\\").replace('"', '\\"')
        return f'[{r["full_name"]}]({r["url"]} "{safe}")'
    return f"[{r['full_name']}]({r['url']})"


def link_with_desc(r):
    """Repo link carrying the description as a title attribute (not visible in the table)."""
    desc = (r.get("description") or "").strip()
    return link(r, clip(desc, TABLE_CLIP)) if desc else link(r)


def render_readme(cur, today, prev, prev_date, hist):
    total = sum(r["stars"] for r in cur)
    year = today[:4]
    new_year = sum(r["created_at"].startswith(year) for r in cur)
    archived = sum(r["archived"] for r in cur)
    langs = {}
    for r in cur:
        if r["language"]:
            langs[r["language"]] = langs.get(r["language"], 0) + 1
    top_langs = ", ".join(f"{k} ({v})" for k, v in sorted(langs.items(), key=lambda kv: -kv[1])[:5])
    first = hist[0]["date"]
    level = hist[-1]["index"]
    L = [
        "# GH500 Index: the most starred GitHub repositories, ranked daily",
        "",
        "**The 500 most-starred repositories on GitHub, ranked every day, with who got in and who dropped out.** A GitHub stars ranking you can download: open data, full history in git.",
        "",
        "English · [Español](README.es.md)",
        "",
        f"[![Stars](https://img.shields.io/github/stars/{REPO}?style=flat)](https://github.com/{REPO}/stargazers)",
        f"[![Updated daily](https://img.shields.io/badge/updated-daily-brightgreen.svg)](.github/workflows/daily.yml)",
        f"[![Last commit](https://img.shields.io/github/last-commit/{REPO}?style=flat)](https://github.com/{REPO}/commits/main)",
        "",
        f"Open data (CSV and JSON), full history in git. Made by [fluyeporlaweb](https://fluyeporlaweb.com/?src=gh500index). "
        f"Main list: [ai-agent-tools](https://github.com/{FLAGSHIP}), a curated directory of open source AI agents, agent skills and MCP servers.",
        "",
        "> **Sponsors:** support this project or get featured at [fluyeporlaweb.com/sponsor](https://fluyeporlaweb.com/sponsor/).",
        "> Recommended tool (affiliate link): [Apify GitHub Trending Scraper](https://fluyeporlaweb.com/go/apify-github-trending-scraper/).",
        "",
        "## Contents",
        "",
        "- [Top GitHub repositories today](#top-github-repositories-today)",
        "- [What changed](#what-changed)",
        "- [Most starred GitHub repos: full ranking](#most-starred-github-repos-full-ranking)",
        "- [FAQ](#faq)",
        "- [Familia Fluye](#familia-fluye)",
        "",
        "## Top GitHub repositories today",
        "",
        "| | |",
        "|---|---|",
        f"| Last update | **{today}** (UTC) |",
        f"| Index level | **{level}** (base 100 on {first}, the sum of stars of the top 500) |",
        f"| Total stars in the top 500 | {fmt(total)} |",
        f"| Cut-off (#500) | {fmt(cur[-1]['stars'])} stars, [{cur[-1]['full_name']}]({cur[-1]['url']}) |",
        f"| Repos created in {year} | {new_year} |",
        f"| Archived repos | {archived} |",
        f"| Most common languages | {top_langs} |",
        "",
    ]
    mv = {}
    if prev:
        entries, exits, renames, moves = diff(cur, prev)
        mv = {key(m): m for m in moves}
        gain = sorted(moves, key=lambda r: (-r["d_stars"], r["rank"]))[:5]
        climb = sorted([m for m in moves if m["d_rank"] > 0], key=lambda r: (-r["d_rank"], r["rank"]))[:5]
        L += ["## What changed", "", f"Compared with {prev_date}.", "",
              "- **In:** " + (", ".join(f"{link(r)} (#{r['rank']})" for r in entries) or "nobody"),
              "- **Out:** " + (", ".join(f"{link(r)} (was #{r['rank']})" for r in exits) or "nobody"),
              "- **Most stars gained:** " + ", ".join(f"{link(r)} +{fmt(r['d_stars'])}" for r in gain),
              "- **Biggest climbers:** " + (", ".join(f"{link(r)} {arrow(r['d_rank'])}" for r in climb) or "none")]
        if renames:
            L.append("- **Renamed:** " + ", ".join(f"{a['full_name']} → {link(b)}" for a, b in renames))
        L += ["", "Every entry and exit since day one is in the [changelog](CHANGELOG.md).", ""]
    else:
        L += ["## What changed", "", f"First snapshot ({today}). This is day one of the index, so there is nothing to compare yet. Entries, exits and movements start tomorrow and are listed in the [changelog](CHANGELOG.md).", ""]
    L += ["## Most starred GitHub repos: full ranking", "",
          "Legend: **Δ** = places up (▲) or down (▼) in the ranking since yesterday · **Δ stars** = stars gained (▲) or lost (▼) since yesterday · \"new\" = new in the ranking · 📦 = archived repository. Hover over a repo for its description.", "",
          "| # | Δ | Repo | Stars | Δ stars | Language |",
          "|---:|:--:|---|---:|---:|---|"]
    for r in cur:
        m = mv.get(key(r))
        d = arrow(m["d_rank"]) if m else ("new" if prev else "")
        ds = arrow(m["d_stars"]) if m else ""
        name = link_with_desc(r) + (" 📦" if r["archived"] else "")
        L.append(f"| {r['rank']} | {d} | {name} | {fmt(r['stars'])} | {ds} | {r['language']} |")
    L += [
        "",
        "📦 = archived repository. Δ compares with the previous snapshot.",
        "",
        "## FAQ",
        "",
        "### What are the most starred GitHub repositories?",
        "",
        f"On {today}: " + ", ".join(f"{r['full_name']} ({fmt(r['stars'])} stars)" for r in cur[:3]) + ". The full top 500 is in the table above and in `data/latest.json`.",
        "",
        "### How many stars does a repo need to be in the top 500?",
        "",
        f"On {today}, at least {fmt(cur[-1]['stars'])} stars (#500 is {cur[-1]['full_name']}).",
        "",
        "### How is the GH500 ranked?",
        "",
        "By total stars, highest first, using the GitHub Search API (`stars:>20000`, sorted by stars, top 500). Ties are broken by name. One GitHub Action runs every day at 03:17 UTC and commits the new snapshot.",
        "",
        "### Do stars measure quality?",
        "",
        "No. Stars measure attention. Some repositories collect stars for reasons other than use, and an archived repository keeps its stars. The index shows all of them and marks archived ones.",
        "",
        "### Where is the data?",
        "",
        "In [`data/`](data): one CSV per day, `latest.json` for the current day and `history.csv` with the index level. Each repo is identified by its numeric GitHub id, so a rename is not counted as an exit and an entry.",
        "",
        "### How do I get on the list?",
        "",
        "You cannot apply. The list is the 500 repositories with the most stars at the time of the run.",
        "",
        "### What is the index level?",
        "",
        f"The sum of the stars of the top 500, scaled so that {first} equals 100. It rises when the 500 collectively gain stars.",
        "",
        "## Familia Fluye",
        "",
    ] + FAMILY_EN + [
        "- Follow updates on [X](https://x.com/fluyeporlaweb) and [Telegram](https://t.me/fluyeporlaweb) (+1.900 members).\n- Explore the curated directory of AI tools, open-source repositories, and agents at [fluyeporlaweb.com](https://fluyeporlaweb.com/?src=github).\n- Submit a tool or repository at [fluyeporlaweb.com/enviar](https://fluyeporlaweb.com/enviar/?src=github) (free queue for open source, 100% async).\n- Related resources: browse the [curated directory of open-source repositories](https://fluyeporlaweb.com/repos/?src=github), reviewed by hand beyond raw star counts.",
        "",
    ]
    return "\n".join(L)


FAMILY_EN = [
    f"- [ai-agent-tools](https://github.com/{FLAGSHIP}): open source AI agents, agent skills and MCP servers, curated and link-checked.",
    "- [apify-marketing-actors](https://github.com/fluyeporlaweb/apify-marketing-actors): Apify Actors for marketing, checked every day.",
    "- [awesome-design-stack](https://github.com/fluyeporlaweb/awesome-design-stack): web design resources and AI design tools.",
    "- [mcp-x-intelligence](https://github.com/fluyeporlaweb/mcp-x-intelligence): X/Twitter research MCP for AI agents.",
    "- [awesome-webs-utiles](https://github.com/fluyeporlaweb/awesome-webs-utiles): free websites that run in the browser.",
]
FAMILY_ES = [
    f"- [ai-agent-tools](https://github.com/{FLAGSHIP}): agentes de IA open source, skills y servidores MCP, con enlaces revisados.",
    "- [apify-marketing-actors](https://github.com/fluyeporlaweb/apify-marketing-actors): Actors de Apify para marketing, revisados cada día.",
    "- [awesome-design-stack](https://github.com/fluyeporlaweb/awesome-design-stack): recursos de diseño web y herramientas de diseño con IA.",
    "- [mcp-x-intelligence](https://github.com/fluyeporlaweb/mcp-x-intelligence): MCP de investigación en X para agentes de IA.",
    "- [awesome-webs-utiles](https://github.com/fluyeporlaweb/awesome-webs-utiles): webs útiles y gratis que funcionan en el navegador.",
]


def fes(n):
    return fmt(n).replace(",", ".")


def render_readme_es(cur, today, prev, prev_date, hist):
    year = today[:4]
    new_year = sum(r["created_at"].startswith(year) for r in cur)
    first = hist[0]["date"]
    L = ["# GH500 Index: los repositorios de GitHub con más estrellas, cada día", "",
         "**Los 500 repositorios con más estrellas de GitHub, ordenados cada día, con los que entran y los que salen.** Un ranking de estrellas de GitHub con datos abiertos (CSV y JSON) e histórico en git.", "",
         "[English](README.md) · Español", "",
         "## Los repos de GitHub con más estrellas hoy", "",
         "| | |", "|---|---|",
         f"| Última actualización | **{today}** (UTC) |",
         f"| Nivel del índice | **{hist[-1]['index']}** (base 100 el {first}, suma de estrellas del top 500) |",
         f"| Corte (nº 500) | {fes(cur[-1]['stars'])} estrellas, [{cur[-1]['full_name']}]({cur[-1]['url']}) |",
         f"| Creados en {year} | {new_year} |", ""]
    mv = {}
    if prev:
        e, x, rn, moves = diff(cur, prev)
        mv = {key(m): m for m in moves}
        gain = sorted(moves, key=lambda r: (-r["d_stars"], r["rank"]))[:5]
        L += ["## Qué ha cambiado", "", f"Comparado con {prev_date}.", "",
              "- **Entran:** " + (", ".join(f"{link(r)} (nº {r['rank']})" for r in e) or "nadie"),
              "- **Salen:** " + (", ".join(f"{link(r)} (era nº {r['rank']})" for r in x) or "nadie"),
              "- **Más estrellas ganadas:** " + ", ".join(f"{link(r)} +{fes(r['d_stars'])}" for r in gain), ""]
    L += ["## Ranking completo", "",
          "La tabla completa (los 500) está en el [README en inglés](README.md#most-starred-github-repos-full-ranking). Aquí, los 100 primeros.", "",
          "Leyenda: **Δ** = cuánto sube (▲) o baja (▼) en el ranking desde ayer · **Δ estrellas** = estrellas ganadas (▲) o perdidas (▼) desde ayer · «new» = nuevo en el ranking · 📦 = repo archivado. Pasa el ratón por un repo para ver su descripción.", "",
          "| # | Δ | Repo | Estrellas | Δ est. | Lenguaje |",
          "|---:|:--:|---|---:|---:|---|"]
    for r in cur[:100]:
        m = mv.get(key(r))
        d = arrow(m["d_rank"]) if m else ("new" if prev else "")
        ds = arrow(m["d_stars"]) if m else ""
        name = link_with_desc(r) + (" 📦" if r["archived"] else "")
        L.append(f"| {r['rank']} | {d} | {name} | {fes(r['stars'])} | {ds} | {r['language']} |")
    L += ["", "📦 = repo archivado. Δ se compara con la foto anterior.", ""]
    L += ["", "## Preguntas frecuentes", "",
          "### ¿Cuáles son los repositorios de GitHub con más estrellas?", "",
          f"El {today}: " + ", ".join(f"{r['full_name']} ({fes(r['stars'])} estrellas)" for r in cur[:3]) + ".", "",
          "### ¿Cuántas estrellas hacen falta para entrar en el top 500?", "",
          f"El {today}, al menos {fes(cur[-1]['stars'])}.", "",
          "### ¿Cómo se calcula?", "",
          "Por estrellas totales con la API de búsqueda de GitHub. Una GitHub Action lo ejecuta cada día a las 03:17 UTC y guarda la foto del día en `data/`.", "",
          "### ¿Las estrellas miden calidad?", "",
          "No. Miden atención. Un repo archivado conserva sus estrellas; el índice los marca.", "",
          "## Familia Fluye", ""] + FAMILY_ES + ["- Sigue las novedades en [X](https://x.com/fluyeporlaweb) y [Telegram](https://t.me/fluyeporlaweb) (+1.900 miembros).\n- Explora el directorio curado de herramientas IA, repos open source y agentes en [fluyeporlaweb.com](https://fluyeporlaweb.com/?src=github).\n- Envía una herramienta o repo en [fluyeporlaweb.com/enviar](https://fluyeporlaweb.com/enviar/?src=github) (cola gratuita para open source, 100 % async).\n- Recursos relacionados: explora el [directorio curado de repositorios open source](https://fluyeporlaweb.com/repos/?src=github), revisado a mano más allá de las estrellas.", ""]
    return "\n".join(L)


def render_llms(cur, today, hist):
    base = f"https://github.com/{REPO}"
    L = ["# GH500 Index", "",
         f"> The 500 most-starred repositories on GitHub, ranked every day by a GitHub Action, with entries, exits and an index level (base 100 on {hist[0]['date']}). Last update: {today}.", "",
         "Maintainer: fluyeporlaweb (https://x.com/fluyeporlaweb). Collaborations: fluyeporlaweb@gmail.com.",
         f"License: MIT ({base}/blob/main/LICENSE).", f"Repository: {base}", "",
         "## Data", "", f"- Latest ranking (JSON): {base}/blob/main/data/latest.json", f"- Daily CSVs and history: {base}/tree/main/data", f"- Changelog: {base}/blob/main/CHANGELOG.md", "",
         f"## Top 20 on {today}", ""]
    L += [f"{r['rank']}. {r['full_name']}: {fmt(r['stars'])} stars ({r['url']})" for r in cur[:20]]
    L += ["", "## FAQ", "",
          f"Most starred GitHub repository on {today}: {cur[0]['full_name']} ({fmt(cur[0]['stars'])} stars).",
          f"Stars needed for the top 500 on {today}: {fmt(cur[-1]['stars'])}.",
          "Method: GitHub Search API, sorted by stars; renames are tracked by numeric repo id.", ""]
    return "\n".join(L)


def render_changelog(data_dir):
    days = snapshots(data_dir)
    sections = []
    prev = None
    for d in days:
        cur = read_csv(os.path.join(data_dir, d + ".csv"))
        if prev is None:
            sections.append(f"## {d}\n\n- Initial snapshot: {len(cur)} repositories, from {link(cur[0])} (#1) to {link(cur[-1])} (#{cur[-1]['rank']}, {fmt(cur[-1]['stars'])} stars).\n")
        else:
            e, x, rn, _ = diff(cur, prev)
            lines = [f"- In: " + (", ".join(f"{link(r)} (#{r['rank']})" for r in e) or "none"),
                     f"- Out: " + (", ".join(f"{link(r)} (was #{r['rank']})" for r in x) or "none")]
            if rn:
                lines.append("- Renamed: " + ", ".join(f"{a['full_name']} → {link(b)}" for a, b in rn))
            sections.append(f"## {d}\n\n" + "\n".join(lines) + "\n")
        prev = cur
    return "# Changelog\n\nEntries, exits and renames of the GH500 Index, newest first. Rebuilt from the daily CSVs in `data/`.\n\n" + "\n".join(reversed(sections))


def posts(cur, today, prev, hist):
    year = today[:4]
    new_year = sum(r["created_at"].startswith(year) for r in cur)
    repo_url = f"https://github.com/{REPO}"
    if not prev:
        top = cur[0]
        en = (f"GH500 Index is live: the 500 most-starred repos on GitHub, updated every day, with who gets in and who drops out.\n\n"
              f"Today: #1 is {top['full_name']} with {fmt(top['stars'])} stars. The cut-off for #500 is {fmt(cur[-1]['stars'])}. "
              f"{new_year} of the 500 were created in {year}.\n\nOpen data (CSV/JSON): {repo_url}\n")
        es = (f"gh500 index ya está en marcha: los 500 repos con más estrellas de github, actualizados cada día, con lo que entra y lo que sale.\n\n"
              f"hoy: el nº 1 es {top['full_name']} con {fmt(top['stars']).replace(",", ".")} estrellas. para entrar hay que pasar de {fmt(cur[-1]['stars']).replace(",", ".")}. "
              f"{new_year} de los 500 nacieron en {year}.\n\ndatos abiertos (csv/json): {repo_url}\n")
        return en, es
    e, x, rn, moves = diff(cur, prev)
    top = max(moves, key=lambda r: (r["d_stars"], -r["rank"]))
    ins_en = ", ".join(f"{r['full_name']} (#{r['rank']})" for r in e) or "nobody"
    outs = ", ".join(r["full_name"] for r in x) or "nobody"
    en = (f"GH500 · {today}\n\nIN: {ins_en}\nOUT: {outs}\nMost stars today: {top['full_name']} +{fmt(top['d_stars'])}\n\nFull list: {repo_url}\n")
    fmt_es = lambda n: fmt(n).replace(",", ".")
    ins_es = ", ".join(f"{r['full_name']} (nº {r['rank']})" for r in e) or "nadie"
    outs_es = ", ".join(r["full_name"] for r in x) or "nadie"
    es = (f"gh500 · {today}\n\nentra: {ins_es}\nsale: {outs_es}\nmás estrellas hoy: {top['full_name']} +{fmt_es(top['d_stars'])}\n\nla lista completa: {repo_url}\n")
    return en, es


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--root", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--from-file", help="read a ranking JSON instead of calling the API (tests)")
    a = ap.parse_args()
    today = a.date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    data_dir = os.path.join(a.root, "data")
    os.makedirs(data_dir, exist_ok=True)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    cur = rank(json.load(open(a.from_file))["repos"])[:a.n] if a.from_file else fetch_top(a.n, token)
    if len(cur) < a.n:
        raise SystemExit("only %d repos returned, expected %d: not writing a partial snapshot" % (len(cur), a.n))
    earlier = [d for d in snapshots(data_dir) if d < today]
    prev = read_csv(os.path.join(data_dir, earlier[-1] + ".csv")) if earlier else None
    prev_date = earlier[-1] if earlier else None
    write_csv(os.path.join(data_dir, today + ".csv"), cur)
    json.dump({"date": today, "n": len(cur), "repos": cur}, open(os.path.join(data_dir, "latest.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    hist = update_history(data_dir, today, cur)
    open(os.path.join(a.root, "README.md"), "w", encoding="utf-8").write(render_readme(cur, today, prev, prev_date, hist))
    open(os.path.join(a.root, "README.es.md"), "w", encoding="utf-8").write(render_readme_es(cur, today, prev, prev_date, hist))
    open(os.path.join(a.root, "llms.txt"), "w", encoding="utf-8").write(render_llms(cur, today, hist))
    open(os.path.join(a.root, "CHANGELOG.md"), "w", encoding="utf-8").write(render_changelog(data_dir))
    en, es = posts(cur, today, prev, hist)
    open(os.path.join(a.root, "post_x.txt"), "w", encoding="utf-8").write(en)
    open(os.path.join(a.root, "post_x_es.txt"), "w", encoding="utf-8").write(es)
    print("ok", today, len(cur), "repos; previous:", prev_date)


if __name__ == "__main__":
    main()
