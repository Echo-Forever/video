from app.utils.storage import Storage
import os

def test_storage_init():
    """测试存储初始化"""
    s = Storage()
    assert s.upload_dir.exists()
    assert s.output_dir.exists()

def test_output_dir():
    """测试输出目录"""
    s = Storage()
    assert "output" in s.get_output_dir()
