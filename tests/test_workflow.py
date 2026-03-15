from pathlib import Path

from app.services.novel_parser import Chapter
from app.services.storyboard import Scene, Storyboard
from app.services.workflow import WorkflowEngine, WorkflowStatus


class StubParser:
    def parse(self, content, title=None):
        chapters = [
            Chapter("chapter_0001", 1, "第一章", "章节一内容", 120),
            Chapter("chapter_0002", 2, "第二章", "章节二内容", 140),
        ]
        return chapters, {"title": title or "测试小说"}


class StubClaudeService:
    def extract_characters(self, content):
        return {"主角": "黑发，白衬衫"}


class StubStoryboardEngine:
    def __init__(self):
        self.calls = []

    def generate_storyboard(self, chapter, style=None, characters=None, optimize_prompts=True):
        self.calls.append((chapter.chapter_id, style, optimize_prompts, characters))
        chapter_no = chapter.chapter_number
        scene = Scene(
            id=f"{chapter.chapter_id}_scene_001",
            scene_number=1,
            chapter_id=chapter.chapter_id,
            duration=10,
            image_prompt=f"raw image {chapter_no}",
            motion_prompt=f"raw motion {chapter_no}",
            narrative_text=f"旁白 {chapter_no}",
            optimized_image_prompt=f"optimized image {chapter_no}",
            optimized_motion_prompt=f"optimized motion {chapter_no}",
        )
        return Storyboard(
            id=f"storyboard_{chapter.chapter_id}",
            chapter_id=chapter.chapter_id,
            chapter_title=chapter.title,
            scenes=[scene],
            total_duration=10,
            created_at="2026-03-14T00:00:00",
            style=style or "电影风格",
        )


class DummyTask:
    def __init__(self, task_id, task_type, prompt, image_url=None):
        self.id = task_id
        self.task_type = task_type
        self.prompt = prompt
        self.image_url = image_url
        self.result_url = None
        self.error = ""


class StubBatchAPI:
    def __init__(self):
        self.calls = []

    def submit_image_task(self, prompt, task_id=None):
        self.calls.append(("submit_image", task_id, prompt))
        return DummyTask(task_id, "image", prompt)

    def generate_video_for_scene(self, scene_id, image_url, motion_prompt):
        self.calls.append(("submit_video", scene_id, motion_prompt, image_url))
        return DummyTask(f"{scene_id}_video", "video", motion_prompt, image_url)

    def execute_task(self, task):
        self.calls.append((f"execute_{task.task_type}", task.id))
        suffix = "jpg" if task.task_type == "image" else "mp4"
        task.result_url = f"https://example.com/{task.id}.{suffix}"
        return task


class StubWorkflowEngine(WorkflowEngine):
    def _compose_chapter_video(self, state, chapter):
        output_path = Path(self.output_dir) / f"{chapter['chapter_id']}_final.mp4"
        output_path.write_bytes(b"video")
        output_str = str(output_path)
        if output_str not in state.output_videos:
            state.output_videos.append(output_str)
        return output_str


def test_create_workflow_parses_chapters_immediately(tmp_path):
    engine = WorkflowEngine(output_dir=str(tmp_path))
    engine._parser = StubParser()

    state = engine.create_workflow("测试内容", novel_title="测试小说")

    assert state.total_chapters == 2
    assert state.progress == 10.0
    assert state.chapters[0]["status"] == "pending"
    assert state.chapters[1]["title"] == "第二章"


def test_run_workflow_processes_chapters_sequentially(tmp_path):
    engine = StubWorkflowEngine(output_dir=str(tmp_path))
    engine._parser = StubParser()
    engine._claude_service = StubClaudeService()
    engine._storyboard_engine = StubStoryboardEngine()
    engine._batch_api = StubBatchAPI()

    state = engine.create_workflow("测试内容", novel_title="测试小说", style="电影风格")
    final_state = engine.run_workflow(state.id)

    assert final_state.status == WorkflowStatus.COMPLETED
    assert final_state.processed_chapters == 2
    assert final_state.processed_scenes == 2
    assert len(final_state.output_videos) == 2

    assert engine._batch_api.calls == [
        ("submit_image", "chapter_0001_scene_001_image", "电影风格\noptimized image 1"),
        ("execute_image", "chapter_0001_scene_001_image"),
        ("submit_video", "chapter_0001_scene_001", "optimized motion 1", "https://example.com/chapter_0001_scene_001_image.jpg"),
        ("execute_video", "chapter_0001_scene_001_video"),
        ("submit_image", "chapter_0002_scene_001_image", "电影风格\noptimized image 2"),
        ("execute_image", "chapter_0002_scene_001_image"),
        ("submit_video", "chapter_0002_scene_001", "optimized motion 2", "https://example.com/chapter_0002_scene_001_image.jpg"),
        ("execute_video", "chapter_0002_scene_001_video"),
    ]

    assert final_state.chapters[0]["status"] == "completed"
    assert final_state.chapters[0]["completed_scenes"] == 1
    assert final_state.storyboards["chapter_0001"]["scenes"][0]["optimized_image_prompt"] == "optimized image 1"
