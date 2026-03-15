import uuid
import os
import urllib.request
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, BackgroundTasks
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from app.api.jimeng import JimengAPI
from app.utils.storage import storage
from app.models.database import TaskRecord, SessionLocal

router = APIRouter()
api = JimengAPI()


# ============ 原有接口 ============

class GenerateImageRequest(BaseModel):
    prompt: str
    session_id: str = None

class ConfirmImageRequest(BaseModel):
    image_url: str
    session_id: str

@router.post("/api/upload-image")
async def upload_image(file: UploadFile = File(...)):
    """上传图片"""
    try:
        # 读取文件内容
        content = await file.read()

        # 检查文件大小 (最大 10MB)
        if len(content) > 10 * 1024 * 1024:
            return JSONResponse({
                "success": False,
                "error": "文件大小不能超过10MB"
            }, status_code=400)

        # 生成唯一文件名
        ext = file.filename.split('.')[-1] if '.' in file.filename else 'jpg'
        filename = f"{uuid.uuid4()}.{ext}"

        # 保存到上传目录
        upload_dir = storage.upload_dir
        filepath = upload_dir / filename
        upload_dir.mkdir(parents=True, exist_ok=True)

        with open(filepath, 'wb') as f:
            f.write(content)

        # 返回文件URL
        file_url = f"/uploads/{filename}"

        return JSONResponse({
            "success": True,
            "image_url": file_url,
            "filename": filename
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)

@router.post("/api/generate-image")
async def generate_image(request: GenerateImageRequest):
    """生成图片"""
    session_id = request.session_id or str(uuid.uuid4())

    try:
        result = api.generate_image(request.prompt)

        # 保存任务到数据库
        db = SessionLocal()
        try:
            task = TaskRecord(
                task_id=result["task_id"],
                session_id=session_id,
                req_key=result["req_key"],
                task_type="image",
                prompt=request.prompt,
                status="pending"
            )
            db.add(task)
            db.commit()
        finally:
            db.close()

        return JSONResponse({
            "success": True,
            "session_id": session_id,
            "task_id": result["task_id"]
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)

@router.get("/api/check-task")
async def check_task(task_id: str):
    """检查任务状态"""
    try:
        # 从数据库获取任务信息
        db = SessionLocal()
        try:
            task = db.query(TaskRecord).filter(TaskRecord.task_id == task_id).first()
            if not task:
                return JSONResponse({
                    "success": False,
                    "error": "Task not found"
                }, status_code=404)
            req_key = task.req_key or "jimeng_t2i_v30"
        finally:
            db.close()

        result = api.get_task_result(task_id, req_key)
        return JSONResponse({
            "success": True,
            "status": result.get("data", {}).get("status", "done"),
            "data": result.get("data", {})
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)

@router.post("/api/confirm-image")
async def confirm_image(request: ConfirmImageRequest):
    """确认图片并生成视频"""
    try:
        result = api.generate_video(image_url=request.image_url)

        # 保存任务到数据库
        db = SessionLocal()
        try:
            task = TaskRecord(
                task_id=result["task_id"],
                session_id=request.session_id,
                req_key=result["req_key"],
                task_type="video",
                image_url=request.image_url,
                status="pending"
            )
            db.add(task)
            db.commit()
        finally:
            db.close()

        return JSONResponse({
            "success": True,
            "task_id": result["task_id"]
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)

@router.get("/api/download-video")
async def download_video(url: str):
    """下载视频并返回，用于解决跨域问题"""
    try:
        # Use urllib to fetch and stream the video
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        response = urllib.request.urlopen(req)

        return StreamingResponse(
            response,
            media_type="video/mp4",
            headers={
                "Content-Disposition": f"attachment; filename=video_{int(uuid.uuid4().hex[:8], 16)}.mp4"
            }
        )
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)

@router.get("/api/files")
async def list_files():
    """列出所有文件"""
    files = storage.list_files()
    return JSONResponse({
        "success": True,
        "files": files
    })

@router.get("/api/history")
async def get_history(limit: int = 20):
    """获取任务历史记录"""
    db = SessionLocal()
    try:
        tasks = db.query(TaskRecord).order_by(
            TaskRecord.created_at.desc()
        ).limit(limit).all()

        history = []
        for task in tasks:
            history.append({
                "task_id": task.task_id,
                "session_id": task.session_id,
                "task_type": task.task_type,
                "prompt": task.prompt,
                "image_url": task.image_url,
                "result_url": task.result_url,
                "status": task.status,
                "error_message": task.error_message,
                "created_at": task.created_at.isoformat() if task.created_at else None,
                "updated_at": task.updated_at.isoformat() if task.updated_at else None
            })

        return JSONResponse({
            "success": True,
            "history": history
        })
    finally:
        db.close()


# ============ 小说转视频接口 ============

from app.services.workflow import WorkflowEngine, WorkflowState

# 工作流引擎实例
_workflow_engine = None

def get_workflow_engine() -> WorkflowEngine:
    """获取工作流引擎实例"""
    global _workflow_engine
    if _workflow_engine is None:
        _workflow_engine = WorkflowEngine()
    return _workflow_engine


class NovelUploadRequest(BaseModel):
    """小说上传请求"""
    content: str
    title: Optional[str] = None
    style: Optional[str] = None
    extract_characters: bool = True


class WorkflowActionRequest(BaseModel):
    """工作流操作请求"""
    workflow_id: str


@router.post("/api/novel/upload")
async def upload_novel(request: NovelUploadRequest):
    """
    上传小说并创建工作流

    - content: 小说文本内容
    - title: 小说标题（可选）
    - style: 画面风格（可选）
    - extract_characters: 是否提取角色信息
    """
    try:
        engine = get_workflow_engine()
        state = engine.create_workflow(
            novel_content=request.content,
            novel_title=request.title,
            style=request.style,
            extract_characters=request.extract_characters
        )

        return JSONResponse({
            "success": True,
            "workflow_id": state.id,
            "novel_id": state.novel_id,
            "status": state.status.value,
            "current_step": state.current_step.value,
            "chapters": state.chapters,
            "total_chapters": state.total_chapters
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.post("/api/novel/upload-file")
async def upload_novel_file(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    style: Optional[str] = Form(None),
    extract_characters: bool = Form(True)
):
    """
    上传小说文件并创建工作流
    """
    try:
        # 读取文件内容
        content = await file.read()

        # 尝试多种编码
        text = None
        for encoding in ['utf-8', 'gbk', 'gb2312', 'big5']:
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue

        if text is None:
            return JSONResponse({
                "success": False,
                "error": "无法解码文件，请使用UTF-8或GBK编码"
            }, status_code=400)

        # 从文件名提取标题
        if not title:
            title = file.filename.rsplit('.', 1)[0] if file.filename else "未命名小说"

        engine = get_workflow_engine()
        state = engine.create_workflow(
            novel_content=text,
            novel_title=title,
            style=style,
            extract_characters=extract_characters
        )

        return JSONResponse({
            "success": True,
            "workflow_id": state.id,
            "novel_id": state.novel_id,
            "title": title,
            "status": state.status.value,
            "current_step": state.current_step.value,
            "chapters": state.chapters,
            "total_chapters": state.total_chapters
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.post("/api/workflow/start")
async def start_workflow(request: WorkflowActionRequest, background_tasks: BackgroundTasks):
    """
    启动工作流
    """
    try:
        engine = get_workflow_engine()

        # 在后台运行工作流
        def run_in_background():
            engine.run_workflow(request.workflow_id)

        background_tasks.add_task(run_in_background)

        return JSONResponse({
            "success": True,
            "workflow_id": request.workflow_id,
            "message": "工作流已启动"
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.get("/api/workflow/status")
async def get_workflow_status(workflow_id: str):
    """
    获取工作流状态
    """
    try:
        engine = get_workflow_engine()
        state = engine.get_workflow_state(workflow_id)

        if not state:
            return JSONResponse({
                "success": False,
                "error": "工作流不存在"
            }, status_code=404)

        return JSONResponse({
            "success": True,
            **state.to_dict()
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.post("/api/workflow/pause")
async def pause_workflow(request: WorkflowActionRequest):
    """
    暂停工作流
    """
    try:
        engine = get_workflow_engine()
        state = engine.pause_workflow(request.workflow_id)

        if not state:
            return JSONResponse({
                "success": False,
                "error": "工作流不存在"
            }, status_code=404)

        return JSONResponse({
            "success": True,
            "workflow_id": request.workflow_id,
            "status": state.status.value
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.post("/api/workflow/resume")
async def resume_workflow(request: WorkflowActionRequest, background_tasks: BackgroundTasks):
    """
    恢复工作流
    """
    try:
        engine = get_workflow_engine()

        # 在后台运行工作流
        def run_in_background():
            engine.resume_workflow(request.workflow_id)

        background_tasks.add_task(run_in_background)

        return JSONResponse({
            "success": True,
            "workflow_id": request.workflow_id,
            "message": "工作流已恢复"
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.post("/api/workflow/cancel")
async def cancel_workflow(request: WorkflowActionRequest):
    """
    取消工作流
    """
    try:
        engine = get_workflow_engine()
        state = engine.cancel_workflow(request.workflow_id)

        if not state:
            return JSONResponse({
                "success": False,
                "error": "工作流不存在"
            }, status_code=404)

        return JSONResponse({
            "success": True,
            "workflow_id": request.workflow_id,
            "status": state.status.value
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.get("/api/workflow/list")
async def list_workflows():
    """
    列出所有工作流
    """
    try:
        engine = get_workflow_engine()
        workflows = engine.list_workflows()

        return JSONResponse({
            "success": True,
            "workflows": workflows
        })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.get("/api/workflow/storyboard")
async def get_storyboard(workflow_id: str, chapter_id: str = None):
    """
    获取分镜脚本
    """
    try:
        engine = get_workflow_engine()
        state = engine.get_workflow_state(workflow_id)

        if not state:
            return JSONResponse({
                "success": False,
                "error": "工作流不存在"
            }, status_code=404)

        if chapter_id:
            storyboard = state.storyboards.get(chapter_id)
            if not storyboard:
                return JSONResponse({
                    "success": False,
                    "error": "章节不存在"
                }, status_code=404)
            return JSONResponse({
                "success": True,
                "storyboard": storyboard
            })
        else:
            return JSONResponse({
                "success": True,
                "storyboards": state.storyboards
            })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)


@router.get("/api/workflow/download")
async def download_workflow_result(workflow_id: str, chapter_id: str = None):
    """
    下载生成的视频
    """
    try:
        engine = get_workflow_engine()
        state = engine.get_workflow_state(workflow_id)

        if not state:
            return JSONResponse({
                "success": False,
                "error": "工作流不存在"
            }, status_code=404)

        if chapter_id:
            # 下载特定章节的视频
            video_path = None
            for path in state.output_videos:
                if chapter_id in path:
                    video_path = path
                    break

            if not video_path or not os.path.exists(video_path):
                return JSONResponse({
                    "success": False,
                    "error": "视频不存在"
                }, status_code=404)

            from fastapi.responses import FileResponse
            return FileResponse(
                video_path,
                media_type="video/mp4",
                filename=f"{chapter_id}.mp4"
            )
        else:
            # 返回所有视频列表
            return JSONResponse({
                "success": True,
                "videos": state.output_videos
            })
    except Exception as e:
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=500)
