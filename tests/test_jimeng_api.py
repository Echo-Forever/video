import pytest
from app.api.jimeng import JimengAPI

def test_api_structure():
    """测试API类结构"""
    api = JimengAPI()
    assert hasattr(api, "generate_image")
    assert hasattr(api, "generate_video")
    assert hasattr(api, "wait_for_completion")
    assert hasattr(api, "get_task_result")

def test_credentials_loaded():
    """测试凭证加载"""
    api = JimengAPI()
    assert api.access_key_id != ""
    assert api.secret_access_key != ""
    assert api.base_url != ""
