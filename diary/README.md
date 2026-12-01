# Daily diary

One diary for everything you do, work and personal: **results, not activity**. Each result is one
line with a picture; a nightly build turns the lines into a small static site with a month
calendar, a page per day and a page per area.

```
 add (you, or an agent)            build (cron, and after every add)         serve
 ──────────────────────            ─────────────────────────────────         ─────
 one JSON line per result   ──▶    static pages in <root>/site/       ──▶    your gateway, or
 + its pictures                    no model, no network                      diary.py serve
 <root>/ledger/DAY.jsonl           same ledger → same bytes
```

`diary.py` is one file. The build uses the Python standard library only (3.10+). Storing pictures
(`add --image`) needs [Pillow](https://pypi.org/project/pillow/).

## Install

```bash
python3 diary/diary.py install --root ~/diary --timezone Europe/Paris
```

This writes `~/.config/diary/config.json` if there is none (see `config.example.json`), creates the
folders and adds one crontab line for the nightly build. It is safe to run again: it keeps an existing
config and never touches other crontab lines. `./setup.sh --diary` runs it for you.

Every machine-specific value lives in that config; use `--config FILE` before the command to keep a
second diary.

| Key | Meaning |
|---|---|
| `root` | folder that holds `ledger/`, `site/` and the Markdown files |
| `timezone` | the zone whose calendar day is a diary day |
| `build_time` | `HH:MM` in that zone for the nightly build (run `install` again after changing it) |
| `url` | address prefix of the site, default `/diary` |
| `repos` | `{name: {"path": ..., "area": ...}}`: repositories whose commits are counted; a line with `--repo name` belongs to that area |
| `served_areas` | `null` = every area; a list = only those reach the site (then run `build --all`) |
| `links` | `{folder: address prefix}`: evidence files under a folder your gateway already serves become links |
| `pages_copy` | optional file name containing `{day}`: a copy of each day's page |
| `passcode` | required by `serve` when it is bound beyond this machine |

## Record a result

```bash
python3 diary/diary.py add --area health --kind measured \
  --goal "Run 5 km without stopping" \
  --result "Ran 4 km in 26 minutes, the longest so far." \
  --value 4 --previous 3 --unit km --metric "Longest run" \
  --image route.jpg --evidence "watch"
```

- `--kind`: `works`, `measured`, `learned`, `decided` or `blocked`.
- `--area` (anything) or `--repo` (a name from the config); one of the two.
- **Show it.** `--image FILE` (repeatable) attaches a picture; `--image before=A --image after=B` shows a
  pair side by side. Numbers given as `--value` with `--previous` (or the same `--metric` on a later
  day) are drawn as bars by the build.
- `--key NAME` on a blocked line keeps it under "still blocked" until a later `works` or `decided`
  line carries the same key. `--headline` makes the line the day's headline.
- Readers may have no access to your machine: a path in the sentence is refused, and evidence is shown
  only when it is an http(s) link.

`add` rebuilds the site, so the line shows at once.

## Build

```bash
python3 diary/diary.py build          # what cron runs
python3 diary/diary.py build --all    # also rewrite every day's Markdown (and page copy)
```

The build prints, and the day's page shows, every result that has no picture.

## Serve

The site is plain files under `<root>/site/`. Two ways:

1. **Behind a gateway you already run.** Map `<url>/a/b` to `site/a/b.html` and
   `<url>/media/(thumb/)?<16 hex>.(webp|jpg|png)` to `site/media/…`; accept nothing else.
2. **Built in.**
   ```bash
   python3 diary/diary.py serve --port 8081              # this machine only
   python3 diary/diary.py serve --port 8081 --host 0.0.0.0   # needs "passcode" in the config
   ```
   Bound beyond this machine it asks every request for the passcode (HTTP Basic, any user name). It is
   plain HTTP: put TLS in front of it before using it over a network you do not trust.

## Check

```bash
python3 diary/check.py
```

Runs a fresh install in a scratch home with a stand-in `crontab`, records lines (with pictures when
Pillow is present), builds twice, serves, and checks the pages. It touches nothing outside its
temporary folder.

## What is never in this repository

Ledgers, pictures, configs with real paths, passcodes. They live under your `root` and in
`~/.config/diary/`.
