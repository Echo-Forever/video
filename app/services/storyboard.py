"""
分镜生成模块
将小说章节拆分为视频片段，生成图像和视频提示词
"""

import json
import uuid
from typing import List, Dict
from dataclasses import dataclass, asdict
from datetime import datetime

from app.services.novel_parser import Chapter
from app.services.claude_service import ClaudeService, SceneDescription


@dataclass
class Scene:
    """分镜场景"""
    id: str
    scene_number: int
    chapter_id: str
    duration: float  # 秒
    image_prompt: str
    motion_prompt: str
    narrative_text: str
    notes: str = ""
    optimized_image_prompt: str = ""
    optimized_motion_prompt: str = ""
    image_url: str = ""
    video_url: str = ""
    status: str = "pending"  # pending, generating_image, generating_video, completed, failed

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Storyboard:
    """分镜脚本"""
    id: str
    chapter_id: str
    chapter_title: str
    scenes: List[Scene]
    total_duration: float
    created_at: str
    style: str = "电影风格"

    def to_dict(self) -> Dict:
        result = asdict(self)
        result['scenes'] = [s.to_dict() for s in self.scenes]
        return result


class StoryboardEngine:
    """分镜生成引擎"""

    # 默认画面风格
    DEFAULT_STYLE = "电影风格，画面精致，光影自然，色彩饱和度适中"

    # 视频API时长限制（秒）
    VIDEO_DURATION_LIMIT = 10

    def __init__(self, claude_service: ClaudeService = None):
        """
        初始化分镜引擎

        Args:
            claude_service: Claude服务实例
        """
        self.claude_service = claude_service or ClaudeService()

    def generate_storyboard(
        self,
        chapter: Chapter,
        style: str = None,
        characters: Dict[str, str] = None,
        optimize_prompts: bool = True
    ) -> Storyboard:
        """
        为章节生成分镜脚本

        Args:
            chapter: 章节对象
            style: 画面风格
            characters: 角色信息

        Returns:
            Storyboard: 分镜脚本
        """
        style = style or self.DEFAULT_STYLE

        # 使用Claude生成分镜描述
        scene_descriptions = self.claude_service.generate_storyboard(
            chapter_content=chapter.content,
            chapter_title=chapter.title,
            characters=characters,
            style=style
        )

        # 转换为Scene对象
        scenes = []
        for i, desc in enumerate(scene_descriptions, 1):
            scene = Scene(
                id=self._generate_scene_id(chapter.chapter_id, i),
                scene_number=i,
                chapter_id=chapter.chapter_id,
                duration=min(desc.duration, self.VIDEO_DURATION_LIMIT),
                image_prompt=desc.image_prompt,
                motion_prompt=desc.motion_prompt,
                narrative_text=desc.narrative_text,
                notes=desc.notes
            )
            scenes.append(scene)

        # 计算总时长
        total_duration = sum(s.duration for s in scenes)

        storyboard = Storyboard(
            id=self._generate_storyboard_id(chapter.chapter_id),
            chapter_id=chapter.chapter_id,
            chapter_title=chapter.title,
            scenes=scenes,
            total_duration=total_duration,
            created_at=datetime.now().isoformat(),
            style=style
        )

        if optimize_prompts and storyboard.scenes:
            self.optimize_storyboard_prompts(
                storyboard=storyboard,
                chapter=chapter,
                style=style,
                characters=characters
            )

        return storyboard

    def optimize_storyboard_prompts(
        self,
        storyboard: Storyboard,
        chapter: Chapter,
        style: str,
        characters: Dict[str, str] = None
    ) -> Storyboard:
        """为每个分镜生成更适合图像和视频模型的专用提示词。"""
        for scene in storyboard.scenes:
            optimized = self.claude_service.optimize_scene_prompts(
                chapter_title=chapter.title,
                scene=scene.to_dict(),
                style=style,
                characters=characters
            )
            scene.optimized_image_prompt = optimized.get("optimized_image_prompt", scene.image_prompt)
            scene.optimized_motion_prompt = optimized.get("optimized_motion_prompt", scene.motion_prompt)
            scene.narrative_text = optimized.get("narrative_text", scene.narrative_text)
            scene.notes = optimized.get("notes", scene.notes)

        return storyboard

    def generate_storyboards_for_chapters(
        self,
        chapters: List[Chapter],
        style: str = None,
        extract_characters: bool = True
    ) -> List[Storyboard]:
        """
        为多个章节生成分镜脚本

        Args:
            chapters: 章节列表
            style: 画面风格
            extract_characters: 是否从全文提取角色信息

        Returns:
            List[Storyboard]: 分镜脚本列表
        """
        storyboards = []
        characters = {}

        # 如果需要，从全文提取角色
        if extract_characters and chapters:
            full_content = "\n\n".join(ch.content for ch in chapters[:3])  # 使用前3章
            characters = self.claude_service.extract_characters(full_content)

        for chapter in chapters:
            storyboard = self.generate_storyboard(
                chapter=chapter,
                style=style,
                characters=characters
            )
            storyboards.append(storyboard)

        return storyboards

    def refine_scene(
        self,
        scene: Scene,
        feedback: str
    ) -> Scene:
        """
        根据反馈优化场景描述

        Args:
            scene: 原场景
            feedback: 反馈信息

        Returns:
            Scene: 优化后的场景
        """
        messages = [
            {"role": "user", "content": f"""
请根据以下反馈优化场景描述：

原场景信息：
- 图像提示词: {scene.image_prompt}
- 动作描述: {scene.motion_prompt}
- 旁白: {scene.narrative_text}

反馈意见:
{feedback}

请输出优化后的JSON格式：
```json
{{
  "image_prompt": "优化后的图像提示词",
  "motion_prompt": "优化后的动作描述",
  "narrative_text": "优化后的旁白"
}}
```
"""}
        ]

        from app.services.claude_service import Message
        messages = [Message(role="user", content=messages[0]["content"])]

        try:
            response = self.claude_service.chat(messages, max_tokens=2048)

            # 解析响应
            if "```json" in response:
                start = response.find("```json") + 7
                end = response.find("```", start)
                json_str = response[start:end].strip()
            else:
                json_str = response.strip()

            data = json.loads(json_str)

            scene.image_prompt = data.get("image_prompt", scene.image_prompt)
            scene.motion_prompt = data.get("motion_prompt", scene.motion_prompt)
            scene.narrative_text = data.get("narrative_text", scene.narrative_text)

        except Exception as e:
            print(f"优化场景失败: {e}")

        return scene

    def merge_short_scenes(
        self,
        storyboard: Storyboard,
        min_duration: float = 5.0
    ) -> Storyboard:
        """
        合并过短的场景

        Args:
            storyboard: 分镜脚本
            min_duration: 最小时长（秒）

        Returns:
            Storyboard: 处理后的分镜脚本
        """
        merged_scenes = []
        current_scene = None

        for scene in storyboard.scenes:
            if current_scene is None:
                current_scene = scene
            elif current_scene.duration < min_duration:
                # 合并场景
                current_scene = self._merge_two_scenes(current_scene, scene)
            else:
                merged_scenes.append(current_scene)
                current_scene = scene

        if current_scene:
            merged_scenes.append(current_scene)

        # 重新编号
        for i, scene in enumerate(merged_scenes, 1):
            scene.scene_number = i
            scene.id = self._generate_scene_id(storyboard.chapter_id, i)

        storyboard.scenes = merged_scenes
        storyboard.total_duration = sum(s.duration for s in merged_scenes)

        return storyboard

    def split_long_scenes(
        self,
        storyboard: Storyboard,
        max_duration: float = 10.0
    ) -> Storyboard:
        """
        拆分过长的场景

        Args:
            storyboard: 分镜脚本
            max_duration: 最大时长（秒）

        Returns:
            Storyboard: 处理后的分镜脚本
        """
        new_scenes = []

        for scene in storyboard.scenes:
            if scene.duration <= max_duration:
                new_scenes.append(scene)
            else:
                # 拆分场景
                split_scenes = self._split_scene(scene, max_duration)
                new_scenes.extend(split_scenes)

        # 重新编号
        for i, scene in enumerate(new_scenes, 1):
            scene.scene_number = i
            scene.id = self._generate_scene_id(storyboard.chapter_id, i)

        storyboard.scenes = new_scenes
        storyboard.total_duration = sum(s.duration for s in new_scenes)

        return storyboard

    def _merge_two_scenes(self, scene1: Scene, scene2: Scene) -> Scene:
        """合并两个场景"""
        return Scene(
            id=scene1.id,
            scene_number=scene1.scene_number,
            chapter_id=scene1.chapter_id,
            duration=scene1.duration + scene2.duration,
            image_prompt=f"{scene1.image_prompt}，接着{scene2.image_prompt}",
            motion_prompt=f"{scene1.motion_prompt}，然后{scene2.motion_prompt}",
            narrative_text=f"{scene1.narrative_text} {scene2.narrative_text}",
            notes=f"合并场景: {scene1.scene_number} + {scene2.scene_number}"
        )

    def _split_scene(self, scene: Scene, max_duration: float) -> List[Scene]:
        """拆分场景"""
        num_splits = int(scene.duration / max_duration) + 1
        split_duration = scene.duration / num_splits

        scenes = []
        for i in range(num_splits):
            new_scene = Scene(
                id=f"{scene.id}_split_{i+1}",
                scene_number=scene.scene_number,
                chapter_id=scene.chapter_id,
                duration=split_duration,
                image_prompt=f"{scene.image_prompt}（第{i+1}部分）",
                motion_prompt=scene.motion_prompt,
                narrative_text=scene.narrative_text if i == 0 else "",  # 只在第一个场景显示旁白
                notes=f"拆分自场景 {scene.scene_number} 第 {i+1} 部分"
            )
            scenes.append(new_scene)

        return scenes

    def _generate_scene_id(self, chapter_id: str, scene_number: int) -> str:
        """生成场景ID"""
        return f"{chapter_id}_scene_{scene_number:03d}"

    def _generate_storyboard_id(self, chapter_id: str) -> str:
        """生成分镜ID"""
        return f"storyboard_{chapter_id}_{uuid.uuid4().hex[:8]}"


# 便捷函数
def create_engine(claude_service: ClaudeService = None) -> StoryboardEngine:
    """创建分镜引擎实例"""
    return StoryboardEngine(claude_service)
