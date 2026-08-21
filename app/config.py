import os
from pathlib import Path


def _env_value(name: str, default: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def _env_path(name: str, default: Path) -> Path:
    return Path(_env_value(name, str(default))).expanduser()


APP_NAME = "mac_qq_sender"
APP_VERSION = "1.1"
APP_ROOT = _env_path("QQ_ASSISTANT_APP_ROOT", Path.home() / "QQStudyAssistantMac")
INBOX_DIR = _env_path("QQ_ASSISTANT_INBOX_DIR", APP_ROOT / "inbox")
TASKS_DIR = _env_path("QQ_ASSISTANT_TASKS_DIR", INBOX_DIR / "tasks")
VIDEOS_DIR = _env_path("QQ_ASSISTANT_VIDEOS_DIR", INBOX_DIR / "videos")
SEND_PACKAGES_DIR = _env_path("QQ_ASSISTANT_SEND_PACKAGES_DIR", INBOX_DIR / "send_packages")
PACKAGE_STAGING_DIR = _env_path("QQ_ASSISTANT_PACKAGE_STAGING_DIR", SEND_PACKAGES_DIR / "staging")
QQ_SEND_LOG_FILE = _env_path("QQ_ASSISTANT_QQ_SEND_LOG_FILE", SEND_PACKAGES_DIR / "qq_send.log")
TODAY_SEND_PACKAGES_FILE = _env_path("QQ_ASSISTANT_TODAY_SEND_PACKAGES_FILE", SEND_PACKAGES_DIR / "today_send_packages.json")
WINDOWS_CONFIG_FILE = _env_path("QQ_ASSISTANT_WINDOWS_CONFIG_FILE", APP_ROOT / "windows_config.json")
TEMPLATES_DIR = _env_path("QQ_ASSISTANT_TEMPLATES_DIR", APP_ROOT / "app" / "templates")
STATIC_DIR = _env_path("QQ_ASSISTANT_STATIC_DIR", APP_ROOT / "app" / "static")

ALLOWED_RESULT_STATUS = {"已发送", "失败", "跳过"}
DEFAULT_LOCAL_STATUS = "待发送"
DEFAULT_WINDOWS_BASE_URL = _env_value("QQ_ASSISTANT_WINDOWS_BASE_URL", "http://192.168.1.25:8765")
DEFAULT_SENDER_QQ_NUMBER = _env_value("QQ_ASSISTANT_DEFAULT_SENDER_QQ_NUMBER", "3769018317")
DEFAULT_TARGET_QQ_NUMBER = _env_value("QQ_ASSISTANT_DEFAULT_TARGET_QQ_NUMBER", "1057850460")
DEFAULT_NAS_UNC_PATH = _env_value(
    "QQ_ASSISTANT_DEFAULT_NAS_UNC_PATH",
    r"\\MiaoMiaoBox\摇杆驱动装置\新2025\1 - 25年3月之前\167267171693473496.MP4",
)
DEFAULT_NAS_MOUNT_NAME = _env_value("QQ_ASSISTANT_DEFAULT_NAS_MOUNT_NAME", "摇杆驱动装置")


def ensure_directories() -> None:
    for path in (
        APP_ROOT,
        INBOX_DIR,
        TASKS_DIR,
        VIDEOS_DIR,
        SEND_PACKAGES_DIR,
        PACKAGE_STAGING_DIR,
        STATIC_DIR,
        TEMPLATES_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)
