"""
Match Russian translated images to English cards for the
Heart of Darkness fan campaign (Russian fan translation).

Why this is not match_images_v2.py
----------------------------------
A large share of the card art was REDRAWN for the Russian edition (all act /
agenda art, many treacheries and enemies), so perceptual hashing alone is not
reliable here. Instead the matcher keys on the printed COLLECTOR NUMBER:

* every English card (including each copy) prints "N / TOTAL" in its footer;
  act decks with several versions print a range "LO - HI / TOTAL";
* Russian files are named NNN-card-a/b.webp where NNN is the collector number
  of the FIRST copy of the card (gaps in numbering = extra copies), and each
  Russian folder is one encounter set with its own TOTAL.

So: English (TOTAL, N) -> Russian folder with that TOTAL -> base = largest
Russian base <= N. Hashes are only used for decisions numbers cannot make:
  - which set when two sets share a TOTAL (two sets of 8 cards),
  - resolving OCR conflicts inside a group of identical copies,
  - which Russian side (a/b) corresponds to the English face (some cards
    have the sides swapped, e.g. Darkness Calls),
  - which rotation to apply to Russian act/agenda/investigator images that
    are stored portrait while the English ones are landscape,
  - a final fill pass for cards whose number could not be read.

Outputs (in WORK_DIR):
  hod_matches.json   per English card JSON: russian face/back + rotations
  hod_matches.txt    human-readable report incl. unmatched images
  review_*.jpg       side-by-side sheets (EN | RU) for visual verification
"""

import os
from translation_paths import REPO as REPO_PATH, PACK, ASSETS, TESSERACT, project, load_matches, save_matches
import re
import sys
import json
import concurrent.futures as cf
from collections import defaultdict, Counter

sys.stdout.reconfigure(encoding='utf-8')
import requests
import imagehash
import pytesseract
from PIL import Image, ImageOps, ImageDraw, ImageFont

pytesseract.pytesseract.tesseract_cmd = TESSERACT

BASE = str(PACK)
EN_ROOT = str(REPO_PATH / 'decomposed/campaign/HeartofDarknessCampaign.cc95ff')
RU_ROOT = os.path.join(str(ASSETS), 'hod', 'c')
WORK_DIR = project('heart-of-darkness')
EN_IMG_DIR = os.path.join(WORK_DIR, 'english')
OCR_CACHE = os.path.join(WORK_DIR, 'ocr_cache_v2.json')
MANUAL = os.path.join(project('heart-of-darkness'), 'manual_matches.txt')

GENERIC_BACKS = ('F64D8EFB75A9E15446D24343DA0A6EEF5B3E43DB', 'A2D42E7E5C43D045D72CE5CFC907E4F886C8C690')
# Russian generic-back images (encounter / player back art); any Russian "-b"
# file that looks like one of these is a generic back and is never used.
RU_GENERIC_REFS = ('t/encounter.webp', 't/player.webp')

# English top-level scenario folder prefix -> Russian scenario folder prefix
SCENARIO_FOLDERS = {'1-': 's1', '2-': 's2', '3-': 's3'}
SHARED_FOLDERS = ('t', 'w', 'k', 'ct')
INVESTIGATOR_FOLDER = 'i'

SWAP_MARGIN = 6       # side swap only if clearly better
COPY_HASH_MAX = 8     # english faces this close (same nickname) are copies of one card

def is_generic(url):
    return any(g in url for g in GENERIC_BACKS)

# ---------------------------------------------------------------------------
# English cards
# ---------------------------------------------------------------------------

def load_english_cards():
    cards = []
    parent = os.path.dirname(EN_ROOT)
    for root, _, files in os.walk(EN_ROOT):
        for f in files:
            if not f.endswith('.json'):
                continue
            p = os.path.join(root, f)
            d = json.load(open(p, encoding='utf-8'))
            if d.get('Name') != 'Card' or not d.get('CustomDeck'):
                continue
            gm = d.get('GMNotes', '')
            if d.get('GMNotes_path'):
                gm = open(os.path.join(parent, d['GMNotes_path']), encoding='utf-8').read()
            g = json.loads(gm) if gm.strip() else {}
            deck = next(iter(d['CustomDeck'].values()))
            rel = os.path.relpath(p, EN_ROOT).replace('\\', '/')
            cards.append({
                'file': rel, 'guid': d['GUID'], 'nick': d.get('Nickname', ''),
                'id': g.get('id') or g.get('TtsZoopGuid'), 'type': g.get('type'),
                'face': deck['FaceURL'], 'back': deck['BackURL'],
            })
    return cards


