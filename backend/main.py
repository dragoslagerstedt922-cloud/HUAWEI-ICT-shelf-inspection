#用于返回明确的HTTP错误
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from secrets import compare_digest
from threading import Lock
from typing import Literal
from fastapi import Depends, FastAPI, HTTPException, UploadFile, Query, Path as PathParameter
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from io import BytesIO
from PIL import Image, UnidentifiedImageError
# YOLO may globally wrap Image.open with optional HEIF fallback after loading.
# Keep Pillow's standard decoder for the JPG/PNG upload validation boundary.
PILLOW_OPEN = Image.open
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

try:
    from .detector import MODEL_PATH, detector, DetectorUnavailable, InvalidImage
    from .image_fetch import download_image
    from .preview import create_preview, read_preview
    from .restock import NoRestockNeeded, RequestIDConflict, RestockConfirmation, save_task
    from .restock import RestockCompletion, TaskNotFound, CompletionConflict, get_task, list_tasks, complete_task
except ImportError:
    from detector import MODEL_PATH, detector, DetectorUnavailable, InvalidImage
    from image_fetch import download_image
    from preview import create_preview, read_preview
    from restock import NoRestockNeeded, RequestIDConflict, RestockConfirmation, save_task
    from restock import RestockCompletion, TaskNotFound, CompletionConflict, get_task, list_tasks, complete_task

logger = logging.getLogger(__name__)
INSPECTION_TIMEZONE = timezone(timedelta(hours=8))
STARTED_AT = datetime.now(INSPECTION_TIMEZONE)
INSPECTION_STATE_LOCK = Lock()
LATEST_INSPECTION: dict | None = None
KNOWN_WEIGHTS_SHA256 = "c50f80eb3e4aa6465610bc8e8de334292f54cfa0d69e5b981d1f4e4488cc7d63"

# 创建应用，供 Uvicorn 启动。
app = FastAPI(title="Shelf Agent Tools", version="0.5.0")

# 测试数据，不代表真实门店库存。
SHELVES = {
    1: {
        "name": "饮料货架",
        "expected_skus": ["coca-cola", "fanta", "sprite"],
        "count_meaning": "商品可见数量，非排面数或实际库存；需人工复核。"
    },
    2: {
        "name": "零食货架",
        "expected_sku": "chips_original",
        "target_facings": 3
    }
}

# 演示阈值按模型类别设置，适用于完整拍到货架的照片。
DEMO_VISIBLE_COUNT_TARGETS = {
    1: {"coca-cola": 4, "fanta": 1, "sprite": 2},
}
RESTOCK_API_KEY = APIKeyHeader(name="X-Restock-Key", auto_error=False)


def require_restock_key(key: str | None = Depends(RESTOCK_API_KEY)):
    expected_key = os.environ.get("SHELF_RESTOCK_API_KEY")
    if not expected_key:
        raise HTTPException(status_code=503, detail="补货任务接口尚未配置访问密钥。")
    if not key or not compare_digest(key.encode(), expected_key.encode()):
        raise HTTPException(status_code=401, detail="补货任务接口鉴权失败。")
    return key


def restock_db_path():
    return Path(os.environ.get("SHELF_RESTOCK_DB") or Path(__file__).resolve().parent / "data" / "restock.sqlite3")


@app.post("/restock/tasks", status_code=201, summary="人工确认后创建演示补货任务")
def create_restock_task(confirmation: RestockConfirmation, key: str | None = Depends(require_restock_key)):
    if not confirmation.confirmed:
        raise HTTPException(status_code=400, detail="请先人工核对货架和后仓数量，再确认提交。")
    target = DEMO_VISIBLE_COUNT_TARGETS.get(confirmation.shelf_id, {}).get(confirmation.product)
    if target is None:
        raise HTTPException(status_code=404, detail="该货架没有对应商品的演示陈列目标。")
    db_path = restock_db_path()
    try:
        task, created = save_task(db_path, confirmation, target)
    except RequestIDConflict:
        raise HTTPException(status_code=409, detail="该提交编号已用于另一组确认数据。") from None
    except NoRestockNeeded:
        raise HTTPException(status_code=409, detail="货架已达到目标，或后仓无可用库存。") from None
    return JSONResponse(task, status_code=201 if created else 200)


