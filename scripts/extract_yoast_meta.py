#!/usr/bin/env python3
"""Extract Yoast SEO titles and meta descriptions from the archived WordPress SQL dumps.

Writes data/yoast-seo-meta.json keyed by catalogue UID (plus '/reparacion-abs/'),
sanitizing legacy commercial hyperbole using the exact same RULES as scripts/public_copy.py
so every SEO keyword, vehicle model and OEM reference from menigar.com is preserved cleanly.
"""
from __future__ import annotations

import gzip
import html
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from public_copy import RULES

BACKUP_DB_DIR = Path('/Users/kaykostar/Documents/MENIGAR/respaldo-web-2026-10-14/bases-de-datos')
POSTMETA_RE = re.compile(r"\(\d+,\s*(\d+),\s*'(_yoast_wpseo_(?:title|metadesc))',\s*'((?:[^'\\]|\\.)*)'\)")
EXTRA_CLEAN = [
    (re.compile(r'\bsolicitar reparaci[oó]n\b', re.I), 'consultar reparación'),
    (re.compile(r'\s+'), ' '),
]


def clean_seo_text(raw: str) -> str:
    text = raw.replace("\\'", "'").replace('\\"', '"').replace('\\r', ' ').replace('\\n', ' ').replace('\\\\', '\\')
    text = html.unescape(text).strip()
    for _, pattern, replacement in RULES:
        text = re.sub(pattern, replacement, text, flags=re.I)
    for pattern, replacement in EXTRA_CLEAN:
        text = pattern.sub(replacement, text)
    return text.strip()


def extract_postmeta(sql_gz_path: Path) -> tuple[dict[int, str], dict[int, str]]:
    titles: dict[int, str] = {}
    descs: dict[int, str] = {}
    in_pm = False
    with gzip.open(sql_gz_path, 'rt', errors='ignore') as fh:
        for line in fh:
            if '_postmeta`' in line[:60] and line.startswith('INSERT INTO'):
                in_pm = True
            if in_pm:
                if '_yoast_wpseo_' in line:
                    for m in POSTMETA_RE.finditer(line):
                        pid = int(m.group(1))
                        val = clean_seo_text(m.group(3))
                        if not val or '%%' in val:
                            continue
                        if m.group(2) == '_yoast_wpseo_title':
                            titles[pid] = val
                        else:
                            descs[pid] = val
                if line.strip().endswith(';'):
                    in_pm = False
    return titles, descs


def build() -> dict:
    cat = json.loads((ROOT / 'data/catalogo-v2.json').read_text(encoding='utf-8'))
    main_t, main_d = extract_postmeta(BACKUP_DB_DIR / 'sm02u0177_wordpress_4.sql.gz')
    abs_t, abs_d = extract_postmeta(BACKUP_DB_DIR / 'sm02u0177_wp464.sql.gz')

    by_uid = {}
    for row in cat:
        sid = row['sourceId']
        t_map, d_map = (main_t, main_d) if row['source'] == 'main' else (abs_t, abs_d)
        entry = {}
        if sid in t_map:
            title = t_map[sid]
            if 'menigar' not in title.casefold():
                title = f'{title} | Menigar'
            entry['title'] = title
        if sid in d_map:
            entry['description'] = d_map[sid][:320]
        if entry:
            by_uid[row['uid']] = entry

    special = {}
    if 39 in abs_t or 39 in abs_d:
        abs_title = abs_t.get(39, 'Reparación módulos ABS en 24-48h - Madrid | Menigar')
        abs_title = re.sub(r'\s*para\s+(?:autos|coches)\s*(?:/|y)\s*motos\b', ' para coches', abs_title, flags=re.I)
        abs_title = re.sub(r'\s*(?:/|y)\s*motos\b', '', abs_title, flags=re.I)
        if 'menigar' not in abs_title.casefold():
            abs_title = f'{abs_title} | Menigar'
        abs_desc = abs_d.get(39, 'Reparación de módulos, bloques hidráulicos y centralitas ABS/ESP en Alcobendas, Madrid. Garantía limitada de 2 años.')
        abs_desc = re.sub(r'\b(autos|coches|vehículos)\s*(?:/|y)\s*motos\b', r'\1', abs_desc, flags=re.I)
        abs_desc = re.sub(r',\s*motos\b|\s+y\s+motos\b', '', abs_desc, flags=re.I)
        special['/reparacion-abs/'] = {
            'title': re.sub(r'\s+', ' ', abs_title).strip(),
            'description': re.sub(r'\s+', ' ', abs_desc).strip()[:320],
        }

    payload = {
        'schemaVersion': 1,
        'source': 'respaldo-web-2026-10-14 (sm02u0177_wordpress_4 + sm02u0177_wp464)',
        'counts': {'uids': len(by_uid), 'titles': sum('title' in v for v in by_uid.values()), 'descriptions': sum('description' in v for v in by_uid.values())},
        'special': special,
        'byUid': dict(sorted(by_uid.items())),
    }
    out = ROOT / 'data/yoast-seo-meta.json'
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Wrote {out.relative_to(ROOT)}: {payload['counts']}")
    return payload


if __name__ == '__main__':
    build()
