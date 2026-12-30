"""Check dated document outputs without writing to the user's real Documents."""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
import tempfile
from unittest import mock

from PIL import Image

import desktop_app as desktop
import output_paths
from preview_session import PreviewSession
import watermark as wm

ROOT = Path(__file__).resolve().parent


def ensure(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def photograph(path):
    image = Image.new('RGB', (480, 320), '#638da4')
    exif = Image.Exif()
    exif[271], exif[272] = 'SONY', 'ILCE-7RM3'
    exif[34665] = {42035: 'SONY', 42036: 'FE 50mm F1.4 ZA'}
    image.save(path, quality=96, exif=exif)


def exercise(run_dir):
    run_dir.mkdir(parents=True, exist_ok=False)
    documents = run_dir / '模拟文档 (redirected)'
    day_one, day_two = date(2031, 1, 2), date(2031, 1, 3)
    destination_one, destination_two = documents / day_one.isoformat(), documents / day_two.isoformat()
    report = {}

    with mock.patch.object(output_paths, 'documents_directory', return_value=documents), \
         mock.patch.object(output_paths, 'local_date', return_value=day_one):
        ensure(output_paths.default_output_directory() == destination_one,
               'The default output is not directly under Documents/YYYY-MM-DD.')
        ensure(output_paths.default_output_directory(today=day_two) == destination_two,
               'An explicit date was ignored.')
        ensure(output_paths.resolve_output_directory() == destination_one, 'Default path resolution differs.')
        ensure(not documents.exists(), 'Resolving the default output created a directory.')
    with mock.patch.object(output_paths, 'documents_directory', side_effect=OSError('Documents unavailable')), \
         mock.patch.object(output_paths, 'local_date', side_effect=AssertionError('An explicit output requested the date')):
        explicit = run_dir / '显式目录'
        ensure(output_paths.resolve_output_directory(explicit) == explicit,
               'An explicit output path did not take precedence.')
        ensure(not explicit.exists(), 'Resolving an explicit output created a directory.')
    with mock.patch.object(output_paths, 'documents_directory', side_effect=OSError('Documents unavailable')):
        try:
            output_paths.resolve_output_directory()
        except (OSError, ValueError, RuntimeError):
            pass
        else:
            raise AssertionError('Unavailable Documents silently fell back to another folder.')
    report['default_is_documents_date_without_path_creation'] = True
    report['explicit_output_bypasses_documents_and_date'] = True
    report['unavailable_documents_does_not_silently_fallback'] = True

    inputs = run_dir / '输入照片'
    inputs.mkdir()
    source = inputs / 'same name.jpg'
    photograph(source)
    original_hash = digest(source)
    settings = wm.load_settings()
    with mock.patch.object(output_paths, 'documents_directory', side_effect=AssertionError('Preview resolved Documents')), \
         mock.patch.object(output_paths, 'local_date', side_effect=AssertionError('Preview resolved the date')):
        session = PreviewSession(settings)
        state = session.preview(source)['state']
        ensure(state is not None, 'Synthetic photo was not savable.')
        ensure(not documents.exists(), 'Preview created the default output.')
    report['preview_does_not_resolve_or_create_output'] = True

    with mock.patch.object(output_paths, 'documents_directory', return_value=documents), \
         mock.patch.object(output_paths, 'local_date', side_effect=[day_one, day_two]) as dates:
        first, _, _ = session.save(source, state=state)
        second, _, _ = session.save(source, state=state)
        ensure(first.parent == destination_one and second.parent == destination_two,
               'A new save did not refresh the local date across midnight.')
        ensure(dates.call_count == 2, 'Each individual save should resolve its date once.')
    first_hash = digest(first)
    with mock.patch.object(output_paths, 'documents_directory', return_value=documents), \
         mock.patch.object(output_paths, 'local_date', return_value=day_one):
        repeated, _, _ = session.save(source, state=state)
    ensure(repeated != first and digest(first) == first_hash, 'A repeated save overwrote an earlier output.')
    explicit_save = run_dir / '一次保存覆盖目录'
    with mock.patch.object(output_paths, 'documents_directory', side_effect=AssertionError('Explicit save resolved Documents')), \
         mock.patch.object(output_paths, 'local_date', side_effect=AssertionError('Explicit save resolved the date')):
        overridden, _, _ = session.save(source, state=state, output_dir=explicit_save)
    ensure(overridden.parent == explicit_save, 'The per-save explicit destination was ignored.')
    report['next_save_refreshes_date_after_midnight'] = True
    report['repeat_save_preserves_prior_output'] = True
    report['per_save_destination_override'] = True

    batch_documents = run_dir / '批次模拟文档'
    with mock.patch.object(output_paths, 'documents_directory', return_value=batch_documents), \
         mock.patch.object(output_paths, 'local_date', side_effect=[day_one, day_two]) as dates:
        batch_one = desktop.process_files([source, source], settings)
        ensure(not batch_one['errors'] and len(batch_one['saved']) == 2, 'Default-date batch failed.')
        ensure({Path(item['target']).parent for item in batch_one['saved']} == {batch_documents / day_one.isoformat()},
               'A batch split across multiple date directories.')
        ensure(dates.call_count == 1, 'A batch did not freeze its date at the start.')
        batch_two = desktop.process_files([source], settings)
        ensure(not batch_two['errors'] and Path(batch_two['saved'][0]['target']).parent == batch_documents / day_two.isoformat(),
               'The following batch reused the previous batch date.')
        ensure(dates.call_count == 2, 'The next batch did not resolve a new date.')
    report['batch_freezes_one_date_and_next_batch_refreshes'] = True
    ensure(digest(source) == original_hash, 'Date-output checks modified an original photograph.')
    report.update(passed=True, originals_unchanged=True)
    return report


def main():
    checks_root = ROOT / 'samples/output-path-check'
    checks_root.mkdir(parents=True, exist_ok=True)
    parent = Path(tempfile.mkdtemp(prefix='run-', dir=checks_root))
    report = {'passed': False, 'run_directory': str(parent)}
    try:
        report.update(exercise(parent / 'checks'))
    except Exception as exc:
        report['failure'] = str(exc)
        print('FAIL: ' + str(exc))
    target = parent / 'report.json'
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    target.write_text(encoded, 'utf-8')
    (checks_root / 'output-path-report.json').write_text(encoded, 'utf-8')
    if report['passed']:
        print('PASS: Documents/date defaults, read-only preview, midnight refresh, frozen batches and explicit overrides.')
    print('Report: ' + str(target))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
