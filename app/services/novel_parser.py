"""
小说解析模块
支持多种章节格式的识别和结构化解析
"""

import re
import json
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
from pathlib import Path


@dataclass
class Chapter:
    """章节数据结构"""
    chapter_id: str
    chapter_number: int
    title: str
    content: str
    word_count: int

    def to_dict(self) -> Dict:
        return asdict(self)


class NovelParser:
    """小说解析器"""

    # 常见章节标题格式
    CHAPTER_PATTERNS = [
        # 中文格式
        r'^第[一二三四五六七八九十百千万零\d]+[章节回卷部篇]',  # 第一章、第1章
        r'^[第][一二三四五六七八九十百千万零\d]+[章节回卷部篇]',  # 同上
        r'^[第][\s]*[一二三四五六七八九十百千万零\d]+[章节回卷部篇]',  # 第 1 章
        # 数字格式
        r'^\d+[\.\、\s]',  # 1. 或 1、或 1 开头
        r'^Chapter\s*\d+',  # Chapter 1 (英文)
        r'^CHAPTER\s*\d+',  # CHAPTER 1 (英文大写)
        # 特殊格式
        r'^[卷第][一二三四五六七八九十百千万零\d]+[章回节]',  # 卷一、第二回
        r'^[壹贰叁肆伍陆柒捌玖拾]+[章节回]',  # 壹章、贰节
    ]

    # 章节分隔符
    SEPARATORS = [
        '\n\n\n',  # 三个换行
        '\n\n',    # 两个换行
        '---',     # 分隔线
        '***',     # 星号分隔
    ]

    def __init__(self, min_chapter_words: int = 50):
        """
        初始化解析器

        Args:
            min_chapter_words: 最小章节字数，用于过滤过短的章节
        """
        self.min_chapter_words = min_chapter_words
        self._compile_patterns()

    def _compile_patterns(self):
        """预编译正则表达式"""
        self._chapter_regex = [
            re.compile(pattern, re.MULTILINE | re.IGNORECASE)
            for pattern in self.CHAPTER_PATTERNS
        ]

    def parse(self, content: str, title: str = None) -> Tuple[List[Chapter], Dict]:
        """
        解析小说内容

        Args:
            content: 小说文本内容
            title: 小说标题（可选）

        Returns:
            Tuple[List[Chapter], Dict]: (章节列表, 元数据)
        """
        # 预处理文本
        content = self._preprocess(content)

        # 检测章节格式并分割
        chapters = self._split_chapters(content)

        # 生成元数据
        metadata = {
            'title': title or '未命名小说',
            'total_chapters': len(chapters),
            'total_words': sum(ch.word_count for ch in chapters),
            'parser_version': '1.0'
        }

        return chapters, metadata

    def parse_file(self, file_path: str, encoding: str = 'utf-8') -> Tuple[List[Chapter], Dict]:
        """
        从文件解析小说

        Args:
            file_path: 文件路径
            encoding: 文件编码

        Returns:
            Tuple[List[Chapter], Dict]: (章节列表, 元数据)
        """
        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        # 尝试多种编码
        encodings = [encoding, 'utf-8', 'gbk', 'gb2312', 'big5']

        content = None
        for enc in encodings:
            try:
                with open(path, 'r', encoding=enc) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue

        if content is None:
            raise ValueError(f"无法解码文件: {file_path}")

        # 从文件名提取标题
        title = path.stem

        return self.parse(content, title)

    def _preprocess(self, content: str) -> str:
        """文本预处理"""
        # 统一换行符
        content = content.replace('\r\n', '\n').replace('\r', '\n')

        # 移除BOM标记
        content = content.lstrip('\ufeff')

        # 移除多余空白（保留段落结构）
        # content = re.sub(r'[ \t]+', ' ', content)

        return content.strip()

    def _split_chapters(self, content: str) -> List[Chapter]:
        """分割章节"""
        chapters = []

        # 尝试匹配章节标题
        matches = self._find_chapter_matches(content)

        if matches:
            # 使用章节标题分割
            chapters = self._split_by_titles(content, matches)
        else:
            # 使用分隔符或长度分割
            chapters = self._split_by_separator(content)

        # 过滤过短的章节
        chapters = [ch for ch in chapters if ch.word_count >= self.min_chapter_words]

        # 重新编号
        for i, ch in enumerate(chapters, 1):
            ch.chapter_number = i
            ch.chapter_id = f"chapter_{i:04d}"

        return chapters

    def _find_chapter_matches(self, content: str) -> List[Tuple[int, str]]:
        """查找所有章节标题匹配"""
        all_matches = []

        for regex in self._chapter_regex:
            for match in regex.finditer(content):
                title = match.group().strip()
                # 避免重复匹配同一位置
                if not any(m[0] == match.start() for m in all_matches):
                    all_matches.append((match.start(), title))

        # 按位置排序
        all_matches.sort(key=lambda x: x[0])

        return all_matches

    def _split_by_titles(self, content: str, matches: List[Tuple[int, str]]) -> List[Chapter]:
        """根据标题位置分割章节"""
        chapters = []

        for i, (pos, title) in enumerate(matches):
            # 章节内容从标题后开始到下一个标题前
            start = pos + len(title)

            if i + 1 < len(matches):
                end = matches[i + 1][0]
            else:
                end = len(content)

            chapter_content = content[start:end].strip()
            title = title.strip()

            if chapter_content:  # 确保有内容
                chapter = Chapter(
                    chapter_id="",  # 后续重新编号
                    chapter_number=i + 1,
                    title=title,
                    content=chapter_content,
                    word_count=len(chapter_content.replace('\n', '').replace(' ', ''))
                )
                chapters.append(chapter)

        return chapters

    def _split_by_separator(self, content: str) -> List[Chapter]:
        """使用分隔符或固定长度分割"""
        chapters = []

        # 尝试使用分隔符
        for sep in self.SEPARATORS:
            if sep in content:
                parts = content.split(sep)
                for i, part in enumerate(parts, 1):
                    part = part.strip()
                    if part and len(part) >= self.min_chapter_words:
                        # 尝试提取标题（第一行）
                        lines = part.split('\n', 1)
                        if len(lines) > 1:
                            title = lines[0][:50]  # 限制标题长度
                            body = lines[1].strip()
                        else:
                            title = f"第{i}部分"
                            body = part

                        chapter = Chapter(
                            chapter_id="",
                            chapter_number=i,
                            title=title,
                            content=body,
                            word_count=len(body.replace('\n', '').replace(' ', ''))
                        )
                        chapters.append(chapter)

                if chapters:
                    return chapters

        # 如果没有分隔符，按固定长度分割
        # 每10000字作为一个章节
        chunk_size = 10000
        for i in range(0, len(content), chunk_size):
            part = content[i:i + chunk_size].strip()
            if part:
                chapter = Chapter(
                    chapter_id="",
                    chapter_number=i // chunk_size + 1,
                    title=f"第{i // chunk_size + 1}部分",
                    content=part,
                    word_count=len(part.replace('\n', '').replace(' ', ''))
                )
                chapters.append(chapter)

        return chapters

    def get_chapter_summary(self, chapter: Chapter, max_length: int = 200) -> str:
        """获取章节摘要"""
        content = chapter.content
        if len(content) <= max_length:
            return content
        return content[:max_length] + "..."


# 便捷函数
def parse_novel(content: str, title: str = None) -> Tuple[List[Chapter], Dict]:
    """解析小说内容的便捷函数"""
    parser = NovelParser()
    return parser.parse(content, title)


def parse_novel_file(file_path: str) -> Tuple[List[Chapter], Dict]:
    """解析小说文件的便捷函数"""
    parser = NovelParser()
    return parser.parse_file(file_path)