#!/usr/bin/env python3
"""One diary for everything its owner does: results, not activity, split into areas.

Mechanism
    Collection and presentation are separate. Collection: whoever finishes something records ONE
    line in the day's ledger (`diary.py add`, or any other writer of the same JSON lines): the
    area and goal it serves, the result in one sentence with its number, a picture of it, and
    where the evidence is. Presentation: `diary.py build` (cron once a day, and after every
    `add`) reads the ledgers and writes
      - the day's Markdown,
      - the whole static site in the root's site/ folder (see "The site"),
      - optionally a copy of the day's page elsewhere (`pages_copy` in the config).
    The site is static: an existing gateway serves it, or `diary.py serve` does. Either maps
    <url>/a/b to site/a/b.html and renders nothing. The build reads files and `git log` only:
    no model, no network, standard library only.

    The whole site is rewritten on every build because a page also shows other days: the month
    calendar, the heat strip, the 14-day strip of each goal, a measured value next to the same
    metric on earlier days, and what is still blocked. Rewriting everything keeps those
    consistent without tracking which pages a new line touches. A file whose text did not change
    is left alone.

    The build also counts each day's commits per watched repository and names every repository
    that had commits but no ledger line. That list is the only place activity appears: it is
    there to show work whose result nobody wrote down, not to be read as progress.

Every night the build enforces three rules on the pages
    - A number is drawn: a line with `value` and an earlier value (`previous`, or the same
      metric on an earlier day), or with `parts`, gets a bar chart drawn by the build.
    - No location on the machine reaches a page: readers may have no access to it. Evidence is
      shown only when it is a link a browser can open; a path written into a sentence is
      replaced by "[a path on the server]" and reported.
    - A result without a picture (no stored picture and no drawn chart) is named on its day's
      page and in the build's output, so the gap is visible every night.

Nothing in this file belongs to one machine
    Every machine-specific value comes from the config file (default CONFIG, or `--config`):
      root          folder that holds ledger/, site/ and the Markdown files
      timezone      the zone whose calendar day is a diary day ("Europe/Paris")
      build_time    "HH:MM" in that zone: when the nightly build runs (`install` writes the cron line)
      url           the address prefix of the site ("/diary")
      repos         {name: {"path": ..., "area": ...}}: repositories whose commits are counted,
                    and the area of a line that names the repository and no area
      served_areas  null = every area in the ledgers; a list = only those reach the site
      links         {folder on this machine: address prefix}: evidence under such a folder is
                    shown as a link, for files that a gateway already serves
      pages_copy    optional file name with {day} in it: where a copy of each day's page goes
      passcode      asked for by `serve` when it is bound to more than this machine
    `diary.py install` writes a first config, creates the folders and adds the cron line.

The site (every page exists once for all areas, and once per area under area/<area>/)
    index.html, area/<area>.html     the latest day that has results
    YYYY-MM-DD.html                  one day, for every day from the first ledger day to today (and one day ahead)
    dates/YYYY-MM.html               one month as a calendar; dates.html is the latest month with results
    year/YYYY.html                   one year: a square per day, and its months
    media/<hash>.webp, media/thumb/  the pictures of results; written by `add` only (the build never
                                     writes or deletes there, it only checks that a named picture exists)

Invariants
    - A ledger line is never edited by the build; every page can be rebuilt at any time.
    - The diary states what the ledger states. It does not summarise, rank or infer: every
      number drawn is a number a ledger line carries, and a comparison is drawn only between
      values the ledger gives (see `comparison`).
    - Same ledgers, same git history, same stored pictures and same last day give byte-identical files; no page
      carries the time it was built. ("Today" in a calendar is marked by the browser.)
    - A "day" is a calendar day in DAY_ZONE (the owner's), whatever the machine's clock says.
    - The renderer needs only `goal`, `kind` and `result` of a line; it ignores fields it does
      not know and never looks at who wrote the line.
    - A line of an area that `served_areas` leaves out reaches no page, not even the "All" pages.

A ledger line (one JSON object)
    at, goal, kind (a key of KINDS), result (one sentence), evidence, repo, by
    Optional, read by the renderer when present and well-formed, ignored otherwise:
      area      text     the part of life or work the line belongs to ("work", "health");
                         without it, the area of the line's `repo` (REPO_AREA), else "unfiled"
      headline  true     this line is the day's headline; without one, the day's first line in
                         page order (a "now works" line when the day has one)
      value     number   the result's number, shown large
      unit      text     what the number counts ("minutes")
      metric    text     what is measured; the same text on a later day draws the two together
      previous  number   the value before, when the sentence itself states one
      max       number   the upper end of the scale, when it has one (1 for a 0-1 score)
      parts     list     [[label, number], ...] the breakdown the sentence states
      key       text     names a blocker: a blocked line with a key stays "still blocked"
                         until a later works or decided line carries the same key
      images    list     media names (see `store_image`) of the pictures that show the result
      image_before, image_after   two media names shown side by side, labelled; both or neither
      caption   text     one line under the pictures, when they need one

Files (all under the config's root)
    ledger/YYYY-MM-DD.jsonl   one JSON object per result
    YYYY-MM-DD.md             the day's diary
    site/                     the pages that are served
"""
import argparse
import base64
import calendar as month_tables
import datetime as dt
import fcntl
import hashlib
import hmac
import html
import http.server
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

CONFIG = Path.home() / '.config' / 'diary' / 'config.json'    # the config file read when --config is not given
# The machine's values. `configure` sets them from the config file before any command runs.
DIARY: Path = None    # the root folder
SITE: Path = None    # DIARY / 'site'
DAY_ZONE: ZoneInfo = None
BUILD_TIME = '23:55'    # in DAY_ZONE
URL = '/diary'    # the site's address prefix
REPOS: dict[str, Path] = {}    # the repositories whose commits are counted
REPO_AREA: dict[str, str] = {}    # the area of a line that names a repository and no area
SERVED_AREAS: set[str] | None = None    # None = every area found in the ledgers
LINKS: dict[str, str] = {}    # folder on this machine -> address prefix under which a gateway serves it
PAGES_COPY = ''    # file name with {day} in it for a copy of each day's page; '' = no copy
PASSCODE = ''
KINDS = {    # what a result is, in the order the page shows them
    'works': 'Now works',
    'measured': 'Measured',
    'learned': 'Learned',
    'decided': 'Decided',
    'blocked': 'Blocked',
}
MEDIA_NAME = re.compile(r'[0-9a-f]{16}\.(?:jpg|png|webp)')    # a picture's file name under SITE/media (and media/thumb)
IMAGE_WIDTH, IMAGE_HEIGHT, THUMB_WIDTH = 1400, 4200, 320    # the most pixels a stored picture and its thumbnail may span
WINDOW = 14    # days in a goal's strip on a day page
HEAT_WEEKS = 16    # weeks in the heat strip under a calendar
WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
          'September', 'October', 'November', 'December')
# One shape per kind, so that colour is never the only signal. Three kinds carry a colour (checked
# as a set for colour-blind separation on the page background); learned and decided are outlines.
MARKS = {
    'works': '<circle cx="5" cy="5" r="4.3" fill="#1a8a6a"/>',
    'measured': '<path d="M5 .8 9.6 9 .4 9Z" fill="#2a72c8"/>',
    'learned': '<path d="M5 .9 9.1 5 5 9.1 .9 5Z" fill="none" stroke="#555" stroke-width="1.5"/>',
    'decided': '<rect x="1.4" y="1.4" width="7.2" height="7.2" fill="none" stroke="#555" stroke-width="1.5"/>',
    'blocked': '<path d="M1.5 1.5 8.5 8.5M8.5 1.5 1.5 8.5" stroke="#cf3a2e" stroke-width="2.4"/>',
}


# A location on a machine, written into a sentence: a path under a system folder, the home
# folder, or a storage address. Readers of the site may have no access to it.
SERVER_PATH = re.compile(r'(?<![\w/.:])(?:~/|/(?:mnt|home|root|tmp|var|opt|srv|etc|usr|data|Users|Volumes)/|'
                         r'(?:s3|gs|file|ssh)://)[^\s,;)\'"]*')
HIDDEN_PATH = '[a path on the server]'


def configure(file: Path) -> None:
    """Set the machine's values from the config file (its keys are described in the module docstring).

    Only `root` is required. After changing `served_areas` run `build --all`: that also
    rewrites the older copies made through `pages_copy` (the copy of a day left with no served
    line is not rewritten: remove that file by hand).
    """
    global DIARY, SITE, DAY_ZONE, BUILD_TIME, URL, REPOS, REPO_AREA, SERVED_AREAS, LINKS, PAGES_COPY, PASSCODE
    try:
        config = json.loads(file.read_text())
    except FileNotFoundError:
        sys.exit(f'{file}: no config file. Run `diary.py install` first, or name one with --config.')
    DIARY = Path(config['root']).expanduser()
    SITE = DIARY / 'site'
    DAY_ZONE = ZoneInfo(config.get('timezone') or 'UTC')
    BUILD_TIME = config.get('build_time') or '23:55'
    URL = '/' + (config.get('url') or '/diary').strip('/')
    repos = config.get('repos') or {}
    REPOS = {name: Path(repo['path']).expanduser() for name, repo in repos.items()}
    REPO_AREA = {name: slug(repo['area']) for name, repo in repos.items() if repo.get('area')}
    SERVED_AREAS = {slug(area) for area in config['served_areas']} if config.get('served_areas') else None
    LINKS = {folder.rstrip('/') + '/': prefix.rstrip('/') + '/' for folder, prefix in (config.get('links') or {}).items()}
    PAGES_COPY = config.get('pages_copy') or ''
    PASSCODE = config.get('passcode') or ''


