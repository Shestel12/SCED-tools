"""
Apply match_images_hod.py results: build the flattened Russian language-pack
folder for Heart of Darkness.

Steps covered (see CLAUDE.md):
  2  Russian images: rotate the act/agenda/investigator images that are stored
     portrait to landscape (rotation decided by the matcher). Originals are
     backed up once to HeartofDarkness_match/russian_originals/ and every run
     rotates FROM the backup, so the script is idempotent.
  1/4/5  Flattened, de-duplicated (by GMNotes id) single-card JSON files with
     unique CustomDeck indices, CardID = index * 100, local file:/// URLs.
  +  Russian campaign guide (Custom_PDF, local PDF path) + container JSON, and
     registration in Russian-FanCampaigns.RussianFC.json.

Run match_images_hod.py first.
"""
import os
from translation_paths import REPO as REPO_PATH, PACK, ASSETS, TESSERACT, project, load_matches, save_matches
import sys
import json
import shutil

sys.stdout.reconfigure(encoding='utf-8')
from PIL import Image

BASE = str(PACK)
REPO = str(REPO_PATH)
EN_ROOT = os.path.join(REPO, 'decomposed', 'campaign', 'HeartofDarknessCampaign.cc95ff')
EN_BAG = os.path.join(REPO, 'downloadable', 'campaign', 'heart_of_darkness.json')
RU_DIR = os.path.join(str(ASSETS), 'hod')
RU_ROOT = os.path.join(RU_DIR, 'c')
RU_GUIDE_PDF = os.path.join(RU_DIR, 'HeartofDarkness-CampaignGuide-ru.pdf')
WORK = project('heart-of-darkness')
BACKUP = os.path.join(WORK, 'russian_originals')
MATCHES = os.path.join(WORK, 'hod_matches.json')

OUT_NAME = 'HeartofDarkness.cc95ff'
OUT_DIR = os.path.join(BASE, OUT_NAME)
OUT_CONTAINER = os.path.join(BASE, OUT_NAME + '.json')
PARENT_CONTAINER = os.path.join(os.path.dirname(BASE), 'Russian-FanCampaigns.RussianFC.json')

GUIDE_EN = os.path.join(EN_ROOT, 'HeartofDarkness-CampaignGuide.f45837.json')
GUIDE_ID = 'CG-Heart-Of-Darkness'
DECK_START = 14001   # 14000-25999 unused by any other Russian pack


def write_json(path, data):
    """indent-2 JSON, LF line endings, trailing newline (repo convention)."""
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')


def file_url(path):
    return 'file:///' + os.path.abspath(path).replace('\\', '/')


def rotate_images(matches):
    rots = {}
    for m in matches:
        for side in ('face', 'back'):
            p, r = m['ru_' + side], m['rot_' + side]
            if p and r:
                if rots.get(p, r) != r:
                    raise SystemExit(f'rotation conflict for {p}')
                rots[p] = r
    n = 0
    for p, r in sorted(rots.items()):
        rel = os.path.relpath(p, RU_ROOT)
        bak = os.path.join(BACKUP, rel)
        if not os.path.exists(bak):
            os.makedirs(os.path.dirname(bak), exist_ok=True)
            shutil.copy2(p, bak)
        im = Image.open(bak)
        if im.size[0] > im.size[1]:
            raise SystemExit(f'backup of {rel} is already landscape - refusing to rotate')
        im = im.rotate(r, expand=True)
        if im.size != (1050, 750):
            im = im.resize((1050, 750), Image.LANCZOS)
        im.save(p, 'WEBP', quality=95, method=6)
        n += 1
    print(f'Step 2: rotated {n} russian images to landscape (originals in {os.path.relpath(BACKUP, BASE)})')

    bad = []
    for root, _, files in os.walk(RU_ROOT):
        for f in files:
            if f.endswith('.webp'):
                s = Image.open(os.path.join(root, f)).size
                if s not in ((750, 1050), (1050, 750)):
                    bad.append((f, s))
    print(f'        non-standard sizes remaining: {bad or "none"}')


def card_json(src, idx, face_url, back_url, gm_id):
    d = json.load(open(src, encoding='utf-8'))
    deck = next(iter(d['CustomDeck'].values()))
    out = {
        'CardID': idx * 100,
        'CustomDeck': {str(idx): {
            'BackIsHidden': deck.get('BackIsHidden', True),
            'BackURL': back_url,
            'FaceURL': face_url,
            'NumHeight': 1,
            'NumWidth': 1,
            'Type': deck.get('Type', 0),
            'UniqueBack': deck.get('UniqueBack', False),
        }},
    }
    if d.get('Description'):
        out['Description'] = d['Description']
    out['GMNotes'] = json.dumps({'id': gm_id}, indent=2)
    out['GUID'] = d['GUID']
    for k in ('HideWhenFaceDown', 'SidewaysCard'):
        if k in d:
            out[k] = d[k]
    out['Name'] = d['Name']
    out['Nickname'] = d.get('Nickname', '')
    t = d.get('Transform', {})
    tr = {}
    if t.get('rotY'):
        tr['rotY'] = t['rotY']
    tr.update({k: t.get(k, 1) for k in ('scaleX', 'scaleY', 'scaleZ')})
    out['Transform'] = tr
    return out


