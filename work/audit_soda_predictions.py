"""Compare validation counts with annotations and render six review examples."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ['YOLO_CONFIG_DIR'] = str(ROOT/'work'/'ultralytics-config')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', default='soda-yolo11n-smoke')
    args = parser.parse_args()
    from ultralytics import YOLO
    from PIL import Image, ImageDraw, ImageOps
    dataset = ROOT/'datasets'/'soda-bottles-v4-detect'
    output = ROOT/'runs'/'detect'/args.run/'validation-audit'
    output.mkdir(exist_ok=True)
    images = sorted((dataset/'valid'/'images').glob('*.jpg'))
    labels = {}
    groups = {c: [] for c in range(3)}
    for image in images:
        rows = [list(map(float, line.split())) for line in
                (dataset/'valid'/'labels'/(image.stem+'.txt')).read_text().splitlines() if line.strip()]
        labels[image.name] = rows
        dominant = Counter(int(row[0]) for row in rows).most_common(1)[0][0]
        groups[dominant].append(image)
    examples = []
    for cls, group in groups.items():
        group.sort(key=lambda p: (len(labels[p.name]), p.name))
        if group:
            examples.extend([group[len(group)//4], group[3*len(group)//4]])
    model = YOLO(str(ROOT/'runs'/'detect'/args.run/'weights'/'best.pt'))
    records = []
    rendered = {}
    for i, image in enumerate(images):
        result = model.predict(str(image), device=0, imgsz=640, conf=0.25, iou=0.7,
                               max_det=300, verbose=False)[0]
        gt = Counter(int(row[0]) for row in labels[image.name])
        pred = Counter(map(int, result.boxes.cls.cpu().tolist()))
        records.append({'image': image.name, 'ground_truth': dict(gt), 'prediction': dict(pred),
                        'absolute_total_error': abs(sum(gt.values())-sum(pred.values())),
                        'absolute_class_errors': {c: abs(gt[c]-pred[c]) for c in range(3)}})
        if image in examples:
            original = Image.open(image).convert('RGB')
            left = original.copy()
            draw = ImageDraw.Draw(left)
            w, h = left.size
            for cls, x, y, bw, bh in labels[image.name]:
                draw.rectangle([(x-bw/2)*w, (y-bh/2)*h, (x+bw/2)*w, (y+bh/2)*h], outline='#00dd55', width=3)
            right = Image.fromarray(result.plot(labels=False, conf=False, line_width=2)[..., ::-1])
            strip = Image.new('RGB', (1120, 355), 'white')
            for offset, pic in ((0, left), (560, right)):
                strip.paste(ImageOps.contain(pic, (558, 315)), (offset, 40))
            d = ImageDraw.Draw(strip)
            d.text((8, 5), 'GT boxes: '+str(dict(gt)), fill='black')
            d.text((568, 5), 'Predicted boxes: '+str(dict(pred)), fill='black')
            d.text((8, 22), image.name[:90], fill='black')
            rendered[image.name] = strip
        if (i+1) % 100 == 0:
            print(f'Validated {i+1}/{len(images)}', flush=True)
    for page in range(2):
        canvas = Image.new('RGB', (1120, 1065), 'white')
        for row, image in enumerate(examples[page*3:(page+1)*3]):
            canvas.paste(rendered[image.name], (0, row*355))
        canvas.save(output/f'review-{page+1}.jpg', quality=90)
    summary = {'split': 'valid', 'images': len(images), 'conf': 0.25, 'iou_nms': 0.7,
               'total_count_mae': sum(r['absolute_total_error'] for r in records)/len(records),
               'class_count_mae': {c: sum(r['absolute_class_errors'][c] for r in records)/len(records) for c in range(3)},
               'exact_total_count_images': sum(r['absolute_total_error']==0 for r in records),
               'review_images': [p.name for p in examples],
               'caveat': 'Counts compare annotations, not physical inventory or front facings. No test-set inference.'}
    (output/'report.json').write_text(json.dumps({'summary': summary, 'records': records}, indent=2), encoding='utf-8')
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
