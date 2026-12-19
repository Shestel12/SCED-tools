"""Export translation issues to a printable PDF report with side-by-side EN/RU cards."""

from __future__ import annotations

import base64
import datetime as _dt
import html
import io
import os
import shutil
import subprocess
import tempfile
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from .cards import natural_key

if TYPE_CHECKING:
    from .state import State

PDF_IMG_MAX_SIDE = 760
PDF_IMG_QUALITY = 86


@dataclass
class IssueItem:
    number: int
    folder: str
    stem: str
    nickname: str
    note: str
    en_links: list[tuple[str, str]]  # [(label, url)]
    en_image: Path | None
    ru_image: Path | None


def _ru_plural(n: int, one: str, few: str, many: str) -> str:
    n_abs = abs(n) % 100
    if 11 <= n_abs <= 19:
        return f'{n} {many}'
    last = n_abs % 10
    if last == 1:
        return f'{n} {one}'
    if 2 <= last <= 4:
        return f'{n} {few}'
    return f'{n} {many}'


def _url_filename(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    name = Path(urllib.parse.unquote(parsed.path)).name
    return name or 'ссылка'


def _encode_image(path: Path | None) -> tuple[str | None, bool]:
    """Return (data_uri, is_landscape) for a local image, resized for compact PDFs."""
    if path is None or not path.is_file():
        return None, False
    try:
        with Image.open(path) as im:
            im = im.convert('RGB')
            w, h = im.size
            is_landscape = w > h
            if max(w, h) > PDF_IMG_MAX_SIDE:
                im.thumbnail((PDF_IMG_MAX_SIDE, PDF_IMG_MAX_SIDE), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format='JPEG', quality=PDF_IMG_QUALITY, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode('ascii')
        return f'data:image/jpeg;base64,{b64}', is_landscape
    except Exception:
        return None, False


def _find_browser() -> str | None:
    candidates = [
        shutil.which('chrome'),
        shutil.which('google-chrome'),
        shutil.which('chromium'),
        shutil.which('msedge'),
        os.path.expandvars(r'%ProgramFiles%\Google\Chrome\Application\chrome.exe'),
        os.path.expandvars(r'%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe'),
        os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe'),
        os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'),
        os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe'),
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return str(c)
    return None


def collect_issues(state: 'State') -> dict[str, list[IssueItem]]:
    """Gather all recorded notes grouped by Russian image folder in natural order."""
    from .cards import is_generic_back
    from .state import SIDES

    notes = state.review.notes
    # Map note_key -> list of (pair, side, en_url, en_path, ru_path)
    usage: dict[str, list[tuple]] = {}
    for pair in state.pairs:
        for card in pair.ru:
            for side in SIDES:
                ru_url = card.url(side)
                if is_generic_back(ru_url):
                    continue
                key = state.ru_key(ru_url)
                if not key or key not in notes:
                    continue
                en_url = pair.en_url(side) if pair.en else ''
                en_key = pair.en_image_key(side) if pair.en else ''
                en_path = state.image(pair, side, 'en') if pair.en else None
                ru_path = state.en_path(ru_url)
                usage.setdefault(key, []).append((pair, side, en_url, en_key, en_path, ru_path))

    by_folder_keys: dict[str, list[str]] = {}
    for key in notes:
        if key not in usage and not (state.project.russian_images / key).is_file():
            continue
        folder, _, _ = key.replace('\\', '/').rpartition('/')
        by_folder_keys.setdefault(folder, []).append(key)

    grouped: dict[str, list[IssueItem]] = {}
    idx = 0
    for folder in sorted(by_folder_keys, key=natural_key):
        items: list[IssueItem] = []
        for key in sorted(by_folder_keys[folder], key=natural_key):
            idx += 1
            stem = os.path.splitext(key.replace('\\', '/').rpartition('/')[2])[0]
            entries = usage.get(key, [])

            # Deduplicate English URLs by visual identity (same rule as State.export).
            en_links: list[tuple[str, str]] = []
            kept_keys: list[tuple[str, str]] = []
            for _pair, side, en_url, en_key, _en_p, _ru_p in entries:
                if not en_url:
                    continue
                if not any(side == s and state._same_image(en_key, k) for k, s in kept_keys):
                    kept_keys.append((en_key, side))
                    en_links.append((_url_filename(en_url), en_url))

            nick = ''
            en_img = None
            ru_img = None
            if entries:
                first_pair = entries[0][0]
                nick = first_pair.en_nickname or first_pair.nickname or first_pair.id
                en_img = next((e[4] for e in entries if e[4] is not None), None)
                ru_img = next((e[5] for e in entries if e[5] is not None), None)
            if ru_img is None:
                candidate = state.project.russian_images / key
                if candidate.is_file():
                    ru_img = candidate

            items.append(IssueItem(
                number=idx,
                folder=folder or '(root)',
                stem=stem,
                nickname=nick,
                note=notes[key]['text'].strip(),
                en_links=en_links,
                en_image=en_img,
                ru_image=ru_img,
            ))
        grouped[folder or '(root)'] = items
    return grouped


def render_html(title: str, grouped: dict[str, list[IssueItem]]) -> str:
    today = _dt.date.today().isoformat()
    total_issues = sum(len(v) for v in grouped.values())
    total_folders = len(grouped)
    badge = f'{_ru_plural(total_issues, "правка", "правки", "правок")} · {_ru_plural(total_folders, "папка", "папки", "папок")}'

    toc_rows = []
    for i, (folder, items) in enumerate(grouped.items()):
        toc_rows.append(
            f'<a class="toc-item" href="#folder-{i}">'
            f'<span class="toc-name">{html.escape(folder)}</span>'
            f'<span class="toc-count">{len(items)}</span>'
            f'</a>'
        )
    toc_html = (
        '<section class="toc">'
        '<div class="toc-title">СОДЕРЖАНИЕ ПО ПАПКАМ</div>'
        f'<div class="toc-grid">{"".join(toc_rows)}</div>'
        '</section>'
    ) if grouped else '<p class="empty">Правок не записано.</p>'

    sections_html = []
    for i, (folder, items) in enumerate(grouped.items()):
        cards_html = []
        for item in items:
            if item.en_links:
                link_parts = [
                    f'<a class="orig-link" href="{html.escape(url, quote=True)}">'
                    f'Оригинал ({html.escape(label)}) ↗</a>'
                    for label, url in item.en_links
                ]
                links_html = ' '.join(link_parts)
            else:
                links_html = '<span class="orig-missing">(нет ссылки на оригинал)</span>'

            en_uri, en_land = _encode_image(item.en_image)
            ru_uri, ru_land = _encode_image(item.ru_image)
            land_cls = ' landscape' if (en_land or ru_land) else ''

            en_img_html = (
                f'<img src="{en_uri}" alt="EN">'
                if en_uri else '<div class="img-missing">Нет изображения EN</div>'
            )
            ru_img_html = (
                f'<img src="{ru_uri}" alt="RU">'
                if ru_uri else '<div class="img-missing">Нет изображения RU</div>'
            )

            cards_html.append(f'''
            <article class="issue-card">
              <div class="card-head">
                <div class="card-head-left">
                  <span class="checkbox"></span>
                  <span class="card-num">#{item.number}</span>
                  <span class="dot">·</span>
                  <span class="card-stem">{html.escape(item.stem)}</span>
                  <span class="card-nick">{html.escape(item.nickname)}</span>
                </div>
                <div class="card-head-right">{links_html}</div>
              </div>
              <div class="note-box">{html.escape(item.note)}</div>
              <div class="img-grid{land_cls}">
                <div class="img-panel">
                  <div class="img-frame">{en_img_html}</div>
                  <div class="img-cap">EN</div>
                </div>
                <div class="img-panel">
                  <div class="img-frame">{ru_img_html}</div>
                  <div class="img-cap">RU</div>
                </div>
              </div>
            </article>
            ''')

        sections_html.append(f'''
        <section class="folder-section" id="folder-{i}">
          <div class="folder-bar">
            <span class="folder-name">{html.escape(folder)}</span>
            <span class="folder-count">{len(items)}</span>
          </div>
          {"".join(cards_html)}
        </section>
        ''')

    return f'''<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>{html.escape(title)} — Правки перевода</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 12mm 13mm 12mm 13mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif;
    color: #1f2937;
    font-size: 10pt;
    line-height: 1.4;
    background: #ffffff;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  .doc-header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 14px;
    padding-bottom: 10px;
    border-bottom: 2px solid #2c4a8a;
    margin-bottom: 14px;
  }}
  .doc-title {{
    margin: 0 0 4px 0;
    font-size: 18pt;
    font-weight: 700;
    color: #162447;
    line-height: 1.18;
  }}
  .doc-sub {{
    font-size: 9pt;
    color: #6b7280;
  }}
  .doc-badge {{
    flex: 0 0 auto;
    margin-top: 2px;
    padding: 5px 12px;
    border-radius: 7px;
    background: #eef3fc;
    border: 1px solid #c9d7f2;
    color: #1e3a7a;
    font-size: 9.5pt;
    font-weight: 600;
    white-space: nowrap;
  }}
  .toc {{
    background: #f8fafc;
    border: 1px solid #dce3ee;
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 16px;
    break-inside: avoid;
  }}
  .toc-title {{
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 0.04em;
    color: #4b5563;
    margin-bottom: 6px;
  }}
  .toc-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    column-gap: 22px;
    row-gap: 3px;
  }}
  .toc-item {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
    text-decoration: none;
    color: #374151;
    font-size: 8.8pt;
    padding: 1px 0;
  }}
  .toc-count {{
    color: #4b5563;
    font-variant-numeric: tabular-nums;
    font-weight: 500;
  }}
  .folder-section {{
    margin-bottom: 12px;
  }}
  .folder-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: #edf2fa;
    border-left: 4px solid #2c4a8a;
    border-radius: 0 5px 5px 0;
    padding: 6px 12px;
    margin: 10px 0 8px 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  .folder-name {{
    font-weight: 700;
    font-size: 10.5pt;
    color: #162447;
  }}
  .folder-count {{
    font-size: 9pt;
    color: #4b5563;
    font-weight: 600;
  }}
  .issue-card {{
    border: 1px solid #d5dbe5;
    border-radius: 8px;
    padding: 9px 11px 8px 11px;
    margin-bottom: 10px;
    background: #ffffff;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .card-head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 10px;
    margin-bottom: 7px;
  }}
  .card-head-left {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
    min-width: 0;
  }}
  .checkbox {{
    display: inline-block;
    width: 11px;
    height: 11px;
    border: 1.3px solid #9ca3af;
    border-radius: 2px;
    margin-right: 2px;
    flex: 0 0 auto;
  }}
  .card-num, .card-stem {{
    font-family: ui-monospace, Consolas, "Courier New", monospace;
    font-weight: 700;
    font-size: 9.5pt;
    color: #111827;
  }}
  .dot {{ color: #9ca3af; font-weight: 700; }}
  .card-nick {{
    color: #4b5563;
    font-size: 9.5pt;
    margin-left: 4px;
  }}
  .card-head-right {{
    flex: 0 0 auto;
    text-align: right;
  }}
  .orig-link {{
    color: #2563eb;
    text-decoration: none;
    font-size: 8.8pt;
    white-space: nowrap;
  }}
  .orig-missing {{
    color: #9ca3af;
    font-size: 8.5pt;
  }}
  .note-box {{
    background: #fffbea;
    border-left: 3px solid #d99b00;
    border-radius: 0 4px 4px 0;
    padding: 6px 10px;
    margin-bottom: 8px;
    font-size: 9.5pt;
    color: #1f2937;
    white-space: pre-wrap;
    word-break: break-word;
  }}
  .img-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }}
  .img-panel {{
    display: flex;
    flex-direction: column;
    align-items: center;
  }}
  .img-frame {{
    width: 100%;
    border: 1px solid #e2e8f0;
    border-radius: 5px;
    background: #f8fafc;
    padding: 4px;
    display: flex;
    justify-content: center;
    align-items: center;
  }}
  .img-frame img {{
    display: block;
    max-width: 100%;
    max-height: 88mm;
    width: auto;
    height: auto;
    object-fit: contain;
  }}
  .img-grid.landscape .img-frame img {{
    max-height: 64mm;
  }}
  .img-missing {{
    height: 60mm;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #9ca3af;
    font-size: 8.5pt;
  }}
  .img-cap {{
    margin-top: 3px;
    font-size: 8pt;
    color: #6b7280;
    font-weight: 600;
  }}
  .empty {{
    color: #6b7280;
    font-style: italic;
  }}
</style>
</head>
<body>
  <header class="doc-header">
    <div>
      <h1 class="doc-title">{html.escape(title)} — Правки перевода</h1>
      <div class="doc-sub">{html.escape(title)} · {today} · кликабельные ссылки ведут на английские оригиналы</div>
    </div>
    <div class="doc-badge">{html.escape(badge)}</div>
  </header>
  {toc_html}
  {"".join(sections_html)}
</body>
</html>
'''


def export_issues_pdf(state: 'State', out_path: Path | None = None) -> tuple[Path, int]:
    """Generate translation_issues.pdf via headless Chrome/Edge. Returns (pdf_path, issue_count)."""
    browser = _find_browser()
    if not browser:
        raise RuntimeError('Neither Google Chrome nor Microsoft Edge was found to render the PDF.')

    target = Path(out_path) if out_path else state.project.pdf_export_path
    grouped = collect_issues(state)
    count = sum(len(v) for v in grouped.values())
    doc_html = render_html(state.project.title, grouped)

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='cc_pdf_') as tmpdir:
        tmp_dir = Path(tmpdir)
        html_file = tmp_dir / 'issues.html'
        pdf_tmp = tmp_dir / 'issues.pdf'
        html_file.write_text(doc_html, encoding='utf-8')

        cmd = [
            browser,
            '--headless=new',
            '--disable-gpu',
            '--no-sandbox',
            '--no-pdf-header-footer',
            f'--print-to-pdf={pdf_tmp}',
            html_file.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if res.returncode != 0 or not pdf_tmp.is_file() or pdf_tmp.stat().st_size == 0:
            err = (res.stderr or res.stdout or '').strip()
            raise RuntimeError(f'Browser PDF export failed (code {res.returncode}): {err}')

        # Atomic move into place (handle cross-drive on Windows via temp file in target.parent).
        staged = target.with_suffix(target.suffix + '.tmp')
        shutil.copyfile(pdf_tmp, staged)
        os.replace(staged, target)

    return target, count