def url_to_local(url):
    tail = url.rstrip('/').split('/')[-1]
    return os.path.join(EN_IMG_DIR, tail if '.' in tail else tail[:16] + '.jpg')


def download_all(urls):
    os.makedirs(EN_IMG_DIR, exist_ok=True)

    def get(u):
        p = url_to_local(u)
        if os.path.exists(p) and os.path.getsize(p) > 1000:
            return None
        r = requests.get(u, headers={'User-Agent': 'Mozilla/5.0'}, timeout=60)
        r.raise_for_status()
        open(p, 'wb').write(r.content)
        return u

    with cf.ThreadPoolExecutor(6) as ex:
        n = sum(1 for x in ex.map(get, sorted(urls)) if x)
    print(f'  downloaded {n} new english images')

# ---------------------------------------------------------------------------
# OCR of collector numbers
# ---------------------------------------------------------------------------

NUM_RE = re.compile(r'(?:(\d{1,2})\s*[-–]\s*)?(\d{1,2})\s*[/|]\s*(\d{1,2})\b')


def ocr_number(path):
    """Return (lo, hi, total) or None. lo == hi for single cards.
    Images stored rotated (landscape card saved portrait) are retried at 90/270."""
    base_im = Image.open(path).convert('L')
    for rot in (0, 90, 270):
        im = base_im.rotate(rot, expand=True) if rot else base_im
        w, h = im.size
        found = []
        for frac in (0.06, 0.09, 0.12):
            c = im.crop((int(w * 0.3), int(h * (1 - frac)), w, h))
            c = c.resize((c.size[0] * 3, c.size[1] * 3))
            for inv in (False, True):
                txt = pytesseract.image_to_string(ImageOps.invert(c) if inv else c, config='--psm 6')
                for m in NUM_RE.finditer(txt):
                    hi, tot = int(m.group(2)), int(m.group(3))
                    lo = int(m.group(1)) if m.group(1) else hi
                    if 0 < lo <= hi <= tot <= 99:
                        found.append((lo, hi, tot))
            if found:
                return list(Counter(found).most_common(1)[0][0])
    return None


def ocr_all(paths):
    cache = json.load(open(OCR_CACHE, encoding='utf-8')) if os.path.exists(OCR_CACHE) else {}
    todo = [p for p in paths if p not in cache]
    with cf.ThreadPoolExecutor(8) as ex:
        for p, r in zip(todo, ex.map(ocr_number, todo)):
            cache[p] = r
    json.dump(cache, open(OCR_CACHE, 'w', encoding='utf-8'), ensure_ascii=False)
    return cache

# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

_hcache = {}


def hashes(path, rot=0):
    key = (path, rot)
    if key not in _hcache:
        im = Image.open(path).convert('RGB')
        if rot:
            im = im.rotate(rot, expand=True)
        im = im.resize((300, 420) if im.size[1] > im.size[0] else (420, 300))
        _hcache[key] = (imagehash.phash(im), imagehash.dhash(im), imagehash.colorhash(im, binbits=3))
    return _hcache[key]


def is_duplicate(p, q, max_ph16=24, max_mad=5.0):
    """True if p (any rotation) is the same picture as q: 256-bit phash and
    mean absolute pixel difference on a 150x210 grayscale thumbnail."""
    import numpy as np

    def load(path, rot=0):
        im = Image.open(path).convert('L')
        if rot:
            im = im.rotate(rot, expand=True)
        return im.resize((150, 210) if im.size[1] > im.size[0] else (210, 150))
    b = load(q)
    for rot in (0, 90, 270):
        a = load(p, rot)
        if a.size != b.size:
            continue
        if (imagehash.phash(a, 16) - imagehash.phash(b, 16) <= max_ph16 and
                np.abs(np.asarray(a, float) - np.asarray(b, float)).mean() <= max_mad):
            return True
    return False


