import yaml
from pathlib import Path

class Config:
    def __init__(self):
        base_dir = Path(__file__).parent.parent
        config_path = base_dir / "config.local.yaml"
        if not config_path.exists():
            config_path = base_dir / "config.yaml"
        with open(config_path, "r") as f:
            self.data = yaml.safe_load(f)

    @property
    def jimeng_access_key_id(self):
        return self.data.get("jimeng", {}).get("access_key_id", "")

    @property
    def jimeng_secret_access_key(self):
        return self.data.get("jimeng", {}).get("secret_access_key", "")

    @property
    def jimeng_base_url(self):
        return self.data.get("jimeng", {}).get("base_url", "")

    # Claude兼容API配置
    @property
    def claude_api_key(self):
        return self.data.get("claude", {}).get("api_key", "")

    @property
    def claude_base_url(self):
        return self.data.get("claude", {}).get("base_url", "")

    @property
    def claude_model(self):
        return self.data.get("claude", {}).get("model", "glm-5")

    @property
    def upload_dir(self):
        return self.data.get("storage", {}).get("upload_dir", "uploads")

    @property
    def results_dir(self):
        return self.data.get("storage", {}).get("results_dir", "results")

    @property
    def novels_dir(self):
        return self.data.get("storage", {}).get("novels_dir", "novels")

config = Config()
