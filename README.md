# 货架巡检与补货协同助手

基于华为云 AgentArts、FastAPI 和 YOLO 的货架巡检演示项目。

## 当前实现（2026-11-27）

- 主智能体接入货架巡检与补货确认两个工作流。
- 查询货架资料，识别可口可乐、芬达、雪碧，统计图片中可见数量并生成标注图。
- 店员核实货架数量、后仓数量并明确确认后，创建待执行的演示补货任务。
- SQLite 保存任务，以 request_id 实现幂等提交。
- 阿里云 Ubuntu 部署、Nginx HTTPS、systemd 常驻与证书自动续期。
- 1号货架演示数量目标：可口可乐4、芬达1、雪碧2；并非真实库存。

图片计数需要人工复核，不能等同于库存或排面数。任务登记不代表实际补货完成。当前模型只支持上述三类饮料。

### 2026-11-30 全闭环上线与动态数据平台（v0.5.0）

- **阿里云生产端已升级至 `0.5.0` 并通过公网 HTTPS 实测**：线上已正式启用 `GET /restock/tasks`、`GET /restock/tasks/{task_id}`、`POST /restock/tasks/{task_id}/complete`（及 `/query` 兼容入口），以及前端只读实时总览 `GET /api/dashboard/overview` 与在线检测预览 `POST /api/dashboard/detect`。
- **华为云 AgentArts 四工作流 + 知识库 v1.1 全闭环跑通**：主智能体已完整挂载「货架巡检练习」「补货确认」「补货任务查询」「补货完成登记」四条工作流及 `v1.1` 版操作知识库（`outputs/knowledge/`），5 步端到端对话实测通过。
- **ShelfFlow 动态数据与实验报告平台上线（`frontend/`）**：部署于 `https://123.57.65.127/dashboard/`，支持网页实时调用阿里云 YOLO11n 检测与 SVG 交互框叠加、每 4 秒自动同步 SQLite 真实补货任务账本，并完整展示 20 轮训练曲线、486 张验证集计数 MAE 复核、架构拓扑在线拨测与合规边界。
- `work/verify_task_lifecycle.py` 使用临时数据库执行 HTTP 生命周期验收通过，不操作生产任务。

## 目录

| 目录 | 内容 |
| --- | --- |
| backend | FastAPI (`v0.5.0`)、YOLO11n 检测、OBS 受限图片下载与标注预览、SQLite 补货持久化与看板只读总览 |
| frontend | ShelfFlow 动态巡检工作台、线上任务账本同步、训练与验证报告可视化网页 |
| deploy | Linux部署、Nginx、systemd、证书和接口验证脚本 |
| outputs | 项目说明、历史实施记录、验收结果、知识库文档(`v1.1`)、工作流代码与图标 |
| work | 数据准备、训练、复核及开发验证脚本与记录 |

历史文件描述的是各自日期的状态，当前进度以本文件为准。

## 本地启动

使用 Python 3.10 或兼容版本，安装依赖并从仓库根目录启动：

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv/Scripts/Activate.ps1
pip install -r backend/requirements-api-inference.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

PyTorch的CPU安装方式、版本锁定与训练说明见 backend 的依赖文件及 outputs 的训练记录。模型权重需放置在 `backend/models/drinks-yolo11n-baseline20.pt`，来源和SHA256见 `backend/models/model-manifest.json`。权重、第三方原始数据集和虚拟环境未随代码提交；请按训练记录取得数据并训练或从项目维护者处取得授权权重。

补货接口需要通过环境变量设置 `SHELF_RESTOCK_API_KEY`；`SHELF_RESTOCK_DB` 可指定SQLite路径。未配置密钥时补货接口返回503。不要把真实密钥写入代码、Git或文档。

访问 `/docs` 查看接口：

- `GET /health`
- `GET /shelves/{shelf_id}`
- `POST /images/check`、`POST /images/detect`
- `POST /images/detect-url`：受限域名下的图片地址检测
- `POST /restock/tasks`：JSON方式提交
- `POST /restock/tasks/query`：为工作流动态JSON兼容问题提供的查询参数入口

补货鉴权密钥始终通过 `X-Restock-Key` 请求头传入。查询参数入口与JSON入口共享人工确认、校验和幂等规则。

## AgentArts配置

平台中的工作流和主智能体已经手动配置并联调。主智能体及两个工作流的脱敏JSONL导出见 [outputs/agentarts](outputs/agentarts/README.md)，保留了智能体配置、节点编排与关联模型元数据，导入后需重新配置密钥和模型权限。尚未执行跨环境导入验证，不能保证无需调整即可重建全部平台配置。

巡检工作流更新后需提交版本，并更新主智能体引用。部署脚本及历史记录中的服务器地址属于具体环境，迁移时应统一替换。2号货架是早期资料示例，尚无饮料数量目标或对应视觉能力。

## 仓库边界

不提交服务器私钥、密码、API密钥、运行数据库、下载依赖、日志、部署归档、第三方原始数据集、训练运行目录及模型权重。图标与项目文档已包含。仓库暂未指定开源许可证；第三方数据和依赖分别遵循原许可。