# ---- days and ledgers ------------------------------------------------------------------------

def today() -> str:
    return dt.datetime.now(DAY_ZONE).date().isoformat()


def shift(day: str, by: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=by)).isoformat()


def span(first: str, last: str) -> list[str]:
    """Every calendar day from `first` to `last`, both included."""
    return [shift(first, i) for i in range((dt.date.fromisoformat(last) - dt.date.fromisoformat(first)).days + 1)]


def weekday(day: str) -> int:
    """0 for Monday to 6 for Sunday."""
    return dt.date.fromisoformat(day).weekday()


def short(day: str, year: bool = False) -> str:
    """'Tue 1 Dec'. Built from the tables above, so the machine's locale cannot change a page."""
    d = dt.date.fromisoformat(day)
    return f'{WEEKDAYS[d.weekday()][:3]} {d.day} {MONTHS[d.month - 1][:3]}' + (f' {d.year}' if year else '')


def month_name(month: str) -> str:
    """'December 2026' for '2026-12'."""
    return f'{MONTHS[int(month[5:7]) - 1]} {month[:4]}'


def month_days(month: str) -> list[str]:
    return [f'{month}-{n:02d}' for n in range(1, month_tables.monthrange(int(month[:4]), int(month[5:7]))[1] + 1)]


def plural(n: int, word: str) -> str:
    return f'{n} {word}{"" if n == 1 else "s"}'


def slug(text: str) -> str:
    """An area as written in a ledger, as it appears in an address: lower case, words joined by '-'.

    The slug is the area's identity ("Home repairs" and "home-repairs" are one area); it is cut
    at 40 characters so that it always fits a file name.
    """
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')[:40].strip('-')


def is_number(value) -> bool:
    """A finite number a page can print and draw (a bool is not one; nor is an integer too large for a float)."""
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def clean(entry) -> dict | None:
    """The line as the pages use it, or None when it is not a result line.

    A result line is a JSON object with a goal and a result (non-blank text) and a known kind.
    Every other field is kept only when it is well-formed (text fields: non-blank text; numbers:
    finite, `max` above 0; `parts`: a list of [text, number]; `headline`: true), so that a
    malformed optional field costs the line its figure, never the day its page. Pictures must be
    media names; `image_before` and `image_after` are kept only as a pair. A location on the
    machine written into the goal, the result or the caption is replaced by HIDDEN_PATH (the
    ledger keeps the sentence as written; `read` reports the line). The line always
    leaves with an `area`: its own, else its repository's, else "unfiled". Fields this function
    does not know pass through untouched and are not read by any page.
    """
    if not isinstance(entry, dict) or not isinstance(entry.get('kind'), str) or entry['kind'] not in KINDS:
        return None
    if not all(isinstance(entry.get(f), str) and entry[f].strip() for f in ('goal', 'result')):
        return None
    parts = entry.get('parts')
    well_formed = {
        **{f: isinstance(entry.get(f), str) and bool(entry[f].strip())
           for f in ('evidence', 'repo', 'area', 'unit', 'metric', 'key')},
        **{f: is_number(entry.get(f)) for f in ('value', 'previous')},
        'max': is_number(entry.get('max')) and entry['max'] > 0,
        'parts': isinstance(parts, list) and bool(parts) and all(
            isinstance(p, list) and len(p) == 2 and isinstance(p[0], str) and is_number(p[1]) for p in parts),
        'headline': entry.get('headline') is True,
        'images': isinstance(entry.get('images'), list) and bool(entry['images']) and all(
            isinstance(name, str) and MEDIA_NAME.fullmatch(name) for name in entry['images']),
        **{f: isinstance(entry.get(f), str) and bool(MEDIA_NAME.fullmatch(entry[f])) for f in ('image_before', 'image_after')},
        'caption': isinstance(entry.get('caption'), str) and bool(entry['caption'].strip()),
        'image_sizes': False,    # never taken from a ledger: `read` fills it from the stored files
    }
    line = {f: v for f, v in entry.items() if well_formed.get(f, True)}
    for field in ('goal', 'result', 'caption'):    # a location on the machine is not shown to readers
        if field in line:
            line[field] = SERVER_PATH.sub(HIDDEN_PATH, line[field])
    if not ('image_before' in line and 'image_after' in line):
        line.pop('image_before', None), line.pop('image_after', None)
    line['area'] = slug(line.get('area', '')) or REPO_AREA.get(line.get('repo'), 'unfiled')
    return line


def media(name: str, thumb: bool = False) -> Path:
    """Where a picture (or its thumbnail) is stored."""
    return SITE / 'media' / ('thumb' if thumb else '') / name


def image_size(file: Path) -> list[int] | None:
    """[width, height] of a WebP picture, read from its first 30 bytes; None for any other file.

    The pages give every picture its width and height so that the text does not jump while
    pictures load. `store_image` writes WebP only, so one format is enough here.
    """
    with open(file, 'rb') as stored:
        head = stored.read(30)
    if len(head) < 30 or head[:4] != b'RIFF' or head[8:12] != b'WEBP':
        return None
    number = lambda first, last: int.from_bytes(head[first:last], 'little')    # noqa: E731
    if head[12:16] == b'VP8X':
        return [1 + number(24, 27), 1 + number(27, 30)]
    if head[12:16] == b'VP8 ':
        return [number(26, 28) & 0x3fff, number(28, 30) & 0x3fff]
    if head[12:16] == b'VP8L':
        return [1 + (number(21, 25) & 0x3fff), 1 + (number(21, 25) >> 14 & 0x3fff)]
    return None


def with_pictures(entry: dict, where: str) -> dict:
    """The line with only the pictures that exist in the media folder, and their sizes.

    A picture named by a line but missing on disk is reported on stderr and left off the page
    (a broken image would say nothing); the result sentence stays. `image_sizes` maps each
    remaining media name to its [width, height] when that can be read.
    """
    names = entry.get('images', []) + [entry[f] for f in ('image_before', 'image_after') if f in entry]
    missing = {name for name in names if not (media(name).is_file() and media(name, thumb=True).is_file())}
    for name in sorted(missing):
        print(f'{where}: picture {name} is not in {media("")}; left out', file=sys.stderr)
    if missing & {entry.get('image_before'), entry.get('image_after')}:
        entry.pop('image_before'), entry.pop('image_after')
    if 'images' in entry:
        entry['images'] = [name for name in entry['images'] if name not in missing]
    sizes = {name: image_size(media(name)) for name in names if name not in missing}
    entry['image_sizes'] = {name: size for name, size in sizes.items() if size}
    return entry


def read(day: str) -> tuple[list[dict], int]:
    """The day's result lines (see `clean`) and the number of lines that are not result lines.

    Such a line is reported on stderr (the cron log) and counted, and the pages say how many
    were left out, so a bad line neither stops the build nor disappears silently.
    """
    ledger = DIARY / 'ledger' / f'{day}.jsonl'
    entries, unusable = [], 0
    if not ledger.exists():
        return entries, unusable
    for number, line in enumerate(ledger.read_text(errors='replace').splitlines(), 1):
        if not line.strip():
            continue
        try:
            entry = clean(json.loads(line))
        except ValueError:
            entry = None
        if entry:
            if HIDDEN_PATH in entry['result'] + entry['goal'] + entry.get('caption', ''):
                print(f'{ledger}:{number}: a server path in the sentence is hidden on the page; reword the line',
                      file=sys.stderr)
            entries.append(with_pictures(entry, f'{ledger}:{number}'))
        else:
            unusable += 1
            print(f'{ledger}:{number}: not a result line (needs goal, kind, result); left out', file=sys.stderr)
    return entries, unusable


def is_day(text: str) -> bool:
    """True for a real date written YYYY-MM-DD, the only form a ledger file or a page is named after."""
    try:
        return dt.date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def ledger_days() -> list[str]:
    """The days that have a ledger file, oldest first; a file not named after a real date is not one."""
    days = []
    for file in (DIARY / 'ledger').glob('*.jsonl'):
        if is_day(file.stem):
            days.append(file.stem)
        else:
            print(f'{file}: not named YYYY-MM-DD after a real date; ignored', file=sys.stderr)
    return sorted(days)


def commits(first: str, last: str) -> dict[str, dict[str, int]]:
    """Commits per day (DAY_ZONE) and repository, on any branch or worktree: {day: {repo: n}}.

    One `git log` per repository over the whole period; each commit is counted on the day of
    its committer date. A repository that cannot be read counts as no commits.
    """
    start = dt.datetime.fromisoformat(first).replace(tzinfo=DAY_ZONE)
    end = dt.datetime.fromisoformat(shift(last, 1)).replace(tzinfo=DAY_ZONE)
    counts: dict[str, dict[str, int]] = {}
    for name, repo in REPOS.items():
        done = subprocess.run(
            ['git', '-C', str(repo), 'log', '--all', '--no-merges', '--format=%ct',
             f'--since={start.isoformat()}', f'--until={end.isoformat()}'],
            capture_output=True, text=True,
        )
        for stamp in done.stdout.split() if done.returncode == 0 else []:
            day = dt.datetime.fromtimestamp(int(stamp), DAY_ZONE).date().isoformat()
            counts.setdefault(day, {}).setdefault(name, 0)
            counts[day][name] += 1
    return counts


def silent_repos(entries: list[dict], activity: dict[str, int], repos: list[str]) -> str:
    """'repo (n commits), ...' for those of `repos` with commits that day and no ledger line naming them."""
    recorded = {entry.get('repo') for entry in entries}
    return ', '.join(f'{name} ({activity[name]} commits)' for name in repos
                     if activity.get(name) and name not in recorded)


