"""Conservatively select a real lens badge from EXIF lens identity.

The camera make alone is not evidence that a third-party lens is a Sony G.
An empty result deliberately leaves the footer unbadged.
"""
from __future__ import annotations

import re
import unicodedata


_OTHER_MAKERS = re.compile(
    r'\b(?:SIGMA|TAMRON|SAMYANG|ROKINON|VILTROX|TOKINA|TTARTISAN|'
    r'7ARTISANS|MEIKE|LAOWA|VOIGTLAENDER|VOIGTLANDER|COSINA|CANON|'
    r'NIKON|NIKKOR|FUJIFILM|FUJINON|OLYMPUS|OM SYSTEM|PANASONIC|'
    r'LUMIX|PENTAX|RICOH|LEICA|YONGNUO|YONG NUO)\b'
)
_SONY = re.compile(r'\bSONY\b')
_ZEISS = re.compile(r'\bZEISS\b')
_SONY_MOUNT_NAME = re.compile(r'\b(?:FE|E)\s+(?:PZ\s+)?\d')
_PRODUCT_CODE = re.compile(r'(?:SONY\s+)?SEL(?:P)?\d+(?:F\d+)?(GM2?|G2?|Z)')


def _clean(value) -> str:
    if value is None:
        return ''
    if isinstance(value, bytes):
        value = value.decode('utf-8', errors='replace')
    return ' '.join(unicodedata.normalize('NFKC', str(value)).upper().split())


def classify_lens(info: dict) -> str | None:
    """Return ``zeiss``, ``g``, ``gm``, or None without guessing from a body.

    Explicit ZA, G, and GM family tokens require a Sony lens identity: a Sony
    LensMake, a Sony name, or the normal E/FE lens naming. Exact SEL product
    identifiers also expose Sony's family suffix. Explicit third-party names
    and conflicting family tokens suppress the badge. A separate EXIF
    LensMake is authoritative over a bare E/FE-like description.
    """
    lens = _clean(info.get('lens'))
    maker = _clean(info.get('lens_make'))
    if not lens and not maker:
        return None
    if _OTHER_MAKERS.search(lens) or _OTHER_MAKERS.search(maker):
        return None
    if maker and not (_SONY.search(maker) or _ZEISS.search(maker)):
        return None

    zeiss = bool(_ZEISS.search(lens) or _ZEISS.search(maker))
    product = _PRODUCT_CODE.fullmatch(lens)
    sony_identity = bool(_SONY.search(maker) or _SONY.search(lens)
                         or _SONY_MOUNT_NAME.search(lens) or product)
    if not sony_identity and not zeiss:
        return None

    families = set()
    if zeiss or re.search(r'\bZA\b', lens):
        families.add('zeiss')
    if re.search(r'\bGM(?:\s+(?:II|2))?\b|\bG\s+MASTER\b', lens):
        families.add('gm')
    # Remove G Master before testing a stand-alone G family token.
    if re.search(r'\bG\b', re.sub(r'\bG\s+MASTER\b', '', lens)):
        families.add('g')
    if product:
        suffix = product.group(1)
        families.add('gm' if suffix.startswith('GM') else
                     'g' if suffix.startswith('G') else 'zeiss')
    return families.pop() if len(families) == 1 else None


def select_badge(info):
    """Select verified OEM artwork or a brand plus explicitly named series."""
    from camera_brands import display_series, lens_profile
    if not info.get('lens'):
        return None
    profile=lens_profile(info)
    if not profile['brand']:
        return None
    if profile['brand'] in ('sony','zeiss'):
        family=classify_lens(info)
        if family:
            return family
        if profile['brand']=='sony' and profile['series']:
            # Contradictory G/GM/ZA metadata must not acquire a generic grade.
            return None
    return 'brand:'+profile['brand']+'|'+display_series(profile)
