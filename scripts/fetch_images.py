"""Signal/Noise: find, download and attach banner images. Runs in GitHub Actions (which has open internet).

For every issue page (issues/*.html and el/issues/*.html), each banner
  <div class="banner" data-label=".." data-src="u1|u2" data-credit="C1|C2" data-page="p1|p2">
gets its best image downloaded to img/<date>/<slug>.jpg, which is put first in data-src,
so the site serves its own copy (no broken links later) and the Instagram slides can use it.

Candidates, in order: the data-src URLs, then og:image / twitter:image / large <img> found on
the data-page URLs. Banners without data-page fall back to the issue's source links whose
host name contains a word from the label or credit (so only the company's own site). Images under 600 px wide, or very tall or
very wide ones, are skipped. Banners whose first data-src is already a local /img/ file are left alone.
Writes social/images.json: {"<date>": {"<label>": "img/<date>/<slug>.jpg", ...}}.
"""
import io, json, re, sys, pathlib, html
from urllib.parse import urljoin, urlparse
import requests
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36',
      'Accept-Language': 'en'}
BANNER = re.compile(r'<div class="banner"([^>]*)>')
ATTR = lambda a, k: (re.search(k + r'="([^"]*)"', a) or [None, ''])[1]


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:40] or 'img'


def get(url, **kw):
    return requests.get(url, headers=UA, timeout=20, allow_redirects=True, **kw)


def page_images(url):
    try:
        r = get(url)
        if r.status_code >= 400 or 'html' not in r.headers.get('content-type', ''):
            return []
    except Exception:
        return []
    t, out = r.text, []
    for k in ('og:image', 'og:image:url', 'twitter:image', 'twitter:image:src'):
        for m in re.finditer(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]+)"' % re.escape(k), t):
            out.append(m.group(1))
        for m in re.finditer(r'<meta[^>]+content="([^"]+)"[^>]+(?:property|name)="%s"' % re.escape(k), t):
            out.append(m.group(1))
    for m in re.finditer(r'<img[^>]+>', t):
        tag = m.group(0)
        src = ATTR(tag, 'src') or ATTR(tag, 'data-src')
        if not src or src.startswith('data:') or re.search(r'logo|icon|avatar|sprite|badge', src, re.I):
            continue
        w = ATTR(tag, 'width')
        if w.isdigit() and int(w) < 600:
            continue
        out.append(src)
    seen, res = set(), []
    for u in out:
        u = urljoin(r.url, html.unescape(u).strip())
        if u.startswith('http') and u not in seen:
            seen.add(u); res.append(u)
    return res[:12]


def fetch_ok(url):
    try:
        r = get(url)
        if r.status_code >= 400:
            return None
        im = Image.open(io.BytesIO(r.content))
        im.load()
    except Exception:
        return None
    w, h = im.size
    if w < 600 or not (1.0 <= w / h <= 3.2):
        return None
    return im


def save(im, path):
    im = im.convert('RGB')
    if im.width > 1600:
        im = im.resize((1600, round(im.height * 1600 / im.width)), Image.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, 'JPEG', quality=85, optimize=True)


def sources_of(text):
    m = re.search(r'<ul class="src">(.*?)</ul>', text, re.S)
    return re.findall(r'href="(https?://[^"]+)"', m.group(1)) if m else []


def process(en_path, mapping):
    date = en_path.stem
    text = en_path.read_text(encoding='utf-8')
    srcs = sources_of(text)
    found = {}
    for m in BANNER.finditer(text):
        a = m.group(1)
        label, src, credit, pages = ATTR(a, 'data-label'), ATTR(a, 'data-src'), ATTR(a, 'data-credit'), ATTR(a, 'data-page')
        if not label or src.startswith('/img/'):
            continue
        cands = [u for u in src.split('|') if u]
        plist = [p for p in pages.split('|') if p]
        if not plist:
            # only the company's own site: a label/credit word must appear in the source's host name
            words = {w for w in re.findall(r'[a-z0-9]{4,}', (label + ' ' + credit).lower())}
            plist = [s for s in srcs if any(w in (urlparse(s).hostname or '') for w in words)][:2]
        for p in plist:
            cands += page_images(p)
        for u in cands[:14]:
            im = fetch_ok(u)
            if im is None:
                continue
            rel = f'img/{date}/{slug(label)}.jpg'
            save(im, ROOT / rel)
            host = urlparse(u).hostname or ''
            who = credit.split('|')[0] or host.replace('www.', '')
            found[label] = (rel, who)
            print(f'{date} · {label}: {u}')
            break
        else:
            print(f'{date} · {label}: no usable image')
    if not found:
        return
    mapping.setdefault(date, {}).update({k: v[0] for k, v in found.items()})
    targets = [en_path, ROOT / 'el' / 'issues' / en_path.name]
    if en_path.name == max(p.name for p in (ROOT / 'issues').glob('*.html')):
        targets += [ROOT / 'index.html', ROOT / 'el' / 'index.html']  # front pages show the newest issue

    def fix(mm):
        a = mm.group(1)
        label = ATTR(a, 'data-label')
        if label not in found or ATTR(a, 'data-src').startswith('/img/'):
            return mm.group(0)
        rel, who = found[label]
        a = re.sub(r'data-src="([^"]*)"', lambda x: f'data-src="/{rel}' + ('|' + x.group(1) if x.group(1) else '') + '"', a)
        a = re.sub(r'data-credit="([^"]*)"', lambda x: f'data-credit="{who}' + ('|' + x.group(1) if x.group(1) else '') + '"', a)
        return f'<div class="banner"{a}>'

    for t in targets:
        if t.exists():
            s = t.read_text(encoding='utf-8')
            s2 = BANNER.sub(fix, s)
            if s2 != s:
                t.write_text(s2, encoding='utf-8')


def main():
    files = sys.argv[1:] or sorted(str(p) for p in (ROOT / 'issues').glob('*.html'))
    mp = ROOT / 'social' / 'images.json'
    mapping = json.loads(mp.read_text()) if mp.exists() else {}
    for f in files:
        p = ROOT / 'issues' / pathlib.Path(f).name
        if p.exists():
            process(p, mapping)
    mp.parent.mkdir(exist_ok=True)
    mp.write_text(json.dumps(mapping, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
