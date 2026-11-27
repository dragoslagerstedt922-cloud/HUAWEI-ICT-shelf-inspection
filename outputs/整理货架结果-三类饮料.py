def main(args: dict) -> dict:
    import json

    try:
        code = int(args.get("code") or 0)
    except (TypeError, ValueError):
        code = 0
    if code != 200:
        return {"message": f"货架查询失败，状态码：{code}。请检查HTTP节点调用详情。"}
    try:
        raw = args.get("body")
        result = json.loads(raw) if isinstance(raw, str) else raw
        shelf = result["data"]
        names = {"coca-cola": "可口可乐", "fanta": "芬达", "sprite": "雪碧"}
        lines = [f"已查询到{result['shelf_id']}号货架", f"名称：{shelf['name']}"]
        skus = shelf.get("expected_skus")
        if skus:
            lines.append("配置商品：" + "、".join(names.get(sku, sku) for sku in skus))
        elif shelf.get("expected_sku"):
            lines.append("预期商品：" + shelf["expected_sku"])
        targets = result.get("demo_visible_count_targets")
        if targets:
            lines.append("演示可见数量目标：")
            for sku, target in targets.items():
                lines.append(f"{names.get(sku, sku)}：{target}个")
            lines.append("以上为演示配置，不代表当前检测数量或实际库存；巡检数量需人工复核。")
        elif "target_facings" in shelf:
            lines.append(f"目标可见排面数：{shelf['target_facings']}")
            lines.append("该货架仅配置资料，尚未配置三类饮料的演示数量目标。")
        return {"message": "\n".join(lines)}
    except (ValueError, TypeError, KeyError, AttributeError):
        return {"message": "货架接口返回格式异常，请检查HTTP节点调用详情。"}
