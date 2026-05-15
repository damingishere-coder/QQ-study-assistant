import json
import re
from pathlib import Path
from typing import Any

from .config import (
    DEFAULT_LOCAL_STATUS,
    DEFAULT_WINDOWS_BASE_URL,
    TASKS_DIR,
    TODAY_SEND_PACKAGES_FILE,
    VIDEOS_DIR,
    WINDOWS_CONFIG_FILE,
)


def sanitize_filename(filename: str) -> str:
    raw_name = Path(filename or "upload.bin").name
    safe_name = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff ]", "_", raw_name)
    return safe_name or "upload.bin"


def task_file_path(task_id: int) -> Path:
    return TASKS_DIR / f"{task_id}.json"


def video_file_path(task_id: int, file_name: str) -> Path:
    safe_name = sanitize_filename(file_name)
    return VIDEOS_DIR / f"{task_id}_{safe_name}"


def normalize_windows_base_url(raw_url: str | None) -> str:
    base_url = (raw_url or DEFAULT_WINDOWS_BASE_URL).strip().rstrip("/")
    return base_url or DEFAULT_WINDOWS_BASE_URL


def load_windows_base_url() -> str:
    if not WINDOWS_CONFIG_FILE.exists():
        return DEFAULT_WINDOWS_BASE_URL

    try:
        with WINDOWS_CONFIG_FILE.open("r", encoding="utf-8") as f:
            config = json.load(f)
    except (json.JSONDecodeError, OSError):
        return DEFAULT_WINDOWS_BASE_URL

    if not isinstance(config, dict):
        return DEFAULT_WINDOWS_BASE_URL
    return normalize_windows_base_url(config.get("windows_base_url"))


def save_windows_base_url(windows_base_url: str) -> str:
    normalized_url = normalize_windows_base_url(windows_base_url)
    with WINDOWS_CONFIG_FILE.open("w", encoding="utf-8") as f:
        json.dump({"windows_base_url": normalized_url}, f, ensure_ascii=False, indent=2)
    return normalized_url


def load_task(task_id: int) -> dict[str, Any]:
    path = task_file_path(task_id)
    if not path.exists():
        raise FileNotFoundError(f"任务不存在: {task_id}")

    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    data.setdefault("local_status", DEFAULT_LOCAL_STATUS)
    return data


def save_task(task_id: int, task_data: dict[str, Any]) -> None:
    path = task_file_path(task_id)
    with path.open("w", encoding="utf-8") as f:
        json.dump(task_data, f, ensure_ascii=False, indent=2)


def list_tasks() -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for task_path in sorted(TASKS_DIR.glob("*.json"), reverse=True):
        try:
            with task_path.open("r", encoding="utf-8") as f:
                task_data = json.load(f)
            task_data.setdefault("local_status", DEFAULT_LOCAL_STATUS)
            tasks.append(task_data)
        except json.JSONDecodeError:
            tasks.append(
                {
                    "task_id": task_path.stem,
                    "customer_name": "无法读取",
                    "qq_number": "-",
                    "video_title": "-",
                    "message_text": "任务 JSON 已损坏，请检查文件。",
                    "mac_video_path": "",
                    "local_status": "异常",
                }
            )

    tasks.sort(
        key=lambda item: (
            str(item.get("task_date", "")),
            int(item.get("task_id", 0)) if str(item.get("task_id", "")).isdigit() else 0,
        ),
        reverse=True,
    )
    return tasks


def _package_sort_key(package: dict[str, Any]) -> tuple[str, int, str]:
    raw_package_id = str(package.get("package_id", ""))
    raw_customer_id = str(package.get("customer_id", ""))
    customer_id = int(raw_customer_id) if raw_customer_id.isdigit() else 0
    return (str(package.get("date") or package.get("task_date") or ""), customer_id, raw_package_id)


def _normalize_video(video_data: Any) -> dict[str, Any]:
    if not isinstance(video_data, dict):
        return {
            "video_id": None,
            "video_title": str(video_data),
            "source_file_path": "",
            "video_library_source": "",
            "display_video_path": "",
        }

    normalized = dict(video_data)
    raw_source = normalized.get("nas_source_file_path") or normalized.get("source_file_path") or ""
    normalized.setdefault("source_file_path", raw_source)
    normalized.setdefault("file_name", Path(str(normalized.get("mac_video_path") or normalized.get("source_file_path") or "")).name)
    normalized["display_video_path"] = str(raw_source or normalized.get("mac_video_path") or "")
    return normalized


