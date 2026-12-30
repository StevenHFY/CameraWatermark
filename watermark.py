"""Read real EXIF and append a caption strip. Input files are never overwritten."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from functools import lru_cache

from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageFont, ImageOps
from lens_badges import classify_lens, select_badge
from camera_brands import BRANDS, camera_brand, camera_name as normalized_camera_name
from metadata_reader import enrich_metadata
from single_line import CompressedFont, draw_compressed, fit_single_line
from output_paths import resolve_output_directory

ROOT = Path(__file__).resolve().parent
FONTS = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
INK = '#252a30'
MUTED = '#70757b'
STYLES = ('signature', 'editorial', 'reference', 'centered')
SUPPORTED = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp'}
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))


def number(value):
    try:
        if isinstance(value, (list, tuple)):
            value = value[0] / value[1] if len(value) == 2 else value[0]
        n = float(value)
        return n if math.isfinite(n) and n > 0 else None
    except (TypeError, ValueError, ZeroDivisionError, OverflowError, IndexError):
        return None


def text(value, limit=250):
    if value is None:
        return ''
    if isinstance(value, bytes):
        value = value.decode('utf-8', errors='replace')
    result=' '.join(str(value).replace('\x00', '').split())
    return result if limit is None else result[:limit]


def pretty(n):
    return format(n, '.4g')


def format_exposure(value):
    n = number(value)
    if not n:
        return ''
    if n < .5:
        inv = 1 / n
        den = round(inv)
        if den and abs(inv - den) / inv < .018:
            return f'1/{den}s'
    return pretty(n) + 's'


def camera_name(make, model):
    return normalized_camera_name(make, model)


def metadata(image):
    exif = image.getexif()
    try:
        details = exif.get_ifd(34665)
    except (KeyError, TypeError, ValueError, SyntaxError):
        details = {}
    get = lambda tag: details.get(tag, exif.get(tag))
    make, model = text(exif.get(271)), text(exif.get(272))
    values = [pretty(v) + suffix for tag, suffix in [(37386, 'mm')]
              if (v := number(get(tag)))]
    if aperture := number(get(33437)):
        values.append('f/' + pretty(aperture))
    if shutter := format_exposure(get(33434)):
        values.append(shutter)
    if iso := number(get(34855) or get(34867)):
        values.append('ISO' + str(round(iso)))
    return {'camera': camera_name(make, model), 'lens': text(get(42036),limit=None),
            'lens_make': text(get(42035)),
            'exposure': '   '.join(values), 'make': make, 'model': model}


def font(kind, size):
    files = {'bold': ['seguisb.ttf', 'arialbd.ttf', 'msyhbd.ttc'],
             'heavy': ['segoeuib.ttf', 'arialbd.ttf', 'msyhbd.ttc'],
             'lens': ['timesbi.ttf', 'georgiaz.ttf', 'arialbi.ttf', 'msyhbd.ttc'],
             'regular': ['segoeui.ttf', 'arial.ttf', 'msyh.ttc'],
             'italic': ['georgiai.ttf', 'ariali.ttf', 'msyh.ttc'],
             'cjk': ['msyh.ttc', 'segoeui.ttf']}
    for file in files[kind]:
        if (FONTS / file).is_file():
            return ImageFont.truetype(str(FONTS / file), max(9, round(size)))
    return ImageFont.load_default(size=max(9, round(size)))


def fit_font(value, kind, size, width, minimum=.68):
    if re.search(r'[\u3400-\u9fff]', value):
        kind = 'cjk'
    minimum = max(9, math.floor(size * minimum))
    current = font(kind, size)
    while current.getlength(value) > width and current.size > minimum:
        current = font(kind, current.size - 1)
    return current


def text_width(value,face,tracking=0.):
    return face.getlength(value)+max(0,len(value)-1)*tracking


def draw_line(draw, value, xy, typeface, fill=INK, align='left',tracking=0.):
    if not value:
        return
    x, y = xy
    if align == 'center':
        x -= text_width(value,typeface,tracking) / 2
    elif align == 'right':
        x -= text_width(value,typeface,tracking)
    if isinstance(typeface,CompressedFont):
        draw_compressed(draw,value,round(x),round(y),typeface,fill)
        return
    if not tracking:
        draw.text((round(x), round(y)), value, font=typeface, fill=fill, anchor='ls')
        return
    for index,char in enumerate(value):
        draw.text((round(x),round(y)),char,font=typeface,fill=fill,anchor='ls')
        following=value[index+1:index+2]
        x+=typeface.getlength(char+following)-typeface.getlength(following)+tracking


def exposure_groups(value):
    """Use real tokens as units rather than spacing a line with literal blanks."""
    upper, lower = [], []
    for token in value.split():
        if token.endswith('mm'):
            upper.append(token[:-2] + ' mm')
        elif token.startswith('f/'):
            upper.append(token)
        elif token.startswith('ISO'):
            lower.append('ISO ' + token[3:])
        elif token.endswith('s'):
            lower.append(token[:-1] + ' s')
        else:
            lower.append(token)
    return upper, lower


def joined_width(items, face, gap):
    return sum(face.getlength(s) for s in items) + max(0,len(items)-1)*gap


def draw_units(draw, units, right, baseline, face, gap, fill=INK, separators=True):
    """Place parameter groups with a measured gutter and subdued separator dots."""
    x = right-joined_width(units,face,gap)
    for index, value in enumerate(units):
        draw_line(draw,value,(x,baseline),face,fill)
        x += face.getlength(value)
        if index<len(units)-1 and separators:
            r=max(.65,face.size*.043)
            mid=baseline-face.size*.34
            draw.ellipse((x+gap/2-r,mid-r,x+gap/2+r,mid+r),fill='#b5b9be')
        if index<len(units)-1:
            x+=gap


def wrap(value, typeface, width,tracking=0.):
    lines, pending = [], ''
    for token in value.split():
        if text_width(token,typeface,tracking) > width:
            # Unusually long unspaced model identifiers still wrap safely.
            chunks, part = [], ''
            for char in token:
                if part and text_width(part + char,typeface,tracking) > width:
                    chunks.append(part)
                    part = ''
                part += char
            token_parts = chunks + ([part] if part else [])
        else:
            token_parts = [token]
        for token in token_parts:
            trial = pending + (' ' if pending else '') + token
            if pending and text_width(trial,typeface,tracking) > width:
                lines.append(pending)
                pending = token
            else:
                pending = trial
    return lines + ([pending] if pending else [])


@lru_cache(maxsize=128)
def badge_image(kind):
    """Keep official artwork distinct from neutral, typeset series labels."""
    if kind in ('zeiss','g','gm'):
        with Image.open(ROOT/'assets'/(kind+'.png')) as image:
            return image.convert('RGBA')
    if not kind.startswith('brand:'):
        raise ValueError('未知镜头标志。')
    brand,_,series=kind[6:].partition('|')
    label='LEICA DG' if brand=='panasonic_leica' else BRANDS[brand][0]
    source=ROOT/'assets/brands'/(brand+'.png')
    logo=None
    if source.is_file() and brand!='ricoh':
        with Image.open(source) as image:
            image=image.convert('RGBA')
            white=Image.new('RGBA',image.size,'white')
            white.alpha_composite(image)
            box=ImageChops.difference(white.convert('RGB'),Image.new('RGB',image.size,'white')).getbbox()
            if box:
                logo=image.crop(box)
    if logo is None:
        face=font('bold',72)
        bounds=face.getbbox(label)
        logo=Image.new('RGBA',(bounds[2]-bounds[0]+4,bounds[3]-bounds[1]+4),(0,0,0,0))
        ImageDraw.Draw(logo).text((2-bounds[0],2-bounds[1]),label,font=face,fill='#252a30')
    target_h=100
    logo=logo.resize((max(1,round(logo.width*target_h/logo.height)),target_h),Image.Resampling.LANCZOS)
    if not series or series==label:return logo
    face=font('bold',34)
    bounds=face.getbbox(series)
    color='#9b771f' if 'Gold Ring' in series else '#b3292d' if ('Red Badge' in series or (brand=='canon' and 'L' in series.split(' / '))) else '#505050'
    result=Image.new('RGBA',(max(logo.width,bounds[2]-bounds[0])+8,147),(0,0,0,0))
    result.paste(logo,((result.width-logo.width)//2,0),logo)
    ImageDraw.Draw(result).text(((result.width-(bounds[2]-bounds[0]))/2-bounds[0],110-bounds[1]),series,font=face,fill=color)
    return result


def badge_width(kind, height):
    image = badge_image(kind)
    return max(1, round(image.width * height / image.height))


def draw_badge(footer, kind, left, top, height):
    size = (badge_width(kind, height), height)
    image = badge_image(kind).resize(size, Image.Resampling.LANCZOS)
    footer.paste(image, (round(left), round(top)), image)


def caption(photo, info, style='signature', scale=1., accent=False,lens_typeface='serif',lens_badge=True,layout_info=None):
    width, height = photo.size
    if width < 64:
        raise ValueError('图片宽度过小，至少需要 64 像素。')
    camera, lens, exposure = (info[k] for k in ('camera', 'lens', 'exposure'))
    if not any((camera, lens, exposure)):
        return photo.copy(), 0
    margin = max(8, round(width*.044))
    inner = width-2*margin
    gutter=max(8,round(width*.052))
    # After EXIF rotation, keep wide photos from acquiring an oversized footer.
    # Portrait and square images use their full width. Wide images are capped
    # by the displayed photo height, without changing the information order.
    design_base=min(float(width),1.35*height)
    pad=max(7,round(design_base*.019*scale))
    left_w=inner*.56-gutter*.5
    right_w=inner*.44-gutter*.5
    primary=fit_font(camera,'bold',design_base*.0235*scale,left_w,.83)
    secondary=fit_font(lens,'regular',design_base*.0142*scale,left_w,.85)
    metric=font('regular',design_base*.0235*scale)
    minor=font('regular',design_base*.0142*scale)
    token_gap=design_base*.0175*scale
    high,low=exposure_groups(exposure)
    lines=[]
    groups=[]
    badges=[]
    tracking_by_face={}
    preferred_footer=design_base*.09*scale
    if style=='signature':
        # The selected reference composition: body at left, lens over settings at right.
        # Ordinary landscape and portrait photos retain the measured reference
        # type proportions. Only panoramas are capped by the photo height.
        design_base=min(float(width),height*1.8)
        margin=max(8,round(width*.0672))
        right_margin=max(8,round(width*.0617))
        inner=width-margin-right_margin
        left_w=inner*.44-gutter*.5
        right_w=inner*.56-gutter*.5
        pad=max(7,round(design_base*.026*scale))
        primary=fit_font(camera,'heavy',design_base*(51/1280)*scale,left_w,.83)
        lens_kind='cjk' if re.search(r'[\u3400-\u9fff]',lens) else ('lens' if lens_typeface=='serif' else 'bold')
        lens_face,lens_tracking=fit_single_line(lens,lens_kind,design_base*(45/1280)*scale,right_w,font)
        metric=font('bold',design_base*(26/1280)*scale)
        token_gap=design_base*.015*scale
        camera_tracking=primary.size*.018
        tracking_by_face={id(primary):camera_tracking,id(lens_face):lens_tracking}
        # Retain the source notation (50mm, ISO800) and use measured spaces.
        units=exposure.split()
        badge_kind=select_badge(info) if lens_badge and units else None
        badge_gap=max(4,design_base*.014*scale)
        def parameter_space():
            badge_h=max(10,round(metric.size*(1.8 if badge_kind and badge_kind.startswith('brand:') else 36/26)))
            reserve=badge_width(badge_kind,badge_h)+badge_gap if badge_kind else 0
            return right_w-reserve,badge_h
        main_color='#0d0d0d'
        parameter_color='#505050'
        ratio=width/height
        preferred_footer=design_base*(.1664 if ratio<=1.05 else .143)*scale
        while joined_width(units,metric,token_gap)>parameter_space()[0] and metric.size>9:
            metric=font('bold',metric.size-1)
        # Very small images may not have room for a badge and readable values.
        if parameter_space()[0]<metric.size*2.5:
            badge_kind=None
        parameter_w,badge_h=parameter_space()
        lens_rows=[lens] if lens else []
        for j,row in enumerate(lens_rows):
            lines.append((row,width-right_margin,j*lens_face.size*1.32,lens_face,main_color,'right'))
        setting_y=lens_face.size*1.27 if lens_rows else 0.
        if lens_rows and units:
            ink=[metric.getbbox(value,anchor='ls') for value in units]
            parameter_top=min(box[1] for box in ink)
            if badge_kind:
                badge_top=(min(box[1] for box in ink)+max(box[3] for box in ink))/2-badge_h/2
                parameter_top=min(parameter_top,badge_top)
            lens_bottom=lens_face.getbbox(lens,anchor='ls')[3]
            setting_y=max(setting_y,lens_bottom-parameter_top+max(3,design_base*.009*scale))
        if units:
            if joined_width(units,metric,token_gap)<=parameter_w:
                groups.append((units,width-right_margin,setting_y,metric,token_gap,parameter_color))
                first_values=units
                first_width=joined_width(units,metric,token_gap)
            else:
                parameter_rows=wrap('  '.join(units),metric,parameter_w)
                for j,row in enumerate(parameter_rows):
                    lines.append((row,width-right_margin,setting_y+j*metric.size*1.4,metric,parameter_color,'right'))
                first_values=[parameter_rows[0]]
                first_width=metric.getlength(parameter_rows[0])
            if badge_kind:
                ink=[metric.getbbox(value,anchor='ls') for value in first_values]
                middle=setting_y+(min(b[1] for b in ink)+max(b[3] for b in ink))/2
                badges.append((badge_kind,width-right_margin-first_width-badge_gap-badge_width(badge_kind,badge_h),
                               middle-badge_h/2,badge_h))
        # Align the camera's visible ink to the middle of the full right-hand block.
        right_bounds=[(y+face.getbbox(s,anchor='ls')[1],y+face.getbbox(s,anchor='ls')[3])
                      for s,x,y,face,color,anchor in lines if s]
        right_bounds.extend((y+face.getbbox(s,anchor='ls')[1],y+face.getbbox(s,anchor='ls')[3])
                            for vals,x,y,face,gap,color in groups for s in vals)
        right_bounds.extend((y,y+h) for kind,x,y,h in badges)
        right_middle=(min(t for t,b in right_bounds)+max(b for t,b in right_bounds))/2 if right_bounds else 0.
        body_rows=wrap(camera,primary,left_w,camera_tracking)
        body_bounds=[(j*primary.size*1.3+primary.getbbox(row,anchor='ls')[1],
                      j*primary.size*1.3+primary.getbbox(row,anchor='ls')[3]) for j,row in enumerate(body_rows)]
        body_middle=(min(t for t,b in body_bounds)+max(b for t,b in body_bounds))/2 if body_bounds else 0.
        for j,row in enumerate(body_rows):
            lines.append((row,margin,right_middle-body_middle+j*primary.size*1.3+design_base*.003,primary,main_color,'left'))
    elif style=='centered':
        baseline=0.
        previous_bottom=None
        for value,face,color in [(camera,primary,INK),(lens,secondary,MUTED),
                                 ('  ·  '.join(high+low),minor,MUTED)]:
            if value==lens and lens:
                kind='cjk' if re.search(r'[\u3400-\u9fff]',lens) else 'regular'
                face,tracking=fit_single_line(lens,kind,face.size,inner,font,0.)
                rows=[lens]
            else: rows=wrap(value,face,inner)
            for row in rows:
                box=face.getbbox(row,anchor='ls')
                if previous_bottom is not None:
                    baseline=max(baseline,previous_bottom-box[1]+max(3,design_base*.009*scale))
                lines.append((row,width/2,baseline,face,color,'center'))
                previous_bottom=baseline+box[3]
                baseline+=face.size*1.46
    elif style=='reference':
        # Keep the four parameter values on one line when there is enough space.
        units=high+low
        metric=font('regular',design_base*.0165*scale)
        while joined_width(units,metric,token_gap)>right_w and metric.size>max(9,design_base*.0135*scale):
            metric=font('regular',metric.size-1)
        # Fall back to a balanced two-row treatment instead of squeezing values.
        if joined_width(units,metric,token_gap)>right_w:
            return caption(photo,info,'editorial',scale,accent,lens_typeface,lens_badge,layout_info=layout_info)
        body_rows=wrap(camera,primary,left_w)
        line_h=primary.size*1.35
        for j,row in enumerate(body_rows):lines.append((row,margin,j*line_h,primary,INK,'left'))
        next_line=max(0,len(body_rows)-1)*line_h+primary.size*.96
        kind='cjk' if re.search(r'[\u3400-\u9fff]',lens) else 'regular'
        secondary,_=fit_single_line(lens,kind,secondary.size,left_w,font,0.)
        for j,row in enumerate([lens] if lens else []):
            lines.append((row,margin,next_line+j*secondary.size*1.44,secondary,MUTED,'left'))
        # Measure the true ink extent to align the exposure line to the left block.
        bounds=[(y+face.getbbox(s,anchor='ls')[1],y+face.getbbox(s,anchor='ls')[3]) for s,x,y,face,c,a in lines if s]
        middle=(min(a for a,b in bounds)+max(b for a,b in bounds))/2 if bounds else 0
        mb=metric.getbbox('0',anchor='ls')
        groups.append((units,width-margin,middle-(mb[1]+mb[3])/2,metric,token_gap,INK))
    else:
        # Two columns share a primary baseline and a secondary baseline.
        while max(joined_width(high,metric,token_gap),joined_width(low,minor,token_gap*.78))>right_w and metric.size>12:
            metric=font('regular',metric.size-1)
            minor=font('regular',max(9,metric.size*.605))
        left_primary=wrap(camera,primary,left_w)
        main_count=max(1,len(left_primary))
        line_h=max(primary.size,metric.size)*1.3
        for j,row in enumerate(left_primary):
            lines.append((row,margin,j*line_h,primary,INK,'left'))
        if high:groups.append((high,width-margin,0.,metric,token_gap,INK))
        secondary_y=(main_count-1)*line_h+max(primary.size,metric.size)*.96
        kind='cjk' if re.search(r'[\u3400-\u9fff]',lens) else 'regular'
        secondary,_=fit_single_line(lens,kind,secondary.size,left_w,font,0.)
        for j,row in enumerate([lens] if lens else []):
            lines.append((row,margin,secondary_y+j*secondary.size*1.44,secondary,MUTED,'left'))
        if low:groups.append((low,width-margin,secondary_y,minor,token_gap*.78,MUTED))
    if layout_info is not None:
        for value,x,y,face,color,anchor in lines:
            if value==lens and lens:
                layout_info['lens_horizontal_scale']=getattr(face,'ratio',1.)
                layout_info['lens_font_size']=face.size
                if getattr(face,'ratio',1.)<.65:
                    layout_info['warning']='镜头名称很长，已保留完整单行；当前尺寸下文字可能较难辨认，建议使用更高分辨率照片。'
    bounds=[]
    for s,x,y,face,color,anchor in lines:
        if s:
            box=face.getbbox(s,anchor='ls')
            bounds.append((y+box[1],y+box[3]))
    for units,x,y,face,gap,color in groups:
        for s in units:
            box=face.getbbox(s,anchor='ls')
            bounds.append((y+box[1],y+box[3]))
    bounds.extend((y,y+h) for kind,x,y,h in badges)
    top=min(a for a,b in bounds)
    bottom=max(b for a,b in bounds)
    block_height=bottom-top
    footer_h=max(round(preferred_footer),math.ceil(block_height+2*pad))
    footer = Image.new('RGB', (width, footer_h), 'white')
    draw = ImageDraw.Draw(footer)
    offset=(footer_h-block_height)/2-top
    for value, x, y0, face, color, anchor in lines:
        draw_line(draw, value, (x, y0+offset), face, color, anchor,tracking_by_face.get(id(face),0.))
    for units,x,y0,face,gap,color in groups:
        draw_units(draw,units,x,y0+offset,face,gap,color,separators=style!='signature')
    for kind,x,y0,h in badges:
        draw_badge(footer,kind,x,y0+offset,h)
    if accent and camera and style!='signature':
        r = max(2, round(width*.0038))
        draw.ellipse((width-margin-2*r, footer_h-pad-2*r, width-margin, footer_h-pad), fill='#e7743d')
    result = Image.new('RGB', (width, height+footer_h), 'white')
    result.paste(photo, (0, 0))
    result.paste(footer, (0, height))
    return result, footer_h


def load_photo(path):
    with Image.open(path) as opened:
        info, metadata_warning = enrich_metadata(path, metadata(opened))
        profile = opened.info.get('icc_profile')
        image = ImageOps.exif_transpose(opened).convert('RGB')
        warning = metadata_warning
        if profile:
            try:
                image = ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                                 SRGB, outputMode='RGB')
                profile = SRGB.tobytes()
            except (ImageCms.PyCMSError, ValueError, OSError) as exc:
                # Do not assign a different profile to pixels that weren't transformed.
                warning = ((warning+'；') if warning else '')+'色彩配置转换失败，保留原配置。'+str(exc)
        return image, info, profile, warning


def atomic_save(image, output_dir, stem, style, quality, profile=None):
    output_dir.mkdir(parents=True, exist_ok=True)
    prefix = stem + '_' + style
    target = output_dir / (prefix + '.jpg')
    counter = 2
    while target.exists():
        target = output_dir / f'{prefix}_{counter}.jpg'
        counter += 1
    fd, temp = tempfile.mkstemp(prefix='.wm-', suffix='.tmp', dir=output_dir)
    os.close(fd)
    try:
        image.save(temp, format='JPEG', quality=quality, subsampling=0,
                   optimize=False, icc_profile=profile)
        # Renaming on Windows refuses to replace an existing destination.
        os.rename(temp, target)
    finally:
        if Path(temp).exists():
            Path(temp).unlink()
    return target


def settings_path():
    """Keep editable settings beside a frozen EXE; otherwise use bundled defaults."""
    if getattr(sys, 'frozen', False):
        external = Path(sys.executable).resolve().parent / 'settings.json'
        if external.is_file():
            return external
    return ROOT / 'settings.json'


def load_settings(style=None):
    settings = json.loads(settings_path().read_text('utf-8-sig'))
    style = style or settings.get('style', 'signature')
    if style not in STYLES:
        raise ValueError('settings.json 的 style 应为 signature、editorial、reference 或 centered。')
    scale = min(2., max(.65, float(settings.get('footer_scale', 1.))))
    quality = min(100, max(75, int(settings.get('jpeg_quality', 96))))
    lens_typeface = settings.get('lens_typeface', 'serif')
    if lens_typeface not in ('serif', 'upright'):
        raise ValueError('lens_typeface 应为 serif（粗斜体）或 upright（直体）。')
    folder = settings.get('output_folder', '水印成片')
    if not isinstance(folder, str) or Path(folder).name != folder or folder in ('.', '..'):
        raise ValueError('output_folder 只允许文件夹名称。')
    return dict(settings, style=style, footer_scale=scale, jpeg_quality=quality,
                lens_typeface=lens_typeface, output_folder=folder,
                accent_dot=bool(settings.get('accent_dot', False)),
                lens_badge=bool(settings.get('lens_badge', True)))


def render_photo(path, settings):
    """Prepare the full-resolution result without creating output files."""
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in SUPPORTED:
        raise ValueError('支持 JPEG、PNG、TIFF、WebP。RAW、HEIC 请先导出 JPEG。')
    if path.parent.name == settings['output_folder']:
        raise ValueError('这是水印成片目录中的照片，已跳过，以免重复加白边。')
    image, info, profile, warning = load_photo(path)
    if not any(info[k] for k in ('camera', 'lens', 'exposure')):
        return image, info, profile, warning
    layout_info={}
    result, strip = caption(image, info, settings['style'], settings['footer_scale'],
                           settings['accent_dot'], settings['lens_typeface'], settings['lens_badge'],
                           layout_info=layout_info)
    if layout_info.get('warning'):
        warning=((warning+'；') if warning else '')+layout_info['warning']
    return result, info, profile, warning


def process_photo(path, settings, output_dir=None):
    """Shared explicit-save processing for the command line and batch mode."""
    destination = resolve_output_directory(output_dir)
    path = Path(path).resolve(strict=True)
    result, info, profile, warning = render_photo(path, settings)
    if not any(info[k] for k in ('camera', 'lens', 'exposure')):
        return None, info, warning
    target = atomic_save(result, destination,
                         path.stem, settings['style'], settings['jpeg_quality'], profile)
    return target, info, warning


def choose_photos():
    command = r'''[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Windows.Forms
$dialog=[Windows.Forms.OpenFileDialog]::new()
$dialog.Title='选择要加相机水印的照片（可多选）'
$dialog.Filter='照片|*.jpg;*.jpeg;*.png;*.tif;*.tiff;*.webp'
$dialog.Multiselect=$true
$dialog.CheckFileExists=$true
if($dialog.ShowDialog() -eq [Windows.Forms.DialogResult]::OK){ConvertTo-Json -InputObject @($dialog.FileNames) -Compress}
$dialog.Dispose()
'''
    proc = subprocess.run(['powershell.exe', '-NoProfile', '-STA', '-Command', command],
                          capture_output=True, encoding='utf-8', check=True,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return json.loads(proc.stdout.strip()) if proc.stdout.strip() else []


def main():
    parser = argparse.ArgumentParser(description='读取真实 EXIF，在照片底部增加白色水印条。')
    parser.add_argument('photos', nargs='*', type=Path)
    parser.add_argument('--choose', action='store_true')
    parser.add_argument('--style', choices=STYLES)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--open-output', action='store_true')
    args = parser.parse_args()
    settings = load_settings(args.style)
    photos = args.photos or ([Path(v) for v in choose_photos()] if args.choose else [])
    if not photos:
        print('未选择照片，已退出。')
        return 0
    destination = resolve_output_directory(args.output_dir)
    output_dirs, ok, errors = set(), 0, 0
    for index, path in enumerate(photos, 1):
        try:
            target, info, warning = process_photo(path, settings, destination)
            if target is None:
                print(f'[{index}/{len(photos)}] 跳过 {path.name}，没有相机或拍摄参数，未添加空白条。')
                continue
            output_dirs.add(str(target.parent))
            ok += 1
            print(f'[{index}/{len(photos)}] 已保存 {target}')
            print('    ' + info['camera'] + ' | ' + info['lens'] + ' | ' + info['exposure'])
            if warning:
                print('    ' + warning)
        except (OSError, ValueError, TypeError, SyntaxError, Image.DecompressionBombError) as exc:
            errors += 1
            print(f'[{index}/{len(photos)}] 处理失败 {path.name}，{exc}')
    print(f'完成，生成 {ok} 张，失败 {errors} 张。原照片未覆盖。')
    if args.open_output and len(output_dirs) == 1:
        os.startfile(next(iter(output_dirs)))
    return 1 if errors else 0


if __name__ == '__main__':
    try:
        if sys.stdout is not None:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as err:
        print('未能启动，' + str(err))
        raise SystemExit(1)
