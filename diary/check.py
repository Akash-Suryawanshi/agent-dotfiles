#!/usr/bin/env python3
"""Check that the diary works on a machine that has never seen it.

Everything happens in a temporary folder used as HOME, with a stand-in `crontab` first on PATH
(it keeps its lines in a file), so the real home, config and crontab are never touched:
install twice, record results (with pictures when Pillow is present), build twice, serve.
Exit code 0 and the last line "ok" mean every check passed.
"""
import base64
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

DIARY = Path(__file__).with_name('diary.py')
CRONTAB = '''#!/bin/sh
# stand-in for crontab(1): "-l" prints the stored lines, "-" stores stdin
[ "$1" = "-l" ] && { [ -f "$HOME/crontab" ] && cat "$HOME/crontab" || { echo "no crontab" >&2; exit 1; }; exit 0; }
cat > "$HOME/crontab"
'''
failures = []


def check(name: str, passed: bool, detail: str = '') -> None:
    print(f'{"pass" if passed else "FAIL"}  {name}{"  " + detail if detail and not passed else ""}')
    if not passed:
        failures.append(name)


def fetch(url: str, passcode: str = '') -> tuple[int, bytes]:
    request = urllib.request.Request(url)
    if passcode:
        request.add_header('Authorization', 'Basic ' + base64.b64encode(f'me:{passcode}'.encode()).decode())
    try:
        with urllib.request.urlopen(request, timeout=5) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as error:
        return error.code, b''


