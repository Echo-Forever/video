"""
工作流引擎
编排小说转视频的完整流程，支持断点续传
"""

import json
import uuid
from typing import List, Dict, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path

from app.config import config


class WorkflowStep(Enum):
    """工作流步骤"""
    INIT = "init"
    PARSING = "parsing"
    STORYBOARD = "storyboard"
    GENERATING_IMAGES = "generating_images"
    GENERATING_VIDEOS = "generating_videos"
    COMPOSING = "composing"
    COMPLETED = "completed"
    FAILED = "failed"


class WorkflowStatus(Enum):
    """工作流状态"""
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class WorkflowState:
    """工作流状态"""
    id: str
    novel_id: str
    novel_title: str
    current_step: WorkflowStep
    status: WorkflowStatus
    progress: float  # 0-100
    total_chapters: int
    processed_chapters: int
    total_scenes: int
    processed_scenes: int
    chapters: List[Dict] = field(default_factory=list)
    storyboards: Dict[str, Dict] = field(default_factory=dict)
    image_tasks: Dict[str, str] = field(default_factory=dict)  # scene_id -> image_url
    video_tasks: Dict[str, str] = field(default_factory=dict)  # scene_id -> video_url
    output_videos: List[str] = field(default_factory=list)
    current_chapter_id: str = ""
    current_scene_id: str = ""
    current_scene_stage: str = ""
    error_message: str = ""
    created_at: str = ""
    updated_at: str = ""
    config: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "novel_id": self.novel_id,
            "novel_title": self.novel_title,
            "current_step": self.current_step.value,
            "status": self.status.value,
            "progress": self.progress,
            "total_chapters": self.total_chapters,
            "processed_chapters": self.processed_chapters,
            "total_scenes": self.total_scenes,
            "processed_scenes": self.processed_scenes,
            "chapters": self.chapters,
            "storyboards": self.storyboards,
            "image_tasks": self.image_tasks,
            "video_tasks": self.video_tasks,
            "output_videos": self.output_videos,
            "current_chapter_id": self.current_chapter_id,
            "current_scene_id": self.current_scene_id,
            "current_scene_stage": self.current_scene_stage,
            "error_message": self.error_message,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "config": self.config
        }