# ---- what a page derives from the ledgers (pure functions of the records) ---------------------

@dataclass(frozen=True)
class View:
    """One reading of the diary: every served area together (area ''), or one area alone.

    `records` holds only the days that have lines in this view; `days` is the diary's whole
    period and `areas` the switcher's list, both the same in every view, so every place has the
    same address in every view and the switcher never leads to a missing page.
    """
    area: str
    records: dict[str, list[dict]]
    days: list[str]
    areas: tuple[str, ...]

    @property
    def base(self) -> str:
        return URL + (f'/area/{self.area}' if self.area else '')

    @property
    def title(self) -> str:
        return 'All areas' if not self.area else area_name(self.area)


def area_name(area: str) -> str:
    """'Home repairs' for 'home-repairs': the area's name on a page."""
    return area.replace('-', ' ').capitalize()


def by_kind(entries: list[dict]) -> list[dict]:
    """The entries in the order of KINDS; ledger order within a kind."""
    return [entry for kind in KINDS for entry in entries if entry['kind'] == kind]


def kind_counts(entries: list[dict]) -> list[tuple[str, int, str]]:
    """(kind, number of results, the words for that number) for each kind that has results."""
    counts = [(kind, sum(entry['kind'] == kind for entry in entries)) for kind in KINDS]
    return [(kind, n, 'now work' if kind == 'works' and n > 1 else KINDS[kind].lower()) for kind, n in counts if n]


def count_words(entries: list[dict]) -> str:
    return ', '.join(f'{n} {words}' for _, n, words in kind_counts(entries)) or 'nothing recorded'


def headline(entries: list[dict]) -> dict:
    """The one line the day is remembered by.

    Rule: the first line marked `headline: true`; without one, the first line in the order the
    day page shows them (now works, measured, learned, decided, blocked). Nothing is ranked.
    """
    return next((e for e in entries if e.get('headline')), by_kind(entries)[0])


def blockers(records: dict[str, list[dict]], day: str) -> tuple[list[tuple[str, dict]], dict[int, str]]:
    """What is still blocked on `day`, and which of the day's lines end a block.

    Rule: a blocked line with a `key` opens a block on its day. The block stays open until a
    later line of kind works or decided, in the same area, carries the same key. Returns
      - (day it was blocked, line) for each block opened BEFORE `day` and still open at its end,
      - {id(line): day it was blocked} for the lines of `day` that close a block.
    A blocked line without a key is shown on its own day only: nothing can tell when it ended.
    """
    open_blocks: dict[tuple[str, str], tuple[str, dict]] = {}
    closing: dict[int, str] = {}
    for d in sorted(records):
        if d > day:
            break
        for entry in records[d]:
            key = (entry['area'], entry.get('key', '').strip())
            if not key[1]:
                continue
            if entry['kind'] == 'blocked':
                open_blocks.setdefault(key, (d, entry))
            elif entry['kind'] in ('works', 'decided') and key in open_blocks:
                since, _ = open_blocks.pop(key)
                if d == day:
                    closing[id(entry)] = since
    return sorted((b for b in open_blocks.values() if b[0] < day), key=lambda b: b[0]), closing


def comparison(entry: dict, day: str, records: dict[str, list[dict]]) -> list[tuple[str, float]]:
    """The values to draw beside this one, oldest first, ending with this one; [] when none.

    Rule: the values of earlier days' lines of the same area with the same `metric` and `unit` (the last five);
    when no earlier day has the metric, the line's own `previous`. Both come from the ledger:
    with neither, no comparison is drawn.
    """
    metric = entry.get('metric')
    earlier = [(short(d), e['value']) for d in sorted(records) if d < day for e in records[d]
               if metric and e.get('metric') == metric and e.get('unit') == entry.get('unit') and 'value' in e
               and e['area'] == entry['area']]
    if not earlier and 'previous' in entry:
        earlier = [('before', entry['previous'])]
    return earlier[-5:] + [(short(day), entry['value'])] if earlier else []


# ---- HTML pieces -----------------------------------------------------------------------------

esc = html.escape


def mark(kind: str) -> str:
    return f'<svg class="m" viewBox="0 0 10 10" aria-hidden="true">{MARKS[kind]}</svg>'


def tallies(entries: list[dict], more: str = '') -> str:
    """The number of results of each kind, each behind its mark; `more` is appended as a last item."""
    groups = [f'<span>{mark(kind)}<b>{n}</b> {words}</span>' for kind, n, words in kind_counts(entries)]
    return f'<p class="tallies">{"".join(groups)}{more}</p>'


def legend() -> str:
    return '<p class="legend">' + ''.join(f'<span>{mark(k)} {label.lower()}</span>' for k, label in KINDS.items()) + '</p>'


def evidence(text: str) -> str:
    """The parts of the evidence a reader can open, as links under the result; '' when there are none.

    The evidence is a list of parts separated by ', '. A part that is an http(s) URL without a
    placeholder is a link; so is a file under a folder that the config's `links` maps to an
    address. Every other part (a path on the machine, a commit, a queue) stays in the ledger
    and reaches no page: it means nothing to a reader without access to the machine.
    """
    links = []
    for part in text.split(', ') if text else []:
        served = next((prefix + part[len(folder):] for folder, prefix in LINKS.items() if part.startswith(folder)), '')
        if re.fullmatch(r'https?://[^\s<>]+', part):
            links.append(f'<a href="{esc(part)}">{esc(part.split("://", 1)[1])}</a>')
        elif served and '..' not in part:
            links.append(f'<a href="{esc(served)}">{esc(part.rsplit("/", 1)[-1])}</a>')
    return f'<p class="e">{" · ".join(links)}</p>' if links else ''


def picture(entry: dict, name: str, label: str = '') -> str:
    """One stored picture as a link to itself (a click enlarges it), with its size and a text equivalent."""
    size = entry['image_sizes'].get(name)
    measures = f' width="{size[0]}" height="{size[1]}"' if size else ''
    words = esc((f'{label}: ' if label else '') + entry.get('caption', entry['result']))
    return (f'<a class="pic" href="{URL}/media/{name}"><img src="{URL}/media/{name}" alt="{words}" '
            f'loading="lazy"{measures}></a>')


def pictures(entry: dict) -> str:
    """The line's pictures: the before/after pair side by side and labelled, then the others, then the caption."""
    out = []
    if 'image_before' in entry:
        pair = ''.join(f'<div><span>{label}</span>{picture(entry, entry[f], label)}</div>'
                       for f, label in (('image_before', 'Before'), ('image_after', 'After')))
        out.append(f'<div class="pair">{pair}</div>')
    out += [picture(entry, name) for name in entry.get('images', [])]
    if not out:
        return ''
    caption = f'<figcaption>{esc(entry["caption"])}</figcaption>' if 'caption' in entry else ''
    return f'<figure class="shots">{"".join(out)}{caption}</figure>'


def first_words(text: str, count: int = 7) -> str:
    """The start of a sentence, enough to recognise it in a list."""
    words = text.split()
    return ' '.join(words[:count]) + ('…' if len(words) > count else '')


def without_picture(entries: list[dict], day: str, records: dict[str, list[dict]]) -> list[dict]:
    """The day's lines that show nothing: no stored picture and no chart drawn by the build, in page order."""
    return [e for e in by_kind(entries) if not pictures(e) and 'class="bars"' not in figure(e, day, records)]


def first_picture(entries: list[dict]) -> str:
    """The media name that stands for a day in a list: the headline's first picture, else the first on the page."""
    for entry in [headline(entries)] + by_kind(entries):
        names = entry.get('images', []) + [entry[f] for f in ('image_after',) if f in entry]
        if names:
            return names[0]
    return ''


def bars(rows: list[tuple[str, float]], top: float, strong: int) -> str:
    """Labelled horizontal bars on one scale from 0 to `top`; row `strong` is the result itself.

    '' when a value lies outside the scale (below 0 or above `top`): a clipped bar would show a
    number the ledger does not state, so such a figure keeps its numbers and draws nothing.
    """
    if any(not 0 <= value <= top for _, value in rows):
        return ''
    out = []
    for i, (label, value) in enumerate(rows):
        out.append(f'<tr{" class=now" if i == strong else ""}><th scope="row">{esc(label)}</th>'
                   f'<td class="bar"><span style="width:{100 * value / top:.1f}%"></span></td><td>{value:g}</td></tr>')
    return f'<table class="bars">{"".join(out)}</table>'


def figure(entry: dict, day: str, records: dict[str, list[dict]]) -> str:
    """The result's number, large, with the bars the ledger line supports; '' without a value.

    Bars are drawn only where the ledger gives values to set side by side on one scale: earlier
    values of the metric or the line's `previous` (see `comparison`), and the line's `parts`.
    The scale runs from 0 to the line's `max`, else to the largest value drawn.
    """
    if 'value' not in entry:
        return ''
    value = entry['value']
    name = ' · '.join(esc(entry[f]) for f in ('unit', 'metric') if f in entry)
    out = [f'<p class="num"><b>{value:g}</b> {name}</p>']
    series = comparison(entry, day, records)
    groups = [(series, len(series) - 1, 'The value before, as this line gives it, and this result.'
               if series and series[0][0] == 'before' else 'The same measure on earlier days, and this result.'),
              ([('overall', value)] + [(label, v) for label, v in entry.get('parts', [])], 0,
               'The overall value and each part, as the line gives them.')]
    for rows, strong, note in groups:
        top = entry.get('max') or max((v for _, v in rows), default=0)
        drawn = bars(rows, top, strong) if len(rows) > 1 and top > 0 else ''
        if drawn:
            scale = f'Scale 0 to {top:g}.' if 'max' in entry else 'Bars start at 0.'
            out.append(f'{drawn}<figcaption>{note} {scale}</figcaption>')
    return f'<figure>{"".join(out)}</figure>'


