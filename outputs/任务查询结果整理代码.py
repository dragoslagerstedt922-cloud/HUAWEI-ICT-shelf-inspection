def main(args: dict) -> dict:
    import json
    try:
        code = int(args.get("code") or 0)
    except (ValueError, TypeError):
        code = 0
    if code != 200:
        hints = {401: "接口鉴权失败，请维护人员检查配置。", 404: "未找到该任务，请核对任务编号。",
                 422: "任务编号或参数格式不正确。", 409: "当前任务信息与操作不符。"}
        return {"message": f"任务操作未成功，状态码：{code}。" + hints.get(code, "请查看HTTP调用详情，不能据此断言任务状态。")}
    try:
        raw = args.get("body")
        task = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(task, dict) or not task.get("task_id"):
            raise ValueError()
        status = task["status"]
        names = {"coca-cola": "可口可乐", "fanta": "芬达", "sprite": "雪碧"}
        lines = [f"任务编号：{task['task_id']}", f"货架编号：{task['shelf_id']}",
                 f"商品：{names.get(task['product'], task['product'])}",
                 f"计划补货数量：{task['restock_quantity']}"]
        if status == "pending":
            lines += ["任务状态：待执行", "任务已登记，实际补货尚未完成。"]
        elif status == "completed":
            lines += ["任务状态：已登记完成（店员人工确认）", f"登记完成数量：{task['completed_quantity']}",
                      f"登记完成时间：{task['completed_at']}",
                      "此状态记录店员的完成声明；系统未自动核实实物、未扣减库存，图片复检需单独执行。"]
        else:
            lines.append(f"任务状态：{status}（未识别状态，请人工核对）")
        return {"message": "\n".join(lines)}
    except (ValueError, TypeError, KeyError):
        return {"message": "任务接口未返回有效记录，请检查调用详情，不要据此宣称已完成。"}