@app.post("/restock/tasks/query", status_code=201,
          summary="通过查询参数人工确认演示补货任务",
          description="用于无法正确发送动态JSON的工作流。与JSON入口使用相同鉴权、人工确认、数量校验和幂等规则；密钥仍只放请求头。")
def create_restock_task_from_query(
    request_id: str = Query(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$"),
    shelf_id: str = Query(min_length=1, max_length=12, pattern=r"^[1-9][0-9]*$"),
    product: str = Query(min_length=1, max_length=64),
    counted_on_shelf: str = Query(min_length=1, max_length=12, pattern=r"^(0|[1-9][0-9]*)$"),
    available_in_backroom: str = Query(min_length=1, max_length=12, pattern=r"^(0|[1-9][0-9]*)$"),
    confirmed: Literal["true", "false", "True", "False"] = Query(),
    key: str | None = Depends(require_restock_key),
):
    confirmation = RestockConfirmation(
        request_id=request_id, shelf_id=int(shelf_id), product=product,
        counted_on_shelf=int(counted_on_shelf),
        available_in_backroom=int(available_in_backroom), confirmed=confirmed.lower() == "true",
    )
    return create_restock_task(confirmation, key)


@app.get("/restock/tasks", summary="查询演示补货任务列表")
def read_restock_tasks(status: Literal["pending", "completed"] | None = None,
                       limit: int = Query(default=20, ge=1, le=100),
                       offset: int = Query(default=0, ge=0),
                       key: str = Depends(require_restock_key)):
    return list_tasks(restock_db_path(), status, limit, offset)


@app.get("/restock/tasks/{task_id}", summary="按任务编号查询演示补货任务")
def read_restock_task(task_id: str = PathParameter(pattern=r"^[0-9a-f]{32}$"),
                      key: str = Depends(require_restock_key)):
    try:
        return get_task(restock_db_path(), task_id)
    except TaskNotFound:
        raise HTTPException(status_code=404, detail="找不到这个补货任务。") from None


def register_completion(task_id, completion):
    if not completion.confirmed:
        raise HTTPException(status_code=400, detail="请店员明确确认已实际完成该任务的补货，再登记完成。")
    try:
        return complete_task(restock_db_path(), task_id, completion)
    except TaskNotFound:
        raise HTTPException(status_code=404, detail="找不到这个补货任务。") from None
    except CompletionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@app.post("/restock/tasks/{task_id}/complete", summary="人工确认后登记演示任务全量完成",
          description="仅记录店员声明的全量完成，不核实实物、不扣减库存、不自动复检。")
def finish_restock_task(completion: RestockCompletion,
                        task_id: str = PathParameter(pattern=r"^[0-9a-f]{32}$"),
                        key: str = Depends(require_restock_key)):
    return register_completion(task_id, completion)


@app.post("/restock/tasks/{task_id}/complete/query", summary="通过查询参数人工登记任务全量完成")
def finish_restock_task_from_query(
    task_id: str = PathParameter(pattern=r"^[0-9a-f]{32}$"),
    confirmed: Literal["true", "false", "True", "False"] = Query(),
    completed_quantity: str = Query(min_length=1, max_length=12, pattern=r"^[1-9][0-9]*$"),
    note: str = Query(default="", max_length=500),
    key: str = Depends(require_restock_key),
):
    return register_completion(task_id, RestockCompletion(
        confirmed=confirmed.lower() == "true", completed_quantity=int(completed_quantity), note=note))


# 浏览器访问 GET /health 时，FastAPI 调用这个函数。
@app.get("/health")
def health():
    # Python 字典会被 FastAPI 转成 JSON 响应。
    return {
        "status": "ok",
        "service": "shelf worker",
        "message":"货架巡检服务活动服务已开启"
    }
#当前的货架接口
@app.get("/shelves/{shelf_id}")
def get_shelf(shelf_id: int):
    shelf = SHELVES.get(shelf_id)

    if shelf is None:
        raise HTTPException(
            status_code=404,
            detail="找不到这个货架"
        )

    result = {
        "shelf_id": shelf_id,
        "data": shelf
    }
    targets = DEMO_VISIBLE_COUNT_TARGETS.get(shelf_id)
    if targets is not None:
        result["demo_visible_count_targets"] = targets
    return result


async def read_checked_image(file: UploadFile):
    limit = 5 * 1024 * 1024
    try:
        content = await file.read(limit + 1)
    finally:
        await file.close()

    return content, validate_image_content(content, file.filename)


def validate_image_content(content: bytes, filename: str | None):
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="图片不能超过5MB")

    try:
        with PILLOW_OPEN(BytesIO(content)) as image:
            width, height = image.size
            image_format = image.format
            if image_format not in {"JPEG", "PNG"}:
                raise HTTPException(status_code=415, detail="当前仅支持JPG和PNG图片")
            if width * height > 16_000_000:
                raise HTTPException(status_code=413, detail="图片像素总数不能超过1600万")
            image.verify()
    except Image.DecompressionBombError:
        raise HTTPException(status_code=413, detail="图片像素总数过大")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise HTTPException(status_code=400, detail="文件不是有效图片或图片已损坏")

    metadata = {
        "filename": filename,
        "width": width,
        "height": height,
        "format": image_format,
        "yolo_connected": False
    }
    return metadata


