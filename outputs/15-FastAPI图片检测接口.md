# FastAPI 图片检测接口

2026-11-16：本地模型已接入，真实 HTTP 上传验证通过。AgentArts WF02 图片传递、插件和补货流程尚未连接。

## 启动服务

在 PowerShell 中执行：

```powershell
cd "C:\Users\pc\Documents\Codex\2026-11-06\huawei-ict-agentarts\backend"
.\.venv-inference\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

也可以从项目根目录执行 `./backend/start-inference.ps1`。如果 PowerShell 限制运行脚本，使用上面的直接命令即可，不必更改系统执行策略。

成功启动后，浏览器打开 http://127.0.0.1:8000/docs 。保持这个 PowerShell 窗口运行；关闭或 Ctrl+C 会停止服务。若已有旧服务占用8000，先在其终端 Ctrl+C，不要重复启动或强制终止未知进程。

本次验证使用临时随机端口并在验证结束后关闭了测试服务，未留下占用8000的后台进程。

重要：新命令使用 `.venv-inference`，原来的 `.venv` 没有 YOLO。使用原环境时，查询和图片检查仍可运行，检测请求会返回503提示缺少依赖。

## 在网页上传测试

1. 展开 `POST /images/detect`，不要选择只检查图片的 `/images/check`。
2. 点击 `Try it out`。
3. `confidence` 保留0.25。
4. `file` 选择一张JPG或PNG，最多5MB、1600万像素。
5. 点击 `Execute`，查看 `Server response` 中的状态码和 `Response body`。

首次请求会加载权重，耗时较长。同一服务进程后续会复用模型。

## 接口约定

- 方法：`POST`。
- 路径：`/images/detect`。
- 请求体：`multipart/form-data`，文件字段名称必须为 `file`。
- 可选查询参数：`confidence`，默认0.25，范围0.05至0.95。
- 模型推理固定参数：imgsz=640、NMS iou=0.7、max_det=300。
- 识别类别：coca-cola（可口可乐）、fanta（芬达）、sprite（雪碧）。
- 不读取任意远程图片URL，不把上传文件名作为磁盘路径，不保存上传图片或创建补货任务。

已验证的一张验证集图片返回以下数量，示例不是对任意图片的预设输出：

```json
{
  "yolo_connected": true,
  "model_id": "drinks-yolo11n-baseline20",
  "device": "cuda:0",
  "counts": {"coca-cola": 0, "fanta": 41, "sprite": 0},
  "total_visible": 41,
  "requires_review": true
}
```

完整响应另有 filename、width、height、format、weights_sha256、confidence_threshold、nms_iou、max_detections、count_meaning，以及 `detections` 数组。每个框含 class_id、class_name、display_name、confidence、bbox_xyxy。

`bbox_xyxy` 是经手机照片EXIF方向校正后的图片像素坐标 `[x1,y1,x2,y2]`；width、height也以方向校正后的图片为准。

数量只表示当前阈值下图片中被检出的可见商品，不代表正面排面、准确库存或确定缺货。`requires_review=true` 明确提示当前模型仍需人工复核。

## 文件和环境

- 接口实现：`backend/main.py`。
- 模型加载与推理：`backend/detector.py`。
- 部署权重：`backend/models/drinks-yolo11n-baseline20.pt`。
- 权重来源与 SHA-256：`backend/models/model-manifest.json`，已核对与训练 best.pt 完全一致。
- 推理依赖：`backend/requirements-api-inference.txt`；额外安装包的锁定记录：`backend/requirements-api-inference-lock.txt`。

为了保留原YOLO训练环境，新建了 `backend/.venv-inference`，Python3.10，通过 `--system-site-packages` 复用 `C:/Users/pc/miniconda3/envs/yolo` 的torch、ultralytics、Pillow等库，只在新环境安装API依赖。

原训练环境没有安装FastAPI，也没有升级原有GPU库。该推理环境依赖原 yolo 环境，不能删除或移动后者。重建本机环境的命令如下（已有环境无需重复执行）：

```powershell
& "C:\Users\pc\miniconda3\envs\yolo\python.exe" -m venv --system-site-packages backend/.venv-inference
.\backend\.venv-inference\Scripts\python.exe -m pip install -r backend/requirements-api-inference-lock.txt
```

迁移电脑时应重建环境、转移权重并核对哈希，不直接复制虚拟环境目录；原GPU环境包清单见 `work/yolo-environment-20261116.txt`。

可以通过环境变量 `SHELF_MODEL_PATH` 指定另一个本地可信权重。服务启动时读取路径，首次检测加载并核对三个类别；替换权重后需要重启。模型仅在本进程加载一次，推理串行锁保护模型状态，GPU不可用时会使用CPU并在响应中明确标明。

## 错误处理

| 状态码 | 含义 |
|---|---|
| 400 | 空文件、无效或无法完整解码的图片 |
| 413 | 超过5MB或1600万像素 |
| 415 | 不是JPG/PNG，例如GIF |
| 422 | 缺少参数或confidence超出范围 |
| 503 | 权重不存在、模型类别不符或缺少推理依赖 |
| 500 | 推理运行失败，查看后端终端日志 |

错误不会伪装为检测成功或输出默认商品数量。

## 已完成验证

用独立临时服务进行了真实 HTTP multipart 上传，而非仅直接调用Python函数。通过的检查包括：

- 健康检查、1号货架200、99号货架404。
- OpenAPI提供检测接口和文件上传字段。
- 真实图片GPU检测、框坐标范围、分类计数与框列表一致。
- 重复请求和两次并发请求结果一致。
- 空白PNG返回0个检测结果。
- 手机照片EXIF方向校正。
- 超像素、无效文件、空文件、超文件大小、GIF、越界confidence的错误码。
- 单独模拟缺失权重返回503。
- 原有图片检查接口验证通过。

最近一次同机测试：首次请求约4.16秒，复用模型后的同图请求约0.05秒；不包含公网穿透延迟，也不代表所有图片的性能。

复现测试：

```powershell
.\backend\.venv-inference\Scripts\python.exe work/verify_detection_http.py
```

测试报告：`work/detection-http-verification.json`，完整响应示例：`work/detection-http-sample.json`。测试程序只关闭自己创建的临时服务。

## AgentArts 下一步

先在本机 `/docs` 上传图片确认响应，再通过当前有效的 Cloudflare 地址访问此接口。2026-11-16再次核对官方文档后更正：普通HTTP请求节点的请求体仅列出none和json，工作流管理文档也明确列出不支持form-data；支持form-data及File上传的是API插件工具。不能把插件工具能力当作普通HTTP节点的能力。

依据：https://support.huaweicloud.com/lowcode-agentarts/http_node.html ，https://support.huaweicloud.com/lowcode-agentarts/agentarts_05_0058.html ，https://support.huaweicloud.com/lowcode-agentarts/agentarts_05_0126.html 。

平台截图已确认普通HTTP节点仅有none/json；开始节点支持File → Image，用户提供的运行输入确认image实际为带临时授权的OBS HTTPS地址。新增 `/images/detect-url` 接收JSON，由后端下载该图片并复用同一检测器。接口已通过模拟OBS下载与真实GPU推理组合测试、真实本地HTTP错误码测试；实际AgentArts OBS下载和平台全链路仍待用户下一次运行验证。具体配置见[AgentArts图片地址接入](16-AgentArts图片地址接入.md)。现有 `/images/detect` 的multipart文件接口保留，也可后续供插件调用。不能把本机 `C:/...` 路径当作云端可读取的文件。

当前已有货架模拟数据的 water_500ml 不在这三个检测类别中，不能据此自动计算水的缺口。后续需要独立的陈列配置和明确的类别映射，再设计核验流程。

依据：FastAPI文件上传 https://fastapi.tiangolo.com/tutorial/request-files/ ，YOLO推理接口 https://docs.ultralytics.com/modes/predict/ 。