def strip(view: View, goal: tuple[str, str], window: list[str], current: str = '') -> str:
    """One column per day of `window` for one goal: a mark per result, a dot for a day without.

    `goal` is (area, goal text). Days outside the diary's period are left out. A gap sets each
    Monday apart, so weeks can be counted. Each column of a day with results links to that day
    and every column carries the day and its counts as its title, so the strip reads without
    colour or sight. Below it: on how many of the days the goal had results, and its last one.
    """
    inside = [d for d in window if view.days[0] <= d <= view.days[-1]]
    cells, active = [], []
    for d in inside:
        mine = by_kind([e for e in view.records.get(d, []) if (e['area'], e['goal']) == goal])
        shown = ''.join(mark(e['kind']) for e in mine[:4]) + (f'<i>+{len(mine) - 4}</i>' if len(mine) > 4 else '')
        title = esc(f'{short(d)}: {count_words(mine)}')
        classes = 'c' + ' cur' * (d == current) + ' wk' * (weekday(d) == 0)
        if mine:
            active.append(d)
            cells.append(f'<a class="{classes}" href="{view.base}/{d}" title="{title}" aria-label="{title}">{shown}</a>')
        else:
            cells.append(f'<span class="{classes}" title="{title}"><i>·</i></span>')
    words = f'Results on {len(active)} of {plural(len(inside), "day")} up to {short(inside[-1])}'
    if active and active[-1] != inside[-1]:
        quiet = (dt.date.fromisoformat(inside[-1]) - dt.date.fromisoformat(active[-1])).days
        words += f'; last on {short(active[-1])}, none for {plural(quiet, "day")} since'
    return f'<p class="mom"><span class="strip">{"".join(cells)}</span><span class="cap">{words}.</span></p>'


def blocked_list(view: View, still: list[tuple[str, dict]], day: str) -> str:
    """The open blocks as of `day`, oldest first, each with the day it was blocked and its age."""
    items = []
    for since, entry in still:
        age = (dt.date.fromisoformat(day) - dt.date.fromisoformat(since)).days
        title = f'Still blocked · {plural(age, "day")}' if age else 'Blocked'    # opened on `day` itself: no age yet
        items.append(f'<li><h3>{mark("blocked")} {title}</h3><p>{esc(entry["result"])}</p>'
                     f'<p class="cap">{esc(entry["goal"])} · since <a href="{view.base}/{since}">{short(since)}</a></p></li>')
    return f'<ul class="still" id="blocked">{"".join(items)}</ul>' if items else ''


def topbar(view: View, place: str, month: str, on: str = '') -> str:
    """The area switcher and the month and year views.

    `place` is this page's address below a view's base ('/2026-12-01'), so that an area chip
    opens the same day, month or year in that area. `month` is the month this page is about.
    """
    chips = []
    for area, name in [('', 'All')] + [(a, area_name(a)) for a in view.areas]:
        here = ' on" aria-current="true' if area == view.area else ''
        chips.append(f'<a class="chip{here}" href="{URL}{"/area/" + area if area else ""}{place}">{esc(name)}</a>')
    views = ''.join(f'<a class="chip{" on" if on == name else ""}" href="{view.base}{to}">{name}</a>'
                    for name, to in (('Month', f'/dates/{month}'), ('Year', f'/year/{month[:4]}')))
    return (f'<header class="top"><a class="brand" href="{view.base}">Diary</a>'
            f'<nav class="chips" aria-label="Areas">{"".join(chips)}</nav>'
            f'<nav class="chips views" aria-label="Views">{views}</nav></header>')


def calendar(view: View, month: str, current: str = '', big: bool = False) -> str:
    """One month as a table, weeks starting on Monday.

    A day with results is one link over its whole cell, showing a mark and a count per kind
    (the counts are also in words in its label). Every other day is plain text: an empty day,
    or, drawn fainter, a day outside the diary's period. The arrows open the neighbouring months
    while they are inside the period. `current` is the day of the page the calendar sits on;
    `big` is the calendar of a month page, where the month's name is the page's heading.
    """
    first, last = view.days[0][:7], view.days[-1][:7]
    year, m = int(month[:4]), int(month[5:7])
    before = f'{year - (m == 1)}-{(m - 2) % 12 + 1:02d}'
    after = f'{year + (m == 12)}-{m % 12 + 1:02d}'

    def arrow(to: str, sign: str) -> str:
        if not first <= to <= last:
            return f'<span class="arrow">{sign}</span>'
        return f'<a class="arrow" href="{view.base}/dates/{to}" aria-label="{month_name(to)}">{sign}</a>'

    days = month_days(month)
    cells = ['<td class="blank"></td>'] * weekday(days[0])
    for d in days:
        entries, number = view.records.get(d), int(d[8:])
        chosen = ' sel' * (d == current)
        if entries:
            label = esc(f'{short(d)}: {count_words(entries)}')
            counts = ''.join(f'<span>{mark(kind)}{n}</span>' for kind, n, _ in kind_counts(entries))
            cells.append(f'<td class="has{chosen}" data-day="{d}"><a href="{view.base}/{d}" title="{label}" '
                         f'aria-label="{label}"><b>{number}</b><span class="ks">{counts}</span></a></td>')
        else:
            outside = ' out' * (not view.days[0] <= d <= view.days[-1])
            cells.append(f'<td class="{(chosen + outside).strip()}" data-day="{d}"><b>{number}</b></td>')
    cells += ['<td class="blank"></td>'] * (-len(cells) % 7)
    rows = ''.join(f'<tr>{"".join(cells[i:i + 7])}</tr>' for i in range(0, len(cells), 7))
    head = ''.join(f'<th scope="col"><abbr title="{name}">{name[:2]}</abbr></th>' for name in WEEKDAYS)
    name = (f'<h1 class="quiet">{month_name(month)}</h1>' if big
            else f'<a href="{view.base}/dates/{month}">{month_name(month)}</a>')
    return (f'<div class="mhead">{arrow(before, "‹")}{name}'
            f'{arrow(after, "›")}</div><table class="cal{" big" * big}" aria-label="{month_name(month)}">'
            f'<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>')


def heat(view: View, start: str, end: str, current: str = '', months: bool = False) -> str:
    """One square per day from `start` to `end`: weeks are columns, Monday on top, darker = more results.

    A square with results links to its day and carries the day and its counts as its title. The
    three shades are fixed steps of the number of results (1-2, 3-5, 6 or more), so a shade means
    the same on every page. A day outside the diary's period is fainter than an empty day. With
    `months`, the week that holds the first of a month carries the month's name above it. The
    sentence under the squares gives the totals in words.
    """
    monday, sunday = shift(start, -weekday(start)), shift(end, 6 - weekday(end))
    squares, results, active = [], 0, 0
    for d in span(monday, sunday):
        entries = view.records.get(d, []) if start <= d <= end else []
        if months and weekday(d) == 0:
            firsts = [x for x in span(d, shift(d, 6)) if x[8:] == '01' and start <= x <= end]
            squares.append(f'<b>{MONTHS[int(firsts[0][5:7]) - 1][:3] if firsts else ""}</b>')
        if not start <= d <= end:
            squares.append('<i class="out"></i>')
        elif not view.days[0] <= d <= view.days[-1]:
            squares.append('<i class="pre"></i>')
        elif not entries:
            squares.append(f'<i{" class=cur" * (d == current)}></i>')
        else:
            results, active = results + len(entries), active + 1
            level = 1 if len(entries) <= 2 else 2 if len(entries) <= 5 else 3
            title = esc(f'{short(d)}: {count_words(entries)}')
            squares.append(f'<a class="l{level}{" cur" * (d == current)}" href="{view.base}/{d}" title="{title}" '
                           f'aria-label="{title}"></a>')
    weeks = len(squares) // (8 if months else 7)
    return (f'<div class="heat{" named" * months}" style="max-width:{weeks * 17}px">{"".join(squares)}</div>'
            f'<p class="cap">{plural(results, "result")} on {plural(active, "day")}. '
            'A darker square is a day with more results (1–2, 3–5, 6 or more).</p>')


def heat_strip(view: View, end: str, current: str = '') -> str:
    """The HEAT_WEEKS weeks that end with the week of `end`."""
    start = shift(end, -weekday(end) - 7 * (HEAT_WEEKS - 1))
    return (f'<section class="weeks"><h2>Last {HEAT_WEEKS} weeks, {esc(view.title.lower())}</h2>'
            f'{heat(view, start, end, current)}</section>')


def page(title: str, kind: str, top: str, body: str) -> str:
    return (PAGE.replace('{title}', esc(title)).replace('{kind}', kind).replace('{zone}', DAY_ZONE.key)
            .replace('{top}', top).replace('{body}', body))


