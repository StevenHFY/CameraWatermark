"""Read vendor lens identities with the bundled ExifTool, without writing tags."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess

from camera_brands import (camera_brand, camera_name, clean, lens_identity,
                           lens_profile, series_catalog, usable_lens)

ROOT=Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def exiftool_path():
    folder=ROOT/'assets/tools/exiftool'
    return next(folder.rglob('exiftool.exe'),None) if folder.is_dir() else None


def verified_name(value):
    return isinstance(value,str) and usable_lens(value) and not re.search(r'\b(?:or|unknown)\b|\s/\s',value,re.I)


def enrich_metadata(path, info):
    """Preserve standard names; use MakerNotes only for missing/weak identity."""
    info=dict(info)
    notes=[]
    current=lens_identity(info)
    needs_vendor=(not usable_lens(info.get('lens')) or not current['brand'] or
                  (current['brand']=='nikon' and not re.search(r'NIKKOR|AF-|AI-',clean(info.get('lens')))))
    if needs_vendor:
        tool=exiftool_path()
        if tool is not None:
            command=[str(tool),'-charset','filename=UTF8','-j','-s',
                     '-Make','-Model','-LensMake','-LensModel','-LensID','-LensType','-@','-']
            # UTF-8 argument data via stdin avoids Windows ANSI argv recoding.
            # '--' keeps the user filename separate from ExifTool options.
            arguments='--\n'+str(Path(path).resolve())+'\n'
            try:
                if any(char in str(Path(path).resolve()) for char in ('\r','\n','\x00')):
                    raise ValueError('Unsupported control character in filename.')
                result=subprocess.run(command,input=arguments,cwd=tool.parent,capture_output=True,
                    encoding='utf-8',errors='replace',timeout=25,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                records=json.loads(result.stdout)
                if result.returncode!=0 or not isinstance(records,list) or len(records)!=1:
                    raise ValueError('MakerNotes reader did not return a valid record.')
                tags=records[0]
                if not isinstance(tags,dict) or tags.get('Error'):raise ValueError('Invalid metadata record.')
                for key,tag in (('make','Make'),('model','Model'),('lens_make','LensMake')):
                    if not info.get(key) and isinstance(tags.get(tag),str):info[key]=tags[tag]
                vendor_name=next((tags.get(tag) for tag in ('LensModel','LensID','LensType') if verified_name(tags.get(tag))),None)
                if not usable_lens(info.get('lens')) and vendor_name:
                    info['lens']=vendor_name
                    info['lens_source']='MakerNotes/ExifTool'
                lens_id=tags.get('LensID')
                if verified_name(lens_id):
                    info['lens_identity_model']=lens_id
            except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
                notes.append('厂商镜头信息读取未完成，已使用照片中的标准 EXIF。')
    brand=camera_brand(info.get('make'),info.get('model'))
    weak_vendor_name=(info.get('lens_source')=='MakerNotes/ExifTool' and not lens_identity(info)['brand'])
    if not usable_lens(info.get('lens')) or weak_vendor_name:
        for item in series_catalog()['fixed_lenses']:
            if brand==item['brand'] and clean(info.get('model')) in {clean(v) for v in item['models']}:
                if info.get('lens_make') and lens_identity(dict(lens=item['lens'],lens_make=info['lens_make']))['conflict']:
                    continue
                info.update(lens=item['lens'],lens_make=item['lens_make'],lens_source='verified_fixed_model',lens_source_url=item['source'])
                notes.append('镜头名称按该固定镜头机型的官方规格补充；拍摄参数仍来自原片。')
                break
    if not usable_lens(info.get('lens')):info['lens']=''
    if len(info.get('lens',''))>4096:
        raise ValueError('镜头名称超过 4096 个字符，无法可靠排版。请检查照片元数据。')
    info['camera']=camera_name(info.get('make'),info.get('model'))
    info['camera_brand']=brand
    profile=lens_profile(info)
    info['lens_brand']=profile['brand']
    info['lens_mount']=profile['mount']
    info['lens_series']=profile['series']
    info['lens_rings']=profile['rings']
    if profile['conflict']:
        notes.append('镜头厂商信息不足或有冲突，已保留原文，不添加未经确认的镜头标志。')
    return info,'；'.join(notes) or None
