"""Local drink detector training. Run with the existing yolo environment."""
import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
(ROOT/'work'/'ultralytics-config').mkdir(parents=True, exist_ok=True)
os.environ['YOLO_CONFIG_DIR'] = str(ROOT/'work'/'ultralytics-config')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--epochs', type=int, default=3)
    parser.add_argument('--name', default='soda-yolo11n-smoke')
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--patience', type=int, default=8)
    parser.add_argument('--close-mosaic', type=int, default=0)
    parser.add_argument('--weights', type=Path, default=Path('C:/Users/pc/Desktop/yolo学习/models/yolo11n.pt'))
    args = parser.parse_args()
    from ultralytics import YOLO, settings
    settings.update({'sync': False, 'wandb': False, 'mlflow': False,
                     'clearml': False, 'comet': False, 'tensorboard': False})
    if not args.weights.is_file():
        raise FileNotFoundError(args.weights)
    output = ROOT/'runs'/'detect'/args.name
    if output.exists():
        raise FileExistsError(f'Choose a new --name: {output}')
    model = YOLO(str(args.weights))
    model.train(data=str(ROOT/'datasets'/'soda-bottles-v4-detect'/'data.yaml'),
                epochs=args.epochs, imgsz=640, batch=args.batch, device=0,
                workers=0, amp=False, cache=False, seed=0, deterministic=True,
                optimizer='AdamW', lr0=0.001, close_mosaic=args.close_mosaic,
                patience=args.patience,
                project=str(ROOT/'runs'/'detect'), name=args.name,
                exist_ok=False, plots=True, save=True, val=True)
    best = output/'weights'/'best.pt'
    loaded = YOLO(str(best))
    if loaded.names != {0: 'coca-cola', 1: 'fanta', 2: 'sprite'}:
        raise ValueError(f'Unexpected names: {loaded.names}')
    image = next((ROOT/'datasets'/'soda-bottles-v4-detect'/'valid'/'images').glob('*.jpg'))
    prediction = loaded.predict(source=str(image), device=0, imgsz=640,
                                conf=0.25, save=True, project=str(output),
                                name='prediction-check', verbose=False)
    summary = {'best_weights': str(best), 'classes': loaded.names,
               'validation_sample': str(image), 'detected_objects': len(prediction[0].boxes),
               'epochs_requested': args.epochs, 'purpose': 'local training and reload verification; field acceptance pending'}
    (output/'training_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