def _normalize_package(package_data: dict[str, Any], package_date: str | None = None) -> dict[str, Any]:
    normalized = dict(package_data)
    normalized.setdefault("package_id", normalized.get("task_id"))
    normalized.setdefault("date", package_date or normalized.get("task_date") or "")
    normalized.setdefault("local_status", DEFAULT_LOCAL_STATUS)
    normalized.setdefault("callback_status", "")
    normalized.setdefault("last_callback_error", "")
    normalized.setdefault("qq_send_status", "")
    normalized.setdefault("qq_prepare_status", "")
    normalized.setdefault("final_message_text", normalized.get("message_text") or "")
    normalized.setdefault("manual_confirm_required", True)
    normalized.setdefault("send_mode", "prepare_only")

    videos = normalized.get("videos")
    if not isinstance(videos, list):
        videos = []
    normalized["videos"] = [_normalize_video(video) for video in videos]

    sources = []
    for video in normalized["videos"]:
        source = video.get("video_library_source")
        if source and source not in sources:
            sources.append(source)
    normalized["video_sources_text"] = "、".join(sources) if sources else "未提供来源"
    normalized["video_count"] = len(normalized["videos"])
    try:
        confirmed_count = int(normalized.get("qq_confirmed_file_count") or 0)
    except (TypeError, ValueError):
        confirmed_count = 0
    normalized["qq_confirmed_file_count"] = confirmed_count
    try:
        expected_count = int(normalized.get("qq_expected_file_count") or 0)
    except (TypeError, ValueError):
        expected_count = 0
    normalized["qq_expected_file_count"] = expected_count
    normalized["qq_video_confirmation_incomplete"] = bool(expected_count > 0 and confirmed_count != expected_count)
    normalized["qq_only_one_video_confirmed"] = bool(normalized["video_count"] > 1 and confirmed_count == 1)
    callback_retry_versions = {
        "nas-finder-bulk-v1",
        "nas-file-url-sequential-v1",
        "nas-file-url-sized-batches-v1",
    }
    retryable_send_record = bool(
        normalized.get("qq_auto_send_version") in callback_retry_versions
        or normalized.get("qq_send_status") == "人工确认已发送，回写失败"
    )
    normalized["can_retry_callback"] = bool(
        normalized.get("last_callback_error")
        and retryable_send_record
        and normalized.get("qq_target_confirmed")
        and normalized["video_count"] > 0
        and confirmed_count == normalized["video_count"]
    )
    return normalized


def _video_id_signature(package_data: dict[str, Any]) -> list[str]:
    videos = package_data.get("videos")
    if not isinstance(videos, list):
        return []
    signature = []
    for video in videos:
        if not isinstance(video, dict):
            continue
        signature.append(str(video.get("video_id") or video.get("video_library_id") or video.get("source_file_path") or ""))
    return sorted(signature)


def _is_same_logical_package(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return (
        str(left.get("package_id")) == str(right.get("package_id"))
        and str(left.get("customer_id") or "") == str(right.get("customer_id") or "")
        and str(left.get("qq_number") or "") == str(right.get("qq_number") or "")
        and _video_id_signature(left) == _video_id_signature(right)
    )


def _merge_local_package_state(new_package: dict[str, Any], old_package: dict[str, Any] | None) -> dict[str, Any]:
    if not old_package or not _is_same_logical_package(new_package, old_package):
        return new_package

    state_keys = [
        "local_status",
        "callback_status",
        "last_callback_error",
        "last_callback_attempt_at",
        "last_note",
        "last_sent_at",
        "final_message_text",
        "qq_prepare_status",
        "qq_prepared_at",
        "qq_send_status",
        "qq_send_attempt_at",
        "qq_send_error",
        "resolved_videos",
        "target_qq_number",
        "sender_qq_number",
        "qq_target_confirmed",
        "qq_target_customer_name",
        "qq_target_confirmation_text",
        "qq_target_confirmation_source",
        "qq_auto_send_version",
        "qq_expected_file_count",
        "qq_confirmed_file_count",
        "qq_staging_dir",
        "qq_staging_file_count",
        "qq_staging_files",
        "qq_send_method",
        "qq_source_dirs",
        "qq_selected_file_count",
        "qq_file_batch_max_bytes",
        "qq_video_total_bytes",
        "qq_file_batches",
        "qq_failed_batch_index",
        "qq_failed_file_index",
        "manual_confirm_required",
        "send_mode",
    ]
    for key in state_keys:
        if old_package.get(key):
            new_package[key] = old_package[key]
    return new_package


def _should_keep_local_package(package_data: dict[str, Any], package_date: str | None) -> bool:
    package_day = str(package_data.get("date") or package_data.get("task_date") or "")
    if package_date and package_day and package_day != package_date:
        return False
    return bool(
        package_data.get("local_status") == "已发送"
        or package_data.get("last_callback_error")
        or package_data.get("qq_send_status")
    )


def _load_package_store() -> dict[str, Any]:
    if not TODAY_SEND_PACKAGES_FILE.exists():
        return {"ok": True, "date": "", "packages": [], "last_refresh_error": ""}

    try:
        with TODAY_SEND_PACKAGES_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "date": "",
            "packages": [],
            "last_refresh_error": "今日客户资料包缓存 JSON 已损坏，请点击“刷新今日名单”重新同步。",
        }

    if not isinstance(data, dict):
        return {"ok": False, "date": "", "packages": [], "last_refresh_error": "今日客户资料包缓存格式错误。"}

    packages = data.get("packages")
    if not isinstance(packages, list):
        packages = []
    data["packages"] = packages
    data.setdefault("last_refresh_error", "")
    return data