def landscape(path):
    w, h = Image.open(path).size
    return w > h


def hdist(en_path, ru_path):
    """Distance EN vs RU, rotating RU to EN's orientation. Returns (dist, rot)."""
    rots = [0] if landscape(en_path) == landscape(ru_path) else [90, 270]
    best = None
    he = hashes(en_path)
    for r in rots:
        hr = hashes(ru_path, r)
        d = (he[0] - hr[0]) + (he[1] - hr[1]) + 0.5 * (he[2] - hr[2])
        if best is None or d < best[0]:
            best = (d, r)
    return best

# ---------------------------------------------------------------------------
# Russian catalog
# ---------------------------------------------------------------------------

def load_russian():
    folders = {}
    for d in sorted(os.listdir(RU_ROOT)):
        dp = os.path.join(RU_ROOT, d)
        if not os.path.isdir(dp):
            continue
        a, b, other = {}, {}, []
        for f in sorted(os.listdir(dp)):
            m = re.match(r'^(\d+)-card-([ab])\.webp$', f)
            if not m:
                other.append(f)
                continue
            (a if m.group(2) == 'a' else b)[int(m.group(1))] = os.path.join(dp, f)
        folders[d] = {'a': a, 'b': b, 'other': other}
    return folders


def main():
    os.makedirs(WORK_DIR, exist_ok=True)
    print('Loading english cards...')
    cards = load_english_cards()
    urls = {c['face'] for c in cards} | {c['back'] for c in cards if not is_generic(c['back'])}
    download_all(urls)
    ru = load_russian()

    ru_paths = [p for fo in ru.values() for side in ('a', 'b') for p in fo[side].values()]
    print('OCR (cached)...')
    ocr = ocr_all(sorted({url_to_local(u) for u in urls}) + ru_paths)

    # Russian folder totals (majority of OCR'd totals) + filename check
    folder_total = {}
    for d, fo in ru.items():
        tots = Counter()
        for base, p in fo['a'].items():
            if ocr.get(p):
                tots[ocr[p][2]] += 1
        folder_total[d] = tots.most_common(1)[0][0] if tots else None
    print('Russian folder totals:', folder_total)

    generic_refs = [os.path.join(RU_ROOT, *r.split('/')) for r in RU_GENERIC_REFS]

    def is_ru_generic(p):
        h = hashes(p)
        return any((h[0] - hashes(g)[0]) + (h[1] - hashes(g)[1]) <= 10 for g in generic_refs)

    ru_generic = {p for fo in ru.values() for p in fo['b'].values() if is_ru_generic(p)}

    # --- unique english cards by face (copies share face URL & id) ----------
    by_face = defaultdict(list)
    for c in cards:
        by_face[c['face']].append(c)
    uniq = []
    for face, cs in by_face.items():
        cs.sort(key=lambda c: c['guid'])
        c0 = cs[0]
        uniq.append({'face': face, 'back': c0['back'], 'nick': c0['nick'], 'type': c0['type'],
                     'guid': c0['guid'], 'files': [c['file'] for c in cs], 'id': c0['id'],
                     'top': c0['file'].split('/')[0], 'fpath': url_to_local(face),
                     'bpath': None if is_generic(c0['back']) else url_to_local(c0['back']),
                     'ocr': ocr.get(url_to_local(face))})

    def allowed_folders(u):
        for pre, ruf in SCENARIO_FOLDERS.items():
            if u['top'].startswith(pre):
                return [d for d in ru if d.startswith(ruf)] + list(SHARED_FOLDERS)
        return [INVESTIGATOR_FOLDER]

    def floor_base(folder, n):
        bases = [b for b in ru[folder]['a'] if b <= n]
        return max(bases) if bases else None

    # --- misfiled russian images: printed total of another folder AND a
    # --- near-duplicate of an image in that folder -> excluded
    misfiled = {}
    for d, fo in ru.items():
        for side in ('a', 'b'):
            for b, p in list(fo[side].items()):
                o = ocr.get(p)
                if not o or folder_total.get(d) in (None, o[2]):
                    continue
                for d2, fo2 in ru.items():
                    if d2 == d or folder_total.get(d2) != o[2]:
                        continue
                    for p2 in list(fo2['a'].values()) + list(fo2['b'].values()):
                        if is_duplicate(p, p2):
                            misfiled[p] = p2
                            break
                if p in misfiled:
                    del fo[side][b]

    # --- copy groups: same nickname + near-identical face image -------------
    groups = []
    for u in sorted(uniq, key=lambda u: u['guid']):
        for g in groups:
            if g[0]['nick'] == u['nick'] and g[0]['top'][:2] == u['top'][:2]:
                h0, h1 = hashes(g[0]['fpath']), hashes(u['fpath'])
                if (h0[0] - h1[0]) + (h0[1] - h1[1]) <= COPY_HASH_MAX:
                    g.append(u)
                    break
        else:
            groups.append([u])

    notes = []

    def face_cost(u, d, b):
        """hash distance of an english face to russian card (either side)."""
        fo = ru[d]
        ds = [hdist(u['fpath'], fo['a'][b])[0]]
        if b in fo['b'] and fo['b'][b] not in ru_generic:
            ds.append(hdist(u['fpath'], fo['b'][b])[0])
        return min(ds)

    # per group: slots + scored options (folder, base)
    G = []
    for g in groups:
        slots = []
        for i, u in enumerate(g):
            o = u['ocr']
            if o and o[0] != o[1] and o[1] - o[0] + 1 == len(g):
                slots.append(o[0] + i)          # multi-version deck "LO-HI/T"
            elif o:
                slots.append(o[1])
            else:
                slots.append(None)
        totals = Counter(u['ocr'][2] for u in g if u['ocr'])
        cand = [d for d in allowed_folders(g[0]) if folder_total.get(d) in totals]
        opts = []
        known = [s for s in slots if s is not None]
        for d in cand:
            bases = Counter(floor_base(d, s) for s in known)
            bases.pop(None, None)
            split = len(bases) > 1
            for b, v in bases.items():
                cost = face_cost(g[0], d, b) - 15 * v / len(known) + (30 if split else 0)
                opts.append((cost, d, b))
        opts.sort()
        G.append({'g': g, 'nick': g[0]['nick'], 'slots': slots, 'opts': opts,
                  'pick': 0 if opts else None})

    # conflict repair: one russian card may serve only one english nickname
    for _ in range(50):
        claims = defaultdict(list)
        for x in G:
            if x['pick'] is not None:
                _, d, b = x['opts'][x['pick']]
                claims[(d, b)].append(x)
        conflict = next(((k, xs) for k, xs in claims.items() if len({x['nick'] for x in xs}) > 1), None)
        if not conflict:
            break
        key, xs = conflict

        def move_penalty(x):
            nxt = [o for o in x['opts'][x['pick'] + 1:] if (o[1], o[2]) != key]
            return (nxt[0][0] if nxt else 1000) - x['opts'][x['pick']][0]
        keep = max(xs, key=move_penalty)
        for x in xs:
            if x['nick'] == keep['nick']:
                continue
            rest = [i for i in range(x['pick'] + 1, len(x['opts']))
                    if (x['opts'][i][1], x['opts'][i][2]) != key]
            notes.append(f"conflict {key[0]}/{key[1]:03d}: {x['nick']} gives way to {keep['nick']}")
            x['pick'] = rest[0] if rest else None

    result = {}   # face url -> assignment
    owner = {}    # (folder, base) -> group that owns the russian face
    for x in G:
        if x['pick'] is None:
            for u in x['g']:
                u['pending'] = True
            continue
        cost, d, b = x['opts'][x['pick']]
        for u, s in zip(x['g'], x['slots']):
            result[u['face']] = {'u': u, 'folder': d, 'base': b, 'slot': s if s is not None else b,
                                 'how': 'ocr' if s is not None else 'copy-group', 'grp': x}
        cur = owner.get((d, b))
        # the group containing the card's own number owns the face; others
        # with the same name but different art are untranslated variants
        if cur is None or (b in x['slots'] and b not in cur['slots']):
            owner[(d, b)] = x

    # --- fill pass: unreadable numbers -> unused russian faces by hash ------
    # (whole copy groups are filled together; best-scoring group first)
    used_a = set(owner)
    pending = [x for x in G if x['pick'] is None]
    while pending:
        scored = []
        for x in pending:
            u = x['g'][0]
            opts = [(face_cost(u, d, b), d, b) for d in allowed_folders(u)
                    for b in ru[d]['a'] if (d, b) not in used_a]
            if opts:
                scored.append((min(opts), x))
            else:
                notes.append(f"NO CANDIDATE for {u['nick']} ({u['guid']})")
                pending.remove(x)
        if not scored:
            break
        (dist, d, b), x = min(scored, key=lambda t: t[0][0])
        pending.remove(x)
        x['slots'] = [b] * len(x['g'])
        for u in x['g']:
            result[u['face']] = {'u': u, 'folder': d, 'base': b, 'slot': b,
                                 'how': f'hash-fill({dist:.0f})', 'grp': x}
        owner[(d, b)] = x
        used_a.add((d, b))

    # --- faces & backs ---------------------------------------------------------
    def per_version_backs(fo, base):
        nxt = min([b for b in fo['a'] if b > base], default=10 ** 6)
        return nxt, any(base < b < nxt for b in fo['b'])

    recs = {}
    for face, r in result.items():
        u, d, base, slot = r['u'], r['folder'], r['base'], r['slot']
        fo = ru[d]
        variant = owner.get((d, base)) is not r['grp']
        ra = None if variant else fo['a'].get(base)
        if variant:
            notes.append(f"untranslated variant: {u['nick']} {u['guid']} (slot {slot}) -> english face kept")
        rb, back_how = None, None
        if u['bpath']:
            nxt, multi = per_version_backs(fo, base)
            if multi:
                if base <= slot < nxt and slot in fo['b']:
                    rb, back_how = fo['b'][slot], 'slot'
                else:
                    notes.append(f"untranslated version back: {u['nick']} {u['guid']} slot {slot} -> english back kept")
            elif not variant and base in fo['b'] and fo['b'][base] not in ru_generic:
                rb, back_how = fo['b'][base], 'base'
        recs[face] = dict(r=r, ra=ra, rb=rb, back_how=back_how)

    # backs still open: reuse the russian back of an english card whose back
    # image is identical (shared unrevealed location sides)
    for face, x in recs.items():
        u = x['r']['u']
        if not u['bpath'] or x['rb'] or x['back_how'] == 'none':
            continue
        if any(f"untranslated version back: {u['nick']} {u['guid']}" in n for n in notes):
            continue
        hb = hashes(u['bpath'])
        best = None
        for f2, y in recs.items():
            if y['rb'] and y['back_how'] in ('slot', 'base'):
                h2 = hashes(y['r']['u']['bpath'])
                dd = (hb[0] - h2[0]) + (hb[1] - h2[1])
                if dd <= COPY_HASH_MAX and (best is None or dd < best[0]):
                    best = (dd, y['rb'])
        if best:
            x['rb'], x['back_how'] = best[1], 'same-english-back'
        else:
            notes.append(f"no russian back for {u['nick']} {u['guid']} -> english back kept")

    out = []
    used_ru = set()
    for face, x in recs.items():
        r, ra, rb = x['r'], x['ra'], x['rb']
        u, d, base, slot = r['u'], r['folder'], r['base'], r['slot']
        fo = ru[d]
        swapped = False
        if ra and rb and x['back_how'] == 'base':
            straight = hdist(u['fpath'], ra)[0] + hdist(u['bpath'], rb)[0]
            swap = hdist(u['fpath'], rb)[0] + hdist(u['bpath'], ra)[0]
            if swap + SWAP_MARGIN < straight:
                ra, rb, swapped = rb, ra, True
        elif ra and not u['bpath'] and base in fo['b'] and fo['b'][base] not in ru_generic:
            # english back generic but russian card has a real b side
            if hdist(u['fpath'], fo['b'][base])[0] + SWAP_MARGIN < hdist(u['fpath'], ra)[0]:
                ra, swapped = fo['b'][base], True
        rec = {
            'nick': u['nick'], 'guid': u['guid'], 'id': u['id'], 'files': u['files'],
            'face_url': u['face'], 'back_url': u['back'],
            'en_face': u['fpath'], 'en_back': u['bpath'],
            'ocr': u['ocr'], 'slot': slot, 'folder': d, 'base': base, 'how': r['how'],
            'back_how': x['back_how'],
            'ru_face': ra, 'ru_back': rb, 'swapped': swapped,
            'rot_face': hdist(u['fpath'], ra)[1] if ra else 0,
            'rot_back': hdist(u['bpath'], rb)[1] if rb else 0,
            'dist_face': round(hdist(u['fpath'], ra)[0], 1) if ra else None,
        }
        used_ru.update(p for p in (ra, rb) if p)
        out.append(rec)

    # --- cross-folder duplicates (OCR-independent misfiled check) -------------
    # a russian image that is a near-copy of an image in ANOTHER folder, while
    # the two are assigned to clearly different english cards, is misfiled in
    # the folder where it fits its english card worse.
    def near(p, q):
        """literal duplicate test (finer than the 64-bit hashes: text-only
        story cards share a template and look alike at 64 bits)."""
        hq = hashes(q)
        if min((hashes(p, r)[0] - hq[0]) + (hashes(p, r)[1] - hq[1]) for r in (0, 90, 270)) > 16:
            return False
        return is_duplicate(p, q)

    def en_same(e1, e2):
        if landscape(e1) != landscape(e2):
            return False
        h1, h2 = hashes(e1), hashes(e2)
        return (h1[0] - h2[0]) + (h1[1] - h2[1]) <= 2 * COPY_HASH_MAX

    partner = {}   # russian path -> list of (english path, record, side)
    for o in out:
        if o['ru_face']:
            partner.setdefault(o['ru_face'], []).append((o['en_face'], o, 'ru_face'))
        if o['ru_back']:
            partner.setdefault(o['ru_back'], []).append((o['en_back'], o, 'ru_back'))
    folder_of = lambda p: os.path.basename(os.path.dirname(p))
    used = sorted(partner)
    for i, p in enumerate(used):
        for q in used[i + 1:]:
            if folder_of(p) == folder_of(q) or not near(p, q):
                continue
            ep, eq = partner[p][0][0], partner[q][0][0]
            if not ep or not eq or en_same(ep, eq):
                continue
            worse = max((p, q), key=lambda x: hdist(partner[x][0][0], x)[0])
            other = q if worse == p else p
            misfiled[worse] = other
            for e, o, side in partner[worse]:
                o[side] = None
                notes.append(f"misfiled duplicate {os.path.relpath(worse, RU_ROOT)} removed from "
                             f"{o['nick']} {o['guid']} ({side}) -> english kept")
            used_ru.discard(worse)

    # --- report ---------------------------------------------------------------
    unused = sorted(p for p in ru_paths if p not in used_ru and p not in ru_generic and p not in misfiled)
    generic_unused = sorted(p for p in ru_generic if p not in used_ru)
    unmatched_en = [u for u in uniq if u['face'] not in result]

    # rotation consistency: one russian image must get one rotation
    rots = defaultdict(set)
    for o in out:
        if o['ru_face']:
            rots[o['ru_face']].add(o['rot_face'])
        if o['ru_back']:
            rots[o['ru_back']].add(o['rot_back'])
    for p, rs in rots.items():
        if len(rs) > 1:
            notes.append(f'ROTATION CONFLICT {os.path.relpath(p, RU_ROOT)}: {rs}')

    # validation vs manual_matches.txt
    manual_ok, manual_bad = 0, []
    if os.path.exists(MANUAL):
        lines = [l.strip() for l in open(MANUAL, encoding='utf-8') if l.strip()]
        id2rec = {o['id']: o for o in out}
        for ids, path in zip(lines[0::2], lines[1::2]):
            path = os.path.normcase(os.path.normpath(path.strip('"')))
            for i in ids.split(','):
                o = id2rec.get(i.strip())
                got = {os.path.normcase(os.path.normpath(x)) for x in (o['ru_face'], o['ru_back']) if x} if o else set()
                if path in got:
                    manual_ok += 1
                else:
                    manual_bad.append((i, path, o and o['ru_face']))

    rel = lambda p: os.path.relpath(p, RU_ROOT).replace('\\', '/') if p else '-'
    with open(os.path.join(WORK_DIR, 'hod_matches.txt'), 'w', encoding='utf-8') as f:
        for o in sorted(out, key=lambda o: (o['folder'], o['base'], o['guid'])):
            f.write(f"{o['folder']}/{o['base']:03d} slot={o['slot']} [{o['how']}] {o['nick']} ({o['guid']}, x{len(o['files'])})\n"
                    f"    face -> {rel(o['ru_face'])} rot={o['rot_face']} d={o['dist_face']}"
                    f"{'  SWAPPED' if o['swapped'] else ''}\n"
                    f"    back -> {rel(o['ru_back']) if o['en_back'] else '(generic, kept)'} rot={o['rot_back']}\n")
        f.write('\nNOTES\n' + '\n'.join(notes) + '\n')
        f.write('\nMISFILED RUSSIAN IMAGES (duplicate of another folder, excluded)\n'
                + '\n'.join(f'{rel(p)} == {rel(q)}' for p, q in misfiled.items()) + '\n')
        f.write('\nUNUSED RUSSIAN IMAGES\n' + '\n'.join(rel(p) for p in unused) + '\n')
        f.write('\nRUSSIAN GENERIC BACKS (intentionally unused)\n' + '\n'.join(rel(p) for p in generic_unused) + '\n')
        f.write('\nENGLISH CARDS WITHOUT MATCH\n' + '\n'.join(f"{u['nick']} {u['guid']}" for u in unmatched_en) + '\n')
        f.write(f'\nMANUAL CHECK: {manual_ok} ok, {len(manual_bad)} bad\n' + '\n'.join(map(str, manual_bad)) + '\n')
    save_matches(os.path.join(WORK_DIR, 'hod_matches.json'), out)

    print(f'\nEnglish unique cards: {len(uniq)}, matched: {len(out)}, unmatched: {len(unmatched_en)}')
    print(f'Russian images: {len(ru_paths)}, used: {len(used_ru)}, generic backs: {len(ru_generic)}, '
          f'misfiled: {len(misfiled)}, UNUSED non-generic: {len(unused)}')
    for p in unused:
        print('   unused:', rel(p))
    print(f'Swapped sides: {sum(o["swapped"] for o in out)}, rotated: '
          f'{sum(1 for p, rs in rots.items() if rs - {0})}')
    print(f'manual_matches.txt: {manual_ok} ok, {len(manual_bad)} bad')
    for n in notes:
        print('  NOTE', n)

    make_review_sheets(out)


