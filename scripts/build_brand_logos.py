#!/usr/bin/env python3
"""Generate lightweight, uniform brand logos in assets/logos/ from MENIGAR's own archive.

Each brand in data/catalogo-v2.json gets a clean WebP logo (<=120x120) saved under
assets/logos/<slug>.webp. When run on a machine without the external WordPress backup,
already-generated logos in assets/logos/ are preserved.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import unicodedata

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BACKUP = Path('/Users/kaykostar/Documents/MENIGAR/respaldo-web-2026-10-14/archivos/httpdocs')
OUT_DIR = ROOT / 'assets' / 'logos'

GENERIC_BRAND = re.compile(r'^(otras?|otros?|varios?|multimarca|general|todas? las marcas|sin marca)$', re.I)

# Verified square brand logos from MENIGAR's repository (assets/media/...) and WordPress backup.
# Relative paths starting with 'assets/' are read from ROOT; others are read from BACKUP.
BRAND_SOURCES: dict[str, str] = {
    'Alfa Romeo': 'assets/media/20/20a55fffa53ad01d-alfaromeo.webp',
    'Alpine': 'assets/media/6d/6db8006103bde6ed-reparacion-alpine.webp',
    'Aprilia': 'reparacion-abs/wp-content/uploads/2023/02/logo_aprilia.jpg',
    'Audi': 'assets/media/a0/a00709210207768c-audi.webp',
    'BMW': 'assets/media/36/36f1fa909a21b897-bmw.webp',
    'BMW Motorrad': 'assets/media/36/36f1fa909a21b897-bmw.webp',
    'Benelli': 'reparacion-abs/wp-content/uploads/2022/10/reparacion_abs_benelli.jpg',
    'Bentley': 'assets/media/9f/9f2836ce87051d9d-reparacion-bentley.webp',
    'Chevrolet': 'assets/media/e3/e3ac0c610101f276-reparacion-chevrolet.webp',
    'Chrysler': 'assets/media/0c/0c05e8274b337226-reparacion-chrysler.webp',
    'Citroën': 'assets/media/75/75da9fe3934ec899-citroen.webp',
    'Dacia': 'assets/media/79/7982c4c04dbc621f-reparacion-dacia.webp',
    'Dodge': 'assets/media/de/de36e3f609b6ef04-reparacion-dodge.webp',
    'Ducati': 'reparacion-abs/wp-content/uploads/2019/12/logo_ducati.jpg',
    'Ferrari': 'wp-content/uploads/2019/10/logo_ferrari.jpg',
    'Fiat': 'assets/media/93/93464211c7bb5696-reparacion-fiat.webp',
    'Ford': 'assets/media/32/32544bb2fb68cf72-ford-logo.webp',
    'GMC': 'assets/media/89/89bcacde27509e94-reparacion-gmc.webp',
    'Harley-Davidson': 'reparacion-abs/wp-content/uploads/2019/12/logo_harley.jpg',
    'Honda': 'assets/media/46/468a24a1e1428218-honda.webp',
    'Honda Moto': 'assets/media/46/468a24a1e1428218-honda.webp',
    'Hummer': 'assets/media/70/70e04afc13f2bc20-reparacion-hummer.webp',
    'Hyundai': 'assets/media/cb/cb88b247d7ebaefb-reparacion-hyundai.webp',
    'Infiniti': 'reparacion-abs/wp-content/uploads/2024/09/logo_reparacion_infiniti.jpg',
    'Iveco': 'assets/media/d4/d46677f9b336b8b6-reparacion-iveco.webp',
    'Jaguar': 'assets/media/06/06a5d11287d21819-jaguar.webp',
    'Jeep': 'assets/media/5b/5b168345da9b06c3-jeep.webp',
    'John Deere': 'wp-content/uploads/2019/02/logo_john_deere.jpg',
    'KTM': 'reparacion-abs/wp-content/uploads/2022/03/reparacion_abs_ktm_moto.jpg',
    'Kawasaki': 'reparacion-abs/wp-content/uploads/2019/12/logo_kawasaki.jpg',
    'Kia': 'assets/media/c6/c618313a1a32d366-reparacion-kia-nuevo.webp',
    'Kymco': 'reparacion-abs/wp-content/uploads/2022/09/reparacion_abs_kymco.jpg',
    'LDV': 'assets/media/f2/f2fbea36537b0218-reparacion-ldv.webp',
    'Lamborghini': 'wp-content/uploads/2019/02/logo_lamborghini.jpg',
    'Lancia': 'assets/media/5f/5ffa99603df07997-reparacion-lancia.webp',
    'Land Rover': 'assets/media/58/58f4ab7a1751b39e-reparacion-landrover.webp',
    'Lexus': 'assets/media/24/24d109e52e4b9d63-reparacion-lexus.webp',
    'Lotus': 'reparacion-abs/wp-content/uploads/2018/11/logo_lotus.jpg',
    'MAN': 'wp-content/uploads/2026/04/logo_man.jpg',
    'MG': 'reparacion-abs/wp-content/uploads/2023/07/logo_mg.jpg',
    'Maserati': 'reparacion-abs/wp-content/uploads/2018/11/logo_maserati.jpg',
    'Massey Ferguson': 'wp-content/uploads/2019/02/logo_massey_ferguson.jpg',
    'Mazda': 'assets/media/b2/b2724a1af9b22924-mazda.webp',
    'Mercedes-Benz': 'assets/media/64/648b1026c3c6794f-mercedes.webp',
    'Mini': 'assets/media/5a/5a7c86913c13d1d0-reparacion-mini.webp',
    'Mitsubishi': 'assets/media/e5/e541d8fc1c4dc5ba-mitsubishi.webp',
    'Moto Guzzi': 'assets/media/54/548e4a0cfcc92a38-reparacion-moto-guzzi.webp',
    'Nissan': 'assets/media/f3/f3774012a74baa0d-reparacio-n-nissan-nuevo-logo.webp',
    'Opel': 'assets/media/c7/c7f311b93abf16f0-opel.webp',
    'Peugeot': 'assets/media/e5/e5a3011fb59f5f9b-reparacion-peugeot-nuevo.webp',
    'Piaggio': 'assets/media/f8/f8f8e46e3a32acdf-reparacion-piaggio.webp',
    'Porsche': 'assets/media/df/dff4a56fa0f886a3-reparacion-porsche.webp',
    'Renault': 'assets/media/c2/c2367c6fac8e9a84-reparacion-renault-nuevo.webp',
    'Rover': 'assets/media/05/05aee873e4d1ed0f-rover.webp',
    'Saab': 'assets/media/1c/1c223c052680b557-reparacion-saab.webp',
    'Santana': 'wp-content/uploads/2024/01/logo-santana.jpg',
    'Seat': 'assets/media/62/62bedb469a1a50c7-seat.webp',
    'Smart': 'assets/media/58/58f4c1754d32e634-reparacion-smart.webp',
    'SsangYong': 'assets/media/64/64aab664e8e82905-reparacion-ssangyong.webp',
    'Subaru': 'assets/media/90/90e2814acc05e64c-reparacion-subaru.webp',
    'Suzuki': 'assets/media/03/0329a50cd797c3f6-suzuki.webp',
    'Suzuki Moto': 'assets/media/03/0329a50cd797c3f6-suzuki.webp',
    'Tata': 'assets/media/eb/ebcd96dbc917214a-reparacion-tata.webp',
    'Toyota': 'assets/media/2f/2f313438f7b5457f-toyota.webp',
    'Triumph': 'reparacion-abs/wp-content/uploads/2019/12/logo_triumph.jpg',
    'Vespa': 'reparacion-abs/wp-content/uploads/2023/01/logo_reparacion_abs_vespa.jpg',
    'Volkswagen': 'assets/media/0f/0f84a0cb014d2de8-vw.webp',
    'Volvo': 'assets/media/93/931fe9df1bff15dc-volvo.webp',
    'Yamaha': 'reparacion-abs/wp-content/uploads/2019/07/logo_yamaha.jpg',
    'Škoda': 'assets/media/c3/c359e977a5a7d94f-skoda.webp',
}


def slugify(brand: str) -> str:
    ascii_name = unicodedata.normalize('NFKD', brand).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', ascii_name).strip('-')


def logo_path(brand: str) -> str:
    return f'/assets/logos/{slugify(brand)}.webp'


def build() -> dict[str, str]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    records = json.loads((ROOT / 'data/catalogo-v2.json').read_text(encoding='utf-8'))
    catalogue_brands = sorted({
        r['brand'] for r in records
        if r.get('brand') and not GENERIC_BRAND.match(r['brand'].strip())
    })
    missing = [b for b in catalogue_brands if b not in BRAND_SOURCES]
    if missing:
        raise SystemExit(f'Faltan logotipos configurados para: {", ".join(missing)}')

    result: dict[str, str] = {}
    written = 0
    for brand in catalogue_brands:
        slug = slugify(brand)
        target = OUT_DIR / f'{slug}.webp'
        rel = BRAND_SOURCES[brand]
        source = (ROOT / rel) if rel.startswith('assets/') else (BACKUP / rel)
        if source.is_file():
            img = Image.open(source)
            img = img.convert('RGBA' if img.mode in ('RGBA', 'LA', 'P') else 'RGB')
            if max(img.size) > 120:
                img.thumbnail((120, 120), Image.LANCZOS)
            img.save(target, 'WEBP', quality=86, alpha_quality=92, method=6)
            written += 1
        elif not target.is_file():
            raise SystemExit(f'Falta el origen y destino del logo de {brand}: {source}')
        result[brand] = f'/assets/logos/{slug}.webp'
    total_kb = sum((OUT_DIR / f'{slugify(b)}.webp').stat().st_size for b in catalogue_brands) / 1024
    print(f'assets/logos/: {len(result)} marcas listas ({written} generadas, {total_kb:.1f} KB total)')
    return result


if __name__ == '__main__':
    build()
