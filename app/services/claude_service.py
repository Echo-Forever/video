"""
Claude兼容API服务
支持自定义base_url的Anthropic兼容API (如阿里云DashScope)
"""

import json
import httpx
from typing import List, Dict, Optional, Generator, Any
from dataclasses import dataclass, asdict
from app.config import config


@dataclass
class Message:
    """消息结构"""
    role: str  # user, assistant, system
    content: str

    def to_dict(self) -> Dict:
        return {"role": self.role, "content": self.content}


@dataclass
class SceneDescription:
    """分镜描述结构"""
    scene_id: int
    duration: float  # 秒
    image_prompt: str  # 图像生成提示词
    motion_prompt: str  # 动作描述
    narrative_text: str  # 旁白文本
    notes: str = ""  # 备注信息

    def to_dict(self) -> Dict:
        return asdict(self)


class ClaudeService:
    """Claude兼容API服务"""

    def __init__(
        self,
        api_key: str = None,
        base_url: str = None,
        model: str = None
    ):
        """
        初始化服务

        Args:
            api_key: API密钥
            base_url: API基础URL
            model: 模型名称
        """
        self.api_key = api_key or config.claude_api_key
        self.base_url = base_url or config.claude_base_url
        self.model = model or config.claude_model

        # 确保base_url格式正确
        if self.base_url.endswith('/'):
            self.base_url = self.base_url.rstrip('/')

        # 构建完整的API端点
        self.api_endpoint = f"{self.base_url}/v1/messages"

    def _get_headers(self) -> Dict[str, str]:
        """获取请求头"""
        return {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01"
        }

    def _extract_json_payload(self, response: str) -> Dict[str, Any]:
        """从模型响应中提取 JSON 数据。"""
        if "```json" in response:
            start = response.find("```json") + 7
            end = response.find("```", start)
            json_str = response[start:end].strip()
        elif "```" in response:
            start = response.find("```") + 3
            end = response.find("```", start)
            json_str = response[start:end].strip()
        else:
            json_str = response.strip()

        return json.loads(json_str)

    def chat(
        self,
        messages: List[Message],
        system: str = None,
        max_tokens: int = 4096,
        temperature: float = 0.7
    ) -> str:
        """
        发送聊天请求

        Args:
            messages: 消息列表
            system: 系统提示
            max_tokens: 最大token数
            temperature: 温度参数

        Returns:
            str: 模型响应内容
        """
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [m.to_dict() for m in messages]
        }

        if system:
            payload["system"] = system

        with httpx.Client(timeout=120.0) as client:
            response = client.post(
                self.api_endpoint,
                headers=self._get_headers(),
                json=payload
            )
            response.raise_for_status()
            result = response.json()

        # 提取响应内容
        content = result.get("content", [])
        if content and isinstance(content, list):
            return content[0].get("text", "")

        return ""

    def chat_stream(
        self,
        messages: List[Message],
        system: str = None,
        max_tokens: int = 4096,
        temperature: float = 0.7
    ) -> Generator[str, None, None]:
        """
        流式聊天请求

        Args:
            messages: 消息列表
            system: 系统提示
            max_tokens: 最大token数
            temperature: 温度参数

        Yields:
            str: 流式响应内容块
        """
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [m.to_dict() for m in messages],
            "stream": True
        }

        if system:
            payload["system"] = system

        with httpx.Client(timeout=120.0) as client:
            with client.stream(
                "POST",
                self.api_endpoint,
                headers=self._get_headers(),
                json=payload
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            data = json.loads(data_str)
                            if data.get("type") == "content_block_delta":
                                delta = data.get("delta", {})
                                text = delta.get("text", "")
                                if text:
                                    yield text
                        except json.JSONDecodeError:
                            continue

    def generate_storyboard(
        self,
        chapter_content: str,
        chapter_title: str,
        characters: Dict[str, str] = None,
        style: str = "电影风格，画面精致，光影自然"
    ) -> List[SceneDescription]:
        """
        生成章节的分镜描述

        Args:
            chapter_content: 章节内容
            chapter_title: 章节标题
            characters: 角色信息字典 {角色名: 外貌描述}
            style: 画面风格描述

        Returns:
            List[SceneDescription]: 分镜描述列表
        """
        system_prompt = self._get_storyboard_system_prompt()
        user_prompt = self._build_storyboard_user_prompt(
            chapter_content,
            chapter_title,
            characters,
            style
        )

        messages = [Message(role="user", content=user_prompt)]

        try:
            response = self.chat(messages, system=system_prompt, max_tokens=8192)
            return self._parse_storyboard_response(response)
        except Exception as e:
            print(f"生成分镜失败: {e}")
            return []

    def _get_storyboard_system_prompt(self) -> str:
        """获取分镜生成的系统提示"""
        return """你是一位专业的影视分镜师，擅长将小说文本转换为精确的视觉分镜描述。

你的任务是将输入的小说片段拆分为约10秒一个的视频镜头，并为每个镜头生成：
1. **image_prompt**: 用于AI图像生成的详细提示词，描述画面的静态构图
2. **motion_prompt**: 用于AI视频生成的动作描述，描述画面中的动态元素
3. **narrative_text**: 旁白或字幕文本
4. **duration**: 建议时长（秒），通常为10秒

## 输出格式
请严格按照以下JSON格式输出，不要添加任何其他文字：

```json
{
  "scenes": [
    {
      "scene_id": 1,
      "duration": 10,
      "image_prompt": "详细的画面描述，包括场景、人物、构图、光线、色彩等",
      "motion_prompt": "画面中的动态描述，如人物动作、镜头运动、环境变化等",
      "narrative_text": "旁白或对话文本",
      "notes": "注意事项（如角色一致性、特殊效果等）"
    }
  ]
}
```

## 关键原则
1. **连贯性**: 确保相邻镜头之间视觉连贯，避免跳跃
2. **角色一致**: 如果提供了角色信息，确保每个镜头中角色的外貌描述一致
3. **画面质量**: 使用高质量、具体的视觉描述词汇
4. **动作自然**: 动作描述要自然流畅，符合物理规律
5. **时长控制**: 每个镜头约10秒，复杂场景可以拆分为多个镜头
6. **覆盖完整**: 确保原文的所有重要情节都有对应的镜头"""

    def _build_storyboard_user_prompt(
        self,
        chapter_content: str,
        chapter_title: str,
        characters: Dict[str, str],
        style: str
    ) -> str:
        """构建分镜生成的用户提示"""
        prompt_parts = [f"## 章节标题\n{chapter_title}\n"]

        if characters:
            prompt_parts.append("## 角色信息")
            for name, desc in characters.items():
                prompt_parts.append(f"- {name}: {desc}")
            prompt_parts.append("")

        prompt_parts.append(f"## 画面风格\n{style}\n")
        prompt_parts.append("## 章节内容")
        prompt_parts.append(chapter_content)

        return "\n".join(prompt_parts)

    def _parse_storyboard_response(self, response: str) -> List[SceneDescription]:
        """解析分镜响应"""
        scenes = []

        # 尝试提取JSON部分
        try:
            data = self._extract_json_payload(response)

            for scene_data in data.get("scenes", []):
                scene = SceneDescription(
                    scene_id=scene_data.get("scene_id", len(scenes) + 1),
                    duration=scene_data.get("duration", 10.0),
                    image_prompt=scene_data.get("image_prompt", ""),
                    motion_prompt=scene_data.get("motion_prompt", ""),
                    narrative_text=scene_data.get("narrative_text", ""),
                    notes=scene_data.get("notes", "")
                )
                scenes.append(scene)

        except json.JSONDecodeError as e:
            print(f"JSON解析失败: {e}")
            print(f"原始响应: {response[:500]}")

        return scenes

    def extract_characters(self, content: str) -> Dict[str, str]:
        """
        从小说内容中提取角色信息

        Args:
            content: 小说内容

        Returns:
            Dict[str, str]: 角色名 -> 外貌描述
        """
        system_prompt = """你是一位专业的文学分析专家。请从给定的小说片段中提取主要角色的信息。

输出JSON格式：
```json
{
  "characters": {
    "角色名": "外貌描述，包括性别、年龄、发型、服装特点等",
    "主角小明": "年轻男性，黑发短发，身穿蓝色校服，身材中等"
  }
}
```

只提取有明确外貌描述的主要角色，不要猜测。"""

        messages = [Message(role="user", content=f"请从以下小说内容中提取角色信息：\n\n{content}")]

        try:
            response = self.chat(messages, system=system_prompt, max_tokens=2048)
            data = self._extract_json_payload(response)
            return data.get("characters", {})

        except Exception as e:
            print(f"提取角色失败: {e}")
            return {}

    def optimize_scene_prompts(
        self,
        chapter_title: str,
        scene: Dict[str, Any],
        style: str,
        characters: Optional[Dict[str, str]] = None
    ) -> Dict[str, str]:
        """
        使用专门的提示词优化分镜，输出更适合图像/视频模型的提示。
        """
        system_prompt = """你是一位专门服务于图生视频链路的提示词优化师。

你的目标是把一个分镜镜头拆成更适合生产的两类提示词：
1. optimized_image_prompt: 专注静态画面构图、人物一致性、镜头语言、光线和材质
2. optimized_motion_prompt: 专注视频中的动作、镜头运动、节奏和时序

要求：
- 保留原剧情，不新增剧情设定
- 明确角色外观一致性
- 避免抽象描述，尽量视觉化
- image prompt 和 motion prompt 各自职责清晰，不重复堆砌
- 输出严格为 JSON

输出格式：
```json
{
  "optimized_image_prompt": "优化后的图像提示词",
  "optimized_motion_prompt": "优化后的视频动作提示词",
  "narrative_text": "润色后的旁白文本",
  "notes": "补充约束或连续性要求"
}
```"""

        prompt_parts = [
            f"## 章节标题\n{chapter_title}",
            f"## 画面风格\n{style}",
            f"## 原始图像提示词\n{scene.get('image_prompt', '')}",
            f"## 原始动作提示词\n{scene.get('motion_prompt', '')}",
            f"## 原始旁白\n{scene.get('narrative_text', '')}",
            f"## 时长\n{scene.get('duration', 10)} 秒",
        ]

        if characters:
            prompt_parts.append("## 角色设定")
            for name, desc in characters.items():
                prompt_parts.append(f"- {name}: {desc}")

        messages = [Message(role="user", content="\n".join(prompt_parts))]

        try:
            response = self.chat(messages, system=system_prompt, max_tokens=2048, temperature=0.4)
            data = self._extract_json_payload(response)
            return {
                "optimized_image_prompt": data.get("optimized_image_prompt", scene.get("image_prompt", "")),
                "optimized_motion_prompt": data.get("optimized_motion_prompt", scene.get("motion_prompt", "")),
                "narrative_text": data.get("narrative_text", scene.get("narrative_text", "")),
                "notes": data.get("notes", scene.get("notes", "")),
            }
        except Exception as e:
            print(f"优化分镜提示词失败: {e}")
            return {
                "optimized_image_prompt": scene.get("image_prompt", ""),
                "optimized_motion_prompt": scene.get("motion_prompt", ""),
                "narrative_text": scene.get("narrative_text", ""),
                "notes": scene.get("notes", ""),
            }


# 便捷函数
def create_service() -> ClaudeService:
    """创建Claude服务实例"""
    return ClaudeService()
