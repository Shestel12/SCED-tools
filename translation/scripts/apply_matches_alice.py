"""
Apply match_images_alice.py results: build the flattened Russian language-pack
folder for Alice in Wonderland (AliceinWonderland.39916d).

Steps covered:
  - Rotate any matched Russian images whose orientation differs from English
    (backing up originals once to AliceinWonderland_match/russian_originals/).
  - Write flattened, de-duplicated single-card JSON files with unique CustomDeck
    indices starting at DECK_START = 17001, CardID = idx * 100, local file:/// URLs.
  - Add Russian Campaign Guide PDF object (CG-AliceInWonderland).
  - Add 3 Russian Campaign Log tokens (CLAIW01, CLAIW02, CLAIW03) pointing to
    src/localization/ru/AliceInWonderland/CampaignLog{1,2,3}.ttslua.
  - Write container JSON AliceinWonderland.39916d.json.
  - Register AliceinWonderland.39916d in Russian-FanCampaigns.RussianFC.json.
  - Create AliceinWonderland_match/card_compare.project.json for optional review.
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
EN_ROOT = os.path.join(REPO, 'decomposed', 'campaign', 'Alice in Wonderland', 'AliceinWonderland.39916d')
EN_CONTAINER = os.path.join(REPO, 'decomposed', 'campaign', 'Alice in Wonderland', 'AliceinWonderland.39916d.json')
RU_ROOT = os.path.join(str(ASSETS), 'alice', 'c')
RU_GUIDE_PDF = os.path.join(str(ASSETS), 'alice', 'Alice-CampaignGuide-ru.pdf')
RU_LOGS = [
    ('AliceinWonderlandCampaignLog1.eda22b.json', 'eda22b', 'CLAIW01', 'Alice-CampaignLog1-ru.webp', 'localization/ru/AliceInWonderland/CampaignLog1'),
    ('AliceinWonderlandCampaignLog2.24a75e.json', '24a75e', 'CLAIW02', 'Alice-CampaignLog2-ru.webp', 'localization/ru/AliceInWonderland/CampaignLog2'),
    ('AliceinWonderlandCampaignLog3.32fa45.json', '32fa45', 'CLAIW03', 'Alice-CampaignLog3-ru.webp', 'localization/ru/AliceInWonderland/CampaignLog3'),
]

WORK = project('alice')
BACKUP = os.path.join(WORK, 'russian_originals')
MATCHES = os.path.join(WORK, 'alice_matches.json')

OUT_NAME = 'AliceinWonderland.39916d'
OUT_DIR = os.path.join(BASE, OUT_NAME)
OUT_CONTAINER = os.path.join(BASE, OUT_NAME + '.json')
PARENT_CONTAINER = os.path.join(os.path.dirname(BASE), 'Russian-FanCampaigns.RussianFC.json')

DECK_START = 17001   # Verified unused across all Russian language packs
GENERIC_BACKS = (
    'F64D8EFB75A9E15446D24343DA0A6EEF5B3E43DB',
    'A2D42E7E5C43D045D72CE5CFC907E4F886C8C690',
)


def write_json(path, data):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')


def file_url(path):
    return 'file:///' + os.path.abspath(path).replace('\\', '/')


def rotate_images(matches):
    rots = {}
    for m in matches:
        for side in ('face', 'back'):
            p, r = m.get('ru_' + side), m.get('rot_' + side, 0)
            if p and r:
                if rots.get(p, r) != r:
                    raise SystemExit(f'Rotation conflict for {p}: {rots[p]} vs {r}')
                rots[p] = r
    n = 0
    for p, r in sorted(rots.items()):
        rel = os.path.relpath(p, RU_ROOT)
        bak = os.path.join(BACKUP, rel)
        if not os.path.exists(bak):
            os.makedirs(os.path.dirname(bak), exist_ok=True)
            shutil.copy2(p, bak)
        im = Image.open(bak)
        im = im.rotate(r, expand=True)
        target_size = (1050, 750) if im.size[0] > im.size[1] else (750, 1050)
        if im.size != target_size:
            im = im.resize(target_size, Image.Resampling.LANCZOS)
        im.save(p, 'WEBP', quality=95, method=6)
        n += 1
    print(f'Rotated {n} Russian images (originals backed up in {os.path.relpath(BACKUP, BASE)})')

    bad = []
    for root, _, files in os.walk(RU_ROOT):
        for f in files:
            if f.endswith('.webp'):
                s = Image.open(os.path.join(root, f)).size
                if s not in ((750, 1050), (1050, 750)):
                    bad.append((f, s))
    print(f'Non-standard sizes remaining: {bad or "none"}')


def card_json(src, idx, face_url, back_url, is_generic_back, gm_id):
    d = json.load(open(src, encoding='utf-8'))
    deck = next(iter(d['CustomDeck'].values()))
    deck_entry = {
        'BackIsHidden': deck.get('BackIsHidden', True),
        'BackURL': back_url,
        'FaceURL': face_url,
        'NumHeight': 1,
        'NumWidth': 1,
        'Type': deck.get('Type', 0),
    }
    if not is_generic_back:
        deck_entry['UniqueBack'] = True
    out = {
        'CardID': idx * 100,
        'CustomDeck': {str(idx): deck_entry},
    }
    if d.get('Description'):
        out['Description'] = d['Description']
    out['GMNotes'] = json.dumps({'id': gm_id}, separators=(',', ':'))
    out['GUID'] = d['GUID']
    for k in ('HideWhenFaceDown', 'SidewaysCard'):
        if k in d:
            out[k] = d[k]
    out['Name'] = d['Name']
    out['Nickname'] = d.get('Nickname', '')
    t = d.get('Transform', {})
    tr = {k: t.get(k, 1) for k in ('scaleX', 'scaleY', 'scaleZ')}
    out['Transform'] = tr
    return out


def main():
    matches = load_matches(MATCHES)
    rotate_images(matches)

    entries = []
    for m in matches:
        src_files = sorted(m['files'], key=lambda f: os.path.basename(f))
        out_name = os.path.basename(src_files[0])
        entries.append((out_name, m, os.path.join(EN_ROOT, src_files[0])))

    ids = [m['id'] for _, m, _ in entries]
    assert len(ids) == len(set(ids)), 'Duplicate IDs across matches'
    names = [n for n, _, _ in entries]
    assert len(names) == len(set(names)), 'Output filename collision'

    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_DIR)

    stats = {'face_ru': 0, 'face_en': 0, 'back_ru': 0, 'back_generic': 0, 'back_en': 0}
    for idx, (name, m, src) in enumerate(sorted(entries, key=lambda e: e[0]), start=DECK_START):
        face = file_url(m['ru_face']) if m['ru_face'] else m['face_url']
        stats['face_ru' if m['ru_face'] else 'face_en'] += 1
        is_gen = any(g in m['back_url'] for g in GENERIC_BACKS)
        if is_gen:
            back = m['back_url']
            stats['back_generic'] += 1
        elif m['ru_back']:
            back = file_url(m['ru_back'])
            stats['back_ru'] += 1
        else:
            back = m['back_url']
            stats['back_en'] += 1
        data = card_json(src, idx, face, back, is_gen, m['id'])
        write_json(os.path.join(OUT_DIR, name), data)

    print(f'Wrote {len(entries)} cards to {OUT_NAME}/ (CustomDeck {DECK_START}-{DECK_START + len(entries) - 1}) {stats}')

    # Campaign Guide PDF object
    guide = {
        'ColorDiffuse': {'b': 1, 'g': 1, 'r': 1},
        'CustomPDF': {
            'PDFPage': 0,
            'PDFPageOffset': 0,
            'PDFPassword': '',
            'PDFUrl': file_url(RU_GUIDE_PDF),
        },
        'GMNotes': json.dumps({'id': 'CG-AliceInWonderland', 'type': 'CampaignGuide'}, indent=2),
        'GUID': 'dddf97',
        'Hands': False,
        'HideWhenFaceDown': False,
        'Name': 'Custom_PDF',
        'Nickname': 'Alice in Wonderland Campaign Guide',
        'Transform': {'scaleX': 2.2, 'scaleY': 1, 'scaleZ': 2.2},
    }
    write_json(os.path.join(OUT_DIR, 'AliceinWonderlandCampaignGuide.dddf97.json'), guide)

    # 3 Campaign Log tokens
    for fn, guid, gm_id, webp_name, lua_req in RU_LOGS:
        webp_path = os.path.join(str(ASSETS), 'alice', webp_name)
        assert os.path.isfile(webp_path), f'Missing campaign log image: {webp_path}'
        log_obj = {
            'ColorDiffuse': {'b': 1, 'g': 1, 'r': 1},
            'CustomImage': {
                'CustomToken': {
                    'MergeDistancePixels': 15,
                    'Stackable': False,
                    'StandUp': False,
                    'Thickness': 0.2,
                },
                'ImageScalar': 1,
                'ImageSecondaryURL': '',
                'ImageURL': file_url(webp_path),
                'WidthScale': 0,
            },
            'GMNotes': json.dumps({'id': gm_id, 'type': 'CampaignLog'}, indent=2),
            'GUID': guid,
            'Hands': False,
            'HideWhenFaceDown': False,
            'LuaScript': f'require("{lua_req}")',
            'Name': 'Custom_Token',
            'Nickname': 'Alice in Wonderland Campaign Log',
            'Transform': {'scaleX': 3.5, 'scaleY': 1, 'scaleZ': 3.5},
        }
        write_json(os.path.join(OUT_DIR, fn), log_obj)
    print(f'Wrote Campaign Guide + 3 Campaign Log objects to {OUT_NAME}/')

    # Container JSON (mesh & decal from English Alice container)
    en_box = json.load(open(EN_CONTAINER, encoding='utf-8'))
    order = sorted(os.path.splitext(f)[0] for f in os.listdir(OUT_DIR) if f.endswith('.json'))
    container = {}
    if en_box.get('AttachedDecals'):
        container['AttachedDecals'] = en_box['AttachedDecals']
    container.update({
        'ColorDiffuse': {'b': 1, 'g': 1, 'r': 1},
        'ContainedObjects_order': order,
        'ContainedObjects_path': OUT_NAME,
        'CustomMesh': en_box['CustomMesh'],
        'Description': en_box.get('Description', 'by TheBeard'),
        'GUID': '39916d',
        'Hands': False,
        'HideWhenFaceDown': False,
        'Name': 'Custom_Model_Bag',
        'Nickname': 'Alice in Wonderland',
        'Tags': ['CampaignBox'],
        'Transform': {'rotY': 270, 'scaleX': 1, 'scaleY': 0.14, 'scaleZ': 1},
    })
    write_json(OUT_CONTAINER, container)
    print(f'Wrote container {os.path.basename(OUT_CONTAINER)} with {len(order)} objects')

    # Register in parent container
    parent = json.load(open(PARENT_CONTAINER, encoding='utf-8'))
    if OUT_NAME not in parent['ContainedObjects_order']:
        parent['ContainedObjects_order'].append(OUT_NAME)
        write_json(PARENT_CONTAINER, parent)
        print(f'Registered {OUT_NAME} in {os.path.basename(PARENT_CONTAINER)}')

    print('Review with the maintained projects/alice/card_compare.project.json')


if __name__ == '__main__':
    main()
