# AgentArts 图片地址接入

日期：2026-11-16。

## 已确认事实

开始节点 `image` 参数为File → Image，但实际运行输入是临时OBS图片地址字符串。普通HTTP请求节点只支持none/json，因此使用JSON传递这个地址，后端下载并检测，无需先封装插件。

用户提供的真实地址含临时授权查询参数，不写入本文、源码、测试报告或服务日志。不要把这种地址固定在工作流里；每次引用新上传图片对应的开始节点变量。地址过期后需重新上传。

新增 `POST /images/detect-url`，输入字段 `image_url`，可选confidence默认0.25。输出结构与 `/images/detect` 相同。现有查询和直接文件上传接口保留。

## 重启后端

正在运行的旧进程不会自动加载新接口。在原FastAPI终端 Ctrl+C，再执行：

```powershell
cd "C:\Users\pc\Documents\Codex\2026-11-06\huawei-ict-agentarts\backend"
.\.venv-inference\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

Cloudflare终端保持运行，无需因为后端重启而重建隧道。在本机或当前公网 `/docs` 中应看到 `/images/detect-url`。

## 工作流配置

建议独立建立 WF02 饮料视觉巡检，先采用：开始 → 饮料视觉检测HTTP → 整理视觉结果代码 → 结束。先跑独立视觉流程，再与WF01和主Agent整合。不要覆盖原来的“查询货架资料”节点。

开始节点保留系统query，添加image、File → Image。WF02图片检测可将image设为必填；已有WF01的可选image无需因此改成必填。

新的HTTP节点：

| 字段 | 值 |
|---|---|
| 名称 | 饮料视觉检测 |
| 请求方式 | POST |
| 域名 | 当前有效Cloudflare HTTPS主机，不带接口路径 |
| 路径 | images/detect-url（左侧已有/时，不重复输入） |
| 输入参数名称 | image_url |
| 输入参数取值方式 | 引用 |
| 输入参数引用值 | 开始 → image |
| 描述 | 开始节点上传图片对应的临时OBS地址 |
| 请求体 | json |
| 鉴权 | 当前本机模拟服务无需鉴权 |
| 异常忽略 | 联调阶段关闭 |

JSON模板按官方文档的变量自动类型处理规则填写，字符串变量外不额外加引号：

```text
{
  "image_url": {{image_url}},
  "confidence": 0.25
}
```

上面是AgentArts模板而非可直接发送的原始JSON。若界面支持插入变量，使用输入参数image_url对应的变量引用。具体插入效果以平台界面及实际运行请求为准；如果返回422，应检查HTTP节点输入/实际请求类型，不要改成硬编码临时地址。

不把完整地址交给大模型处理，也不让大模型“读取”图片URL后声称已检测。HTTP直接接收开始变量。

## 后端下载规则

只允许当前观察到的AgentArts OBS图片主机，HTTPS、443端口、`/file/`路径，禁止跳转、用户名密码、其他主机以及本机路径。允许域名可由SHELF_IMAGE_ALLOWED_HOSTS环境变量配置，使用精确主机名、逗号分隔，不支持通配域名；新账号或区域需重新核对。

图片流最多5MB，下载带超时保护；随后验证JPG/PNG和1600万像素限制，再运行模型。不保存下载图片和完整带授权URL。当前不把错误伪装为成功检测。

- 地址无效或不被允许：400。
- 图片过期、无权访问或不存在：400，提示重新上传。
- 超过图片大小或像素限制：413。
- 下载服务错误：502；超时：504。
- 参数结构错误：422。
- 模型不可用：503。

## 测试与进度边界

`work/verify_image_url.py` 已验证：模拟OBS下载返回真实验证图片，完整保留签名查询字符串，经真实GPU模型得到检测响应；验证域名限制、拒绝跳转、大小限制、过期错误映射、无效图片；另启动真实临时HTTP服务核对JSON请求错误码。

测试明确模拟了上游OBS网络，不把它写成真实OBS下载已完成。报告：`work/image-url-verification.json`。原文件上传HTTP测试在此次重构后也已再次通过。

下一项验收：用户重启服务，使用平台新上传图片对应的image变量调用新接口，得到200及yolo_connected=true，再配置中文结果展示。此项尚未完成。

平台JSON引用规则依据：https://support.huaweicloud.com/lowcode-agentarts/http_node.html 。
