def main(args: dict) -> dict:
    import json

    try:
        code = int(args.get("code", 0))
    except (ValueError, TypeError):
        code = 0

    if code != 200:
        hints = {
            400: "请重新上传图片，并检查图片地址是否有效。",
            413: "图片超过大小或像素限制，请缩小后重试。",
            415: "请使用JPG或PNG图片。",
            422: "请检查HTTP节点的JSON请求体和图片变量引用。",
            503: "检测模型尚未就绪，请检查后端运行环境和权重。",
            504: "下载图片超时，请稍后重试。",
        }
        hint = hints.get(code, "请检查后端服务和公网连接。")
        return {"message": "图片检测未成功，状态码：" + str(code) + "。" + hint}

    try:
        raw = args.get("body", "")
        data = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, dict) or data.get("yolo_connected") is not True:
            raise ValueError("Detection not confirmed")
        counts = data["counts"]
        names = {"coca-cola": "可口可乐", "fanta": "芬达", "sprite": "雪碧"}
        if not isinstance(counts, dict):
            raise ValueError("Invalid counts")
        for name in names:
            value = counts.get(name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError("Invalid class count")
        total = data["total_visible"]
        if not isinstance(total, int) or isinstance(total, bool) or total != sum(counts[name] for name in names):
            raise ValueError("Inconsistent total")
        if "detections" in data:
            if not isinstance(data["detections"], list) or len(data["detections"]) != total:
                raise ValueError("Inconsistent detection list")
        message = (
            "饮料图片检测结果\n"
            f"可口可乐：{counts['coca-cola']} 个\n"
            f"芬达：{counts['fanta']} 个\n"
            f"雪碧：{counts['sprite']} 个\n"
            f"合计检出：{total} 个\n"
        )
        try:
            shelf_raw = args.get("shelf_body")
            shelf = json.loads(shelf_raw) if isinstance(shelf_raw, str) else shelf_raw
        except (ValueError, TypeError):
            shelf = None
        targets = shelf.get("demo_visible_count_targets") if isinstance(shelf, dict) else None
        comparison = []
        review_items = []
        if isinstance(targets, dict) and targets:
            for name, target in targets.items():
                if name not in names or not isinstance(target, int) or isinstance(target, bool) or target <= 0:
                    comparison = []
                    break
                actual = counts[name]
                outcome = "达到演示目标" if actual >= target else f"低于演示目标 {target - actual} 个，待复核"
                comparison.append(f"{names[name]}：检出 {actual} / 目标 {target}，{outcome}")
                if actual < target:
                    review_items.append(names[name])
        if comparison:
            message += "\n陈列对照（演示目标）\n"
            message += "\n".join(comparison) + "\n"
            if review_items:
                products = "、".join(review_items)
                message += (
                    f"\n补货前待复核：{products}。\n"
                    "请先核对货架实际陈列数量及后仓可用库存，再由店员确认是否补货及补货数量。\n"
                )
            else:
                message += "\n已配置的商品均达到本次演示目标。\n"
        else:
            message += "\n未取得适用的陈列目标，本次仅展示图片检测结果。\n"
        message += "请结合完整货架照片和人工盘点复核可见数量。"
        inspected_at = data.get("inspected_at")
        if isinstance(inspected_at, str) and inspected_at:
            message = f"检测时间：{inspected_at.replace('T', ' ', 1)}\n" + message
        preview_path = data.get("preview_path")
        preview_base = args.get("preview_base_url", "")
        if (
            isinstance(preview_base, str) and preview_base.startswith("https://")
            and isinstance(preview_path, str) and preview_path.startswith("/images/previews/")
        ):
            preview_url = preview_base.rstrip("/") + preview_path
            message += f"\n\n![货架检测标注图]({preview_url})\n\n[打开标注图]({preview_url})"
        return {"message": message}
    except (ValueError, KeyError, TypeError):
        return {"message": "检测接口已响应，但结果格式或数量不一致，请检查HTTP节点输出。"}