# 图片检查接口保留原行为，不加载模型、不保存图片。
@app.post("/images/check")
async def check_image(file: UploadFile):
    _, metadata = await read_checked_image(file)
    return metadata


class DetectionBox(BaseModel):
    class_id: int
    class_name: str
    display_name: str
    confidence: float
    bbox_xyxy: list[float] = Field(description="经EXIF方向校正后，图片像素坐标[x1,y1,x2,y2]。", min_length=4, max_length=4)


class DetectionResult(BaseModel):
    filename: str | None
    width: int
    height: int
    format: str
    yolo_connected: bool
    model_id: str
    weights_sha256: str
    device: str
    confidence_threshold: float
    nms_iou: float
    max_detections: int
    counts: dict[str, int]
    total_visible: int
    detections: list[DetectionBox]
    count_meaning: str
    requires_review: bool


@app.post("/images/detect", response_model=DetectionResult,
          summary="检测三类饮料并返回可见数量",
          description="上传JPG/PNG图片（最多5MB、1600万像素）。只返回检测结果，不判断缺货、不创建补货任务。")
async def detect_image(file: UploadFile, confidence: float = Query(default=0.25, ge=0.05, le=0.95)):
    content, metadata = await read_checked_image(file)
    return await run_detection(content, metadata, confidence)


async def run_detection(content, metadata, confidence):
    try:
        result = await run_in_threadpool(detector.predict, content, confidence)
    except InvalidImage as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DetectorUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Drink image inference failed")
        raise HTTPException(status_code=500, detail="图片检测失败，请查看后端日志。") from exc
    return {**metadata, **result}


class ImageURLRequest(BaseModel):
    image_url: str = Field(min_length=1, max_length=16384, repr=False,
                           description='开始节点image变量提供的临时OBS图片地址，不是本机文件路径。')
    confidence: float = Field(default=0.25, ge=0.05, le=0.95)
    include_preview: bool = False


class ImageURLResult(DetectionResult):
    inspected_at: str = Field(description="服务器完成检测的时间，UTC+08:00。")
    preview_path: str | None = None


def _record_latest_inspection(result: dict, preview_path: str | None, source: str, inference_ms: int):
    snapshot = {
        "source": source,
        "inspected_at": result["inspected_at"],
        "filename": result.get("filename"),
        "width": result["width"],
        "height": result["height"],
        "format": result["format"],
        "model_id": result["model_id"],
        "device": result["device"],
        "weights_sha256": result["weights_sha256"],
        "confidence_threshold": result["confidence_threshold"],
        "counts": result["counts"],
        "total_visible": result["total_visible"],
        "detections": result["detections"],
        "preview_path": preview_path,
        "inference_ms": inference_ms,
    }
    global LATEST_INSPECTION
    with INSPECTION_STATE_LOCK:
        LATEST_INSPECTION = snapshot


@app.post('/images/detect-url', response_model=ImageURLResult, response_model_exclude_unset=True,
          summary='通过AgentArts临时图片地址检测饮料',
          description='接收JSON图片地址，在允许的OBS域名下载JPG/PNG后检测。图片最多5MB、1600万像素，不保存图片和授权地址。')
async def detect_image_url(body: ImageURLRequest):
    content, filename = await run_in_threadpool(download_image, body.image_url)
    metadata = await run_in_threadpool(validate_image_content, content, filename)
    t0 = time.monotonic()
    result = await run_detection(content, metadata, body.confidence)
    inference_ms = round((time.monotonic() - t0) * 1000)
    inspected_at = datetime.now(INSPECTION_TIMEZONE)
    result["inspected_at"] = inspected_at.isoformat(timespec="seconds")
    preview_path = await run_in_threadpool(
        create_preview, content, result["detections"], PILLOW_OPEN, inspected_at
    )
    if body.include_preview:
        result["preview_path"] = preview_path
    _record_latest_inspection(result, preview_path, "agentarts_workflow", inference_ms)
    return result


