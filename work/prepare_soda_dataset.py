"""Prepare a separate YOLO detection dataset; never modify the download."""
import argparse
import hashlib
import json
import math
import shutil
from collections import Counter, defaultdict
from pathlib import Path


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def convert(line):
    parts = line.split()
    cls = int(parts[0])
    values = list(map(float, parts[1:]))
    if cls not in range(3) or not all(math.isfinite(v) for v in values):
        raise ValueError('Invalid class or non-finite coordinate')
    reasons = []
    if len(values) == 4:
        x, y, w, h = values
        if w <= 0 or h <= 0:
            return None, ['drop_zero_area']
        x1, y1, x2, y2 = x-w/2, y-h/2, x+w/2, y+h/2
    elif len(values) >= 6 and len(values) % 2 == 0:
        x1, x2 = min(values[::2]), max(values[::2])
        y1, y2 = min(values[1::2]), max(values[1::2])
        reasons.append('polygon_to_box')
    else:
        raise ValueError('Unknown annotation format')
    original = (x1, y1, x2, y2)
    x1, y1, x2, y2 = (max(0., min(1., v)) for v in original)
    if original != (x1, y1, x2, y2):
        reasons.append('clip_to_image')
    if x2 <= x1 or y2 <= y1:
        return None, reasons + ['drop_zero_area']
    box = [(x1+x2)/2, (y1+y2)/2, x2-x1, y2-y1]
    return str(cls) + ' ' + ' '.join(format(v, '.12g') for v in box), reasons


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    source, dest = args.source.resolve(), args.destination.resolve()
    if dest.exists():
        raise SystemExit('Destination already exists; use a new directory.')
    if source == dest or source in dest.parents or dest in source.parents:
        raise SystemExit('Source and destination must be separate directories.')
    report = {'source': str(source), 'destination': str(dest),
              'classes': ['coca-cola', 'fanta', 'sprite'], 'splits': {},
              'changes': [], 'source_label_sha256': {}, 'exact_image_duplicates': []}
    hashes = defaultdict(list)
    for split in ('train', 'valid', 'test'):
        image_dir, label_dir = source/split/'images', source/split/'labels'
        images = sorted(p for p in image_dir.iterdir() if p.suffix.lower() in ('.jpg', '.jpeg', '.png'))
        if not images:
            raise ValueError(f'No images in {split}')
        stems = {p.stem for p in images}
        if len(stems) != len(images) or stems != {p.stem for p in label_dir.glob('*.txt')}:
            raise ValueError(f'Image/label mismatch in {split}')
        (dest/split/'images').mkdir(parents=True)
        (dest/split/'labels').mkdir()
        counts = Counter()
        for image in images:
            relative = f'{split}/labels/{image.stem}.txt'
            label = source/relative
            report['source_label_sha256'][relative] = digest(label)
            cleaned = []
            for row, line in enumerate(label.read_text(encoding='utf-8').splitlines(), 1):
                if not line.strip():
                    continue
                converted, reasons = convert(line)
                if reasons:
                    report['changes'].append({'file': relative, 'row': row,
                                              'actions': reasons, 'before': line, 'after': converted})
                if converted is not None:
                    cleaned.append(converted)
                    counts[int(converted.split()[0])] += 1
            (dest/relative).write_text('\n'.join(cleaned) + ('\n' if cleaned else ''), encoding='utf-8')
            target = dest/split/'images'/image.name
            shutil.copy2(image, target)
            sha = digest(image)
            if sha != digest(target):
                raise ValueError(f'Copy verification failed: {image}')
            hashes[sha].append(f'{split}/images/{image.name}')
        report['splits'][split] = {'images': len(images), 'objects_by_class': dict(counts)}
        print(split, report['splits'][split], flush=True)
    for files in hashes.values():
        if len(files) > 1:
            report['exact_image_duplicates'].append({'files': files, 'cross_split': len({f.split('/')[0] for f in files}) > 1})
    for relative, sha in report['source_label_sha256'].items():
        if digest(source/relative) != sha:
            raise ValueError('Source annotation changed during preparation')
    # Final validation of saved labels, including the actual box boundaries.
    for label in dest.glob('*/labels/*.txt'):
        for line in label.read_text().splitlines():
            fields = line.split()
            assert len(fields) == 5 and int(fields[0]) in range(3)
            x, y, w, h = map(float, fields[1:])
            assert w > 0 and h > 0
            assert min(x-w/2, y-h/2) >= -1e-10
            assert max(x+w/2, y+h/2) <= 1+1e-10
    config = (f'path: {json.dumps(dest.as_posix(), ensure_ascii=False)}\n'
              'train: train/images\nval: valid/images\ntest: test/images\n'
              'nc: 3\nnames: [coca-cola, fanta, sprite]\n')
    (dest/'data.yaml').write_text(config, encoding='utf-8')
    for name in ('README.dataset.txt', 'README.roboflow.txt'):
        if (source/name).exists():
            shutil.copy2(source/name, dest/name)
    (dest/'preparation_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Changed annotation rows:', len(report['changes']))
    print('Exact duplicate groups:', len(report['exact_image_duplicates']))
    print('Cross-split duplicate groups:', sum(g['cross_split'] for g in report['exact_image_duplicates']))
    print('Saved:', dest/'data.yaml')


if __name__ == '__main__':
    main()
