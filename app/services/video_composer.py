"""
视频合成服务
使用FFmpeg进行视频拼接、转场效果、字幕添加等
"""

import os
import subprocess
import json
import tempfile
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
from pathlib import Path
import shutil

from app.config import config


@dataclass
class VideoSegment:
    """视频片段"""
    id: str
    source_url: str
    local_path: str = ""
    duration: float = 0.0
    order: int = 0

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Transition:
    """转场效果"""
    type: str  # fade, dissolve, wipe, none
    duration: float = 0.5  # 秒

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class CompositionResult:
    """合成结果"""
    output_path: str
    total_duration: float
    segment_count: int
    success: bool
    error: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


class VideoComposer:
    """视频合成器"""

    # 支持的转场效果
    TRANSITION_TYPES = ["none", "fade", "dissolve", "wipe"]

    def __init__(self, output_dir: str = None):
        """
        初始化视频合成器

        Args:
            output_dir: 输出目录
        """
        self.output_dir = output_dir or config.results_dir
        self.temp_dir = tempfile.gettempdir()
        self._ensure_dirs()
        self._check_ffmpeg()

    def _ensure_dirs(self):
        """确保目录存在"""
        Path(self.output_dir).mkdir(parents=True, exist_ok=True)

    def _check_ffmpeg(self):
        """检查FFmpeg是否可用"""
        try:
            result = subprocess.run(
                ["ffmpeg", "-version"],
                capture_output=True,
                text=True
            )
            if result.returncode == 0:
                print("[VideoComposer] FFmpeg已就绪")
                self.ffmpeg_available = True
            else:
                self.ffmpeg_available = False
        except FileNotFoundError:
            print("[VideoComposer] 警告: FFmpeg未安装，视频合成功能不可用")
            self.ffmpeg_available = False

    def compose_videos(
        self,
        video_paths: List[str],
        output_filename: str,
        transition: Transition = None,
        add_audio: str = None
    ) -> CompositionResult:
        """
        合成多个视频片段

        Args:
            video_paths: 视频文件路径列表
            output_filename: 输出文件名
            transition: 转场效果
            add_audio: 背景音乐路径

        Returns:
            CompositionResult: 合成结果
        """
        if not self.ffmpeg_available:
            return CompositionResult(
                output_path="",
                total_duration=0,
                segment_count=len(video_paths),
                success=False,
                error="FFmpeg未安装"
            )

        if not video_paths:
            return CompositionResult(
                output_path="",
                total_duration=0,
                segment_count=0,
                success=False,
                error="没有视频片段"
            )

        output_path = os.path.join(self.output_dir, output_filename)
        transition = transition or Transition(type="fade", duration=0.5)

        try:
            if len(video_paths) == 1:
                # 单个视频，直接复制
                shutil.copy(video_paths[0], output_path)
                duration = self._get_video_duration(video_paths[0])
                return CompositionResult(
                    output_path=output_path,
                    total_duration=duration,
                    segment_count=1,
                    success=True
                )

            # 多个视频，使用FFmpeg拼接
            if transition.type == "none":
                result = self._concat_simple(video_paths, output_path)
            else:
                result = self._concat_with_transition(
                    video_paths, output_path, transition
                )

            # 添加背景音乐
            if add_audio and os.path.exists(add_audio):
                result = self._add_background_music(
                    result.output_path, add_audio, output_path
                )

            return result

        except Exception as e:
            return CompositionResult(
                output_path="",
                total_duration=0,
                segment_count=len(video_paths),
                success=False,
                error=str(e)
            )

    def _concat_simple(
        self,
        video_paths: List[str],
        output_path: str
    ) -> CompositionResult:
        """
        简单拼接（无转场）

        Args:
            video_paths: 视频路径列表
            output_path: 输出路径

        Returns:
            CompositionResult: 合成结果
        """
        # 创建文件列表
        list_file = os.path.join(self.temp_dir, "concat_list.txt")
        with open(list_file, "w") as f:
            for path in video_paths:
                # 使用绝对路径并转义单引号
                abs_path = os.path.abspath(path).replace("'", "'\\''")
                f.write(f"file '{abs_path}'\n")

        # FFmpeg拼接
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", list_file,
            "-c", "copy",
            output_path
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        # 清理临时文件
        os.remove(list_file)

        if result.returncode != 0:
            raise Exception(f"FFmpeg拼接失败: {result.stderr}")

        total_duration = self._get_video_duration(output_path)

        return CompositionResult(
            output_path=output_path,
            total_duration=total_duration,
            segment_count=len(video_paths),
            success=True
        )

    def _concat_with_transition(
        self,
        video_paths: List[str],
        output_path: str,
        transition: Transition
    ) -> CompositionResult:
        """
        带转场效果的拼接

        Args:
            video_paths: 视频路径列表
            output_path: 输出路径
            transition: 转场效果

        Returns:
            CompositionResult: 合成结果
        """
        # 使用xfade滤镜实现转场
        # 首先获取每个视频的时长
        durations = [self._get_video_duration(p) for p in video_paths]

        # 构建复杂滤镜
        filter_parts = []
        inputs = []

        for i, path in enumerate(video_paths):
            inputs.extend(["-i", path])

        # 构建xfade链
        current_output = "[0:v]"
        offset = durations[0] - transition.duration

        for i in range(1, len(video_paths)):
            next_input = f"[{i}:v]"
            output = f"[v{i}]"

            filter_parts.append(
                f"{current_output}{next_input}xfade=transition={transition.type}:"
                f"duration={transition.duration}:offset={offset:.2f}{output}"
            )

            current_output = output
            offset += durations[i] - transition.duration

        filter_complex = ";".join(filter_parts)

        cmd = [
            "ffmpeg", "-y"
        ] + inputs + [
            "-filter_complex", filter_complex,
            "-map", current_output,
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "23",
            output_path
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            # 如果xfade失败，回退到简单拼接
            print(f"[VideoComposer] xfade失败，使用简单拼接: {result.stderr}")
            return self._concat_simple(video_paths, output_path)

        total_duration = self._get_video_duration(output_path)

        return CompositionResult(
            output_path=output_path,
            total_duration=total_duration,
            segment_count=len(video_paths),
            success=True
        )

    def _add_background_music(
        self,
        video_path: str,
        audio_path: str,
        output_path: str
    ) -> CompositionResult:
        """
        添加背景音乐

        Args:
            video_path: 视频路径
            audio_path: 音频路径
            output_path: 输出路径

        Returns:
            CompositionResult: 合成结果
        """
        temp_output = output_path + ".temp.mp4"

        cmd = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-i", audio_path,
            "-filter_complex", "[1:a]aloop=0:size=2e+09[a];[a]volume=0.3[audio]",
            "-map", "0:v",
            "-map", "[audio]",
            "-c:v", "copy",
            "-c:a", "aac",
            "-shortest",
            temp_output
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"[VideoComposer] 添加背景音乐失败: {result.stderr}")
            # 返回原视频
            duration = self._get_video_duration(video_path)
            return CompositionResult(
                output_path=video_path,
                total_duration=duration,
                segment_count=1,
                success=True,
                error="背景音乐添加失败"
            )

        # 替换原文件
        shutil.move(temp_output, output_path)
        duration = self._get_video_duration(output_path)

        return CompositionResult(
            output_path=output_path,
            total_duration=duration,
            segment_count=1,
            success=True
        )

    def add_subtitles(
        self,
        video_path: str,
        subtitle_path: str,
        output_path: str
    ) -> CompositionResult:
        """
        添加字幕

        Args:
            video_path: 视频路径
            subtitle_path: 字幕文件路径(SRT格式)
            output_path: 输出路径

        Returns:
            CompositionResult: 合成结果
        """
        if not self.ffmpeg_available:
            return CompositionResult(
                output_path="",
                total_duration=0,
                segment_count=1,
                success=False,
                error="FFmpeg未安装"
            )

        # 使用subtitles滤镜
        subtitle_filter = f"subtitles='{subtitle_path}':force_style='FontSize=24,FontName=Noto Sans CJK SC,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,Outline=2'"

        cmd = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-vf", subtitle_filter,
            "-c:a", "copy",
            output_path
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            raise Exception(f"添加字幕失败: {result.stderr}")

        duration = self._get_video_duration(output_path)

        return CompositionResult(
            output_path=output_path,
            total_duration=duration,
            segment_count=1,
            success=True
        )

    def _get_video_duration(self, video_path: str) -> float:
        """
        获取视频时长

        Args:
            video_path: 视频路径

        Returns:
            float: 时长（秒）
        """
        cmd = [
            "ffprobe",
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            video_path
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode == 0:
            data = json.loads(result.stdout)
            return float(data.get("format", {}).get("duration", 0))

        return 0.0

    def create_srt_file(
        self,
        subtitles: List[Dict],
        output_path: str
    ) -> str:
        """
        创建SRT字幕文件

        Args:
            subtitles: 字幕列表 [{"start": 0.0, "end": 10.0, "text": "字幕内容"}]
            output_path: 输出路径

        Returns:
            str: 字幕文件路径
        """
        def format_time(seconds: float) -> str:
            hours = int(seconds // 3600)
            minutes = int((seconds % 3600) // 60)
            secs = int(seconds % 60)
            millis = int((seconds - int(seconds)) * 1000)
            return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

        srt_content = []
        for i, sub in enumerate(subtitles, 1):
            start = format_time(sub.get("start", 0))
            end = format_time(sub.get("end", 10))
            text = sub.get("text", "")

            srt_content.append(f"{i}")
            srt_content.append(f"{start} --> {end}")
            srt_content.append(text)
            srt_content.append("")

        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n".join(srt_content))

        return output_path


# 便捷函数
def create_composer(output_dir: str = None) -> VideoComposer:
    """创建视频合成器实例"""
    return VideoComposer(output_dir)