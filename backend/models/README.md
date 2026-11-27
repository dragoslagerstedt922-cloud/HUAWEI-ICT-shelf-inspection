# 饮料检测权重

当前部署文件：`drinks-yolo11n-baseline20.pt`。

来源：本项目 `runs/detect/soda-yolo11n-baseline20/weights/best.pt` 的副本。
数据：Roboflow 100 soda-bottles v4，发布页注明 CC BY 4.0。
类别：0 coca-cola、1 fanta、2 sprite。
数据说明：https://universe.roboflow.com/roboflow-100/soda-bottles/dataset/4

模型使用已有 YOLO11n 预训练权重训练20轮。详细验证和计数局限见 `outputs/14-饮料检测基线训练与计数复核.md`。模型仅检测可见商品，未经独立门店评估，不直接判定缺货。

大文件未加入 Git。换电脑需同时转移权重，并核对项目的 artifact_manifest.json 中 SHA-256；只复制代码不会获得模型。环境变量 SHELF_MODEL_PATH 可以指定另一个可信的、类别一致的本地权重文件；替换后重启服务。
