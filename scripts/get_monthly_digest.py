#!/usr/bin/env python3
"""
Build a curated digest of German and Berlin news from the last 45 days.

Run via `mise monthly-digest` so OPENAI_API_KEY and the venv are loaded.

Flags:
    --no-ai           Skip the OpenAI classifier. Print the deduped list only.
    --output <path>   Write to a specific file instead of the default.
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from openai import OpenAI
from rapidfuzz import fuzz


FEEDS: tuple[tuple[str, str], ...] = (
    # Existing feeds
    ("iamexpat", "https://www.iamexpat.de/rss/news-germany"),
    ("gesetze", "https://www.gesetze-im-internet.de/aktuDienst-rss-feed.xml"),
    ("buzer", "https://www.buzer.de/gesetze_feed.xml"),
    ("events-weekly", "https://www.berlineventsweekly.com/feed"),
    ("berlin-life", "https://theberlinlife.substack.com/feed"),
    ("20percent", "http://www.20percent.berlin/feed"),
    # English-language German news
    ("dw-ger", "https://rss.dw.com/rdf/rss-en-ger"),
    ("thelocal-de", "https://feeds.thelocal.com/rss/de"),
    ("thelocal-berlin", "https://feeds.thelocal.com/rss/de/berlin"),
    ("deutschland-de", "https://www.deutschland.de/en/feed-news/rss.xml"),
    # Berlin news
    ("tagesspiegel", "https://www.tagesspiegel.de/contentexport/feed/home"),
    ("checkpoint", "https://checkpoint.tagesspiegel.de/feed"),
    ("morgenpost", "https://www.morgenpost.de/rss"),
    ("berliner-zeitung", "https://www.berliner-zeitung.de/feed.xml"),
    ("tip-berlin", "https://www.tip-berlin.de/feed/"),
    ("taz", "https://taz.de/!p4608;rss/"),
    ("berliner-abendblatt", "https://berliner-abendblatt.de/feed"),
    ("berliner-woche", "https://www.berliner-woche.de/rss"),
    ("entwicklungsstadt", "https://entwicklungsstadt.de/feed/"),
    ("berlinspectator", "https://berlinspectator.com/feed/"),
    ("qiez", "https://www.qiez.de/feed/"),
    # German national news
    ("tagesschau", "https://www.tagesschau.de/xml/rss2/"),
    ("spiegel", "https://www.spiegel.de/schlagzeilen/index.rss"),
    ("zeit", "https://newsfeed.zeit.de/index"),
    ("faz", "https://www.faz.net/rss/aktuell/"),
    ("sz", "https://rss.sueddeutsche.de/rss/Alles"),
    ("welt", "https://www.welt.de/feeds/latest.rss"),
    ("stern", "https://www.stern.de/feed/standard/all/"),
    ("focus", "https://rss.focus.de/"),
    ("fr", "https://www.fr.de/rssfeed.rdf"),
    ("merkur", "https://www.merkur.de/rssfeed.rdf"),
    ("augsburger-allgemeine", "https://www.augsburger-allgemeine.de/rss/"),
    ("abendblatt", "https://www.abendblatt.de/rss"),
    ("t-online", "https://feeds.t-online.de/rss/nachrichten"),
    ("n-tv", "https://www.n-tv.de/rss"),
    ("handelsblatt", "https://www.handelsblatt.com/contentexport/feed/schlagzeilen"),
    ("wiwo", "https://feeds.cms.wiwo.de/rss/schlagzeilen"),
    ("manager-magazin", "https://www.manager-magazin.de/news/index.rss"),
    ("jungle-world", "https://jungle.world/rss.xml"),
    ("netzpolitik", "https://netzpolitik.org/feed/"),
    # rbb24 by section
    ("rbb24-aktuell", "https://www.rbb24.de/aktuell/index.xml/feed=rss.xml"),
    ("rbb24-politik", "https://www.rbb24.de/politik/index.xml/feed=rss.xml"),
    ("rbb24-wirtschaft", "https://www.rbb24.de/wirtschaft/index.xml/feed=rss.xml"),
    # Public broadcasters
    ("zdf", "https://www.zdfheute.de/rss/zdf/nachrichten"),
    ("zdf-politik", "https://www.zdfheute.de/rss/zdf/nachrichten/politik"),
    ("dlf", "https://www.deutschlandfunk.de/nachrichten-100.rss"),
    # Berlin lifestyle
    ("mitvergnuegen", "https://mitvergnuegen.com/feed/"),
    # Berlin government
    (
        "lea",
        "https://www.berlin.de/einwanderung/ueber-uns/aktuelles/index.php/rss",
    ),
    (
        "senat",
        "https://www.berlin.de/presse/pressemitteilungen/index/feed"
        "?startdate={start_date}&enddate={end_date}"
        "&alle-senatsverwaltungen=on"
        "&institutions%5B%5D=Presse-+und+Informationsamt+des+Landes+Berlin"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Bildung%2C+Jugend+und+Familie"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Finanzen"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Inneres+und+Sport"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Arbeit%2C+Soziales%2C+Gleichstellung%2C+Integration%2C+Vielfalt+und+Antidiskriminierung"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Justiz+und+Verbraucherschutz"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Kultur+und+Gesellschaftlichen+Zusammenhalt"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Stadtentwicklung%2C+Bauen+und+Wohnen"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Mobilit%C3%A4t%2C+Verkehr%2C+Klimaschutz+und+Umwelt"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Wirtschaft%2C+Energie+und+Betriebe"
        "&institutions%5B%5D=Senatsverwaltung+f%C3%BCr+Wissenschaft%2C+Gesundheit+und+Pflege"
        "&alle-bezirksamt=on"
        "&institutions%5B%5D=Bezirksamt+Charlottenburg-Wilmersdorf"
        "&institutions%5B%5D=Bezirksamt+Friedrichshain-Kreuzberg"
        "&institutions%5B%5D=Bezirksamt+Lichtenberg"
        "&institutions%5B%5D=Bezirksamt+Marzahn-Hellersdorf"
        "&institutions%5B%5D=Bezirksamt+Mitte"
        "&institutions%5B%5D=Bezirksamt+Neuk%C3%B6lln"
        "&institutions%5B%5D=Bezirksamt+Pankow"
        "&institutions%5B%5D=Bezirksamt+Reinickendorf"
        "&institutions%5B%5D=Bezirksamt+Spandau"
        "&institutions%5B%5D=Bezirksamt+Steglitz-Zehlendorf"
        "&institutions%5B%5D=Bezirksamt+Tempelhof-Sch%C3%B6neberg"
        "&institutions%5B%5D=Bezirksamt+Treptow-K%C3%B6penick"
        "&alle-justiz=on"
        "&institutions%5B%5D=Polizei+Berlin"
        "&institutions%5B%5D=Kammergericht+Berlin"
        "&institutions%5B%5D=Landesarbeitsgericht+%2F+Arbeitsgericht"
        "&institutions%5B%5D=Oberverwaltungsgericht+Berlin-Brandenburg"
        "&institutions%5B%5D=Sozialgericht+Berlin"
        "&institutions%5B%5D=Strafverfolgungsbeh%C3%B6rden+%2F+General-%2C+Staats-+und+Amtsanwaltschaften"
        "&institutions%5B%5D=Verfassungsgerichtshof+des+Landes+Berlin"
        "&institutions%5B%5D=Verwaltungsgericht+Berlin"
        "&alle-landesbeauftragte=on"
        "&institutions%5B%5D=Beauftragte+des+Senats+f%C3%BCr+Integration+und+Migration"
        "&institutions%5B%5D=Beauftragter+zur+Aufarbeitung+der+SED-Diktatur"
        "&institutions%5B%5D=B%C3%BCrger-+und+Polizeibeauftragter+des+Landes+Berlin"
        "&institutions%5B%5D=Pflegebeauftragte+des+Landes+Berlin"
        "&institutions%5B%5D=Landestierschutzbeauftragte"
        "&institutions%5B%5D=Landeswahlleitung"
        "&institutions%5B%5D=Berliner+Jobcenter"
        "&institutions%5B%5D=Haupt-Jugend-+und+Auszubildendenvertretung"
        "&institutions%5B%5D=Landesamt+f%C3%BCr+Einwanderung"
        "&institutions%5B%5D=Landesamt+f%C3%BCr+Fl%C3%BCchtlingsangelegenheiten+und+Unterbringung"
        "&institutions%5B%5D=Landesamt+f%C3%BCr+Gesundheit+und+Soziales"
        "&institutions%5B%5D=Landesdenkmalamt"
        "&institutions%5B%5D=Rechnungshof+von+Berlin"
        "&institutions%5B%5D=Ehemalige+Beh%C3%B6rden"
        "&bt=",
    ),
)

SOURCE_LABELS: dict[str, str] = {
    "20percent": "20% Berlin, weekly Berlin news roundup",
    "abendblatt": "Hamburger Abendblatt, Hamburg regional daily",
    "augsburger-allgemeine": "Augsburger Allgemeine, regional daily in Bavaria/Swabia",
    "berlin-life": "The Berlin Life, expat newsletter",
    "berliner-abendblatt": "Berliner Abendblatt, free Berlin weekly",
    "berliner-woche": "Berliner Woche, Berlin neighbourhood weekly",
    "berliner-zeitung": "Berliner Zeitung, Berlin daily newspaper",
    "berlinspectator": "Berlin Spectator, English-language Berlin blog",
    "buzer": "buzer.de, German law tracker",
    "checkpoint": "Tagesspiegel Checkpoint, Berlin politics newsletter",
    "deutschland-de": "deutschland.de, German government portal in English",
    "dlf": "Deutschlandfunk, national public radio news",
    "dw-ger": "Deutsche Welle Germany section, in English",
    "entwicklungsstadt": "Entwicklungsstadt Berlin, urban development blog",
    "events-weekly": "Berlin Events Weekly, weekly event roundup",
    "faz": "Frankfurter Allgemeine Zeitung, conservative national daily",
    "focus": "Focus, national weekly magazine",
    "fr": "Frankfurter Rundschau, centre-left national daily",
    "gesetze": "Bundesgesetzblatt, federal law gazette",
    "handelsblatt": "Handelsblatt, national business daily",
    "iamexpat": "IamExpat, English news for expats in Germany",
    "jungle-world": "Jungle World, left-wing weekly newspaper",
    "lea": "LEA, Berlin immigration office announcements",
    "manager-magazin": "Manager Magazin, national business monthly",
    "merkur": "Münchner Merkur, regional daily in Bavaria",
    "mitvergnuegen": "Mit Vergnügen, Berlin lifestyle and food",
    "morgenpost": "Berliner Morgenpost, Berlin daily newspaper",
    "n-tv": "n-tv, national news TV channel",
    "netzpolitik": "netzpolitik.org, digital rights and tech policy blog",
    "qiez": "QIEZ, Berlin city magazine",
    "rbb24-aktuell": "rbb24, Berlin-Brandenburg public broadcaster, breaking news",
    "rbb24-politik": "rbb24 Politics, Berlin-Brandenburg public broadcaster",
    "rbb24-wirtschaft": "rbb24 Business, Berlin-Brandenburg public broadcaster",
    "senat": "Berlin Senate and borough offices, press releases",
    "spiegel": "Der Spiegel, national weekly magazine",
    "stern": "Stern, national weekly magazine",
    "sz": "Süddeutsche Zeitung, centre-left national daily",
    "t-online": "t-online, national online news portal",
    "tagesschau": "Tagesschau, national public TV news",
    "tagesspiegel": "Der Tagesspiegel, Berlin daily newspaper",
    "taz": "taz, left-wing national daily newspaper",
    "thelocal-berlin": "The Local Berlin, news about Berlin",
    "thelocal-de": "The Local Germany, news about Germany",
    "tip-berlin": "tip Berlin, Berlin city magazine",
    "welt": "Die Welt, conservative national daily",
    "wiwo": "WirtschaftsWoche, national business weekly",
    "zdf": "ZDF, national public TV news",
    "zdf-politik": "ZDF Politics, national public TV",
    "zeit": "Die Zeit, national weekly newspaper",
}

USER_AGENT = "Mozilla/5.0 (All About Berlin monthly digest research; contact@allaboutberlin.com)"
TIMEOUT = 15
FEED_FETCH_WORKERS = 10
WINDOW_DAYS = 45
FUZZY_MATCH_THRESHOLD = 85

OPENAI_MODEL = "gpt-5-mini"
CLASSIFY_BATCH_SIZE = 30
CLASSIFY_WORKERS = 4

STATUSES = ("in_effect", "upcoming", "not_confirmed")
STATUS_HEADINGS = {
    "in_effect": "Changes in effect",
    "upcoming": "Upcoming changes",
    "not_confirmed": "Not confirmed",
}


@dataclass
class Headline:
    date: dt.date
    source: str
    title: str
    url: str


@dataclass
class DedupedHeadline:
    date: dt.date
    title: str
    sources: list[tuple[str, str]]


@dataclass
class ClassifiedHeadline:
    date: dt.date
    title: str
    summary: str
    status: str
    sources: list[tuple[str, str]]


@dataclass
class FeedResult:
    source: str
    url: str
    headlines: list[Headline] = field(default_factory=list)
    total_entries: int = 0
    error: str | None = None


def build_feed_url(url_template: str, window_start: dt.date, window_end: dt.date) -> str:
    return url_template.format_map(
        {
            "start_date": window_start.strftime("%d.%m.%Y"),
            "end_date": window_end.strftime("%d.%m.%Y"),
        }
    )


def clean_text(element) -> str:
    if element is None:
        return ""
    text = html.unescape(element.get_text(strip=True))
    return " ".join(text.split())


def parse_entry_date(entry) -> dt.date | None:
    for tag_name in ("pubDate", "dc:date", "published", "updated"):
        tag = entry.find(tag_name)
        if tag is None:
            continue
        text = tag.get_text(strip=True)
        if not text:
            continue
        try:
            return parsedate_to_datetime(text).date()
        except (TypeError, ValueError):
            pass
        try:
            return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except ValueError:
            pass
    return None


def parse_entry_link(entry) -> str:
    for link_tag in entry.find_all("link"):
        rel = link_tag.get("rel")
        if rel not in (None, "alternate"):
            continue
        href = link_tag.get("href") or link_tag.get_text(strip=True)
        if href:
            return href
    return ""


def fetch_feed(
    source: str,
    url_template: str,
    window_start: dt.date,
    window_end: dt.date,
) -> FeedResult:
    url = build_feed_url(url_template, window_start, window_end)
    try:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as error:
        return FeedResult(source=source, url=url, error=f"fetch failed: {error}")

    soup = BeautifulSoup(response.content, "xml")
    entries = soup.find_all("item") or soup.find_all("entry")
    total_entries = len(entries)
    headlines: list[Headline] = []
    for entry in entries:
        date = parse_entry_date(entry)
        if date is None or not (window_start <= date <= window_end):
            continue
        title = clean_text(entry.find("title"))
        link = parse_entry_link(entry)
        if title and link:
            headlines.append(Headline(date=date, source=source, title=title, url=link))

    error = None if total_entries > 0 else "no entries parsed"
    return FeedResult(source=source, url=url, headlines=headlines, total_entries=total_entries, error=error)


def fetch_all_feeds(
    window_start: dt.date,
    window_end: dt.date,
) -> tuple[list[Headline], list[FeedResult]]:
    all_headlines: list[Headline] = []
    failed_feeds: list[FeedResult] = []
    total_feeds = len(FEEDS)
    feeds_done = 0

    with ThreadPoolExecutor(max_workers=FEED_FETCH_WORKERS) as pool:
        futures = {pool.submit(fetch_feed, source, url, window_start, window_end): source for source, url in FEEDS}
        for future in as_completed(futures):
            result = future.result()
            feeds_done += 1
            if result.error:
                failed_feeds.append(result)
                print(
                    f"  [{feeds_done:2d}/{total_feeds}] {result.source}: FAILED ({result.error})",
                    file=sys.stderr,
                    flush=True,
                )
            else:
                all_headlines.extend(result.headlines)
                print(
                    f"  [{feeds_done:2d}/{total_feeds}] {result.source}: {len(result.headlines)} headlines (of {result.total_entries})",
                    file=sys.stderr,
                    flush=True,
                )

    return all_headlines, failed_feeds


PUNCTUATION_PATTERN = re.compile(r"[^\w\s]+", re.UNICODE)


def normalize_title(title: str) -> str:
    stripped = PUNCTUATION_PATTERN.sub(" ", title.lower())
    return " ".join(stripped.split())


def deduplicate(headlines: list[Headline]) -> list[DedupedHeadline]:
    groups: list[list[Headline]] = []
    group_titles: list[str] = []
    for headline in headlines:
        normalized_title = normalize_title(headline.title)
        matched_group: list[Headline] | None = None
        for index, group_title in enumerate(group_titles):
            if fuzz.token_set_ratio(normalized_title, group_title) >= FUZZY_MATCH_THRESHOLD:
                matched_group = groups[index]
                break
        if matched_group is None:
            groups.append([headline])
            group_titles.append(normalized_title)
        else:
            matched_group.append(headline)

    deduped_headlines: list[DedupedHeadline] = []
    for group in groups:
        group.sort(key=lambda h: h.date)
        canonical = max(group, key=lambda h: len(h.title))
        seen_urls: set[str] = set()
        sources: list[tuple[str, str]] = []
        for headline in group:
            if headline.url in seen_urls:
                continue
            seen_urls.add(headline.url)
            sources.append((headline.source, headline.url))
        deduped_headlines.append(
            DedupedHeadline(
                date=group[0].date,
                title=canonical.title,
                sources=sources,
            )
        )
    deduped_headlines.sort(key=lambda h: h.date, reverse=True)
    return deduped_headlines


def build_system_prompt(today: dt.date) -> str:
    return f"""Today is {today.isoformat()}.

