import json
import os
import time
import asyncio
from typing import List, Dict, Optional, Callable, Any
from dataclasses import dataclass, asdict
from enum import Enum
from concurrent.futures import ThreadPoolExecutor
from app.config import config

# 禁用代理，避免SOCKS错误
for var in ['HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy',
            'SOCKS_PROXY', 'socks_proxy', 'ALL_PROXY', 'all_proxy']:
    os.environ.pop(var, None)

class JimengAPI:
    def __init__(self):
        self.access_key_id = config.jimeng_access_key_id
        self.secret_access_key = config.jimeng_secret_access_key
        self.base_url = config.jimeng_base_url
        self._service = None

    def _get_service(self):
        """获取火山引擎visual服务"""
        if self._service is None:
            from volcengine import visual
            from volcengine.visual.VisualService import VisualService
            self._service = VisualService()
            self._service.set_ak(self.access_key_id)
            self._service.set_sk(self.secret_access_key)
        return self._service

    def generate_image(self, prompt: str) -> dict:
        """生成图片 - 即梦文生图3.0"""
        service = self._get_service()

        form = {
            "req_key": "jimeng_t2i_v30",
            "prompt": prompt,
            "seed": -1,
            "width": 1024,
            "height": 1024,
        }

        resp = service.cv_sync2async_submit_task(form)

        if resp.get("code") != 10000:
            raise Exception(f"API错误: {resp.get('message')} (code: {resp.get('code')})")

        return {
            "task_id": resp.get("data", {}).get("task_id"),
            "req_key": "jimeng_t2i_v30",
            "status": "submitted"
        }

    def generate_video(self, prompt: str = None, image_url: str = None) -> dict:
        """生成视频 - 即梦视频3.0 Pro"""
        service = self._get_service()

        form = {
            "req_key": "jimeng_ti2v_v30_pro",
            "prompt": prompt or "",
            "seed": -1,
            "frames": 241,
            "aspect_ratio": "16:9"
        }

        # 图生视频
        if image_url:
            form["image_urls"] = [image_url]

        resp = service.cv_sync2async_submit_task(form)

        if resp.get("code") != 10000:
            raise Exception(f"API错误: {resp.get('message')} (code: {resp.get('code')})")

        return {
            "task_id": resp.get("data", {}).get("task_id"),
            "req_key": "jimeng_ti2v_v30_pro",
            "status": "submitted"
        }

    def get_task_result(self, task_id: str, req_key: str) -> dict:
        """查询任务结果"""
        service = self._get_service()

        form = {
            "req_key": req_key,
            "task_id": task_id,
            "req_json": json.dumps({"return_url": True})
        }

        resp = service.cv_sync2async_get_result(form)
        return resp

    def wait_for_completion(self, task_id: str, req_key: str, timeout: int = 600) -> dict:
        """轮询等待任务完成"""
        start_time = time.time()

        while time.time() - start_time < timeout:
            result = self.get_task_result(task_id, req_key)

            if result.get("code") != 10000:
                raise Exception(f"查询错误: {result.get('message')}")

            status = result.get("data", {}).get("status")

            if status == "done":
                return result
            elif status in ["failed", "expired"]:
                raise Exception(f"任务失败: {status}")

            print(f"[API] Task status: {status}")
            time.sleep(5)

        raise TimeoutError("任务超时")


# ============ 批量处理扩展 ============

class TaskStatus(Enum):
    """任务状态枚举"""
    PENDING = "pending"
    SUBMITTED = "submitted"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class BatchTask:
    """批量任务"""
    id: str
    task_type: str  # "image" or "video"
    prompt: str
    image_url: Optional[str] = None
    task_id: Optional[str] = None
    result_url: Optional[str] = None
    status: TaskStatus = TaskStatus.PENDING
    error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "task_type": self.task_type,
            "prompt": self.prompt,
            "image_url": self.image_url,
            "task_id": self.task_id,
            "result_url": self.result_url,
            "status": self.status.value,
            "error": self.error,
            "retry_count": self.retry_count
        }


@dataclass
class BatchResult:
    """批量处理结果"""
    total: int
    completed: int
    failed: int
    tasks: List[BatchTask]

    def to_dict(self) -> Dict:
        return {
            "total": self.total,
            "completed": self.completed,
            "failed": self.failed,
            "tasks": [t.to_dict() for t in self.tasks]
        }


