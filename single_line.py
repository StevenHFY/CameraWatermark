"""Measure and render a complete lens name as one line in a bounded column."""
from __future__ import annotations

import math
from PIL import Image, ImageDraw


class CompressedFont:
    """A last-resort horizontal fit with baseline-aware geometry."""
    def __init__(self, base, ratio):
        self.base, self.ratio, self.size = base, ratio, base.size

    def getlength(self, value):
        return self.base.getlength(value) * self.ratio

    def getbbox(self, value, anchor='ls'):
        left, top, right, bottom = self.base.getbbox(value, anchor=anchor)
        return math.floor(left*self.ratio), top, math.ceil(right*self.ratio), bottom

    def __getattr__(self, key):
        return getattr(self.base, key)


def occupied_width(value, face, tracking=0.):
    box = face.getbbox(value, anchor='ls')
    return max(face.getlength(value), box[2])-min(0,box[0])+max(0,len(value)-1)*tracking


def fit_single_line(value, kind, size, width, font_factory, preferred_tracking=.045):
    """Keep every character; reduce tracking, then size, then fit horizontally."""
    face=font_factory(kind,size)
    width=max(1,float(width)-3.)
    tracking=face.size*preferred_tracking
    if value and occupied_width(value,face,tracking)>width:
        tracking=max(0.,min(tracking,(width-occupied_width(value,face))/max(1,len(value)-1)))
    while value and occupied_width(value,face,tracking)>width and face.size>9:
        face=font_factory(kind,face.size-1)
        tracking=0.
    if value and occupied_width(value,face)>width:
        face=CompressedFont(face,width/occupied_width(value,face))
        tracking=0.
    return face,tracking


def draw_compressed(draw, value, x, y, face, fill):
    box=face.base.getbbox(value,anchor='ls')
    if box[2]<=box[0] or box[3]<=box[1]:return
    mask=Image.new('RGBA',(box[2]-box[0],box[3]-box[1]),(0,0,0,0))
    ImageDraw.Draw(mask).text((-box[0],-box[1]),value,font=face.base,fill=fill,anchor='ls')
    bounds=face.getbbox(value,anchor='ls')
    mask=mask.resize((max(1,bounds[2]-bounds[0]),mask.height),Image.Resampling.LANCZOS)
    draw._image.paste(mask,(round(x)+bounds[0],round(y)+bounds[1]),mask)