def day_page(view: View, day: str, silent: str, unusable: int) -> str:
    """One day, read top-down: date, headline, counts, results by goal, still blocked, footer.

    Beside it (below it on a phone, so the day is read first) the month calendar with this day
    outlined, and the heat strip. `day` may be the day after the period (see `build`).
    """
    records, entries = view.records, view.records.get(day, [])
    with_results = [d for d in view.days if d in records]

    def step(rel: str) -> str:
        """The link to the nearest day with results, saying how many empty days lie between."""
        nearer = [d for d in with_results if (d < day if rel == 'prev' else d > day)]
        if not nearer:
            return f'<span class="off">{"no earlier result" if rel == "prev" else "no later result"}</span>'
        to = nearer[-1] if rel == 'prev' else nearer[0]
        between = abs((dt.date.fromisoformat(to) - dt.date.fromisoformat(day)).days) - 1
        gap = f' <span class="cap">{plural(between, "empty day")} between</span>' if between else ''
        label = f'‹ {short(to)}' if rel == 'prev' else f'{short(to)} ›'
        return f'<span><a rel="{rel}" href="{view.base}/{to}">{label}</a>{gap}</span>'

    goals: dict[tuple[str, str], list[dict]] = {}
    for entry in entries:    # goals in the order they first appear in the day's ledger
        goals.setdefault((entry['area'], entry['goal']), []).append(entry)
    still, closing = blockers(records, day)
    window = span(shift(day, 1 - WINDOW), day)
    date = dt.date.fromisoformat(day)

    body = [f'<article><header><p class="dow">{WEEKDAYS[date.weekday()]}</p>'
            f'<h1>{date.day} {MONTHS[date.month - 1]} {date.year}</h1>']
    carried = (f'<span><a href="#blocked">{mark("blocked")}<b>{len(still)}</b> still blocked</a></span>'
               if still else '')
    if entries:
        body.append(f'<p class="headline">{esc(headline(entries)["result"])}</p>{tallies(entries, carried)}')
    else:    # the period's last day and the day after it may still get lines; earlier days are over
        nothing = 'Nothing recorded yet.' if day >= view.days[-1] else 'Nothing was recorded for this day.'
        body.append(f'<p class="headline none">{nothing}</p>{tallies([], carried) if carried else ""}')
    body.append('</header>')

    for goal, items in goals.items():
        area = f'<span class="area">{esc(area_name(goal[0]))}</span>' if not view.area else ''
        body.append(f'<section class="goal"><h2><span>{esc(goal[1])}</span>{area}</h2>{strip(view, goal, window, day)}')
        for entry in by_kind(items):
            ends = closing.get(id(entry))
            unblocks = (f'<p class="cap">Ends a block open since <a href="{view.base}/{ends}">{short(ends)}</a>.</p>'
                        if ends else '')
            body.append(f'<div class="item {entry["kind"]}"><p class="kind">{mark(entry["kind"])} '
                        f'{KINDS[entry["kind"]].lower()}</p><div><p>{esc(entry["result"])}</p>{pictures(entry)}'
                        f'{figure(entry, day, records)}{unblocks}{evidence(entry.get("evidence", ""))}</div></div>')
        body.append('</section>')

    body.append(blocked_list(view, still, day))
    bare = without_picture(entries, day, records)
    if bare:    # the same lines the build prints: a result should be shown, not only told
        starts = '; '.join(f'“{esc(first_words(e["result"]))}”' for e in bare)
        body.append(f'<p class="foot">{plural(len(bare), "result")} of this day {"has" if len(bare) == 1 else "have"} '
                    f'no picture: {starts}.</p>')
    if silent:
        body.append(f'<p class="foot">Work with no recorded result: {esc(silent)}.</p>')
    if unusable:
        body.append(f'<p class="foot">Ledger lines of this day that could not be read and are not shown: {unusable}.</p>')
    body.append(f'<nav class="days" aria-label="Days">{step("prev")}{step("next")}</nav></article>')
    inside = min(day, view.days[-1])    # the day after the period may fall in a month that has no page yet
    month = inside[:7]
    body.append(f'<aside>{calendar(view, month, day)}{legend()}{heat_strip(view, inside, day)}</aside>')
    area = f' ({view.title})' if view.area else ''
    return page(f'Diary{area}, {short(day, year=True)}', 'day', topbar(view, f'/{day}', month), '\n'.join(body))


def month_page(view: View, month: str, unusable: int) -> str:
    """One month: the calendar as the way in, then the month in numbers, what is still blocked,
    its days with their headlines (newest first), each goal day by day, the heat strip and how
    the pages are made."""
    days = [d for d in month_days(month) if view.days[0] <= d <= view.days[-1]]
    entries = [e for d in days for e in view.records.get(d, [])]
    active = [d for d in days if d in view.records]
    body = [calendar(view, month, big=True), legend(),
            f'<p class="cap">A mark counts what was recorded on that day; a day with results opens when clicked. '
            f'<a href="{view.base}/dates">Latest month with results</a></p>']
    if entries:
        body.append(f'<section><h2>{plural(len(entries), "result")} on {plural(len(active), "day")}</h2>'
                    f'{tallies(entries)}</section>')
    else:
        body.append('<section><h2>Nothing recorded this month</h2></section>')
    # as of the end of the month's last day: later lines must not close what was open then
    still, _ = blockers({d: lines for d, lines in view.records.items() if d <= days[-1]}, shift(days[-1], 1))
    body.append(blocked_list(view, still, days[-1]))
    if active:
        body.append('<section><h2>This month, day by day</h2><ul class="daylist">')
        for d in reversed(active):
            name = first_picture(view.records[d])
            thumb = (f'<a class="thumb" href="{view.base}/{d}" tabindex="-1" aria-hidden="true">'
                     f'<img src="{URL}/media/thumb/{name}" alt="" loading="lazy"></a>') if name else ''
            body.append(f'<li><a class="when" href="{view.base}/{d}"><span>{WEEKDAYS[weekday(d)][:3]}</span> '
                        f'<b>{int(d[8:])}</b></a><div><p><a href="{view.base}/{d}">'
                        f'{esc(headline(view.records[d])["result"])}</a></p>{tallies(view.records[d])}</div>{thumb}</li>')
        body.append('</ul></section>')

    goals = dict.fromkeys((e['area'], e['goal']) for e in entries)
    if goals:
        body.append('<section class="goals"><h2>Goals, day by day</h2>')
        for goal in goals:
            area = f'<span class="area">{esc(area_name(goal[0]))}</span>' if not view.area else ''
            body.append(f'<h3><span>{esc(goal[1])}</span>{area}</h3>{strip(view, goal, days)}')
        body.append('</section>')
    body.append(heat_strip(view, days[-1]))
    body.append('<section class="foot"><h2>How these pages are made</h2><ul>'
                '<li>Still blocked: a blocked line with a <code>key</code> stays listed until a later “now works” or '
                '“decided” line carries the same key; a blocked line without a key shows on its own day only.</li>'
                '<li>A day’s headline is the line marked <code>headline</code>; without one, the first line of its '
                'page (“now works” lines come first).</li>'
                '<li>In a goal’s strip one column is one day and one mark is one result; a gap sets each Monday apart.</li>'
                '<li>A number is drawn beside an earlier one only when the ledger gives both: the same '
                '<code>metric</code> on an earlier day, or the line’s own <code>previous</code>.</li>'
                f'<li>Pages are rebuilt from the ledger files after every recorded line and once a day ({BUILD_TIME}, {DAY_ZONE.key}); '
                'nothing is written by a model.</li>'
                + (f'<li>Ledger lines of this month that could not be read and are not shown: {unusable}.</li>'
                   if unusable else '')
                + '</ul></section>')
    area = f' ({view.title})' if view.area else ''
    return page(f'Diary{area}, {month_name(month)}', 'month', topbar(view, f'/dates/{month}', month, 'Month'),
                '\n'.join(body))


def year_page(view: View, year: str) -> str:
    """One year: a square per day, then its months with their counts, each opening its calendar."""
    first, last = max(f'{year}-01-01', view.days[0]), min(f'{year}-12-31', view.days[-1])
    years = sorted({d[:4] for d in view.days})

    def other(to: str, sign: str) -> str:
        return f'<a class="arrow" href="{view.base}/year/{to}">{sign}</a>' if to in years else f'<span class="arrow">{sign}</span>'

    body = [f'<div class="mhead">{other(str(int(year) - 1), "‹")}<h1 class="quiet">{year}, {esc(view.title.lower())}</h1>'
            f'{other(str(int(year) + 1), "›")}</div>',
            f'<div class="yearheat">{heat(view, f"{year}-01-01", f"{year}-12-31", months=True)}</div>',
            '<table class="months">']
    for month in sorted({d[:7] for d in span(first, last)}, reverse=True):
        entries = [e for d in month_days(month) for e in view.records.get(d, [])]
        active = sum(d in view.records for d in month_days(month))
        counts = tallies(entries) if entries else '<p class="cap">nothing recorded</p>'
        body.append(f'<tr><th scope="row"><a href="{view.base}/dates/{month}">{MONTHS[int(month[5:7]) - 1]}</a></th>'
                    f'<td>{counts}</td><td class="cap">{plural(active, "day") if entries else ""}</td></tr>')
    body.append('</table>')
    area = f' ({view.title})' if view.area else ''
    return page(f'Diary{area}, {year}', 'year', topbar(view, f'/year/{year}', f'{last[:7]}', 'Year'), '\n'.join(body))


