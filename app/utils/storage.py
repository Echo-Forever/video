import os
from pathlib import Path
from datetime import datetime
from app.config import config

class Storage:
    def __init__(self):
        self.upload_dir = Path(config.upload_dir)
        self.upload_dir.mkdir(parents=True, exist_ok=True)

        # 创建 output 目录用于存放生成的视频
        self.output_dir = self.upload_dir / "output"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def save_image(self, image_data: bytes, session_id: str) -> str:
        """保存图片"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{session_id}_{timestamp}.jpg"
        filepath = self.upload_dir / filename

        with open(filepath, "wb") as f:
            f.write(image_data)

        return str(filepath)

    def save_video(self, video_data: bytes, session_id: str) -> str:
        """保存视频"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{session_id}_{timestamp}.mp4"
        filepath = self.output_dir / filename

        with open(filepath, "wb") as f:
            f.write(video_data)

        return str(filepath)

    def get_file_url(self, filepath: str) -> str:
        """获取文件访问URL"""
        filename = Path(filepath).name
        return f"/uploads/output/{filename}"

    def get_output_dir(self) -> str:
        """获取输出目录路径"""
        return str(self.output_dir)

    def list_files(self, session_id: str = None) -> list:
        """列出文件"""
        files = []
        for f in self.output_dir.iterdir():
            if f.is_file():
                files.append({
                    "name": f.name,
                    "url": self.get_file_url(str(f)),
                    "created": datetime.fromtimestamp(f.stat().st_ctime).isoformat()
                })
        return files

storage = Storage()