def main():
    matches = load_matches(MATCHES)
    rotate_images(matches)

    # one output file per english id; keep alphabetically first file name
    entries = []
    for m in matches:
        src_files = sorted(m['files'], key=lambda f: os.path.basename(f))
        entries.append((os.path.basename(src_files[0]), m, os.path.join(EN_ROOT, src_files[0])))
    ids = [m['id'] for _, m, _ in entries]
    assert len(ids) == len(set(ids)), 'duplicate ids across matches'
    names = [n for n, _, _ in entries]
    assert len(names) == len(set(names)), 'file name collision'

    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_DIR)

    generic = ('F64D8EFB75A9E15446D24343DA0A6EEF5B3E43DB', 'A2D42E7E5C43D045D72CE5CFC907E4F886C8C690')
    stats = {'face_ru': 0, 'face_en': 0, 'back_ru': 0, 'back_generic': 0, 'back_en': 0}
    for idx, (name, m, src) in enumerate(sorted(entries, key=lambda e: e[0]), start=DECK_START):
        face = file_url(m['ru_face']) if m['ru_face'] else m['face_url']
        stats['face_ru' if m['ru_face'] else 'face_en'] += 1
        if any(g in m['back_url'] for g in generic):
            back = m['back_url']
            stats['back_generic'] += 1
        elif m['ru_back']:
            back = file_url(m['ru_back'])
            stats['back_ru'] += 1
        else:
            back = m['back_url']
            stats['back_en'] += 1
        data = card_json(src, idx, face, back, m['id'])
        write_json(os.path.join(OUT_DIR, name), data)
    print(f'Steps 1/4/5: wrote {len(entries)} cards to {OUT_NAME}/ '
          f'(CustomDeck {DECK_START}-{DECK_START + len(entries) - 1}) {stats}')

    # campaign guide: give the english guide an id (once) and add the russian one
    g = json.load(open(GUIDE_EN, encoding='utf-8'))
    gm = json.dumps({'id': GUIDE_ID, 'type': 'CampaignGuide'}, indent=2)
    if g.get('GMNotes') != gm:
        g['GMNotes'] = gm   # key already exists (empty) in the decomposed english guide
        write_json(GUIDE_EN, g)
        print(f'Added GMNotes id {GUIDE_ID} to english campaign guide')
    guide = {
        'ColorDiffuse': {'b': 1, 'g': 1, 'r': 1},
        'CustomPDF': {'PDFPage': 0, 'PDFPageOffset': 0, 'PDFPassword': '', 'PDFUrl': file_url(RU_GUIDE_PDF)},
        'GMNotes': gm,
        'GUID': 'f45837',
        'Hands': False,
        'HideWhenFaceDown': False,
        'Name': 'Custom_PDF',
        'Nickname': 'Heart of Darkness - Campaign Guide',
        'Transform': {'rotY': 270, 'scaleX': 2.2, 'scaleY': 1, 'scaleZ': 2.2},
    }
    write_json(os.path.join(OUT_DIR, 'HeartofDarkness-CampaignGuide.f45837.json'), guide)

    # container (modelled on NightofVespers.0531f8.json, mesh from the english bag)
    bag = json.load(open(EN_BAG, encoding='utf-8'))
    order = sorted(os.path.splitext(f)[0] for f in os.listdir(OUT_DIR) if f.endswith('.json'))
    container = {}
    if bag.get('AttachedDecals'):
        container['AttachedDecals'] = bag['AttachedDecals']
    container.update({
        'ColorDiffuse': {'b': 1, 'g': 1, 'r': 1},
        'ContainedObjects_order': order,
        'ContainedObjects_path': OUT_NAME,
        'CustomMesh': bag['CustomMesh'],
        'Description': bag.get('Description', ''),
        'GUID': 'cc95ff',
        'Hands': False,
        'HideWhenFaceDown': False,
        'Name': 'Custom_Model_Bag',
        'Nickname': 'Heart of Darkness',
        'Tags': ['CampaignBox'],
        'Transform': {'rotY': 270, 'scaleX': 1, 'scaleY': 0.14, 'scaleZ': 1},
    })
    write_json(OUT_CONTAINER, container)
    print(f'Container: {os.path.basename(OUT_CONTAINER)} with {len(order)} objects')

    parent = json.load(open(PARENT_CONTAINER, encoding='utf-8'))
    if OUT_NAME not in parent['ContainedObjects_order']:
        parent['ContainedObjects_order'].append(OUT_NAME)
        write_json(PARENT_CONTAINER, parent)
        print(f'Registered {OUT_NAME} in {os.path.basename(PARENT_CONTAINER)}')


if __name__ == '__main__':
    main()