@app.post("/api/dashboard/detect", summary="可视化工作台上传图片实时检测并生成标注预览")
async def dashboard_detect_image(
    file: UploadFile,
    confidence: float = Query(default=0.25, ge=0.05, le=0.95),
):
    content, metadata = await read_checked_image(file)
    t0 = time.monotonic()
    result = await run_detection(content, metadata, confidence)
    inference_ms = round((time.monotonic() - t0) * 1000)
    inspected_at = datetime.now(INSPECTION_TIMEZONE)
    result["inspected_at"] = inspected_at.isoformat(timespec="seconds")
    preview_path = await run_in_threadpool(
        create_preview, content, result["detections"], PILLOW_OPEN, inspected_at
    )
    result["preview_path"] = preview_path
    result["inference_ms"] = inference_ms
    _record_latest_inspection(result, preview_path, "web_workbench", inference_ms)
    return result


@app.get("/api/dashboard/overview", summary="可视化工作台只读实时总览（不含任何鉴权密钥）")
def dashboard_overview():
    now = datetime.now(INSPECTION_TIMEZONE)
    ledger = list_tasks(restock_db_path(), None, 100, 0)
    tasks = ledger["tasks"]
    pending_tasks = [t for t in tasks if t.get("status") == "pending"]
    completed_tasks = [t for t in tasks if t.get("status") == "completed"]
    by_product = {
        sku: {"pending": 0, "completed": 0, "planned_units": 0, "completed_units": 0}
        for sku in ("coca-cola", "fanta", "sprite")
    }
    for t in tasks:
        sku = t.get("product", "")
        if sku in by_product:
            qty = int(t.get("restock_quantity") or 0)
            by_product[sku]["planned_units"] += qty
            if t.get("status") == "completed":
                by_product[sku]["completed"] += 1
                by_product[sku]["completed_units"] += int(t.get("completed_quantity") or qty)
            else:
                by_product[sku]["pending"] += 1

    with INSPECTION_STATE_LOCK:
        latest = dict(LATEST_INSPECTION) if LATEST_INSPECTION else None
    if latest and latest.get("preview_path"):
        key = latest["preview_path"].rsplit("/", 1)[-1].removesuffix(".jpg")
        if read_preview(key) is None:
            latest["preview_expired"] = True
        else:
            latest["preview_expired"] = False

    return {
        "server_time": now.isoformat(timespec="seconds"),
        "started_at": STARTED_AT.isoformat(timespec="seconds"),
        "uptime_seconds": max(0, int((now - STARTED_AT).total_seconds())),
        "service": {
            "name": app.title,
            "version": app.version,
            "model_id": MODEL_PATH.stem,
            "weights_present": MODEL_PATH.is_file(),
            "model_loaded": detector._model is not None,
            "device": ("cuda:0" if detector._device == 0 else "cpu") if detector._device is not None else "cpu",
            "weights_sha256": detector._sha256 or KNOWN_WEIGHTS_SHA256,
        },
        "shelf": {
            "shelf_id": 1,
            "name": SHELVES[1]["name"],
            "targets": DEMO_VISIBLE_COUNT_TARGETS[1],
            "count_meaning": SHELVES[1]["count_meaning"],
        },
        "task_stats": {
            "total": ledger["total"],
            "pending": len(pending_tasks),
            "completed": len(completed_tasks),
            "planned_units": sum(int(t.get("restock_quantity") or 0) for t in tasks),
            "completed_units": sum(int(t.get("completed_quantity") or 0) for t in completed_tasks),
            "by_product": by_product,
        },
        "tasks": tasks,
        "latest_inspection": latest,
    }


@app.get("/images/previews/{key}.jpg", response_class=Response)
def get_detection_preview(key: str):
    content = read_preview(key)
    if content is None:
        raise HTTPException(status_code=404, detail="标注图已失效，请重新检测。")
    return Response(content, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@app.get("/", include_in_schema=False)
def root_redirect():
    return RedirectResponse(url="/dashboard/", status_code=302)


FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/dashboard", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="dashboard")

