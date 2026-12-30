"""Prepare a watermarked preview in memory and save only on an explicit request."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image
import watermark as wm
from output_paths import resolve_output_directory


def source_stamp(path):
    stat = Path(path).stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


@dataclass(frozen=True)
class PreviewState:
    source: Path
    stamp: tuple
    settings: dict
    image: Image.Image
    info: dict
    profile: bytes | None
    warning: str | None

    @property
    def savable(self):
        return any(self.info.get(key) for key in ('camera', 'lens', 'exposure'))


class PreviewSession:
    def __init__(self, settings, output_dir=None):
        self.settings = dict(settings)
        self.output_dir = Path(output_dir) if output_dir else None

    def _prepare(self, path):
        source = Path(path).resolve(strict=True)
        stamp = source_stamp(source)
        settings = dict(self.settings)
        image, info, profile, warning = wm.render_photo(source, settings)
        if source_stamp(source) != stamp:
            raise ValueError('原照片在读取过程中发生变化，请重新预览。')
        return PreviewState(source, stamp, settings, image, info, profile, warning)

    def preview(self, path):
        state = self._prepare(path)
        display = state.image.copy()
        display.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        return dict(source=state.source, image=display, info=dict(state.info),
                    warning=state.warning, savable=state.savable,
                    state=state if state.savable else None)

    def save(self, path, state=None, output_dir=None):
        destination = resolve_output_directory(output_dir if output_dir is not None else self.output_dir)
        source = Path(path).resolve(strict=True)
        if state is None:
            state = self._prepare(source)
        else:
            if state.source != source:
                raise ValueError('当前照片与预览不一致，请重新预览后保存。')
            if source_stamp(source) != state.stamp:
                raise ValueError('原照片已变化，请重新预览后再保存。')
            if self.settings != state.settings:
                raise ValueError('水印设置已变化，请重新预览后再保存。')
        if not state.savable:
            return None, dict(state.info), state.warning
        target = wm.atomic_save(state.image, destination, source.stem, state.settings['style'],
                                state.settings['jpeg_quality'], state.profile)
        return target, dict(state.info), state.warning