Keep a headline only if BOTH are true:
1. It describes a specific change or event:
    - new rules or law changes
    - changes to taxes and social benefits
    - changes to price of daily items
    - public transit changes, disruptions or major improvements
    - disruption to daily life (public transit, weather, strike)
    - major day, event, festival (public holidays, yearly events, major sports)
    - important upcoming weather events
    - astronomical events (eclipses, northern lights)
    - changes to daily practices (commuting, recycling)
    - bureaucratic changes
2. It applies in Berlin or across Germany (not strictly elsewhere)

These topics matter most:
    - taxes, health insurance, public pension insurance
    - personal finances
    - immigration law
    - employee rights
    - major events in the next month
    - tenant law
    - parenting
    - Berlin public transit
    - major events taking place in Berlin

Colour pieces or gossip around those topics are irrelevant.

Drop everything else: opinion, accidents, individual crime, obituaries, sports, culture, single-location news, private-sector offers, political debate without a concrete outcome.

For each kept item, set:
- status: in_effect (applies today) | upcoming (passed, signed, or officially scheduled) | not_confirmed (proposed, drafted, leaked, under debate).
- summary: one short headline, simple words, under 15 words. Rewrite — do not copy.

For dropped items, set status to "upcoming" and summary to "". These fields will be ignored."""


def classify_batch(
    client: OpenAI,
    system_prompt: str,
    batch: list[DedupedHeadline],
    batch_start: int,
) -> list[dict]:
    lines = []
    for index, headline in enumerate(batch):
        source_labels = " / ".join(SOURCE_LABELS[source] for source, _ in headline.sources)
        lines.append(f"{index}. [{headline.date.isoformat()}] [{source_labels}] {headline.title}")
    user_prompt = "Headlines:\n\n" + "\n".join(lines)

    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["items"],
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["index", "keep", "status", "summary"],
                    "properties": {
                        "index": {"type": "integer"},
                        "keep": {"type": "boolean"},
                        "status": {"type": "string", "enum": list(STATUSES)},
                        "summary": {"type": "string"},
                    },
                },
            }
        },
    }

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "classifications", "schema": schema, "strict": True},
        },
    )
    payload = json.loads(response.choices[0].message.content)
    classifications = payload.get("items", [])
    for classification in classifications:
        classification["headline_index"] = batch_start + classification["index"]
    return classifications


def classify_headlines(deduped_headlines: list[DedupedHeadline]) -> list[ClassifiedHeadline]:
    if not deduped_headlines:
        return []
    if not os.environ.get("OPENAI_API_KEY"):
        print("[classify] OPENAI_API_KEY is not set; skipping classifier", file=sys.stderr, flush=True)
        return []

    today = dt.date.today()
    system_prompt = build_system_prompt(today)
    client = OpenAI()

    batches: list[tuple[int, list[DedupedHeadline]]] = []
    for batch_start in range(0, len(deduped_headlines), CLASSIFY_BATCH_SIZE):
        batches.append((batch_start, deduped_headlines[batch_start : batch_start + CLASSIFY_BATCH_SIZE]))

    print(
        f"[classify] {len(deduped_headlines)} headlines in {len(batches)} batches of up to {CLASSIFY_BATCH_SIZE} with {OPENAI_MODEL}",
        file=sys.stderr,
        flush=True,
    )

    classifications: list[dict] = []
    batches_done = 0
    with ThreadPoolExecutor(max_workers=CLASSIFY_WORKERS) as pool:
        futures = {
            pool.submit(classify_batch, client, system_prompt, batch, batch_start): batch_start
            for batch_start, batch in batches
        }
        for future in as_completed(futures):
            batch_start = futures[future]
            try:
                batch_classifications = future.result()
            except Exception as error:
                print(f"  [classify] batch at offset {batch_start} FAILED: {error}", file=sys.stderr, flush=True)
                continue
            classifications.extend(batch_classifications)
            batches_done += 1
            kept = sum(1 for classification in batch_classifications if classification["keep"])
            print(
                f"  [classify] batch at offset {batch_start:3d}: {kept}/{len(batch_classifications)} kept ({batches_done}/{len(batches)} batches)",
                file=sys.stderr,
                flush=True,
            )

    classified_headlines: list[ClassifiedHeadline] = []
    for classification in classifications:
        if not classification.get("keep"):
            continue
        headline_index = classification["headline_index"]
        if not (0 <= headline_index < len(deduped_headlines)):
            continue
        headline = deduped_headlines[headline_index]
        classified_headlines.append(
            ClassifiedHeadline(
                date=headline.date,
                title=headline.title,
                summary=classification["summary"].strip() or headline.title,
                status=classification["status"],
                sources=headline.sources,
            )
        )

    print(
        f"[classify] kept {len(classified_headlines)} of {len(deduped_headlines)} headlines",
        file=sys.stderr,
        flush=True,
    )
    return classified_headlines


def render_source_links(sources: list[tuple[str, str]]) -> str:
    return ", ".join(f"[{slug}]({url})" for slug, url in sources)


def render_broken_feeds_section(failed_feeds: list[FeedResult]) -> list[str]:
    if not failed_feeds:
        return []
    lines = ["## TODO: broken feeds", ""]
    for feed in failed_feeds:
        lines.append(f"- [ ] {feed.source}: {feed.error}")
        lines.append(f"      <{feed.url}>")
    lines.append("")
    return lines


def render_digest_by_date(
    window_start: dt.date,
    window_end: dt.date,
    deduped_headlines: list[DedupedHeadline],
    failed_feeds: list[FeedResult],
) -> str:
    lines = [f"# News digest: {window_start.isoformat()} to {window_end.isoformat()}", ""]
    lines.extend(render_broken_feeds_section(failed_feeds))

    by_date: dict[dt.date, list[DedupedHeadline]] = defaultdict(list)
    for headline in deduped_headlines:
        by_date[headline.date].append(headline)

    for date in sorted(by_date, reverse=True):
        lines.append(f"## {date.isoformat()}")
        lines.append("")
        for headline in by_date[date]:
            lines.append(f"- {headline.title} ({render_source_links(headline.sources)})")
        lines.append("")

    return "\n".join(lines) + "\n"


def render_digest_by_status(
    window_start: dt.date,
    window_end: dt.date,
    classified_headlines: list[ClassifiedHeadline],
    failed_feeds: list[FeedResult],
) -> str:
    lines = [f"# News digest: {window_start.isoformat()} to {window_end.isoformat()}", ""]
    lines.extend(render_broken_feeds_section(failed_feeds))

    by_status: dict[str, list[ClassifiedHeadline]] = defaultdict(list)
    for headline in classified_headlines:
        by_status[headline.status].append(headline)

    for status in STATUSES:
        headlines = by_status.get(status, [])
        if not headlines:
            continue
        lines.append(f"## {STATUS_HEADINGS[status]}")
        lines.append("")
        headlines.sort(key=lambda h: h.date, reverse=True)
        for headline in headlines:
            lines.append(f"- [ ] {headline.summary} ({render_source_links(headline.sources)})")
        lines.append("")

    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Skip the OpenAI classifier",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Output file path (default: monthly-digest-YYYY-MM-DD.md next to the script)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    window_end = dt.date.today()
    window_start = window_end - dt.timedelta(days=WINDOW_DAYS)

    print(
        f"[window] {window_start.isoformat()} to {window_end.isoformat()} ({WINDOW_DAYS} days)",
        file=sys.stderr,
        flush=True,
    )
    print(f"[fetch] fetching {len(FEEDS)} feeds...", file=sys.stderr, flush=True)
    all_headlines, failed_feeds = fetch_all_feeds(window_start, window_end)
    print(
        f"[fetch] {len(all_headlines)} headlines in window, {len(failed_feeds)} feed(s) failed",
        file=sys.stderr,
        flush=True,
    )

    print(f"[dedupe] grouping {len(all_headlines)} headlines...", file=sys.stderr, flush=True)
    deduped_headlines = deduplicate(all_headlines)
    print(
        f"[dedupe] {len(deduped_headlines)} unique headlines "
        f"({len(all_headlines) - len(deduped_headlines)} duplicates removed)",
        file=sys.stderr,
        flush=True,
    )

    if args.no_ai:
        markdown = render_digest_by_date(window_start, window_end, deduped_headlines, failed_feeds)
    else:
        classified_headlines = classify_headlines(deduped_headlines)
        if len(classified_headlines) > 100:
            print(
                f"[warn] classifier kept {len(classified_headlines)} headlines (over 100). Filter is too loose.",
                file=sys.stderr,
                flush=True,
            )
        markdown = render_digest_by_status(window_start, window_end, classified_headlines, failed_feeds)

    output_path = args.output or (Path(__file__).parent / f"monthly-digest-{window_end.isoformat()}.md")
    output_path.write_text(markdown)
    print(f"[write] {output_path}", file=sys.stderr, flush=True)

    sys.stdout.write(markdown)
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
