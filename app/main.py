import os
# 禁用代理环境变量，避免 SOCKS 错误
for var in ['HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy',
            'SOCKS_PROXY', 'socks_proxy', 'ALL_PROXY', 'all_proxy']:
    os.environ.pop(var, None)

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path
from app.api.routes import router
from app.config import config
from app.models.database import init_db

# 初始化数据库
init_db()

app = FastAPI(title="文本转3D视频工具")

# 获取基础目录
BASE_DIR = Path(__file__).parent.parent

# 挂载静态文件
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# 挂载上传目录
upload_dir = BASE_DIR / config.upload_dir
app.mount("/uploads", StaticFiles(directory=str(upload_dir)), name="uploads")

# 注册路由
app.include_router(router)

@app.get("/")
async def root():
    return FileResponse(str(BASE_DIR / "static" / "index.html"))

@app.get("/novel")
async def novel_page():
    """小说转漫剧页面"""
    return FileResponse(str(BASE_DIR / "static" / "novel.html"))

# 挂载结果目录
results_dir = BASE_DIR / config.results_dir
results_dir.mkdir(parents=True, exist_ok=True)
app.mount("/results", StaticFiles(directory=str(results_dir)), name="results")