PAGE = '''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,">
<title>{title}</title>
<style>
:root{--ink:#242424;--soft:#666;--line:#d9d5cb;--link:#2f5f8f;--blocked:#cf3a2e;--bar:#2a72c8}
*{box-sizing:border-box}
body{font-family:Georgia,'Times New Roman',serif;font-size:19px;line-height:1.7;background:#faf9f6;
color:var(--ink);margin:0}
a{color:var(--link);text-underline-offset:3px}
h1,h2,h3{font-weight:normal;line-height:1.25;margin:0}
p{margin:0}ul{list-style:none;margin:0;padding:0}
code,.e{font-family:ui-monospace,Menlo,Consolas,monospace}
.cap{color:var(--soft);font-size:15px;line-height:1.5}
.m{width:.62em;height:.62em;vertical-align:.02em;flex:none}

.top{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;padding:10px 16px;border-bottom:1px solid var(--line)}
.brand{font-size:22px;color:var(--ink);text-decoration:none}
.chips{display:flex;flex-wrap:wrap;gap:6px}.views{margin-left:auto}
.chip{font-size:15px;line-height:20px;padding:9px 15px;min-width:52px;text-align:center;border:1px solid var(--line);border-radius:99px;
background:#fff;color:var(--ink);text-decoration:none}
.chip.on{background:var(--ink);color:#fff;border-color:var(--ink)}

main{max-width:932px;margin:0 auto;padding:26px 16px 80px}
main.day{max-width:1096px;display:grid;grid-template-columns:316px minmax(0,1fr);column-gap:44px;align-items:start}
main.day>article{grid-column:2;grid-row:1;min-width:0}main.day>aside{grid-column:1;grid-row:1}
section{margin-top:40px}
h1{font-size:34px}h1.quiet{font-size:24px;margin-bottom:14px}
h2{font-size:23px}h3{font-size:19px}

.mhead{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;font-size:19px}
.mhead>a:not(.arrow){color:var(--ink);text-decoration:none}.mhead h1{margin:0}
.arrow{width:40px;height:40px;display:grid;place-items:center;border:1px solid var(--line);background:#fff;
color:var(--ink);text-decoration:none;flex:none}
span.arrow{color:#c5c0b4;background:none}
.cal{width:calc(100% + 8px);margin:0 -4px;table-layout:fixed;border-collapse:separate;border-spacing:4px}
.cal th{font-size:12px;font-weight:normal;color:var(--soft);letter-spacing:.04em;padding:0}
.cal abbr{text-decoration:none}
.cal td{height:52px;padding:0;vertical-align:top;border:1px solid var(--line);font-size:13px;line-height:1.3;
color:#767064;position:relative}
.cal td.blank{border:0}.cal td.out{border-style:dotted;color:#a8a293}
.cal b{display:block;font-weight:normal;padding:3px 5px 0}
.cal td.has{background:#fff;border-color:#a8a293}
.cal a{display:block;color:var(--ink);text-decoration:none}
.cal a::after{content:"";position:absolute;inset:0}
.cal a:hover::after,.cal a:focus-visible::after{background:rgba(47,95,143,.08)}
.cal a b{font-size:15px}
.ks{display:flex;flex-wrap:wrap;gap:0 6px;padding:1px 5px 4px;font-size:12px}
.ks span{white-space:nowrap}.ks .m{margin-right:2px}
.cal td.sel{outline:2px solid var(--ink);outline-offset:-1px}
.cal td.today b::after{content:" today";font-size:10px;color:var(--link)}
.cal td.today{border-color:var(--link);border-style:dashed}
.cal.big td{height:92px;font-size:15px}.cal.big a b{font-size:19px}.cal.big .ks{font-size:15px;gap:0 10px}
.legend{font-size:13px;color:var(--soft);line-height:1.9;margin-top:8px}
.legend span{white-space:nowrap;margin-right:12px}
.weeks{margin-top:22px;border-top:1px dashed var(--line);padding-top:12px}
.weeks h2{font-size:16px;color:var(--soft);margin-bottom:8px}
.heat{display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,auto);grid-auto-columns:minmax(0,1fr);gap:2px;
margin-bottom:8px}
.heat>*{display:block;aspect-ratio:1;background:#ece9e1}
.heat .out{background:none}.heat .pre{background:#f3f1eb}
.heat.named{grid-template-rows:auto repeat(7,auto)}
.heat b{aspect-ratio:auto;background:none;font-weight:normal;font-size:11px;line-height:1.5;color:var(--soft);
white-space:nowrap;overflow:visible;width:0}.heat .l1{background:#b9cfb2}.heat .l2{background:#86a97d}.heat .l3{background:#4d7c44}
.heat .cur{outline:2px solid var(--ink);outline-offset:-1px}
.yearheat .heat{max-width:none!important}

.dow{color:var(--soft);font-size:17px}
.headline{font-size:22px;line-height:1.5;margin:14px 0;padding-left:14px;border-left:3px solid var(--ink)}
.headline.none{border-color:var(--line);color:var(--soft)}
.tallies{display:flex;flex-wrap:wrap;gap:2px 20px;font-size:16px;color:var(--soft)}
.tallies b{font-weight:normal;font-size:22px;color:var(--ink);margin:0 5px 0 4px}
.tallies a{color:inherit}
.goal h2,.goals h3{display:flex;justify-content:space-between;align-items:baseline;gap:12px;
border-bottom:1px solid var(--line);padding-bottom:4px}
.goals h3{margin-top:20px}
.area{font-size:14px;color:var(--soft);white-space:nowrap}
.mom{display:flex;flex-wrap:wrap;align-items:flex-end;gap:4px 14px;margin:8px 0 2px}
.strip{display:inline-flex;flex-wrap:wrap;gap:8px 0}
.c{width:20px;min-height:26px;display:flex;flex-direction:column-reverse;align-items:center;gap:3px;
padding-bottom:4px;border-bottom:2px solid var(--line);text-decoration:none;color:#707070;line-height:1}
.c .m{width:9px;height:9px}.c i{font-style:normal;font-size:12px}
.c.wk{margin-left:8px}.c.wk:first-child{margin-left:0}.c.cur{border-bottom-color:var(--ink)}
a.c:hover,a.c:focus-visible{background:#efece4}
.item{display:grid;grid-template-columns:118px minmax(0,1fr);column-gap:12px;padding:12px 0;
border-bottom:1px dotted #bdb8ab}
.kind{font-size:15px;color:var(--soft);white-space:nowrap;padding-top:4px}
.item.blocked>div{border-left:3px solid var(--blocked);padding-left:12px}
.e{font-size:13px;line-height:1.5;color:var(--soft);margin-top:4px;overflow-wrap:anywhere}
.shots{margin:10px 0 8px}.shots img{display:block;width:100%;height:auto;border:1px solid var(--line);background:#fff}
.shots .pic{display:block}.shots .pic+.pic{margin-top:8px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:8px;align-items:start}
.pair span{display:block;font-size:14px;color:var(--soft);margin-bottom:2px}
.pair+.pic{margin-top:8px}
dialog.zoom{border:0;padding:0;background:none;max-width:98vw;max-height:98vh}
dialog.zoom::backdrop{background:rgba(20,20,20,.82)}
dialog.zoom img{display:block;max-width:98vw;max-height:96vh;width:auto;height:auto;background:#fff}
figure{margin:2px 0 4px}
.num{font-size:15px;color:var(--soft);line-height:1.3}
.num b{font-weight:normal;font-size:34px;color:var(--ink);margin-right:6px;font-variant-numeric:tabular-nums}
.bars{border-collapse:collapse;width:100%;max-width:500px;font-size:14px;line-height:1.3;margin-top:4px;
font-variant-numeric:tabular-nums}
.bars th{font-weight:normal;text-align:left;white-space:nowrap;padding:3px 10px 3px 0;color:var(--soft);width:1%}
.bars td{padding:3px 0}.bars td:last-child{padding-left:8px;width:1%;text-align:right}
.bar span{display:block;height:9px;background:#9db9dc;border-radius:0 3px 3px 0}
.now .bar span{background:var(--bar)}.now th,.now td{color:var(--ink)}
figcaption{font-size:13px;color:var(--soft);line-height:1.4;margin-top:2px}
.still{margin-top:28px}
.still li{background:#fbf1ee;border:1px solid #e6c9c2;padding:10px 14px;margin-top:8px;font-size:18px}
.still h3{font-size:16px;color:#9a2f22}
.foot{font-size:15px;color:var(--soft);line-height:1.5;margin-top:22px;border-top:1px dashed var(--line);padding-top:8px}
.foot h2{font-size:15px}.foot li{margin-top:4px}.foot code{font-size:13px}
nav.days{display:flex;justify-content:space-between;gap:12px;font-size:17px;margin-top:26px}
nav.days>:last-child{text-align:right}nav.days .cap{display:block;font-size:13px}.off{color:#707070}
.daylist li{display:grid;grid-template-columns:60px minmax(0,1fr) auto;column-gap:14px;padding:12px 0;
border-bottom:1px solid var(--line)}.daylist{border-top:1px solid var(--line);margin-top:10px}
.when{text-decoration:none;color:var(--soft);font-size:15px;line-height:1.2}
.when b{display:block;font-weight:normal;font-size:28px;color:var(--ink)}
.thumb img{display:block;width:132px;height:88px;object-fit:cover;border:1px solid var(--line)}
.daylist p a{color:var(--ink);text-decoration-color:#b9b4a6}.daylist .tallies{font-size:15px}.daylist .tallies b{font-size:18px}
.months{border-collapse:collapse;width:100%;margin-top:26px}
.months th,.months td{border-top:1px solid var(--line);padding:10px 12px 10px 0;text-align:left;font-weight:normal;
vertical-align:baseline}.months td:last-child{text-align:right;padding-right:0;white-space:nowrap}

@media(max-width:860px){
main.day{display:block}main.day>aside{margin-top:44px;border-top:1px solid var(--line);padding-top:22px}
.views{margin-left:0}h1{font-size:30px}
.item{display:block}.kind{padding:0 0 2px}
.cal.big td{height:64px;font-size:13px}.cal.big a b{font-size:15px}.cal.big .ks{font-size:12px;gap:0 6px}
.yearheat .heat{gap:1px}.months td:last-child{display:none}
.thumb img{width:84px;height:60px}}
</style></head><body>
{top}
<main class="{kind}">
{body}
</main><script>
// Without this script every page still reads and every link works. It adds three conveniences:
// a click on a picture enlarges it over the page (without the script, or with a modifier key, the
// click opens the picture itself); today's cell is marked (the pages are built once a day, so only
// the browser knows today); left and right arrows open the previous and next day.
try{var now=new Intl.DateTimeFormat('en-CA',{timeZone:'{zone}'}).format(new Date());
  document.querySelectorAll('td[data-day="'+now+'"]').forEach(function(c){c.classList.add('today')});}catch(e){}
var zoom=document.createElement('dialog');zoom.className='zoom';
zoom.setAttribute('aria-label','Enlarged picture. Click it or press Escape to close.');
if(zoom.showModal){document.body.appendChild(zoom);zoom.addEventListener('click',function(){zoom.close()});}
document.addEventListener('keydown',function(e){
  if(zoom.open||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||/INPUT|TEXTAREA/.test(e.target.tagName))return;
  var rel=e.key==='ArrowLeft'?'prev':e.key==='ArrowRight'?'next':'';
  var a=rel&&document.querySelector('a[rel='+rel+']');if(a)location.href=a.href;});
document.addEventListener('click',function(e){
  var p=e.target.closest&&e.target.closest('a.pic');
  if(!p||!zoom.showModal||zoom.open||e.button||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;
  e.preventDefault();zoom.innerHTML='';var big=new Image();big.src=p.href;big.alt=p.firstChild.alt;
  zoom.appendChild(big);zoom.showModal();});
</script></body></html>
'''


