from app.config import config

def test_config_loaded():
    """测试配置加载"""
    assert config.jimeng_base_url != ""
    assert config.upload_dir == "uploads"

def test_jimeng_credentials():
    """测试即梦凭证"""
    assert config.jimeng_access_key_id != ""
    assert config.jimeng_secret_access_key != ""
