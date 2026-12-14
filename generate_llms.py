"""Generate the AI:AT llms.txt service catalogue.

Drafts one Markdown file per service from ai-at.eu with Firecrawl, and builds llms.txt from the
reviewed service files and llms-template.txt. See README.md for the workflow.
"""

import os
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import load_dotenv
from firecrawl import Firecrawl

load_dotenv()

# --- Settings -----------------------------------------------------------------

# True: scrape service pages that don't have a .md file yet and write drafts (uses Firecrawl credits).
# False: only rebuild llms.txt from the existing .md files and the template.
SCRAPE = True
# Only used with SCRAPE = True. True also rescrapes services that already have a file and writes
# <name>.neu.md next to it, to compare against the current web page.
RESCRAPE_EXISTING = False

SITE_URL = "https://ai-at.eu"
MD_BASE_URL = f"{SITE_URL}/llms/services/"

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "llms-output-en"      # mirrors the website: upload its contents to the site root
MD_DIR = OUT_DIR / "llms" / "services"
TEMPLATE = BASE_DIR / "llms-template.txt"  # the full llms.txt, with {{SERVICES}} where the service list goes
PLACEHOLDER = "{{SERVICES}}"

SERVICES_PREFIX = "/en/services/"
# Service pages to leave out, including their sub-pages, e.g. "/en/services/trustworthy-ai/copyright-law"
EXCLUDE = ()
# Services whose page lives outside /en/services/: (page URL, file name, name or None to take it from the page)
EXTRA_SERVICES = [
    ("https://ai-at.eu/en/ecosystem", "community-ecosystem-services", "Community & Ecosystem Services"),
]
# Services without a web page of their own: (file name, name). They get an empty template to write by hand.
MANUAL_SERVICES = [
    ("ai-data-implementation", "AI & Data Implementation"),
    ("ai-adoption-innovation-services", "AI Adoption & Innovation Services"),
    ("learning-skill-development", "Learning & Skill Development"),
]
# Order of services in llms.txt, by file name without .md. Files not listed here follow alphabetically.
ORDER = [
    "ai-advisory-orientation",
    "exclusive-access-to-the-european-hpc-infrastructure",
    "ai-data-implementation",
    "ai-adoption-innovation-services",
    "community-ecosystem-services",
    "learning-skill-development",
    "trustworthy-ai",
    "trustworthy-ai-copyright-law",
    "trustworthy-ai-transparency",
    "trustworthy-ai-ethics-check-list",
    "bundles",
    "bundles-start-ai",
    "bundles-build-ai",
    "bundles-scale-ai",
    "start-build-scale-track",
    "executive-track",
    "executive-track-women-in-leadership",
]

# --- Internals ----------------------------------------------------------------

SKIP_EXT = (".xml", ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".zip", ".json", ".txt")
MISSING = "_Not stated on the web page – please add._"
DRAFT_MARK = "<!-- DRAFT"

FACTS_FORMAT = {
    "type": "json",
    "prompt": (
        "Extract the key facts about the service described on this page. "
        "Use only information stated on the page and write in English. "
        "Do not invent anything: if the page does not say, leave the field empty."
    ),
    "schema": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Official name of the service."},
            "short_description": {"type": "string", "description": "One sentence, at most 20 words: what the service offers and for whom."},
            "summary": {"type": "string", "description": "Two to three sentences: what the service is and what problem it solves."},
            "audience": {"type": "string", "description": "Who it is for."},
            "eligibility": {"type": "string", "description": "Conditions for participation or access."},
            "how_to_apply": {"type": "string", "description": "How to apply, register or get started."},
            "costs": {"type": "string"},
            "contact": {"type": "string", "description": "Contact person, email or contact form."},
            "what_you_get": {"type": "array", "items": {"type": "string"}, "description": "What participants concretely receive."},
        },
        "required": ["name", "short_description"],
    },
}

UI_NOISE = re.compile(
    r"^\s*([^→\n]{0,40}→|.*↗|To the registration|Go to registration|Read more.*|Show all|Choose a date.*"
    r"|See the agenda|Opens .* in a new tab\.?|Next page|- \d+|- …|AI:AT|ENGLISH|DEUTSCH|TRAINING|WEBINAR"
    r"|COURSE|ONLINE \(Zoom\)|### Newsletteranmeldung / Subscription|### View Details|Website( LinkedIn)?( Email)?"
    r"|Start AI\s*→\s*Build AI\s*→\s*Scale AI.*|Copyright Law\s*→.*)\s*$"
)


def normalize(url):
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path.rstrip("/") or "/", "", ""))


def is_service_page(url):
    path = urlsplit(url).path.lower().rstrip("/")
    if not path.startswith(SERVICES_PREFIX) or path.endswith(SKIP_EXT):
        return False
    return not any(path == e.rstrip("/") or path.startswith(e.rstrip("/") + "/") for e in EXCLUDE)


def slug_for(url):
    path = urlsplit(url).path.strip("/")
    return path[len(SERVICES_PREFIX.strip("/")) + 1:].replace("/", "-")


def clean(md):
    md = re.sub(r"\[(Zum Inhalt springen|Skip to content)\]\([^)]*\)[^\n]*", "", md)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)       # images
    md = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md)   # [text](url) -> text
    md = re.sub(r"\\\\\n", "\n", md)                   # line-break artifacts in cards
    md = "\n".join(l for l in md.splitlines() if not UI_NOISE.match(l))
    md = re.sub(r"[ \t]*→[ \t]*$", "", md, flags=re.M)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def fill(value):
    text = (value or "").strip()
    return text or MISSING