# ---- commands --------------------------------------------------------------------------------

def store_image(source: Path) -> str:
    """Put a picture in the media folder and return its media name.

    The picture is stored as WebP inside IMAGE_WIDTH x IMAGE_HEIGHT pixels (never enlarged),
    upright (a phone photo's orientation tag is applied), with a thumbnail at most THUMB_WIDTH
    wide; a transparent picture is laid on the page's background and only the first frame of an
    animation is kept. Nothing of the source but its pixels is stored: no file name, no
    metadata. The name is the hash of the stored bytes, so the same picture given twice is one
    file, and each file appears complete or not at all. This is the one place that needs
    Pillow: the build reads no pixels, so cron runs on the standard library alone.
    """
    from PIL import Image, ImageOps
    with Image.open(source) as opened:
        upright = ImageOps.exif_transpose(opened)
        if upright.mode in ('RGBA', 'LA', 'P'):
            layer = upright.convert('RGBA')
            flat = Image.new('RGB', layer.size, '#faf9f6')
            flat.paste(layer, mask=layer.getchannel('A'))
        else:
            flat = upright.convert('RGB')

    def encoded(width: int, height: int) -> bytes:
        scale = min(1, width / flat.width, height / flat.height)
        scaled = flat if scale == 1 else flat.resize(
            (max(1, round(flat.width * scale)), max(1, round(flat.height * scale))), Image.LANCZOS)
        out = io.BytesIO()
        scaled.save(out, 'WEBP', quality=84, method=6)
        return out.getvalue()

    full = encoded(IMAGE_WIDTH, IMAGE_HEIGHT)
    name = hashlib.sha256(full).hexdigest()[:16] + '.webp'
    for file, data in ((media(name, thumb=True), encoded(THUMB_WIDTH, IMAGE_HEIGHT)), (media(name), full)):
        file.parent.mkdir(parents=True, exist_ok=True)
        if not file.exists():
            partial = file.with_name(f'.{file.name}.{os.getpid()}.partial')
            partial.write_bytes(data)
            os.replace(partial, file)
    return name


def add(args) -> None:
    """Append one result to the day's ledger; refuse an entry that states no result or belongs nowhere.

    A line needs a repository or an area (a personal entry has no repository). The optional
    flags write the optional fields of the same name; a field not given is not written.
    `--image FILE` (repeatable) stores a picture and names it in `images`; one
    `--image before=FILE` with one `--image after=FILE` stores the pair shown side by side. The
    site is then rebuilt (the same build as the nightly one), so the line shows at once; if
    that build fails the line is still recorded and the command exits with the error.
    """
    if len(args.result.split()) < 4:
        sys.exit('the result must be a sentence: what is now true, with its number if it has one')
    if args.repo and args.repo not in REPOS:
        sys.exit(f'--repo: {args.repo} is not in the config; known: {", ".join(REPOS) or "none"} (or give --area)')
    if not args.repo and not slug(args.area or ''):
        sys.exit('give --repo (a repository named in the config) or --area (any part of work or life)')
    if SERVER_PATH.search(' '.join(filter(None, (args.goal, args.result, args.caption)))):
        sys.exit('the goal, result or caption names a path on the machine: readers may have no access to it. '
                 'Say what is true and attach a picture (--image); the path belongs in --evidence.')
    sources: dict[str, list[Path]] = {'': [], 'before': [], 'after': []}
    for given in args.image or []:    # "before=FILE" and "after=FILE" mark the pair; a bare FILE is a plain picture
        label, _, path = given.partition('=') if given.startswith(('before=', 'after=')) else ('', '', given)
        if not Path(path).is_file():
            sys.exit(f'--image: {path} is not a file; nothing was recorded')
        sources[label].append(Path(path))
    if len(sources['before']) != len(sources['after']) or len(sources['before']) > 1:
        sys.exit('--image: give one before=FILE together with one after=FILE; nothing was recorded')
    entry = {
        'at': dt.datetime.now(DAY_ZONE).isoformat(timespec='seconds'),
        'goal': args.goal.strip(), 'kind': args.kind, 'result': args.result.strip(),
        'evidence': args.evidence.strip(), 'repo': args.repo, 'area': slug(args.area or ''),
        'by': args.by.strip(), 'headline': args.headline, 'key': args.key, 'metric': args.metric,
        'value': args.value, 'unit': args.unit, 'previous': args.previous, 'max': args.max,
        'images': [store_image(source) for source in sources['']],
        'image_before': ''.join(store_image(source) for source in sources['before']),
        'image_after': ''.join(store_image(source) for source in sources['after']),
        'caption': (args.caption or '').strip(),
    }
    entry = {field: value for field, value in entry.items()    # a field not given is left out; 0 is a value
             if value is not None and value is not False and value != '' and value != []}
    day = args.date or today()
    ledger = DIARY / 'ledger' / f'{day}.jsonl'
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, 'a') as out:
        out.write(json.dumps(entry, ensure_ascii=False) + '\n')
    print(f'recorded in {ledger}')
    build(argparse.Namespace(date=day, all=False))    # the line is on the site at once, not at the nightly build


def write(file: Path, text: str) -> None:
    """Put `text` in `file` in one step, and only when it differs.

    A reader never gets half a page, and a page that did not change keeps its modification
    time, so the browser's cached copy stays valid.
    """
    if file.exists() and file.read_text() == text:
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    partial = file.with_name(f'.{file.name}.partial')
    partial.write_text(text)
    os.replace(partial, file)


def markdown(day: str, entries: list[dict], silent: str) -> str:
    """The day as Markdown: goals in ledger order, results in the order of KINDS."""
    md = [f'# {day}', '']
    if not entries:
        md.append('No result was recorded for this day.')
    for goal in dict.fromkeys(entry['goal'] for entry in entries):
        md += [f'## {goal}', '']
        md += [f"- **{KINDS[e['kind']]}:** {e['result']} _(evidence: {e.get('evidence', '')})_"
               for e in by_kind(entries) if e['goal'] == goal]
        md.append('')
    if silent:
        md += ['## Work with no recorded result', '', silent, '']
    return '\n'.join(md) + '\n'


