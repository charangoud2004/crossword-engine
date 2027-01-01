"""Gets one day's news from the Guardian and saves it, so reruns use the same articles.

Try it:  python news.py 2026-12-30
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
CACHE = HERE / "data" / "news"
API = "https://content.guardianapis.com/search"
SECTIONS = {
    "sports": "sport|football",
    "entertainment": "film|music|tv-and-radio|stage|culture",
    "current_affairs": "politics|business|technology|world|uk-news",
}
PER_TOPIC = 6
MIN_BODY = 600  # characters; skips picture posts and stubs
READ = 1300  # characters of each article that the creator and the player both read (Groq's free limits are small)
SKIP_TONES = {"tone/letters", "tone/comment", "tone/obituaries", "tone/recipes"}


def load_env(path=HERE / ".env"):
    """Read KEY=value lines from .env without overriding real environment variables."""
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def get_json(params):
    try:
        with urllib.request.urlopen(f"{API}?{urllib.parse.urlencode(params)}", timeout=30) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as err:
        # Raise without the URL, because the URL contains the key.
        raise SystemExit(f"Guardian API error {err.code}: check GUARDIAN_API_KEY in .env") from None


def tones(item):
    return {tag["id"] for tag in item.get("tags", [])}


def reading(article):
    """The opening of the article, cut at the end of a sentence."""
    body = " ".join(article["body"].split())
    if len(body) <= READ:
        return body
    return body[:body.rfind(". ", 0, READ) + 1] or body[:READ]


def fetch(day):
    """Articles published on `day` (YYYY-MM-DD), from the saved copy if there is one."""
    saved = CACHE / f"{day}.json"
    if saved.exists():
        return json.loads(saved.read_text(encoding="utf-8"))
    load_env()
    key = os.environ.get("GUARDIAN_API_KEY")
    if not key:
        raise SystemExit("GUARDIAN_API_KEY is missing. Copy .env.example to .env and fill it in.")
    articles = []
    for topic, sections in SECTIONS.items():
        reply = get_json({
            "section": sections, "type": "article", "from-date": day, "to-date": day,
            "use-date": "published", "page-size": 50, "show-fields": "bodyText", "show-tags": "tone", "api-key": key,
        })
        # Proper news stories first, then features and reviews; readers' letters and opinion are left out.
        results = sorted(reply["response"]["results"], key=lambda item: "tone/news" not in tones(item))
        good = [
            {
                "topic": topic,
                "title": item["webTitle"],
                "url": item["webUrl"],
                "published_date": item["webPublicationDate"][:10],
                "body": item["fields"]["bodyText"],
            }
            for item in results
            if not tones(item) & SKIP_TONES and item["webPublicationDate"][:10] == day and len(item.get("fields", {}).get("bodyText", "")) >= MIN_BODY
        ]
        if len(good) < 3:
            raise SystemExit(f"Only {len(good)} usable {topic} articles on {day}; pick another day.")
        articles += good[:PER_TOPIC]
    CACHE.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(articles, indent=2, ensure_ascii=False), encoding="utf-8")
    return articles


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for a in fetch(sys.argv[1]):
        print(f"{a['topic']:16} {len(a['body']):6} chars  {a['title']}")