def make_review_sheets(out, per_sheet=24):
    """Side-by-side EN | RU pairs (rotated as they will be applied)."""
    try:
        font = ImageFont.truetype('arial.ttf', 13)
    except OSError:
        font = None
    pairs = []
    for o in sorted(out, key=lambda o: (o['folder'], o['base'], o['guid'])):
        lab = f"{o['folder'][:10]}/{o['base']:03d} {o['nick'][:22]}"
        pairs.append((o['en_face'], o['ru_face'], o['rot_face'], lab + (' SW' if o['swapped'] else '')))
        if o['en_back']:
            pairs.append((o['en_back'], o['ru_back'], o['rot_back'], '  back'))
    W, H, cols = 230, 300, 4
    for s in range(0, len(pairs), per_sheet):
        chunk = pairs[s:s + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        S = Image.new('RGB', (cols * (2 * W + 20), rows * (H + 20)), 'white')
        d = ImageDraw.Draw(S)
        for i, (e, r, rot, lab) in enumerate(chunk):
            x, y = (i % cols) * (2 * W + 20), (i // cols) * (H + 20)
            for j, (p, rr) in enumerate(((e, 0), (r, rot))):
                if not p:
                    d.text((x + j * W + 10, y + 100), 'NONE', fill='red', font=font)
                    continue
                im = Image.open(p).convert('RGB')
                if rr:
                    im = im.rotate(rr, expand=True)
                im.thumbnail((W - 4, H - 4))
                S.paste(im, (x + j * W + 2, y + 2))
            d.text((x + 2, y + H + 2), lab, fill='black', font=font)
        S.save(os.path.join(WORK_DIR, f'review_{s // per_sheet:02d}.jpg'), quality=80)


if __name__ == '__main__':
    main()
