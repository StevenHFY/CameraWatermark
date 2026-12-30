"""Independent camera/lens identities and evidence-based lens series.

Mounts, optical families and decorative rings are separate properties. No
lens identity or ring is inferred from the camera make or shooting aperture.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
import re
import unicodedata

ROOT = Path(__file__).resolve().parent
BRANDS = {
    'canon': ('Canon', r'\bCANON\b|佳能'),
    'nikon': ('Nikon', r'\bNIKON\b|\bNIKKOR\b|尼康|尼克尔'),
    'sony': ('SONY', r'\bSONY\b|索尼'),
    'leica': ('Leica', r'\bLEICA\b|徕卡|莱卡'),
    'ricoh': ('RICOH', r'\bRICOH\b|理光'),
    'fujifilm': ('FUJIFILM', r'\bFUJIFILM\b|\bFUJINON\b|\bFUJI PHOTO\b|富士'),
    'panasonic': ('LUMIX', r'\bPANASONIC\b|\bLUMIX\b|\bMATSUSHITA\b|松下'),
    'olympus': ('OLYMPUS', r'\bOLYMPUS\b|奥林巴斯'),
    'om_system': ('OM SYSTEM', r'\bOM[ -]SYSTEM\b|\bOM DIGITAL\b'),
    'pentax': ('PENTAX', r'\bPENTAX\b|宾得'),
    'hasselblad': ('HASSELBLAD', r'\bHASSELBLAD\b|哈苏'),
    'dji': ('DJI', r'\bDJI\b|大疆'),
    'sigma': ('SIGMA', r'\bSIGMA\b|适马'),
    'tamron': ('TAMRON', r'\bTAMRON\b|腾龙'),
    'zeiss': ('ZEISS', r'\bZEISS\b|蔡司'),
    'tokina': ('Tokina', r'\bTOKINA\b|图丽'),
    'samyang': ('SAMYANG', r'\bSAMYANG\b|三阳'),
    'rokinon': ('ROKINON', r'\bROKINON\b'),
    'viltrox': ('VILTROX', r'\bVILTROX\b|唯卓仕'),
    'laowa': ('LAOWA', r'\bLAOWA\b|\bVENUS OPTICS\b|老蛙'),
    'voigtlander': ('Voigtländer', r'\bVOIGTL(?:AENDER|ANDER|ÄNDER)\b|福伦达'),
    'cosina': ('COSINA', r'\bCOSINA\b|确善能'),
    'ttartisan': ('TTArtisan', r'\bTTARTISAN\b|铭匠'),
    '7artisans': ('7Artisans', r'\b7ARTISANS\b|七工匠'),
    'meike': ('MEIKE', r'\bMEIKE\b|美科'),
    'yongnuo': ('YONGNUO', r'\bYONG[ -]?NUO\b|永诺'),
    'irix': ('Irix', r'\bIRIX\b'),
    'lensbaby': ('Lensbaby', r'\bLENSBABY\b'),
    'kodak': ('KODAK', r'\bKODAK\b|柯达'),
    'phase_one': ('Phase One', r'\bPHASE[ -]ONE\b'),
    'schneider': ('Schneider', r'\bSCHNEIDER\b|施耐德'),
    'minolta': ('MINOLTA', r'\bMINOLTA\b|美能达'),
    'samsung': ('SAMSUNG', r'\bSAMSUNG\b|三星'),
    'panasonic_leica': ('LUMIX / LEICA DG', r'(?!)'),
}


def clean(value):
    if value is None:
        return ''
    if isinstance(value, bytes):
        value = value.decode('utf-8', errors='replace')
    return ' '.join(unicodedata.normalize('NFKC', str(value)).replace('\x00', ' ').upper().split())


def named_brands(value):
    value = clean(value)
    return {key for key, (_, pattern) in BRANDS.items() if re.search(pattern, value)}


def camera_brand(make, model=''):
    makers, models = named_brands(make), named_brands(model)
    # Ricoh manufactures both brands. Historic Olympus names stay Olympus.
    if 'pentax' in models and makers & {'ricoh', 'pentax'}:
        return 'pentax'
    if 'olympus' in models and makers & {'olympus', 'om_system'}:
        return 'olympus'
    candidates = makers or models
    return next(iter(candidates)) if len(candidates) == 1 else None


def camera_name(make, model):
    make, model = ' '.join(str(make or '').split()), ' '.join(str(model or '').split())
    brand = camera_brand(make, model)
    if not brand:
        return model if not make or clean(model).startswith(clean(make)) else (make+' '+model).strip()
    label, pattern = BRANDS[brand]
    if not model:
        return label
    model = re.sub(r'^(?:'+pattern+r')[\s-]*', '', model, count=1, flags=re.I).strip() or model
    if brand == 'sony':
        model = {'ILCE-7RM3':'α7R III', 'ILCE-7RM3A':'α7R IIIA',
                 'ILCE-7RM4':'α7R IV', 'ILCE-7RM5':'α7R V'}.get(model.upper(), model)
    return label+' '+model


def usable_lens(value):
    value = clean(value)
    return bool(value and value not in {'UNKNOWN','UNDEFINED','N/A','NONE','0','65535','NOT AVAILABLE'}
                and not re.fullmatch(r'[\d. ]+', value))


def lens_identity(info):
    raw = info.get('lens_identity_model') or info.get('lens') or ''
    if not usable_lens(raw):
        return dict(brand=None, conflict=False, evidence='missing_lens')
    lens = re.split(r'\b(?:FOR|MOUNTED ON|MOUNT:)\b', clean(raw), maxsplit=1)[0].strip()
    lens = re.sub(r'\s*\(?(?:SONY E|CANON RF|CANON EF|NIKON Z|FUJIFILM X|LEICA L)(?:[- ]MOUNT)?\)?$', '', lens).strip()
    maker_text = clean(info.get('lens_make'))
    makers, names = named_brands(maker_text), named_brands(lens)
    if re.search(r'\bLEICA\s+D(?:G|\s+VARIO)\b', lens):
        if not makers or makers <= {'panasonic','leica'}:
            return dict(brand='panasonic_leica', conflict=False, evidence='co_branded_lens')
    if len(names) > 1:
        if names <= {'sony','zeiss'}:
            names = {'sony' if re.search(r'\b(?:FE|E)\s+\d|\bZA\b',lens) else 'zeiss'}
        else:
            return dict(brand=None, conflict=True, evidence='multiple_lens_brands')
    inferred = set(names)
    if not inferred:
        patterns = {
            'canon': r'^(?:RF-S|RF|EF-S|EF-M|EF|FD|TS-E|MP-E|CN-E)\s*\d',
            'nikon': r'\bNIKKOR\b',
            'sony': r'^(?:(?:FE|E)\s+(?:PZ\s+)?\d|SEL(?:P)?\d)',
            'fujifilm': r'^(?:XF|XC|GF)\s*\d',
            'panasonic': r'\bLUMIX\b',
            'olympus': r'\bM\.?\s*ZUIKO\b|\bZUIKO DIGITAL\b',
            'pentax': r'^(?:HD|SMC)\s+(?:PENTAX[- ]?)?(?:D\s*FA|DA|FA)\b',
            'hasselblad': r'^(?:XCD|HCD|HC)\s*\d',
            'sigma': r'\b(?:DG|DC)\s+(?:DN|OS|HSM)\b',
            'tamron': r'\bDI\s*(?:III|II)\b.*\b(?:VXD|RXD|USD|OSD|VC)\b',
            'leica': r'\b(?:SUMMILUX|SUMMICRON|SUMMARIT|SUMMARON|NOCTILUX|ELMARIT)\b',
            'zeiss': r'\b(?:BATIS|LOXIA|TOUIT|MILVUS|OTUS)\b',
            'tokina': r'\b(?:AT-X|ATX-I|FIRIN|FÍRIN)\b',
        }
        inferred = {key for key, pattern in patterns.items() if re.search(pattern, lens)}
        # DG DN is a Sigma identity; a mount-like FE prefix is not an OEM claim.
        if inferred == {'sony','sigma'}:
            inferred = {'sigma'}
    if len(makers) > 1 or len(inferred) > 1:
        return dict(brand=None, conflict=True, evidence='ambiguous_lens_identity')
    named = next(iter(inferred), None)
    maker = next(iter(makers), None)
    if maker and named and maker != named:
        groups = ({'ricoh','pentax'}, {'olympus','om_system'}, {'sony','zeiss'},
                  {'samyang','rokinon'}, {'cosina','voigtlander'})
        if {maker,named} not in groups:
            return dict(brand=None, conflict=True, evidence='lens_make_model_conflict')
        if {maker,named} == {'olympus','om_system'}:
            named = maker
    if maker_text and not maker:
        return dict(brand=None, conflict=True, evidence='unrecognized_lens_make')
    return dict(brand=named or maker, conflict=False,
                evidence='LensMake/LensModel' if maker else 'distinctive_lens_name')


def model_key(value):
    value = re.sub(r'\bZOOM[- ]*','',clean(value)).replace('NIKON','').replace('NIKKOR','').replace('FUJIFILM','').replace('FUJINON','')
    value = re.sub(r'(?<=\d)\.0(?=\D|$)', '', value)
    return re.sub(r'[^A-Z0-9.]+','', value)


@lru_cache(maxsize=1)
def series_catalog():
    return json.loads((ROOT/'assets/lens-series.json').read_text('utf-8'))


def lens_profile(info):
    identity = lens_identity(info)
    brand = identity['brand']
    profile = dict(identity, mount=None, series=[], rings=[], badge=None)
    if not brand:
        return profile
    lens = clean(info.get('lens_identity_model') or info.get('lens'))
    series = profile['series']
    if brand == 'canon':
        match = re.search(r'\b(RF-S|RF|EF-S|EF-M|EF|FD|TS-E|MP-E|CN-E)(?=\s|\d)',lens)
        if match:
            mount = match.group(1)
            profile['mount'] = 'EF' if mount in ('TS-E','MP-E') else mount
        if re.search(r'(?:\d(?:\.\d+)?\s*L(?=\s|$)|\bL\b)',lens) and profile['mount'] in ('EF','RF'):
            series.append('L'); profile['rings'].append('red')
        if re.search(r'\bDO\b',lens):
            series.append('DO')
    elif brand == 'nikon':
        if re.search(r'\b(?:NIKKOR\s+)?Z\s*\d',lens):
            profile['mount']='Z'
            if re.search(r'\bS\b|\bS-LINE\b',lens):series.append('S-Line')
        elif re.search(r'\bAF(?:-S|-P|-I)?\b|\bAI(?:-S)?\b',lens):profile['mount']='F'
    elif brand == 'sony':
        profile['mount']='E' if re.search(r'\b(?:FE|E)\s|\bSEL',lens) else None
        if re.search(r'\bGM(?:\s+II)?\b|\bG MASTER\b|SEL\w+GM2?$',lens):series.append('GM')
        elif re.search(r'\bZA\b|SEL\w+Z$',lens):series.append('ZA')
        elif re.search(r'\bG\b|SEL\w+G2?$',lens):series.append('G')
    elif brand == 'sigma':
        for name in ('Art','Sports','Contemporary','EX'):
            if re.search(r'\b'+name.upper()+r'\b',lens):series.append(name)
    elif brand == 'tamron':
        if re.search(r'\bSP\b',lens):series.append('SP')
        if re.search(r'\bG2\b',lens):series.append('G2')
    elif brand == 'fujifilm':
        match=re.search(r'\b(XF|XC|GF)\s*\d',lens)
        if match:
            series.append(match.group(1));profile['mount']='G' if match.group(1)=='GF' else 'X'
    elif brand in ('olympus','om_system'):
        if re.search(r'\bPRO\b',lens):series.append('PRO')
    elif brand == 'pentax':
        if re.search(r'\bLIMITED\b',lens):series.append('Limited')
        if re.search(r'(?:\b(?:D\s*FA|DA|FA|A)\s*[*★☆]|\bSTAR\b)',lens):series.append('Star')
        match=re.search(r'\b(D\s*FA|DA|FA)\b',lens)
        if match:profile['mount']='K'
    elif brand == 'panasonic':
        if re.search(r'\bS\s+PRO\b',lens):series.append('S PRO');profile['mount']='L'
    elif brand == 'panasonic_leica':
        series.append('LEICA DG')
    elif brand == 'leica':
        for name in ('NOCTILUX','SUMMILUX','SUMMICRON','SUMMARIT','SUMMARON','ELMARIT','ELMAR'):
            if re.search(r'\b'+name+r'\b',lens):series.append(name.title());break
    elif brand == 'viltrox':
        for name in ('LAB','PRO','AIR'):
            if re.search(r'\b'+name+r'\b',lens):series.append(name)
    elif brand == 'zeiss':
        for name in ('BATIS','LOXIA','TOUIT','MILVUS','OTUS'):
            if re.search(r'\b'+name+r'\b',lens):series.append(name.title())
        for mount in ('ZF.2','ZF','ZE','ZM'):
            if re.search(r'\b'+re.escape(mount)+r'\b',lens):profile['mount']=mount;break
    elif brand == 'voigtlander':
        for name in ('APO-LANTHAR','NOKTON','ULTRON','COLOR-SKOPAR','HELIAR'):
            if name in lens:series.append(name.title())
    elif brand == 'hasselblad':
        match=re.search(r'\b(XCD|HCD|HC)\s*\d',lens)
        if match:series.append(match.group(1));profile['mount']=match.group(1)
    elif brand == 'tokina':
        if re.search(r'\bATX[- ]I\b',lens):series.append('atx-i')
        elif re.search(r'\bAT-X\b',lens):series.append('AT-X')
    for entry in series_catalog()['verified_models']:
        if entry['brand'] == brand and model_key(lens) in {model_key(v) for v in entry['models']}:
            for value in entry.get('series',[]):
                if value not in series:series.append(value)
            profile['rings'].extend(value for value in entry.get('rings',[]) if value not in profile['rings'])
            if entry.get('mount'):profile['mount']=entry['mount']
            profile['catalog_source']=entry['source']
    return profile


def display_series(profile):
    labels=list(profile['series'])
    if 'gold' in profile['rings']:labels.append('Gold Ring')
    if 'red_badge' in profile['rings']:labels.append('Red Badge')
    if profile['brand']=='canon' and profile['mount']:
        labels.insert(0,profile['mount'])
    return ' / '.join(labels)
