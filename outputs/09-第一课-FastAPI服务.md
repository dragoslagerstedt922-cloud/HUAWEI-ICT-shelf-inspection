# 第一课 让浏览器调用你的Python函数

本课目标：理解请求到响应的路径，并能在浏览器验证接口。当前已建好独立环境与最小服务，未接YOLO、库存或AgentArts。

## 当前实际环境

- 电脑使用Miniconda；base为Python 3.9.1，yolo环境为3.10.21，pydata为3.12.14。
- 本课以pydata中的Python解释器创建独立backend/.venv，包安装在练习环境，没有向原YOLO环境安装或升级依赖。
- py启动器报告No installed Pythons found!，所以不使用之前路线中的py -m venv。
- 实测安装版本：FastAPI 0.162.2、Uvicorn 0.54.0；完整依赖保存在backend/requirements-lock.txt。

项目目录：C:\Users\pc\Documents\Codex\2026-11-06\huawei-ict-agentarts

## 代码在哪里

backend/main.py：

```python
from fastapi import FastAPI

app = FastAPI(title="Shelf Agent Tools", version="0.1.0")

@app.get("/health")
def health():
    return {"status": "ok"}
```

逐行理解：

1. import：从已安装的fastapi包导入FastAPI。
2. app：创建应用对象，包含接口注册信息；此时还没有监听端口。
3. @app.get：把HTTP GET请求的/health路径关联到下面的函数。
4. health：有人访问该路径时执行的Python函数。
5. return：返回Python字典，FastAPI将它转成JSON发送给浏览器。

Uvicorn是启动并运行这个应用的服务程序。浏览器通过HTTP访问Uvicorn，Uvicorn把请求交给FastAPI应用，再将响应传回。

## 现在请动手

打开浏览器访问 http://127.0.0.1:8000/health ，预期看到：

```json
{"status":"ok"}
```

再访问 http://127.0.0.1:8000/docs ，展开GET /health，点击Try it out，再点击Execute，观察响应码200和Response body。

最后访问 http://127.0.0.1:8000/ ，这里未注册根路径，预期404和Not Found。这不代表服务坏了：地址的路径要和代码中的路径匹配。

## 地址和命令是什么意思

- 127.0.0.1：当前这台电脑。
- 8000：服务监听的端口。
- /health：接口路径，不是磁盘文件。
- GET：读取数据的一种HTTP请求方法。
- JSON：发送数据的文本格式，不等于Python字典本身。
- HTTP 200：本次请求成功；这里只说明健康接口正常，不表示YOLO已接入。

今后自己启动时，在PowerShell中运行：

```powershell
cd "C:\Users\pc\Documents\Codex\2026-11-06\huawei-ict-agentarts\backend"
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

main:app表示main.py里的app对象；--reload用于开发时保存代码后重载；Ctrl+C停止你在该终端启动的服务。

目前Codex已启动一个不带--reload的服务供你访问。不要重复执行启动命令，否则可能出现端口占用。修改代码前，先让Codex停止其启动的服务，再在你自己的终端执行上面的命令。修改保存后，使用--reload的开发服务会自动重载。

若退出Codex或电脑重启，服务不保证继续运行；重新启动即可。第一课只绑定本机，没有公网部署。

## 下一项小练习

完成上面的浏览器验证后，在返回字典中新增service字段，值为shelf-agent，例如：

```python
return {"status": "ok", "service": "shelf-agent"}
```

以重载方式启动并保存后刷新浏览器，检查是否出现新字段。先尝试解释为什么单纯修改Python文件可能不会改变已经运行的服务。

## 已完成的验证

本轮实际请求/health返回200及正确JSON；/docs返回200且包含Swagger UI初始化；/openapi.json中包含/health路径。尚未目视检查你电脑浏览器中的文档资源加载情况；若/docs空白但/health正常，先检查文档页面使用的外部静态资源能否加载。

依据：https://fastapi.tiangolo.com/tutorial/first-steps/