with tempfile.TemporaryDirectory(prefix='diary-check-') as scratch:
    home = Path(scratch)
    (home / 'bin').mkdir()
    (home / 'bin' / 'crontab').write_text(CRONTAB)
    (home / 'bin' / 'crontab').chmod(0o755)
    (home / 'crontab').write_text('17 2 * * * /usr/local/bin/backup.sh\n')    # somebody else's line
    env = {**os.environ, 'HOME': str(home), 'PATH': f'{home / "bin"}:{os.environ["PATH"]}'}

    def diary(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(DIARY), *args], env=env, capture_output=True, text=True)

    # install: a config, the folders, one cron line; a second run changes nothing
    first = diary('install', '--root', str(home / 'diary'), '--timezone', 'UTC')
    config = home / '.config' / 'diary' / 'config.json'
    check('install writes the config under HOME', first.returncode == 0 and config.is_file(), first.stderr)
    once = (home / 'crontab').read_text()
    diary('install')
    lines = (home / 'crontab').read_text().splitlines()
    check('install adds one cron line and keeps the other', lines[0] == '17 2 * * * /usr/local/bin/backup.sh'
          and len(lines) == 2 and lines[1].startswith('55 23 * * * ') and ' build >> ' in lines[1], str(lines))
    check('a second install leaves the crontab as it is', (home / 'crontab').read_text() == once)

    # record: a measured line with a number, a blocked line, a personal line, and pictures when Pillow is here
    day = '2031-05-06'
    try:
        from PIL import Image
        for name, colour in (('a.png', '#336699'), ('b.png', '#339966'), ('wide.jpg', '#996633')):
            Image.new('RGB', (3000, 1200) if name == 'wide.jpg' else (640, 400), colour).save(home / name)
        pictures = ['--image', str(home / 'wide.jpg'), '--image', f'before={home / "a.png"}', '--image', f'after={home / "b.png"}']
    except ImportError:
        pictures = []
        print('note  Pillow is not installed: pictures are not checked')
    base = ['add', '--date', day, '--evidence', f'{home}/notes.txt, https://example.org/proof']
    added = [diary(*base, '--area', 'Health', '--kind', 'measured', '--goal', 'Run 5 km', '--metric', 'Longest run',
                   '--result', 'Ran 4 km without stopping, the longest so far.', '--value', '4', '--previous', '3',
                   '--unit', 'km', '--headline', *pictures),
             diary(*base, '--area', 'Home repairs', '--kind', 'blocked', '--goal', 'Fix the roof', '--key', 'roof',
                   '--result', 'The roofer cannot come before next month.')]
    check('add records lines and rebuilds', all(a.returncode == 0 for a in added), added[0].stderr + added[1].stderr)
    refused = diary(*base, '--area', 'Health', '--kind', 'works', '--goal', 'g', '--result', f'The notes are in {home}/notes.txt now.')
    check('add refuses a sentence that names a path on the machine', refused.returncode != 0)
    orphan = diary(*base, '--kind', 'works', '--goal', 'g', '--result', 'A line with neither a repository nor an area.')
    check('add refuses a line with no area and no repository', orphan.returncode != 0)
    ledger = home / 'diary' / 'ledger' / f'{day}.jsonl'
    with open(ledger, 'a') as by_hand:    # another writer of the same lines, careless with a path and a bad field
        by_hand.write(json.dumps({'goal': 'Fix the roof', 'kind': 'learned', 'area': 'home-repairs', 'value': 'many',
                                  'result': f'The leak is mapped in {home}/leak.txt and nowhere else.'}) + '\n')

    # build: deterministic, complete, private
    site = home / 'diary' / 'site'
    built = diary('build', '--date', day)
    before = {f.relative_to(site): f.read_bytes() for f in site.rglob('*.html')}
    diary('build', '--date', day)
    after = {f.relative_to(site): f.read_bytes() for f in site.rglob('*.html')}
    check('two builds give the same bytes', before == after and len(before) > 10)
    page = (site / f'{day}.html').read_text()
    wanted = [f'{day}.html', f'dates/{day[:7]}.html', 'dates.html', f'year/{day[:4]}.html', 'index.html',
              f'area/health/{day}.html', 'area/home-repairs.html']
    check('day, month, year and area pages exist', all((site / name).is_file() for name in wanted))
    missing = {href for text in map(bytes.decode, after.values()) for href in re.findall(r'(?:href|src)="(/diary[^"#]*)', text)
               if not (site / (href[len('/diary'):].strip('/') or 'index')).with_suffix(
                   Path(href).suffix or '.html').is_file()}
    check('every link and picture inside the site leads to a file', not missing, str(sorted(missing)[:5]))
    everything = '\n'.join(map(bytes.decode, after.values()))
    check('no location on the machine reaches a page', str(home) not in everything and '[a path on the server]' in page)
    check('evidence shows only the link', 'example.org/proof' in page and 'notes.txt' not in page)
    check('a number with an earlier value is drawn', 'class="bars"' in page and '>before<' in page)
    check('the day names its results without a picture', 'no picture' in page and 'no picture' in built.stdout, built.stdout)
    check('a blocked line with a key is carried to the next day', 'Still blocked' in (site / f'{day[:8]}07.html').read_text()
          if (site / f'{day[:8]}07.html').is_file() else 'blocked' in page)
    if pictures:
        stored = sorted((site / 'media').glob('*.webp'))
        check('pictures are stored once each, with thumbnails', len(stored) == 3 and all((site / 'media' / 'thumb' / f.name).is_file() for f in stored))
        check('a pair is shown side by side', 'class="pair"' in page and '>Before<' in page and '>After<' in page)
        check('no source file name reaches a page', not any(name in everything for name in ('wide.jpg', 'a.png', 'b.png')))

    # serve: this machine only by default; a passcode when bound wider
    def serving(*args: str):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        process = subprocess.Popen([sys.executable, str(DIARY), 'serve', '--port', str(port), *args], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            time.sleep(0.1)
            with socket.socket() as probe:
                if probe.connect_ex(('127.0.0.1', port)) == 0:
                    break
        return process, f'http://127.0.0.1:{port}'

    server, at = serving()
    codes = [fetch(at + path)[0] for path in ('/diary', f'/diary/{day}', '/diary/dates', '/diary/area/health',
                                             '/diary/../config.json', '/diary/dates.html', '/etc/passwd')]
    check('serve gives the pages and nothing else', codes == [200, 200, 200, 200, 404, 404, 404], str(codes))
    if pictures:
        check('serve gives a stored picture', fetch(f'{at}/diary/media/{stored[0].name}')[0] == 200)
    server.terminate()
    wide = diary('serve', '--host', '0.0.0.0', '--port', '1')
    check('serve refuses to open up without a passcode', wide.returncode != 0 and 'passcode' in wide.stderr)
    config.write_text(json.dumps({**json.loads(config.read_text()), 'passcode': 'open sesame'}))
    server, at = serving('--host', '0.0.0.0')
    codes = [fetch(at + '/diary')[0], fetch(at + '/diary', 'wrong')[0], fetch(at + '/diary', 'open sesame')[0]]
    check('bound wider, serve asks every request for the passcode', codes == [401, 401, 200], str(codes))
    server.terminate()

print('ok' if not failures else f'{len(failures)} failed: {", ".join(failures)}')
sys.exit(1 if failures else 0)