def save_today_packages(
    packages: list[dict[str, Any]],
    *,
    package_date: str | None,
    windows_base_url: str,
    fetched_at: str,
) -> None:
    old_packages = {
        str(package.get("package_id")): package
        for package in list_today_packages(include_completed=True)
        if package.get("package_id") is not None
    }
    normalized_packages = []
    seen_package_ids: set[str] = set()
    for package in packages:
        normalized = _normalize_package(package, package_date)
        seen_package_ids.add(str(normalized.get("package_id")))
        merged = _merge_local_package_state(normalized, old_packages.get(str(normalized.get("package_id"))))
        normalized_packages.append(merged)
    for package_id, old_package in old_packages.items():
        if package_id in seen_package_ids:
            continue
        if _should_keep_local_package(old_package, package_date):
            normalized_packages.append(_normalize_package(old_package, package_date))
    normalized_packages.sort(key=_package_sort_key)
    payload = {
        "ok": True,
        "date": package_date or "",
        "windows_base_url": normalize_windows_base_url(windows_base_url),
        "fetched_at": fetched_at,
        "last_refresh_error": "",
        "packages": normalized_packages,
    }
    with TODAY_SEND_PACKAGES_FILE.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def save_package_refresh_error(error_message: str, *, windows_base_url: str) -> None:
    data = _load_package_store()
    data["ok"] = False
    data["windows_base_url"] = normalize_windows_base_url(windows_base_url)
    data["last_refresh_error"] = error_message
    with TODAY_SEND_PACKAGES_FILE.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def list_today_packages(*, include_completed: bool = True) -> list[dict[str, Any]]:
    data = _load_package_store()
    packages: list[dict[str, Any]] = []
    for package_data in data.get("packages", []):
        if not isinstance(package_data, dict):
            continue
        package = _normalize_package(package_data, data.get("date") or None)
        if not include_completed and package.get("local_status") == "已发送" and not package.get("last_callback_error"):
            continue
        packages.append(package)
    packages.sort(key=_package_sort_key)
    return packages


def get_today_package_store() -> dict[str, Any]:
    data = _load_package_store()
    data["packages"] = list_today_packages(include_completed=True)
    return data


def load_today_package(package_id: str) -> dict[str, Any]:
    for package in list_today_packages(include_completed=True):
        if str(package.get("package_id")) == str(package_id):
            return package
    raise FileNotFoundError(f"客户资料包不存在: {package_id}")


def save_today_package(package_id: str, updated_package: dict[str, Any]) -> None:
    data = _load_package_store()
    package_found = False
    packages: list[dict[str, Any]] = []

    for package_data in data.get("packages", []):
        if not isinstance(package_data, dict):
            continue
        current_id = str(package_data.get("package_id"))
        if current_id == str(package_id):
            package_found = True
            packages.append(_normalize_package(updated_package, data.get("date") or None))
        else:
            packages.append(_normalize_package(package_data, data.get("date") or None))

    if not package_found:
        raise FileNotFoundError(f"客户资料包不存在: {package_id}")

    packages.sort(key=_package_sort_key)
    data["packages"] = packages
    with TODAY_SEND_PACKAGES_FILE.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def upsert_today_package(package_id: str, updated_package: dict[str, Any]) -> None:
    data = _load_package_store()
    package_date = str(updated_package.get("task_date") or updated_package.get("date") or data.get("date") or "")
    package_found = False
    packages: list[dict[str, Any]] = []

    for package_data in data.get("packages", []):
        if not isinstance(package_data, dict):
            continue
        current_id = str(package_data.get("package_id"))
        if current_id == str(package_id):
            package_found = True
            packages.append(_normalize_package(updated_package, package_date))
        else:
            packages.append(_normalize_package(package_data, data.get("date") or package_date or None))

    if not package_found:
        packages.append(_normalize_package(updated_package, package_date))

    packages.sort(key=_package_sort_key)
    data["ok"] = True
    data["date"] = package_date
    data.setdefault("windows_base_url", load_windows_base_url())
    data.setdefault("fetched_at", "")
    data.setdefault("last_refresh_error", "")
    data["packages"] = packages
    with TODAY_SEND_PACKAGES_FILE.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