def service_md(name, facts, page_url, details):
    lines = [
        f"{DRAFT_MARK} from {date.today().isoformat()}, generated from {page_url or 'no web page'}. "
        "To be reviewed and completed by the service owner; then delete this line. -->",
        "",
        f"# {name}",
        "",
        f"> {fill(facts.get('short_description'))}",
        "",
    ]
    if (facts.get("summary") or "").strip():
        lines += [facts["summary"].strip(), ""]
    if page_url:
        lines += [f"Web page: {page_url}", ""]
    for heading, key in (("Audience", "audience"), ("Eligibility", "eligibility"),
                         ("How to apply", "how_to_apply"), ("Costs", "costs"), ("Contact", "contact")):
        lines += [f"## {heading}", "", fill(facts.get(key)), ""]
    items = [i.strip() for i in (facts.get("what_you_get") or []) if i and i.strip()]
    lines += ["## What you get", ""] + ([f"- {i}" for i in items] or [MISSING]) + [""]
    if details:
        lines += ["## Details from the web page", "", details, ""]
    return "\n".join(lines)


def write_draft(slug, text):
    path = MD_DIR / f"{slug}.md"
    if path.exists():
        path = MD_DIR / f"{slug}.neu.md"
        print(f"  {slug}.md already exists -> wrote {path.name} to compare instead")
    else:
        print(f"  wrote {path.name}")
    path.write_text(text, encoding="utf-8")


def draft_services():
    if not os.environ.get("FIRECRAWL_API_KEY"):
        raise SystemExit("FIRECRAWL_API_KEY is not set. Copy .env.example to .env and add your key.")
    app = Firecrawl()

    links = app.map(SITE_URL, limit=1000, include_subdomains=False).links
    services, seen = [], set()
    for link in links:
        if is_service_page(link.url) and normalize(link.url) not in seen:
            seen.add(normalize(link.url))
            services.append((link.url, link.title, slug_for(link.url), None))
    for url, slug, name in EXTRA_SERVICES:
        if normalize(url) not in seen:
            seen.add(normalize(url))
            services.append((url, None, slug, name))

    print(f"Found {len(services)} service pages:")
    for url, _, slug, _ in services:
        print(f"   {url} -> {slug}.md")

    if not RESCRAPE_EXISTING:
        services = [s for s in services if not (MD_DIR / f"{s[2]}.md").exists()]
    print(f"Scraping {len(services)} of them")

    docs = []
    if services:
        docs = app.batch_scrape(
            [url for url, _, _, _ in services],
            formats=["markdown", FACTS_FORMAT],
            only_main_content=True,
            exclude_tags=["nav", "header", "footer", "aside", "form", "script", "style"],
        ).data
    by_url = {normalize(d.metadata.source_url): d for d in docs if d.metadata and d.metadata.source_url}

    MD_DIR.mkdir(parents=True, exist_ok=True)
    print("Drafts:")
    for url, title, slug, fixed_name in services:
        doc = by_url.get(normalize(url))
        if doc is None or (doc.metadata.status_code and doc.metadata.status_code >= 400):
            print(f"  could not scrape {url}, skipped")
            continue
        facts = doc.json if isinstance(doc.json, dict) else {}
        name = fixed_name or facts.get("name") or (doc.metadata.title or title or slug).split(" | ")[0]
        write_draft(slug, service_md(name, facts, url, clean(doc.markdown or "")))
    for slug, name in MANUAL_SERVICES:
        if not (MD_DIR / f"{slug}.md").exists():
            write_draft(slug, service_md(name, {}, None, ""))


def build_index():
    if not TEMPLATE.exists():
        raise SystemExit(f"{TEMPLATE.name} not found next to the script.")
    template = TEMPLATE.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise SystemExit(f"{TEMPLATE.name} has no {PLACEHOLDER} line where the service list should go.")
    if "Ã" in template:
        print(f"Warning: {TEMPLATE.name} contains garbled umlauts (e.g. 'Ã¼' instead of 'ü'). "
              "Fix them before publishing.")

    files = [p for p in MD_DIR.glob("*.md") if not p.name.endswith(".neu.md")]
    rank = {slug: i for i, slug in enumerate(ORDER)}
    files.sort(key=lambda p: (rank.get(p.stem, len(ORDER)), p.stem))

    entries, drafts, incomplete = [], [], []
    for p in files:
        text = p.read_text(encoding="utf-8")
        lines = text.splitlines()
        name = next((l[2:].strip() for l in lines if l.startswith("# ")), p.stem)
        desc = next((l[2:].strip() for l in lines if l.startswith("> ")), "")
        if desc == MISSING:
            desc = ""
        entries.append(f"- [{name}]({MD_BASE_URL}{p.name})" + (f": {desc}" if desc else ""))
        if DRAFT_MARK in text:
            drafts.append(p.name)
        if MISSING in text:
            incomplete.append(p.name)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "llms.txt").write_text(template.replace(PLACEHOLDER, "\n".join(entries)), encoding="utf-8")
    print(f"Saved {(OUT_DIR / 'llms.txt').relative_to(BASE_DIR)} with {len(entries)} services")

    unlisted = [p.stem for p in files if p.stem not in rank]
    if unlisted:
        print("Not in ORDER (listed at the end):", ", ".join(unlisted))
    if drafts:
        print("Not reviewed yet (still marked DRAFT):", ", ".join(drafts))
    if incomplete:
        print("Still contain 'please add' placeholders:", ", ".join(incomplete))


if __name__ == "__main__":
    if SCRAPE:
        draft_services()
    build_index()