"""Load the local drink detector once and serialize access to its predictor."""
import hashlib
from io import BytesIO
import os
from pathlib import Path
from threading import Lock

from PIL import Image, ImageOps
PILLOW_OPEN = Image.open

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = Path(os.environ.get('SHELF_MODEL_PATH', str(
    ROOT/'backend'/'models'/'drinks-yolo11n-baseline20.pt')))
CLASS_NAMES = {0: 'coca-cola', 1: 'fanta', 2: 'sprite'}
DISPLAY_NAMES = {'coca-cola': '可口可乐', 'fanta': '芬达', 'sprite': '雪碧'}


class DetectorUnavailable(RuntimeError):
    pass


class InvalidImage(ValueError):
    pass


class DrinkDetector:
    def __init__(self):
        self._lock = Lock()
        self._model = None
        self._sha256 = None
        self._device = None

    def _load(self):
        if self._model is not None:
            return
        if not MODEL_PATH.is_file():
            raise DetectorUnavailable('未找到检测权重，请检查 SHELF_MODEL_PATH 配置。')
        config = ROOT/'work'/'ultralytics-config'
        config.mkdir(parents=True, exist_ok=True)
        os.environ['YOLO_CONFIG_DIR'] = str(config)
        try:
            import torch
            from ultralytics import YOLO
        except ImportError as exc:
            raise DetectorUnavailable('当前环境缺少 YOLO 依赖，请使用推理环境启动服务。') from exc
        model = YOLO(str(MODEL_PATH))
        if model.names != CLASS_NAMES:
            raise DetectorUnavailable('模型类别不匹配，需要 coca-cola、fanta、sprite 三类检测模型。')
        self._device = 0 if torch.cuda.is_available() else 'cpu'
        self._sha256 = hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest()
        self._model = model

    def predict(self, content: bytes, confidence: float) -> dict:
        try:
            with PILLOW_OPEN(BytesIO(content)) as original:
                image = ImageOps.exif_transpose(original).convert('RGB')
                image.load()
        except (OSError, ValueError, SyntaxError) as exc:
            raise InvalidImage('图片无法完整解码，请更换图片。') from exc
        # Ultralytics caches predictor state: use a single model under this lock.
        with self._lock:
            self._load()
            result = self._model.predict(source=image, device=self._device, imgsz=640,
                                         conf=confidence, iou=0.7, max_det=300,
                                         save=False, verbose=False)[0]
            counts = {name: 0 for name in CLASS_NAMES.values()}
            detections = []
            for row in result.boxes.data.cpu().tolist():
                x1, y1, x2, y2, score, cls = row
                class_id = int(cls)
                name = CLASS_NAMES[class_id]
                counts[name] += 1
                detections.append({'class_id': class_id, 'class_name': name,
                                   'display_name': DISPLAY_NAMES[name],
                                   'confidence': round(score, 6),
                                   'bbox_xyxy': [round(v, 3) for v in (x1, y1, x2, y2)]})
            return {'width': image.width, 'height': image.height,
                    'yolo_connected': True, 'model_id': MODEL_PATH.stem,
                    'weights_sha256': self._sha256,
                    'device': 'cuda:0' if self._device == 0 else 'cpu',
                    'confidence_threshold': confidence, 'nms_iou': 0.7,
                    'max_detections': 300, 'counts': counts,
                    'total_visible': sum(counts.values()), 'detections': detections,
                    'count_meaning': '图片中被模型检出的可见商品数量，不代表正面排面数或库存。',
                    'requires_review': True}


detector = DrinkDetector()