class WorkflowEngine:
    """工作流引擎"""

    def __init__(
        self,
        output_dir: str = None,
        progress_callback: Callable[[str, WorkflowState], None] = None
    ):
        """
        初始化工作流引擎

        Args:
            output_dir: 输出目录
            progress_callback: 进度回调函数
        """
        self.output_dir = output_dir or config.results_dir
        self.progress_callback = progress_callback

        # 延迟初始化服务（避免循环导入）
        self._parser = None
        self._claude_service = None
        self._storyboard_engine = None
        self._batch_api = None
        self._video_composer = None

        # 工作流状态存储
        self._workflows: Dict[str, WorkflowState] = {}

        # 确保目录存在
        Path(self.output_dir).mkdir(parents=True, exist_ok=True)

    @property
    def parser(self):
        if self._parser is None:
            from app.services.novel_parser import NovelParser
            self._parser = NovelParser()
        return self._parser

    @property
    def claude_service(self):
        if self._claude_service is None:
            from app.services.claude_service import ClaudeService
            self._claude_service = ClaudeService()
        return self._claude_service

    @property
    def storyboard_engine(self):
        if self._storyboard_engine is None:
            from app.services.storyboard import StoryboardEngine
            self._storyboard_engine = StoryboardEngine(self.claude_service)
        return self._storyboard_engine

    @property
    def batch_api(self):
        if self._batch_api is None:
            from app.api.jimeng import JimengBatchAPI
            self._batch_api = JimengBatchAPI(max_concurrent=2, request_delay=2.0)
        return self._batch_api

    @property
    def video_composer(self):
        if self._video_composer is None:
            from app.services.video_composer import VideoComposer
            self._video_composer = VideoComposer(self.output_dir)
        return self._video_composer

    def create_workflow(
        self,
        novel_content: str,
        novel_title: str = None,
        style: str = None,
        extract_characters: bool = True
    ) -> WorkflowState:
        """
        创建新的工作流

        Args:
            novel_content: 小说内容
            novel_title: 小说标题
            style: 画面风格
            extract_characters: 是否提取角色

        Returns:
            WorkflowState: 工作流状态
        """
        workflow_id = str(uuid.uuid4())
        novel_id = f"novel_{uuid.uuid4().hex[:8]}"

        now = datetime.now().isoformat()

        state = WorkflowState(
            id=workflow_id,
            novel_id=novel_id,
            novel_title=novel_title or "未命名小说",
            current_step=WorkflowStep.PARSING,
            status=WorkflowStatus.PENDING,
            progress=10.0,
            total_chapters=0,
            processed_chapters=0,
            total_scenes=0,
            processed_scenes=0,
            created_at=now,
            updated_at=now,
            config={
                "style": style or "电影风格，画面精致",
                "extract_characters": extract_characters
            }
        )

        # 保存小说内容到临时文件
        novel_path = Path(self.output_dir) / f"{novel_id}.txt"
        novel_path.write_text(novel_content, encoding="utf-8")

        chapters, _ = self.parser.parse(novel_content, state.novel_title)
        state.chapters = [self._build_chapter_entry(ch.to_dict()) for ch in chapters]
        state.total_chapters = len(state.chapters)

        self._workflows[workflow_id] = state
        self._save_state(state)

        return state

    def run_workflow(self, workflow_id: str) -> WorkflowState:
        """
        运行工作流

        Args:
            workflow_id: 工作流ID

        Returns:
            WorkflowState: 最终状态
        """
        state = self._workflows.get(workflow_id)
        if not state:
            state = self._load_state(workflow_id)
            if not state:
                raise ValueError(f"工作流不存在: {workflow_id}")

        try:
            state.status = WorkflowStatus.RUNNING
            self._update_state(state)

            if not state.chapters:
                state.current_step = WorkflowStep.PARSING
                self._update_state(state)
                self._step_parse_novel(state)

            characters = self._extract_characters(state)

            for chapter_index, chapter in enumerate(state.chapters):
                if chapter.get("status") == WorkflowStatus.COMPLETED.value:
                    continue

                self._process_chapter(state, chapter, chapter_index, characters)

                if state.status == WorkflowStatus.PAUSED:
                    return state

            # 完成
            state.current_step = WorkflowStep.COMPLETED
            state.status = WorkflowStatus.COMPLETED
            state.progress = 100.0
            state.current_chapter_id = ""
            state.current_scene_id = ""
            state.current_scene_stage = ""
            self._update_state(state)

        except Exception as e:
            state.status = WorkflowStatus.FAILED
            state.current_step = WorkflowStep.FAILED
            state.error_message = str(e)
            self._update_state(state)

        return state

    def pause_workflow(self, workflow_id: str) -> Optional[WorkflowState]:
        """暂停工作流"""
        state = self._workflows.get(workflow_id) or self._load_state(workflow_id)
        if state and state.status == WorkflowStatus.RUNNING:
            state.status = WorkflowStatus.PAUSED
            self._update_state(state)
        return state

    def resume_workflow(self, workflow_id: str) -> WorkflowState:
        """恢复工作流"""
        state = self._workflows.get(workflow_id) or self._load_state(workflow_id)
        if state and state.status == WorkflowStatus.PAUSED:
            return self.run_workflow(workflow_id)
        return state

    def cancel_workflow(self, workflow_id: str) -> Optional[WorkflowState]:
        """取消工作流"""
        state = self._workflows.get(workflow_id) or self._load_state(workflow_id)
        if state:
            state.status = WorkflowStatus.FAILED
            state.error_message = "用户取消"
            self._update_state(state)
        return state

    def get_workflow_state(self, workflow_id: str) -> Optional[WorkflowState]:
        """获取工作流状态"""
        return self._workflows.get(workflow_id) or self._load_state(workflow_id)

    def list_workflows(self) -> List[Dict]:
        """列出所有工作流"""
        workflows = []
        for f in Path(self.output_dir).glob("workflow_*.json"):
            try:
                state = self._load_state(f.stem.replace("workflow_", ""))
                if state:
                    workflows.append({
                        "id": state.id,
                        "novel_title": state.novel_title,
                        "status": state.status.value,
                        "progress": state.progress,
                        "created_at": state.created_at
                    })
            except Exception:
                continue
        return workflows

    # ============ 步骤实现 ============

    def _step_parse_novel(self, state: WorkflowState):
        """步骤1: 解析小说"""
        novel_path = Path(self.output_dir) / f"{state.novel_id}.txt"
        if not novel_path.exists():
            raise FileNotFoundError(f"小说文件不存在: {novel_path}")

        content = novel_path.read_text(encoding="utf-8")
        chapters, _ = self.parser.parse(content, state.novel_title)

        state.total_chapters = len(chapters)
        state.chapters = [self._build_chapter_entry(ch.to_dict()) for ch in chapters]
        state.progress = 10.0
        self._update_state(state)

    def _process_chapter(
        self,
        state: WorkflowState,
        chapter_dict: Dict,
        chapter_index: int,
        characters: Dict[str, str]
    ):
        """按章节串行执行：分镜 -> 每个分镜先图后视频 -> 合成章节视频。"""
        from app.services.novel_parser import Chapter

        chapter = Chapter(
            chapter_id=chapter_dict["chapter_id"],
            chapter_number=chapter_dict["chapter_number"],
            title=chapter_dict["title"],
            content=chapter_dict["content"],
            word_count=chapter_dict["word_count"]
        )

        chapter_id = chapter.chapter_id
        state.current_chapter_id = chapter_id

        storyboard_dict = state.storyboards.get(chapter_id)
        if not storyboard_dict:
            state.current_step = WorkflowStep.STORYBOARD
            state.current_scene_id = ""
            state.current_scene_stage = "storyboard"
            self._set_chapter_status(state, chapter_id, "storyboard")

            storyboard = self.storyboard_engine.generate_storyboard(
                chapter=chapter,
                style=state.config.get("style"),
                characters=characters,
                optimize_prompts=True
            )
            storyboard_dict = storyboard.to_dict()
            state.storyboards[chapter_id] = storyboard_dict
            self._refresh_scene_totals(state)
            self._sync_chapter_scene_counts(state, chapter_id)
            state.progress = self._chapter_progress(state, chapter_index, 0.2)
            self._update_state(state)

        scenes = storyboard_dict.get("scenes", [])
        total_scenes = len(scenes) or 1

        for scene_index, scene in enumerate(scenes):
            if state.status == WorkflowStatus.PAUSED:
                return

            scene_id = scene["id"]
            state.current_scene_id = scene_id

            if not scene.get("image_url"):
                state.current_step = WorkflowStep.GENERATING_IMAGES
                state.current_scene_stage = "image"
                self._set_chapter_status(state, chapter_id, "generating_images")
                self._update_scene_status(state, chapter_id, scene_id, "generating_image")

                image_prompt = scene.get("optimized_image_prompt") or scene.get("image_prompt", "")
                style_prefix = state.config.get("style", "").strip()
                final_image_prompt = f"{style_prefix}\n{image_prompt}".strip()
                image_task = self.batch_api.submit_image_task(
                    prompt=final_image_prompt,
                    task_id=f"{scene_id}_image"
                )
                image_result = self.batch_api.execute_task(image_task)
                if not image_result.result_url:
                    raise RuntimeError(image_result.error or f"分镜图片生成失败: {scene_id}")

                state.image_tasks[scene_id] = image_result.result_url
                self._update_scene_media(
                    state,
                    chapter_id,
                    scene_id,
                    image_url=image_result.result_url,
                    status="image_completed"
                )
                state.progress = self._chapter_progress(
                    state,
                    chapter_index,
                    0.2 + ((scene_index + 0.5) / total_scenes) * 0.35
                )
                self._update_state(state)

            if state.status == WorkflowStatus.PAUSED:
                return

            if not scene.get("video_url"):
                state.current_step = WorkflowStep.GENERATING_VIDEOS
                state.current_scene_stage = "video"
                self._set_chapter_status(state, chapter_id, "generating_videos")
                self._update_scene_status(state, chapter_id, scene_id, "generating_video")

                motion_prompt = scene.get("optimized_motion_prompt") or scene.get("motion_prompt", "")
                video_task = self.batch_api.generate_video_for_scene(
                    scene_id,
                    state.image_tasks[scene_id],
                    motion_prompt
                )
                video_result = self.batch_api.execute_task(video_task)
                if not video_result.result_url:
                    raise RuntimeError(video_result.error or f"分镜视频生成失败: {scene_id}")

                state.video_tasks[scene_id] = video_result.result_url
                self._update_scene_media(
                    state,
                    chapter_id,
                    scene_id,
                    video_url=video_result.result_url,
                    status="completed"
                )
                state.processed_scenes = self._count_completed_scenes(state)
                self._sync_chapter_scene_counts(state, chapter_id)
                state.progress = self._chapter_progress(
                    state,
                    chapter_index,
                    0.55 + ((scene_index + 1) / total_scenes) * 0.25
                )
                self._update_state(state)

        if state.status == WorkflowStatus.PAUSED:
            return

        output_path = self._compose_chapter_video(state, chapter_dict)
        if output_path:
            chapter_dict["output_video"] = output_path

        self._set_chapter_status(state, chapter_id, WorkflowStatus.COMPLETED.value)
        state.processed_chapters = self._count_completed_chapters(state)
        state.current_step = WorkflowStep.COMPOSING
        state.current_scene_id = ""
        state.current_scene_stage = "composing"
        state.progress = self._chapter_progress(state, chapter_index, 1.0)
        self._update_state(state)

    def _compose_chapter_video(self, state: WorkflowState, chapter: Dict) -> Optional[str]:
        """合成单章视频。"""
        from app.services.video_composer import Transition
        import httpx

        chapter_id = chapter["chapter_id"]
        storyboard = state.storyboards.get(chapter_id, {})
        scenes = storyboard.get("scenes", [])

        local_videos: Dict[str, str] = {}
        for scene in scenes:
            scene_id = scene["id"]
            video_url = state.video_tasks.get(scene_id)
            if not video_url:
                continue
            try:
                local_path = Path(self.output_dir) / f"{scene_id}.mp4"
                if not local_path.exists():
                    with httpx.Client(timeout=120.0) as client:
                        resp = client.get(video_url)
                        resp.raise_for_status()
                        local_path.write_bytes(resp.content)
                local_videos[scene_id] = str(local_path)
            except Exception as e:
                print(f"下载视频失败 {scene_id}: {e}")

        video_paths = []
        for scene in scenes:
            local_path = local_videos.get(scene["id"])
            if local_path:
                video_paths.append(local_path)

        if not video_paths:
            return None

        state.current_step = WorkflowStep.COMPOSING
        self._set_chapter_status(state, chapter_id, "composing")
        output_filename = f"{chapter_id}_final.mp4"
        result = self.video_composer.compose_videos(
            video_paths=video_paths,
            output_filename=output_filename,
            transition=Transition(type="fade", duration=0.5)
        )
        if not result.success:
            raise RuntimeError(result.error or f"章节视频合成失败: {chapter_id}")

        if result.output_path not in state.output_videos:
            state.output_videos.append(result.output_path)

        return result.output_path

    def _extract_characters(self, state: WorkflowState) -> Dict[str, str]:
        """提取全局角色设定，并缓存到工作流配置中。"""
        cached = state.config.get("characters")
        if isinstance(cached, dict) and cached:
            return cached

        if not state.config.get("extract_characters", True) or not state.chapters:
            state.config["characters"] = {}
            return {}

        full_content = "\n".join(ch["content"] for ch in state.chapters[:3])
        characters = self.claude_service.extract_characters(full_content)
        state.config["characters"] = characters
        self._update_state(state)
        return characters

    def _build_chapter_entry(self, chapter: Dict) -> Dict:
        """补齐章节运行时状态字段。"""
        entry = dict(chapter)
        entry.setdefault("status", "pending")
        entry.setdefault("scene_count", 0)
        entry.setdefault("completed_scenes", 0)
        entry.setdefault("output_video", "")
        return entry

    def _refresh_scene_totals(self, state: WorkflowState):
        """根据当前分镜刷新场景统计。"""
        state.total_scenes = sum(
            len(storyboard.get("scenes", []))
            for storyboard in state.storyboards.values()
        )
        state.processed_scenes = self._count_completed_scenes(state)

    def _count_completed_scenes(self, state: WorkflowState) -> int:
        return sum(
            1
            for storyboard in state.storyboards.values()
            for scene in storyboard.get("scenes", [])
            if scene.get("video_url")
        )

    def _count_completed_chapters(self, state: WorkflowState) -> int:
        return sum(1 for chapter in state.chapters if chapter.get("status") == WorkflowStatus.COMPLETED.value)

    def _sync_chapter_scene_counts(self, state: WorkflowState, chapter_id: str):
        storyboard = state.storyboards.get(chapter_id, {})
        scenes = storyboard.get("scenes", [])
        for chapter in state.chapters:
            if chapter["chapter_id"] == chapter_id:
                chapter["scene_count"] = len(scenes)
                chapter["completed_scenes"] = sum(1 for scene in scenes if scene.get("video_url"))
                break

    def _set_chapter_status(self, state: WorkflowState, chapter_id: str, status: str):
        for chapter in state.chapters:
            if chapter["chapter_id"] == chapter_id:
                chapter["status"] = status
                break

    def _update_scene_status(self, state: WorkflowState, chapter_id: str, scene_id: str, status: str):
        storyboard = state.storyboards.get(chapter_id, {})
        for scene in storyboard.get("scenes", []):
            if scene["id"] == scene_id:
                scene["status"] = status
                break

    def _update_scene_media(
        self,
        state: WorkflowState,
        chapter_id: str,
        scene_id: str,
        image_url: str = None,
        video_url: str = None,
        status: str = None
    ):
        storyboard = state.storyboards.get(chapter_id, {})
        for scene in storyboard.get("scenes", []):
            if scene["id"] != scene_id:
                continue
            if image_url is not None:
                scene["image_url"] = image_url
            if video_url is not None:
                scene["video_url"] = video_url
            if status:
                scene["status"] = status
            break

    def _chapter_progress(self, state: WorkflowState, chapter_index: int, chapter_fraction: float) -> float:
        total_chapters = max(state.total_chapters or len(state.chapters), 1)
        base = chapter_index / total_chapters
        chapter_weight = 85.0 / total_chapters
        return min(95.0, 10.0 + base * 85.0 + chapter_fraction * chapter_weight)

    # ============ 状态管理 ============

    def _update_state(self, state: WorkflowState):
        """更新状态"""
        state.updated_at = datetime.now().isoformat()
        self._workflows[state.id] = state
        self._save_state(state)

        if self.progress_callback:
            self.progress_callback(state.id, state)

    def _save_state(self, state: WorkflowState):
        """保存状态到文件"""
        state_path = Path(self.output_dir) / f"workflow_{state.id}.json"
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state.to_dict(), f, ensure_ascii=False, indent=2)

    def _load_state(self, workflow_id: str) -> Optional[WorkflowState]:
        """从文件加载状态"""
        state_path = Path(self.output_dir) / f"workflow_{workflow_id}.json"
        if not state_path.exists():
            return None

        with open(state_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        return WorkflowState(
            id=data["id"],
            novel_id=data["novel_id"],
            novel_title=data["novel_title"],
            current_step=WorkflowStep(data["current_step"]),
            status=WorkflowStatus(data["status"]),
            progress=data["progress"],
            total_chapters=data["total_chapters"],
            processed_chapters=data["processed_chapters"],
            total_scenes=data["total_scenes"],
            processed_scenes=data.get("processed_scenes", 0),
            chapters=data.get("chapters", []),
            storyboards=data.get("storyboards", {}),
            image_tasks=data.get("image_tasks", {}),
            video_tasks=data.get("video_tasks", {}),
            output_videos=data.get("output_videos", []),
            current_chapter_id=data.get("current_chapter_id", ""),
            current_scene_id=data.get("current_scene_id", ""),
            current_scene_stage=data.get("current_scene_stage", ""),
            error_message=data.get("error_message", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            config=data.get("config", {})
        )


# 便捷函数
def create_engine(
    output_dir: str = None,
    progress_callback: Callable[[str, WorkflowState], None] = None
) -> WorkflowEngine:
    """创建工作流引擎实例"""
    return WorkflowEngine(output_dir, progress_callback)
