"""Signal/Noise: choose which downloaded candidate each banner uses, after looking at
social/candidates/<date>.jpg.

Usage: python scripts/pick_images.py 2026-12-07 "Maxon Plus=2" "Claude Projects=0"
  LABEL=N  use candidate N (1-3) for the banner with that data-label
  LABEL=0  use no downloaded image (falls back to the page's generated art)
Labels not named keep candidate 1. Updates the English and Greek issue (and the front
pages if this is the newest issue), social/images.json, and deletes unused candidates.
"""
import json, re, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
BANNER = re.compile(r'<div class="banner"([^>]*)>')


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:40] or 'img'


def main(date, picks):
    choice = {}
    for p in picks:
        label, _, n = p.rpartition('=')
        choice[label] = int(n)
    mp = ROOT / 'social' / 'images.json'
    mapping = json.loads(mp.read_text(encoding='utf-8')) if mp.exists() else {}
    day = mapping.setdefault(date, {})
    for label, n in choice.items():
        if label not in day:
            print(f'unknown label (no images): {label}'); continue
        new = f'img/{date}/{slug(label)}-{n}.jpg' if n else ''
        if new and not (ROOT / new).exists():
            print(f'{label}: candidate {n} does not exist'); continue
        old = '/' + day[label]

        def fix(m):
            a = m.group(1)
            if f'data-label="{label}"' not in a:
                return m.group(0)
            def src(x):
                parts = [u for u in x.group(1).split('|') if u and u != old]
                return 'data-src="' + '|'.join((['/' + new] if new else []) + parts) + '"'
            a = re.sub(r'data-src="([^"]*)"', src, a)
            if not new and 'data-noimg=' not in a:
                a += ' data-noimg="1"'  # tells the image Action not to fetch this banner again
            return f'<div class="banner"{a}>'

        files = [ROOT / 'issues' / f'{date}.html', ROOT / 'el' / 'issues' / f'{date}.html']
        if f'{date}.html' == max(p.name for p in (ROOT / 'issues').glob('*.html')):
            files += [ROOT / 'index.html', ROOT / 'el' / 'index.html']
        for f in files:
            if f.exists():
                t = f.read_text(encoding='utf-8')
                f.write_text(BANNER.sub(fix, t), encoding='utf-8')
        if new:
            day[label] = new
        else:
            day.pop(label)
        print(f'{label}: ' + (f'candidate {n}' if n else 'no image'))
    # delete candidates nobody uses
    used = set(day.values())
    for f in (ROOT / 'img' / date).glob('*.jpg') if (ROOT / 'img' / date).exists() else []:
        if f'img/{date}/{f.name}' not in used and re.search(r'-\d\.jpg$', f.name):
            if any(f.name.startswith(slug(l) + '-') for l in choice):
                f.unlink()
    mp.write_text(json.dumps(mapping, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])