def build(args) -> None:
    """Rebuild under a lock: one build at a time.

    `add` runs in several sessions and the nightly build may start meanwhile. Each build reads
    the ledgers after it holds the lock, so the last one to run includes every recorded line,
    and two builds never write the same file at once.
    """
    DIARY.mkdir(parents=True, exist_ok=True)
    with open(DIARY / '.build.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rebuild(args)


def rebuild(args) -> None:
    """Write the day's Markdown and the optional copy of its page, and rewrite the whole site.

    The site covers every day from the first day with a served line to the later of today and
    the last such day, whatever `--date` is: the date only chooses which day's Markdown is
    written. One more day page is written for the day after that period, so that the page of
    "today" exists from midnight until the first build of the new day; no calendar or count
    includes it. `--all` also writes the Markdown and the page copy of every day that has a
    ledger. Files in SITE that this build did not write are removed, so SITE is always exactly
    what the ledgers give (an area that is no longer served leaves no page behind).

    Lines that could not be read have no area, so their count is shown on the all-areas pages only.
    """
    args.date = args.date or today()
    ledgers = ledger_days()
    read_days = {day: read(day) for day in ledgers}
    everything = {day: lines for day, (entries, _) in read_days.items()
                  if (lines := [e for e in entries if SERVED_AREAS is None or e['area'] in SERVED_AREAS])}
    unusable = {day: n for day, (_, n) in read_days.items() if n}
    last = max(list(everything) + [today()])
    days = span(min(everything, default=last), last)
    areas = tuple(sorted({e['area'] for entries in everything.values() for e in entries}))
    activity = commits(min(days[0], args.date), max(last, args.date))
    repos = [r for r in REPOS if SERVED_AREAS is None or REPO_AREA.get(r) in SERVED_AREAS]

    pages = {}
    for area in ('',) + areas:
        records = {day: mine for day, entries in everything.items()
                   if (mine := [e for e in entries if not area or e['area'] == area])}
        view = View(area, records, days, areas)
        mine = [r for r in repos if not area or REPO_AREA.get(r) == area]
        prefix = f'area/{area}/' if area else ''
        for day in days:    # commits are set against every served line of the day, whatever its area
            silent = silent_repos(everything.get(day, []), activity.get(day, {}), mine)
            pages[f'{prefix}{day}.html'] = day_page(view, day, silent, 0 if area else unusable.get(day, 0))
        pages[f'{prefix}{shift(last, 1)}.html'] = day_page(view, shift(last, 1), '', 0)
        for month in sorted({d[:7] for d in days}):
            unread = 0 if area else sum(n for d, n in unusable.items() if d[:7] == month)
            pages[f'{prefix}dates/{month}.html'] = month_page(view, month, unread)
        for year in sorted({d[:4] for d in days}):
            pages[f'{prefix}year/{year}.html'] = year_page(view, year)
        latest = max(records, default=last)
        pages[f'{prefix}dates.html'] = pages[f'{prefix}dates/{latest[:7]}.html']
        pages[f'area/{area}.html' if area else 'index.html'] = pages[f'{prefix}{latest}.html']
    for name, text in pages.items():
        write(SITE / name, text)
    for stale in set(SITE.rglob('*.html')) - {SITE / name for name in pages}:
        stale.unlink()

    for day in ledgers if args.all else [args.date]:
        silent = silent_repos(everything.get(day, []), activity.get(day, {}), repos)
        write(DIARY / f'{day}.md', markdown(day, everything.get(day, []), silent))
        copy = Path(PAGES_COPY.replace('{day}', day)).expanduser() if PAGES_COPY else None
        if copy and copy.parent.is_dir() and f'{day}.html' in pages:
            write(copy, pages[f'{day}.html'])
    entries = everything.get(args.date, [])
    print(f'{DIARY / (args.date + ".md")}: {len(entries)} results, {len({e["goal"] for e in entries})} goals; '
          f'site: {len(days)} days, {len(areas)} areas, {len(pages)} pages in {SITE}')
    bare = without_picture(entries, args.date, everything)
    if bare:    # every night's log names them, as the day's page does
        print(f'{args.date}: {plural(len(bare), "result")} with no picture:')
        for entry in bare:
            print(f'  - {first_words(entry["result"], 12)}')


def cron_line(config: Path) -> tuple[str, str]:
    """(the crontab line of the nightly build, the part of it that identifies it as this diary's).

    BUILD_TIME is a time in DAY_ZONE; cron runs on the machine's clock, so the line carries that
    moment in the machine's zone as it is today (after a clock change, `install` again).
    """
    hour, minute = (int(part) for part in BUILD_TIME.split(':'))
    at = dt.datetime.now(DAY_ZONE).replace(hour=hour, minute=minute, second=0, microsecond=0).astimezone()
    named = '' if config == CONFIG else f' --config {config}'
    command = f'{Path(__file__).resolve()}{named} build >>'
    return f'{at.minute} {at.hour} * * * {sys.executable} {command} {DIARY / "cron.log"} 2>&1', command


def install(args) -> None:
    """Make this machine keep a diary: a config (when there is none), the folders, the nightly cron line.

    Safe to run again: an existing config is kept, and the crontab is rewritten only when this
    diary's line is missing or differs. That line is recognised by this script's path and its
    `build` command; every other crontab line is passed through untouched, in its place.
    """
    if not args.config.exists():
        args.config.parent.mkdir(parents=True, exist_ok=True)
        first = {'root': args.root or str(Path.home() / 'diary'), 'timezone': args.timezone or 'UTC', 'build_time': '23:55',
                 'url': '/diary', 'repos': {}, 'served_areas': None, 'links': {}, 'pages_copy': None, 'passcode': ''}
        args.config.write_text(json.dumps(first, indent=2) + '\n')
        print(f'wrote {args.config}: set the timezone and the repositories to watch there')
    configure(args.config)
    for folder in (DIARY / 'ledger', SITE / 'media' / 'thumb'):
        folder.mkdir(parents=True, exist_ok=True)
    line, mine = cron_line(args.config)
    if not shutil.which('crontab'):
        print(f'no crontab on this machine; run the nightly build some other way:\n  {line}')
        return
    listed = subprocess.run(['crontab', '-l'], capture_output=True, text=True)
    lines = listed.stdout.splitlines() if listed.returncode == 0 else []    # "no crontab for user" is an empty one
    wanted = [line if mine in old else old for old in lines] + ([] if any(mine in old for old in lines) else [line])
    if wanted != lines:
        subprocess.run(['crontab', '-'], input='\n'.join(wanted) + '\n', text=True, check=True)
    print(f'{"wrote" if wanted != lines else "kept"} the cron line: {line}')


def serve(args) -> None:
    """Serve the site with the standard library, for a machine that has no gateway in front.

    <url>/a/b is site/a/b.html and <url>/media/... is a stored picture; nothing else is
    reachable: a path part holds only a-z, 0-9 and '-', and a picture's name is 16 hex digits.
    Bound to this machine only by default. Bound wider it refuses to start without a passcode
    in the config and asks every request for it (HTTP Basic, any user name).
    """
    local = args.host in ('127.0.0.1', 'localhost', '::1')
    if not local and not PASSCODE:
        sys.exit(f'--host {args.host} lets other machines read the diary: set "passcode" in the config first')
    pages = re.compile(re.escape(URL) + r'((?:/[a-z0-9][a-z0-9-]*)*)')
    stored = re.compile(re.escape(URL) + r'/(media/(?:thumb/)?[0-9a-f]{16}\.(?:jpg|png|webp))')
    kinds = {'.html': 'text/html; charset=utf-8', '.webp': 'image/webp', '.jpg': 'image/jpeg', '.png': 'image/png'}

    class Site(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            try:    # "Basic <base64 of user:passcode>"; anything else is no passcode
                given = base64.b64decode(self.headers.get('Authorization', '')[6:]).partition(b':')[2]
            except ValueError:
                given = b''
            path = self.path.split('?', 1)[0]
            page, picture = pages.fullmatch(path), stored.fullmatch(path)
            file = SITE / f"{page.group(1)[1:] or 'index'}.html" if page else SITE / picture.group(1) if picture else None
            if not local and not hmac.compare_digest(given, PASSCODE.encode()):
                self.send_response(401)
                self.send_header('WWW-Authenticate', 'Basic realm="diary"')
                body = b'Passcode required'
            elif path in ('', '/'):
                self.send_response(302)
                self.send_header('Location', URL)
                body = b''
            elif file and file.is_file():
                self.send_response(200)
                self.send_header('Content-Type', kinds[file.suffix])
                body = file.read_bytes()
            else:
                self.send_response(404)
                body = b'Not found'
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    print(f'serving {SITE} at http://{args.host}:{args.port}{URL}')
    http.server.ThreadingHTTPServer((args.host, args.port), Site).serve_forever()


def a_day(text: str) -> str:
    """The command line's date, refused unless it is a real YYYY-MM-DD: it names a ledger file."""
    if not is_day(text):
        raise argparse.ArgumentTypeError('a date is written YYYY-MM-DD')
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--config', type=Path, default=CONFIG, help=f'the config file (default {CONFIG})')
    commands = parser.add_subparsers(dest='command', required=True)
    adder = commands.add_parser('add', help='record one result')
    adder.add_argument('--goal', required=True, help='the outcome this serves, in a few words')
    adder.add_argument('--kind', required=True, choices=list(KINDS))
    adder.add_argument('--result', required=True, help='one sentence: what is now true')
    adder.add_argument('--evidence', required=True, help='path or URL where it can be checked (only links are shown)')
    adder.add_argument('--repo', help='a repository named in the config; not needed with --area')
    adder.add_argument('--area', help='the part of work or life it belongs to; default: the area of --repo')
    adder.add_argument('--by', default='', help='who recorded it')
    adder.add_argument('--date', type=a_day, help='the day it belongs to (default: today)')
    adder.add_argument('--headline', action='store_true', help="make this the day's headline")
    adder.add_argument('--key', help='names a blocker: the same key on a later works/decided line ends it')
    adder.add_argument('--metric', help='what is measured; the same text on a later day draws both')
    adder.add_argument('--value', type=float, help="the result's number, as the sentence states it")
    adder.add_argument('--unit', help='what the number counts')
    adder.add_argument('--previous', type=float, help='the value before, when the sentence states one')
    adder.add_argument('--max', type=float, help='the upper end of the scale (1 for a 0-1 score)')
    adder.add_argument('--image', action='append', metavar='[before=|after=]FILE',
                       help='a picture that shows the result (repeatable); before=FILE and after=FILE make a pair')
    adder.add_argument('--caption', help='one line under the pictures, only when they need one')
    adder.set_defaults(run=add)
    builder = commands.add_parser('build', help="write the day's diary and the site")
    builder.add_argument('--date', type=a_day, help="the day whose Markdown is written (default: today)")
    builder.add_argument('--all', action='store_true', help="also rewrite every day's Markdown and page copy")
    builder.set_defaults(run=build)
    installer = commands.add_parser('install', help='write a first config, create the folders, add the nightly cron line')
    installer.add_argument('--root', help='where the diary lives, for a new config (default: ~/diary)')
    installer.add_argument('--timezone', help='the zone of a diary day, for a new config (default: UTC)')
    installer.set_defaults(run=install)
    server = commands.add_parser('serve', help='serve the site without a gateway')
    server.add_argument('--port', type=int, default=8081)
    server.add_argument('--host', default='127.0.0.1', help='0.0.0.0 needs a passcode in the config')
    server.set_defaults(run=serve)
    args = parser.parse_args()
    if args.command != 'install':
        configure(args.config)
    args.run(args)


if __name__ == '__main__':
    main()