class JimengBatchAPI(JimengAPI):
    """即梦API批量处理扩展"""

    def __init__(self, max_concurrent: int = 3, request_delay: float = 1.0):
        """
        初始化批量API

        Args:
            max_concurrent: 最大并发数
            request_delay: 请求间隔（秒）
        """
        super().__init__()
        self.max_concurrent = max_concurrent
        self.request_delay = request_delay
        self._executor = ThreadPoolExecutor(max_workers=max_concurrent)

    def submit_image_task(self, prompt: str, task_id: str = None) -> BatchTask:
        """
        提交图像生成任务

        Args:
            prompt: 图像描述
            task_id: 自定义任务ID

        Returns:
            BatchTask: 任务对象
        """
        import uuid
        task = BatchTask(
            id=task_id or str(uuid.uuid4()),
            task_type="image",
            prompt=prompt
        )
        return task

    def submit_video_task(
        self,
        prompt: str,
        image_url: str,
        task_id: str = None
    ) -> BatchTask:
        """
        提交视频生成任务

        Args:
            prompt: 动作描述
            image_url: 图片URL
            task_id: 自定义任务ID

        Returns:
            BatchTask: 任务对象
        """
        import uuid
        task = BatchTask(
            id=task_id or str(uuid.uuid4()),
            task_type="video",
            prompt=prompt,
            image_url=image_url
        )
        return task

    def execute_task(
        self,
        task: BatchTask,
        progress_callback: Callable[[str, float], None] = None
    ) -> BatchTask:
        """
        执行单个任务

        Args:
            task: 任务对象
            progress_callback: 进度回调函数

        Returns:
            BatchTask: 更新后的任务对象
        """
        try:
            task.status = TaskStatus.SUBMITTED

            if task.task_type == "image":
                # 提交图像生成任务
                result = self.generate_image(task.prompt)
                task.task_id = result["task_id"]
                task.status = TaskStatus.RUNNING

                # 等待完成
                final_result = self.wait_for_completion(
                    task.task_id,
                    "jimeng_t2i_v30",
                    timeout=300
                )
                task.result_url = final_result.get("data", {}).get("image_url")
                task.status = TaskStatus.COMPLETED

            elif task.task_type == "video":
                # 提交视频生成任务
                result = self.generate_video(
                    prompt=task.prompt,
                    image_url=task.image_url
                )
                task.task_id = result["task_id"]
                task.status = TaskStatus.RUNNING

                # 等待完成
                final_result = self.wait_for_completion(
                    task.task_id,
                    "jimeng_ti2v_v30_pro",
                    timeout=600
                )
                task.result_url = final_result.get("data", {}).get("video_url")
                task.status = TaskStatus.COMPLETED

            if progress_callback:
                progress_callback(task.id, 1.0)

        except Exception as e:
            task.error = str(e)
            task.retry_count += 1
            if task.retry_count >= task.max_retries:
                task.status = TaskStatus.FAILED
            else:
                task.status = TaskStatus.PENDING

        return task

    def execute_batch(
        self,
        tasks: List[BatchTask],
        progress_callback: Callable[[str, int, int], None] = None
    ) -> BatchResult:
        """
        批量执行任务

        Args:
            tasks: 任务列表
            progress_callback: 进度回调 (task_id, completed, total)

        Returns:
            BatchResult: 批量结果
        """
        completed_count = 0
        failed_count = 0
        total = len(tasks)

        def task_callback(task_id: str, progress: float):
            nonlocal completed_count
            if progress >= 1.0:
                completed_count += 1
            if progress_callback:
                progress_callback(task_id, completed_count, total)

        # 按顺序执行（避免并发问题）
        for i, task in enumerate(tasks):
            if task.status == TaskStatus.COMPLETED:
                continue

            # 添加请求延迟
            if i > 0:
                time.sleep(self.request_delay)

            result = self.execute_task(task, task_callback)

            if result.status == TaskStatus.FAILED:
                failed_count += 1

        return BatchResult(
            total=total,
            completed=completed_count,
            failed=failed_count,
            tasks=tasks
        )

    async def execute_batch_async(
        self,
        tasks: List[BatchTask],
        progress_callback: Callable[[str, int, int], None] = None
    ) -> BatchResult:
        """
        异步批量执行任务

        Args:
            tasks: 任务列表
            progress_callback: 进度回调

        Returns:
            BatchResult: 批量结果
        """
        loop = asyncio.get_event_loop()

        def run_batch():
            return self.execute_batch(tasks, progress_callback)

        return await loop.run_in_executor(self._executor, run_batch)

    def create_image_video_pipeline(
        self,
        scenes: List[Dict],
        style_prefix: str = ""
    ) -> List[BatchTask]:
        """
        创建图像-视频生成流水线

        Args:
            scenes: 场景列表，每个场景包含 image_prompt 和 motion_prompt
            style_prefix: 风格前缀

        Returns:
            List[BatchTask]: 任务列表（图像任务）
        """
        tasks = []
        for i, scene in enumerate(scenes):
            image_prompt = f"{style_prefix} {scene.get('image_prompt', '')}".strip()
            task = self.submit_image_task(
                prompt=image_prompt,
                task_id=f"scene_{i+1:03d}_image"
            )
            tasks.append(task)

        return tasks

    def generate_video_for_scene(
        self,
        scene_id: str,
        image_url: str,
        motion_prompt: str
    ) -> BatchTask:
        """
        为场景生成视频

        Args:
            scene_id: 场景ID
            image_url: 图片URL
            motion_prompt: 动作描述

        Returns:
            BatchTask: 视频任务
        """
        return self.submit_video_task(
            prompt=motion_prompt,
            image_url=image_url,
            task_id=f"{scene_id}_video"
        )


# 便捷函数
def create_batch_api(
    max_concurrent: int = 3,
    request_delay: float = 1.0
) -> JimengBatchAPI:
    """创建批量API实例"""
    return JimengBatchAPI(max_concurrent, request_delay)
