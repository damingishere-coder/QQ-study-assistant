import subprocess
import time
import unicodedata
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace
from pathlib import Path
from typing import Any


class QQAutomationError(RuntimeError):
    def __init__(self, message: str, **details: Any):
        super().__init__(message)
        self.details = details


try:
    import objc
    import AppKit
    import pyautogui
    import pyperclip
    import Quartz

    MACOS_AUTOMATION_IMPORT_ERROR: Exception | None = None
except Exception as exc:
    objc = None
    AppKit = None
    Quartz = None
    MACOS_AUTOMATION_IMPORT_ERROR = exc

    def _missing_macos_dependency(*_args: Any, **_kwargs: Any) -> None:
        raise QQAutomationError(_macos_automation_unavailable_message())

    pyautogui = SimpleNamespace(
        hotkey=_missing_macos_dependency,
        click=_missing_macos_dependency,
        press=_missing_macos_dependency,
        doubleClick=_missing_macos_dependency,
    )
    pyperclip = SimpleNamespace(copy=_missing_macos_dependency)

from .config import (
    DEFAULT_NAS_MOUNT_NAME,
    DEFAULT_NAS_UNC_PATH,
    DEFAULT_SENDER_QQ_NUMBER,
    DEFAULT_TARGET_QQ_NUMBER,
    PACKAGE_STAGING_DIR,
    QQ_SEND_LOG_FILE,
)


def _macos_automation_unavailable_message() -> str:
    if MACOS_AUTOMATION_IMPORT_ERROR is None:
        return ""
    return (
        "当前运行环境缺少 macOS QQ 自动化依赖，无法真实操作 QQ。"
        "Docker 容器可用于启动 Web/API、健康检查和查看资料包；真实 QQ 发送请使用 Mac 本地启动方式。"
    )


def _require_macos_automation() -> None:
    if MACOS_AUTOMATION_IMPORT_ERROR is None:
        return
    raise QQAutomationError(
        _macos_automation_unavailable_message(),
        missing_dependency=str(MACOS_AUTOMATION_IMPORT_ERROR),
    )


LONGMAO_VPN_APP_NAME = "龙猫云机场"
LONGMAO_VPN_APP_PROCESS_MARKER = "/Applications/龙猫云机场.app/Contents/MacOS/龙猫云机场"
LONGMAO_VPN_CORE_PROCESS_MARKER = "net.lm.clients/clash"
LONGMAO_VPN_PROCESS_MARKERS = (
    "/Applications/龙猫云机场.app/",
    LONGMAO_VPN_CORE_PROCESS_MARKER,
)
QQ_SEARCH_RESULT_CLICK_Y_OFFSET = 32
QQ_SEARCH_RESULT_MIN_Y_FROM_WINDOW_TOP = 100
QQ_SEARCH_RESULT_CARD_CLICK_X_FROM_WINDOW_LEFT = 135
LONGMAO_POWER_BUTTON_X_RATIO = 0.554
LONGMAO_POWER_BUTTON_Y_FROM_WINDOW_BOTTOM = 86
QQ_FILE_SEND_ERROR_MARKERS = ("闪送", "发送异常", "发送失败", "重新发送")
QQ_FILE_SEND_FLASH_MARKERS = ("闪传", "闪传发送", "文件总大小超过", "转为闪传", "闪送")
QQ_FILE_BATCH_MAX_BYTES = 1_900_000_000
QQ_SEND_METHOD_NAS_FINDER_BULK = "nas-finder-bulk-v1"
QQ_SEND_METHOD_NAS_FILE_URL_SEQUENTIAL = "nas-file-url-sequential-v1"
QQ_SEND_METHOD_NAS_FILE_URL_SIZED_BATCHES = "nas-file-url-sized-batches-v1"
QQ_PREPARE_METHOD_NAS_FILE_URL_SIZED_BATCHES = "prepare-only-nas-file-url-sized-batches-v1"


def resolve_video_path(task_data: dict[str, Any]) -> Path:
    raw_source = task_data.get("nas_source_file_path") or task_data.get("source_file_path") or DEFAULT_NAS_UNC_PATH
    if isinstance(raw_source, str) and raw_source.startswith("\\\\"):
        nas_path = _resolve_unc_path(raw_source)
        if nas_path.exists():
            return nas_path

    if raw_source:
        source_path = Path(raw_source)
        if source_path.exists():
            return source_path

    for key in ("resolved_video_path", "mac_video_path"):
        raw_path = task_data.get(key)
        if raw_path and Path(raw_path).exists():
            return Path(raw_path)

    if isinstance(raw_source, str) and raw_source.startswith("\\\\"):
        return _resolve_unc_path(raw_source)

    raise QQAutomationError("任务缺少可发送的视频路径")


def resolve_package_video_path(video_data: dict[str, Any]) -> Path:
    return resolve_video_path(video_data)


def display_video_path(task_data: dict[str, Any]) -> str:
    raw_source = task_data.get("nas_source_file_path") or task_data.get("source_file_path")
    if isinstance(raw_source, str) and raw_source.startswith("\\\\"):
        return str(_resolve_unc_path(raw_source))
    if raw_source:
        return str(raw_source)
    return str(task_data.get("resolved_video_path") or task_data.get("mac_video_path") or "")


def _resolve_unc_path(unc_path: str) -> Path:
    parts = [part for part in unc_path.strip("\\").split("\\") if part]
    if len(parts) < 3:
        raise QQAutomationError(f"无法解析 NAS 路径: {unc_path}")

    share_name = parts[1] or DEFAULT_NAS_MOUNT_NAME
    return Path("/Volumes") / share_name / Path(*parts[2:])


def ensure_video_exists(video_path: Path) -> None:
    if not video_path.exists():
        raise QQAutomationError(
            f"视频文件不存在: {video_path}。请先在 Finder 挂载 smb://MiaoMiaoBox/{DEFAULT_NAS_MOUNT_NAME}"
        )
    if not video_path.is_file():
        raise QQAutomationError(f"视频路径不是文件: {video_path}")


def activate_qq() -> None:
    _require_macos_automation()
    subprocess.run(["open", "-a", "QQ"], check=True)
    time.sleep(1.2)


def prepare_qq_message(task_data: dict[str, Any], final_message_text: str) -> dict[str, Any]:
    video_path = resolve_video_path(task_data)
    ensure_video_exists(video_path)
    target_qq_number = str(task_data.get("target_qq_number") or task_data.get("qq_number") or DEFAULT_TARGET_QQ_NUMBER)
    customer_name = str(task_data.get("customer_name") or "").strip()
    sender_qq_number = str(task_data.get("sender_qq_number") or DEFAULT_SENDER_QQ_NUMBER)
    package_id = str(task_data.get("task_id") or "")

    _write_qq_send_log(package_id, "prepare_single_start", target_qq_number=target_qq_number, expected_file_count=1)
    activate_qq()
    target_confirmation = _open_and_confirm_target_contact(target_qq_number, customer_name=customer_name, package_id=package_id)
    attach_result = _attach_files([video_path], package_id=package_id)

    return {
        "sender_qq_number": sender_qq_number,
        "target_qq_number": target_confirmation["target_qq_number"],
        "resolved_video_path": str(video_path),
        "qq_target_confirmed": target_confirmation["qq_target_confirmed"],
        "qq_target_customer_name": target_confirmation["qq_target_customer_name"],
        "qq_target_confirmation_text": target_confirmation["qq_target_confirmation_text"],
        "qq_target_confirmation_source": target_confirmation["qq_target_confirmation_source"],
        "qq_expected_file_count": 1,
        "qq_confirmed_file_count": attach_result["qq_confirmed_file_count"],
        "qq_staging_dir": attach_result["qq_staging_dir"],
        "qq_staging_file_count": attach_result["qq_staging_file_count"],
    }


def prepare_qq_package(package_data: dict[str, Any], final_message_text: str) -> dict[str, Any]:
    prepared = _resolve_package_videos(package_data)
    target_qq_number = str(package_data.get("target_qq_number") or package_data.get("qq_number") or DEFAULT_TARGET_QQ_NUMBER)
    customer_name = str(package_data.get("customer_name") or "").strip()
    sender_qq_number = str(package_data.get("sender_qq_number") or DEFAULT_SENDER_QQ_NUMBER)
    package_id = str(package_data.get("package_id") or "")

    _write_qq_send_log(package_id, "prepare_package_start", target_qq_number=target_qq_number, expected_file_count=len(prepared))
    activate_qq()
    target_confirmation = _open_and_confirm_target_contact(target_qq_number, customer_name=customer_name, package_id=package_id)
    attach_result = _attach_files([Path(video["resolved_video_path"]) for video in prepared], package_id=package_id)
    prepared = _with_staging_paths(prepared, attach_result["qq_staging_files"])

    return {
        "sender_qq_number": sender_qq_number,
        "target_qq_number": target_confirmation["target_qq_number"],
        "qq_target_confirmed": target_confirmation["qq_target_confirmed"],
        "qq_target_customer_name": target_confirmation["qq_target_customer_name"],
        "qq_target_confirmation_text": target_confirmation["qq_target_confirmation_text"],
        "qq_target_confirmation_source": target_confirmation["qq_target_confirmation_source"],
        "resolved_videos": prepared,
        "qq_expected_file_count": len(prepared),
        "qq_confirmed_file_count": attach_result["qq_confirmed_file_count"],
        "qq_staging_dir": attach_result["qq_staging_dir"],
        "qq_staging_file_count": attach_result["qq_staging_file_count"],
    }


def prepare_qq_package_for_manual_send(package_data: dict[str, Any], final_message_text: str) -> dict[str, Any]:
    resolved_videos = _resolve_package_videos(package_data)
    video_paths = [Path(video["resolved_video_path"]) for video in resolved_videos]
    target_qq_number = str(package_data.get("target_qq_number") or package_data.get("qq_number") or DEFAULT_TARGET_QQ_NUMBER)
    customer_name = str(package_data.get("customer_name") or "").strip()
    sender_qq_number = str(package_data.get("sender_qq_number") or DEFAULT_SENDER_QQ_NUMBER)
    package_id = str(package_data.get("package_id") or "")
    send_method = QQ_PREPARE_METHOD_NAS_FILE_URL_SIZED_BATCHES

    _write_qq_send_log(package_id, "manual_prepare_package_start", target_qq_number=target_qq_number, expected_file_count=len(resolved_videos))
    activate_qq()
    target_confirmation = _open_and_confirm_target_contact(target_qq_number, customer_name=customer_name, package_id=package_id)
    attach_result = _prepare_files_via_chat_box_sized_batches(video_paths, package_id=package_id)
    _paste_text(final_message_text)
    _write_qq_send_log(
        package_id,
        "manual_prepare_package_complete",
        target_qq_number=target_confirmation["target_qq_number"],
        expected_file_count=len(resolved_videos),
        confirmed_file_count=attach_result["qq_confirmed_file_count"],
    )

    return {
        "sender_qq_number": sender_qq_number,
        "target_qq_number": target_confirmation["target_qq_number"],
        "qq_target_confirmed": target_confirmation["qq_target_confirmed"],
        "qq_target_customer_name": target_confirmation["qq_target_customer_name"],
        "qq_target_confirmation_text": target_confirmation["qq_target_confirmation_text"],
        "qq_target_confirmation_source": target_confirmation["qq_target_confirmation_source"],
        "resolved_videos": resolved_videos,
        "sent_video_ids": _ids_from_resolved_videos(resolved_videos, "video_id"),
        "task_ids": _ids_from_resolved_videos(resolved_videos, "task_id"),
        "qq_send_status": "待人工发送",
        "qq_send_method": send_method,
        "qq_expected_file_count": len(resolved_videos),
        "qq_confirmed_file_count": attach_result["qq_confirmed_file_count"],
        "qq_source_dirs": attach_result["qq_source_dirs"],
        "qq_selected_file_count": attach_result["qq_selected_file_count"],
        "qq_file_batch_max_bytes": attach_result.get("qq_file_batch_max_bytes"),
        "qq_video_total_bytes": attach_result.get("qq_video_total_bytes"),
        "qq_file_batches": attach_result.get("qq_file_batches", []),
        "manual_confirm_required": True,
        "send_mode": "prepare_only",
    }


def prepare_and_send_qq_package(
    package_data: dict[str, Any],
    final_message_text: str,
    *,
    manage_vpn: bool = True,
) -> dict[str, Any]:
    return _prepare_and_send_qq_package_legacy(package_data, final_message_text, manage_vpn=manage_vpn)


def _prepare_and_send_qq_package_legacy(
    package_data: dict[str, Any],
    final_message_text: str,
    *,
    manage_vpn: bool = True,
) -> dict[str, Any]:
    resolved_videos = _resolve_package_videos(package_data)
    target_qq_number = str(package_data.get("target_qq_number") or package_data.get("qq_number") or DEFAULT_TARGET_QQ_NUMBER)
    customer_name = str(package_data.get("customer_name") or "").strip()
    sender_qq_number = str(package_data.get("sender_qq_number") or DEFAULT_SENDER_QQ_NUMBER)
    package_id = str(package_data.get("package_id") or "")

    _write_qq_send_log(package_id, "send_package_start", target_qq_number=target_qq_number, expected_file_count=len(resolved_videos))
    vpn_guard = _longmao_vpn_disabled_for_qq_send(package_id) if manage_vpn else nullcontext()
    with vpn_guard:
        activate_qq()
        target_confirmation = _open_and_confirm_target_contact(target_qq_number, customer_name=customer_name, package_id=package_id)
        attach_result = _send_files_via_chat_box_sized_batches(
            [Path(video["resolved_video_path"]) for video in resolved_videos],
            package_id=package_id,
        )
        _paste_text(final_message_text)
        _send_prepared_message_now()
    _write_qq_send_log(
        package_id,
        "send_package_complete",
        target_qq_number=target_confirmation["target_qq_number"],
        expected_file_count=len(resolved_videos),
        confirmed_file_count=attach_result["qq_confirmed_file_count"],
    )

    return {
        "sender_qq_number": sender_qq_number,
        "target_qq_number": target_confirmation["target_qq_number"],
        "qq_target_confirmed": target_confirmation["qq_target_confirmed"],
        "qq_target_customer_name": target_confirmation["qq_target_customer_name"],
        "qq_target_confirmation_text": target_confirmation["qq_target_confirmation_text"],
        "qq_target_confirmation_source": target_confirmation["qq_target_confirmation_source"],
        "resolved_videos": resolved_videos,
        "sent_video_ids": _ids_from_resolved_videos(resolved_videos, "video_id"),
        "task_ids": _ids_from_resolved_videos(resolved_videos, "task_id"),
        "qq_send_status": "已发送",
        "qq_send_method": attach_result["qq_send_method"],
        "qq_expected_file_count": len(resolved_videos),
        "qq_confirmed_file_count": attach_result["qq_confirmed_file_count"],
        "qq_source_dirs": attach_result["qq_source_dirs"],
        "qq_selected_file_count": attach_result["qq_selected_file_count"],
        "qq_file_batch_max_bytes": attach_result.get("qq_file_batch_max_bytes"),
        "qq_video_total_bytes": attach_result.get("qq_video_total_bytes"),
        "qq_file_batches": attach_result.get("qq_file_batches", []),
    }


def _resolve_package_videos(package_data: dict[str, Any]) -> list[dict[str, Any]]:
    videos = package_data.get("videos")
    if not isinstance(videos, list) or not videos:
        raise QQAutomationError("客户资料包里没有可发送的视频")

    resolved_videos: list[dict[str, Any]] = []
    for index, video_data in enumerate(videos, start=1):
        if not isinstance(video_data, dict):
            raise QQAutomationError(f"第 {index} 个视频数据格式错误")
        video_path = resolve_package_video_path(video_data)
        ensure_video_exists(video_path)
        resolved_videos.append(
            {
                "task_id": video_data.get("task_id"),
                "video_id": video_data.get("video_id"),
                "video_title": video_data.get("video_title") or video_data.get("file_name") or f"视频 {index}",
                "resolved_video_path": str(video_path),
            }
        )

    return resolved_videos


def _ids_from_resolved_videos(resolved_videos: list[dict[str, Any]], key: str) -> list[int]:
    ids: list[int] = []
    for video in resolved_videos:
        raw_id = video.get(key)
        try:
            ids.append(int(raw_id))
        except (TypeError, ValueError):
            continue
    return ids


def build_package_send_plan(package_data: dict[str, Any]) -> dict[str, Any]:
    resolved_videos = _resolve_package_videos(package_data)
    video_paths = [Path(video["resolved_video_path"]) for video in resolved_videos]
    send_method = QQ_SEND_METHOD_NAS_FILE_URL_SIZED_BATCHES
    _ensure_video_paths_ready(video_paths, send_method=send_method)
    plan = _plan_sized_file_batches(video_paths, send_method=send_method)

    file_sizes_by_index: dict[int, int] = {}
    for batch in plan["batches"]:
        for file_info in batch["file_infos"]:
            file_sizes_by_index[int(file_info["file_index"])] = int(file_info["size_bytes"])

    videos = []
    for index, video in enumerate(resolved_videos, start=1):
        video_path = Path(video["resolved_video_path"])
        videos.append(
            {
                "file_index": index,
                "task_id": video.get("task_id"),
                "video_id": video.get("video_id"),
                "video_title": video.get("video_title") or video_path.name,
                "file_name": video_path.name,
                "resolved_video_path": str(video_path),
                "size_bytes": file_sizes_by_index.get(index, 0),
            }
        )

    return {
        "qq_send_method": send_method,
        "qq_file_batch_max_bytes": plan["max_bytes"],
        "qq_video_total_bytes": plan["total_bytes"],
        "qq_selected_file_count": len(video_paths),
        "qq_source_dirs": _source_dirs_from_video_paths(video_paths),
        "videos": videos,
        "qq_file_batches": plan["batch_summaries"],
    }


def send_prepared_message() -> None:
    with _longmao_vpn_disabled_for_qq_send("prepared-message"):
        _send_prepared_message_now()


def _send_prepared_message_now() -> None:
    activate_qq()
    pyautogui.hotkey("enter")
    time.sleep(0.6)


def _open_and_confirm_target_contact(
    target_qq_number: str,
    *,
    customer_name: str = "",
    package_id: str = "",
) -> dict[str, Any]:
    target_digits = _digits_only(target_qq_number)
    if not target_digits:
        raise QQAutomationError("客户资料包缺少有效 QQ 号，已停止发送，避免误发给当前聊天窗口")

    window = _qq_main_window_bounds()
    if window is None:
        raise QQAutomationError("无法定位 QQ 主窗口，不能安全搜索并确认客户 QQ，已停止发送")

    _write_qq_send_log(package_id, "confirm_target_start", target_qq_number=target_digits, customer_name=customer_name)
    _search_contact(target_digits, window=window, package_id=package_id)
    search_match = _wait_for_target_search_result(target_digits, customer_name, window)
    click_result = _click_confirmed_target_search_result(target_digits, search_match, window, package_id)
    clicked_name = click_result["clicked_name"]
    search_confirmation_text = _target_confirmation_text(clicked_name, search_match.get("confirmation_text", ""), "")
    search_confirmed_digits = _extract_confirmed_target_digits(search_confirmation_text, target_digits)
    if search_confirmed_digits != target_digits:
        _write_qq_send_log(
            package_id,
            "confirm_target_search_failed",
            target_qq_number=target_digits,
            clicked_name=clicked_name,
            search_text=search_match.get("confirmation_text", ""),
        )
        raise QQAutomationError(
            f"QQ 搜索结果没有精确匹配目标 QQ {target_digits}，已停止发送，避免误发。",
            target_qq_number=target_digits,
            confirmation_text=search_confirmation_text,
        )
    time.sleep(1.0)
    chat_header_text = _read_screen_text(_qq_chat_header_region(window))
    if not chat_header_text.strip():
        confirmation_text = search_confirmation_text
        confirmation_source = click_result["click_method"]
        _write_qq_send_log(
            package_id,
            "confirm_target_success_without_header",
            target_qq_number=search_confirmed_digits,
            customer_name=customer_name,
            confirmation_source=confirmation_source,
            confirmation_text=confirmation_text,
        )
        return {
            "target_qq_number": search_confirmed_digits,
            "qq_target_confirmed": True,
            "qq_target_customer_name": customer_name,
            "qq_target_confirmation_text": confirmation_text[:300],
            "qq_target_confirmation_source": confirmation_source,
        }
    confirmation_text = _target_confirmation_text(clicked_name, search_match.get("confirmation_text", ""), chat_header_text)
    header_confirmed_digits = _extract_confirmed_target_digits(chat_header_text, target_digits)
    header_has_customer = bool(customer_name and _normalize_compare_text(customer_name) in _normalize_compare_text(chat_header_text))
    if not customer_name and not header_confirmed_digits:
        _write_qq_send_log(
            package_id,
            "confirm_target_header_failed",
            target_qq_number=target_digits,
            chat_header_text=chat_header_text,
            search_text=search_match.get("confirmation_text", ""),
        )
        raise QQAutomationError(
            f"QQ 已打开搜索结果，但当前会话标题没有识别到目标 QQ {target_digits}，已停止发送，避免误发。",
            target_qq_number=target_digits,
            confirmation_text=confirmation_text,
        )
    if customer_name and not (header_has_customer or header_confirmed_digits):
        _write_qq_send_log(
            package_id,
            "confirm_target_by_clicked_search_result",
            target_qq_number=target_digits,
            customer_name=customer_name,
            confirmation_source=click_result["click_method"],
            confirmation_text=confirmation_text,
        )

    confirmed_digits = header_confirmed_digits or search_confirmed_digits
    confirmation_source = "chat_header_ocr" if header_confirmed_digits or header_has_customer else click_result["click_method"]
    _write_qq_send_log(
        package_id,
        "confirm_target_success",
        target_qq_number=confirmed_digits,
        customer_name=customer_name,
        confirmation_source=confirmation_source,
        confirmation_text=confirmation_text,
    )
    return {
        "target_qq_number": confirmed_digits,
        "qq_target_confirmed": True,
        "qq_target_customer_name": customer_name,
        "qq_target_confirmation_text": confirmation_text[:300],
        "qq_target_confirmation_source": confirmation_source,
    }


@contextmanager
def longmao_vpn_disabled_for_qq_send(package_id: str):
    with _longmao_vpn_disabled_for_qq_send(package_id):
        yield


@contextmanager
def _longmao_vpn_disabled_for_qq_send(package_id: str):
    _require_macos_automation()
    vpn_state_before = _longmao_vpn_connection_state()
    if vpn_state_before == "connected":
        _write_qq_send_log(package_id, "vpn_disconnect_start", vpn_app=LONGMAO_VPN_APP_NAME)
        _set_longmao_vpn_connected(False)
        _write_qq_send_log(package_id, "vpn_disconnect_complete", vpn_app=LONGMAO_VPN_APP_NAME)
    elif vpn_state_before in {"disconnected", "not_running"}:
        _write_qq_send_log(package_id, "vpn_already_disconnected", vpn_app=LONGMAO_VPN_APP_NAME, vpn_state=vpn_state_before)
    else:
        _write_qq_send_log(package_id, "vpn_state_unknown", vpn_app=LONGMAO_VPN_APP_NAME)
        raise QQAutomationError(
            f"无法确认 {LONGMAO_VPN_APP_NAME} 是否已断开，已停止 QQ 发送，避免在 VPN 运行状态下发送视频。",
            vpn_app=LONGMAO_VPN_APP_NAME,
            vpn_state=vpn_state_before,
        )

    body_failed = False
    try:
        yield
    except BaseException:
        body_failed = True
        raise
    finally:
        if vpn_state_before == "connected":
            try:
                _set_longmao_vpn_connected(True)
                _write_qq_send_log(package_id, "vpn_restore_complete", vpn_app=LONGMAO_VPN_APP_NAME)
            except Exception as exc:
                _write_qq_send_log(package_id, "vpn_restore_failed", vpn_app=LONGMAO_VPN_APP_NAME, error=str(exc))
                if not body_failed:
                    raise QQAutomationError(f"QQ 发送流程已结束，但恢复 {LONGMAO_VPN_APP_NAME} 失败: {exc}") from exc


def _longmao_vpn_connection_state() -> str:
    if not _longmao_vpn_process_lines():
        return "not_running"

    try:
        _activate_longmao_vpn()
        window = _longmao_window_bounds()
        if window is None:
            return "unknown"
        visible_text = _read_screen_text(window)
    except Exception:
        return "unknown"

    return _longmao_vpn_state_from_text(visible_text)


def _longmao_vpn_state_from_text(visible_text: str) -> str:
    normalized = _normalize_compare_text(visible_text)
    if (
        "未连接" in visible_text
        or "已断开" in visible_text
        or "快速连接" in visible_text
        or "weilianjie" in normalized
        or "kuaisulianjie" in normalized
    ):
        return "disconnected"
    if (
        "已连接" in visible_text
        or "连接中" in visible_text
        or "断开连接" in visible_text
        or "yilianjie" in normalized
        or "duankailianjie" in normalized
    ):
        return "connected"
    return "unknown"


def _longmao_vpn_process_lines() -> list[str]:
    try:
        result = subprocess.run(["ps", "ax", "-o", "pid=,args="], capture_output=True, text=True, check=True)
    except subprocess.SubprocessError:
        return []
    lines: list[str] = []
    for line in result.stdout.splitlines():
        if any(marker in line for marker in LONGMAO_VPN_PROCESS_MARKERS):
            lines.append(line)
    return lines


def _activate_longmao_vpn() -> None:
    subprocess.run(["open", "-a", LONGMAO_VPN_APP_NAME], check=True)
    time.sleep(0.8)


def _longmao_window_bounds() -> dict[str, int] | None:
    _require_macos_automation()
    windows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID)
    candidates: list[dict[str, int]] = []
    for window in windows:
        if window.get("kCGWindowOwnerName") != LONGMAO_VPN_APP_NAME:
            continue
        bounds = window.get("kCGWindowBounds") or {}
        width = int(bounds.get("Width") or 0)
        height = int(bounds.get("Height") or 0)
        if width < 250 or height < 350:
            continue
        candidates.append(
            {
                "x": int(bounds.get("X") or 0),
                "y": int(bounds.get("Y") or 0),
                "width": width,
                "height": height,
            }
        )
    if not candidates:
        return None
    return max(candidates, key=lambda item: item["width"] * item["height"])


def _set_longmao_vpn_connected(connected: bool) -> None:
    current_state = _longmao_vpn_connection_state()
    if connected and current_state == "connected":
        return
    if not connected and current_state in {"disconnected", "not_running"}:
        return
    if current_state == "unknown":
        raise QQAutomationError(
            f"无法确认 {LONGMAO_VPN_APP_NAME} 当前连接状态，已停止切换 VPN。",
            vpn_app=LONGMAO_VPN_APP_NAME,
        )

    _click_longmao_power_button()
    desired_states = {"connected"} if connected else {"disconnected", "not_running"}
    final_state = _wait_for_longmao_vpn_state(desired_states, timeout_seconds=12.0)
    if final_state not in desired_states:
        action_text = "恢复连接" if connected else "断开连接"
        raise QQAutomationError(
            f"{LONGMAO_VPN_APP_NAME} 未能{action_text}，当前识别状态：{final_state}。",
            vpn_app=LONGMAO_VPN_APP_NAME,
            vpn_state=final_state,
        )


def _click_longmao_power_button() -> None:
    _activate_longmao_vpn()
    window = _longmao_window_bounds()
    if window is None:
        raise QQAutomationError(f"无法定位 {LONGMAO_VPN_APP_NAME} 窗口，不能切换 VPN 状态")
    click_point = _longmao_power_button_click_point(window)
    pyautogui.click(click_point["x"], click_point["y"])
    time.sleep(0.8)


def _longmao_power_button_click_point(window: dict[str, int]) -> dict[str, int]:
    return {
        "x": int(round(window["x"] + window["width"] * LONGMAO_POWER_BUTTON_X_RATIO)),
        "y": int(round(window["y"] + window["height"] - LONGMAO_POWER_BUTTON_Y_FROM_WINDOW_BOTTOM)),
    }


def _wait_for_longmao_vpn_state(desired_states: set[str], *, timeout_seconds: float) -> str:
    last_state = "unknown"
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        last_state = _longmao_vpn_connection_state()
        if last_state in desired_states:
            return last_state
        time.sleep(0.5)
    return last_state


def _search_contact(
    target_qq_number: str,
    *,
    window: dict[str, int] | None = None,
    package_id: str = "",
) -> None:
    window = window or _qq_main_window_bounds()
    search_region = _qq_search_results_region(window) if window else None
    before_text = _read_screen_text(search_region) if search_region else ""
    attempts = ("accessibility", "sidebar_click", "command_f")
    for attempt in attempts:
        if attempt == "accessibility" and _set_qq_search_field_by_accessibility(target_qq_number):
            pass
        elif attempt == "sidebar_click" and window is not None:
            _click_qq_sidebar_search_field(window)
            _paste_search_text(target_qq_number)
        elif attempt == "command_f":
            pyautogui.hotkey("command", "f")
            time.sleep(0.2)
            _paste_search_text(target_qq_number)
        else:
            continue

        time.sleep(0.8)
        visible_text = _read_screen_text(search_region) if search_region else ""
        if target_qq_number in _digit_groups(visible_text):
            _write_qq_send_log(
                package_id,
                "search_input_confirmed",
                target_qq_number=target_qq_number,
                method=attempt,
                search_text=visible_text[:300],
            )
            return

    after_text = _read_screen_text(search_region) if search_region else ""
    _write_qq_send_log(
        package_id,
        "search_input_failed",
        target_qq_number=target_qq_number,
        before_text=before_text[:300],
        after_text=after_text[:300],
    )
    raise QQAutomationError(
        f"QQ 搜索框没有成功输入目标 QQ {target_qq_number}，已停止发送。"
        f"最后识别内容：{after_text[:160] or before_text[:160] or '空'}",
        target_qq_number=target_qq_number,
        confirmation_text=after_text or before_text,
    )


def _paste_search_text(target_qq_number: str) -> None:
    pyautogui.hotkey("command", "a")
    time.sleep(0.1)
    pyperclip.copy(target_qq_number)
    pyautogui.hotkey("command", "v")


def _click_qq_sidebar_search_field(window: dict[str, int]) -> None:
    # QQ 6.x places the sidebar search box just right of the vertical navigation rail.
    pyautogui.click(window["x"] + 140, window["y"] + 70)
    time.sleep(0.2)


def _set_qq_search_field_by_accessibility(target_qq_number: str) -> bool:
    applescript = f'''
tell application "QQ" to activate
delay 0.2
tell application "System Events"
    tell process "QQ"
        set candidateFields to {{}}
        repeat with theWindow in windows
            try
                set candidateFields to candidateFields & (every text field of entire contents of theWindow whose description contains "搜索")
            end try
            try
                set candidateFields to candidateFields & (every text field of entire contents of theWindow whose name contains "搜索")
            end try
            try
                set candidateFields to candidateFields & (every text field of entire contents of theWindow whose value contains "搜索")
            end try
        end repeat
        if (count of candidateFields) is 0 then return "missing"
        set targetField to item 1 of candidateFields
        set focused of targetField to true
        set value of targetField to "{_escape_applescript(target_qq_number)}"
        delay 0.2
        return "ok"
    end tell
end tell
return "missing"
'''
    try:
        result = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, check=True)
    except subprocess.SubprocessError:
        return False
    return result.stdout.strip() == "ok"


def _digits_only(value: str) -> str:
    return "".join(char for char in str(value or "") if char.isdigit())


def _wait_for_target_search_result(
    target_digits: str,
    customer_name: str,
    window: dict[str, int],
) -> dict[str, int]:
    deadline = time.time() + 8.0
    region = _qq_search_results_region(window)
    last_text = ""
    while time.time() < deadline:
        accessibility_match = _find_target_search_result_by_accessibility(target_digits)
        text_items = [
            item
            for item in _read_screen_text_items(region)
            if not _is_probable_search_input_item(item, window)
        ]
        visible_text = "\n".join(item["text"] for item in text_items)
        last_text = visible_text or last_text
        if accessibility_match:
            confirmation_text = "\n".join(
                part for part in (visible_text, accessibility_match.get("confirmation_text", "")) if part
            )
            if _search_result_text_matches(confirmation_text, target_digits, customer_name):
                return {
                    "center_x": accessibility_match["center_x"],
                    "center_y": accessibility_match["center_y"],
                    "confirmation_text": confirmation_text[:300],
                    "source": "accessibility_bounds",
                }
        ocr_match = _find_target_search_result_in_text_items(text_items, target_digits, customer_name, window)
        if ocr_match:
            return {
                "center_x": ocr_match["center_x"],
                "center_y": ocr_match["center_y"],
                "confirmation_text": visible_text[:300],
                "source": "ocr_text_bounds",
            }
        if _search_result_text_matches(visible_text, target_digits, customer_name):
            return {
                "center_x": window["x"] + 190,
                "center_y": window["y"] + 125,
                "confirmation_text": visible_text[:300],
                "source": "first_contact_row_estimate",
            }
        time.sleep(0.4)

    raise QQAutomationError(
        f"QQ 搜索结果里没有识别到目标 QQ {target_digits}"
        f"{' / ' + customer_name if customer_name else ''}，已停止发送，避免误发。"
        f"最后识别内容：{last_text[:160]}"
    )


def _click_confirmed_target_search_result(
    target_digits: str,
    search_match: dict[str, Any],
    window: dict[str, int],
    package_id: str,
) -> dict[str, str]:
    clicked_name = _click_target_search_result_by_accessibility(target_digits)
    if _extract_confirmed_target_digits(clicked_name, target_digits) == target_digits:
        if _wait_until_search_result_closed_after_click(
            target_digits,
            window,
            package_id,
            "accessibility_search_result",
        ):
            _write_qq_send_log(
                package_id,
                "confirm_target_clicked",
                target_qq_number=target_digits,
                click_method="accessibility_search_result",
                clicked_name=clicked_name,
            )
            return {
                "clicked_name": clicked_name,
                "click_method": "accessibility_search_result",
            }

    click_point = _search_result_click_point(search_match, window)
    pyautogui.click(click_point["x"], click_point["y"])
    time.sleep(0.4)
    clicked_text = search_match.get("confirmation_text", "")
    click_fields = {
        "clicked_name": clicked_text[:120],
        "click_source": search_match.get("source", ""),
        "click_x": click_point["x"],
        "click_y": click_point["y"],
        "raw_click_x": click_point["raw_x"],
        "raw_click_y": click_point["raw_y"],
        "text_click_x": click_point["text_x"],
        "text_click_y": click_point["text_y"],
        "click_y_offset": click_point["y_offset"],
        "min_click_y": click_point["min_y"],
    }
    if _wait_until_search_result_closed_after_click(target_digits, window, package_id, "coordinate_search_result"):
        _write_qq_send_log(
            package_id,
            "confirm_target_clicked",
            target_qq_number=target_digits,
            click_method="coordinate_search_result",
            **click_fields,
        )
        return {
            "clicked_name": clicked_text,
            "click_method": "coordinate_search_result",
        }

    pyautogui.press("enter")
    time.sleep(0.5)
    if _wait_until_search_result_closed_after_click(target_digits, window, package_id, "coordinate_search_result_enter"):
        _write_qq_send_log(
            package_id,
            "confirm_target_clicked",
            target_qq_number=target_digits,
            click_method="coordinate_search_result_enter",
            **click_fields,
        )
        return {
            "clicked_name": clicked_text,
            "click_method": "coordinate_search_result_enter",
        }

    pyautogui.doubleClick(click_point["x"], click_point["raw_y"])
    time.sleep(0.8)
    _wait_until_search_result_closed(target_digits, window)
    _write_qq_send_log(
        package_id,
        "confirm_target_clicked",
        target_qq_number=target_digits,
        click_method="coordinate_search_result_double_click",
        **click_fields,
    )
    return {
        "clicked_name": clicked_text,
        "click_method": "coordinate_search_result_double_click",
    }


def _wait_until_search_result_closed_after_click(
    target_digits: str,
    window: dict[str, int],
    package_id: str,
    click_method: str,
) -> bool:
    try:
        _wait_until_search_result_closed(target_digits, window, timeout=1.2)
    except QQAutomationError as exc:
        _write_qq_send_log(
            package_id,
            "confirm_target_click_still_open",
            target_qq_number=target_digits,
            click_method=click_method,
            error=str(exc)[:240],
        )
        return False
    return True


def _search_result_click_point(search_match: dict[str, Any], window: dict[str, int]) -> dict[str, int]:
    raw_x = int(search_match["center_x"])
    raw_y = int(search_match["center_y"])
    min_y = int(window["y"] + QQ_SEARCH_RESULT_MIN_Y_FROM_WINDOW_TOP)
    text_y = max(raw_y - QQ_SEARCH_RESULT_CLICK_Y_OFFSET, min_y)
    card_x = int(window["x"] + QQ_SEARCH_RESULT_CARD_CLICK_X_FROM_WINDOW_LEFT)
    return {
        "x": card_x,
        "y": text_y,
        "raw_x": raw_x,
        "raw_y": raw_y,
        "text_x": raw_x,
        "text_y": text_y,
        "y_offset": QQ_SEARCH_RESULT_CLICK_Y_OFFSET,
        "min_y": min_y,
    }


def _click_target_search_result_by_accessibility(target_digits: str) -> str:
    applescript = f'''
tell application "QQ" to activate
delay 0.2
tell application "System Events"
    tell process "QQ"
        repeat with theWindow in windows
            try
                set candidateElements to every UI element of entire contents of theWindow whose name contains "{_escape_applescript(target_digits)}"
                repeat with candidateElement in candidateElements
                    set candidateName to name of candidateElement as text
                    if candidateName does not contain "进入综合搜索" and candidateName does not contain "聊天记录" then
                        click candidateElement
                        return candidateName
                    end if
                end repeat
            end try
        end repeat
    end tell
end tell
return ""
'''
    try:
        result = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, check=True)
    except subprocess.SubprocessError:
        return ""
    return result.stdout.strip()


def _find_target_search_result_by_accessibility(target_digits: str) -> dict[str, Any] | None:
    applescript = f'''
tell application "QQ" to activate
delay 0.2
tell application "System Events"
    tell process "QQ"
        repeat with theWindow in windows
            try
                set candidateElements to every UI element of entire contents of theWindow whose name contains "{_escape_applescript(target_digits)}"
                repeat with candidateElement in candidateElements
                    set candidateName to name of candidateElement as text
                    set candidateRole to role of candidateElement as text
                    if my isUsableSearchResult(candidateName, candidateRole) then
                        set candidatePosition to position of candidateElement
                        set candidateSize to size of candidateElement
                        return candidateName & "|||" & candidateRole & "|||" & ¬
                            (item 1 of candidatePosition as text) & "|||" & ¬
                            (item 2 of candidatePosition as text) & "|||" & ¬
                            (item 1 of candidateSize as text) & "|||" & ¬
                            (item 2 of candidateSize as text)
                    end if
                end repeat
            end try
            try
                set candidateElements to every UI element of entire contents of theWindow whose value contains "{_escape_applescript(target_digits)}"
                repeat with candidateElement in candidateElements
                    set candidateName to value of candidateElement as text
                    set candidateRole to role of candidateElement as text
                    if my isUsableSearchResult(candidateName, candidateRole) then
                        set candidatePosition to position of candidateElement
                        set candidateSize to size of candidateElement
                        return candidateName & "|||" & candidateRole & "|||" & ¬
                            (item 1 of candidatePosition as text) & "|||" & ¬
                            (item 2 of candidatePosition as text) & "|||" & ¬
                            (item 1 of candidateSize as text) & "|||" & ¬
                            (item 2 of candidateSize as text)
                    end if
                end repeat
            end try
        end repeat
    end tell
end tell
return ""

on isUsableSearchResult(candidateName, candidateRole)
    if candidateRole contains "text field" then return false
    if candidateRole contains "文本栏" then return false
    if candidateName contains "搜索" then return false
    if candidateName contains "进入综合搜索" then return false
    if candidateName contains "聊天记录" then return false
    if candidateName contains "查找用户" then return false
    if candidateName contains "群聊" then return false
    return true
end isUsableSearchResult
'''
    try:
        result = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, check=True)
    except subprocess.SubprocessError:
        return None
    parts = result.stdout.strip().split("|||")
    if len(parts) != 6:
        return None
    try:
        x = float(parts[2])
        y = float(parts[3])
        width = float(parts[4])
        height = float(parts[5])
    except ValueError:
        return None
    if width <= 0 or height <= 0:
        return None
    return {
        "center_x": int(x + width / 2),
        "center_y": int(y + height / 2),
        "confirmation_text": parts[0],
        "role": parts[1],
    }


def _wait_until_search_result_closed(
    target_digits: str,
    window: dict[str, int],
    timeout: float = 5.0,
) -> None:
    deadline = time.time() + timeout
    region = _qq_search_results_region(window)
    last_text = ""
    popup_markers = ("联系人", "聊天记录", "进入综合搜索", "查找用户", "来自：")
    while time.time() < deadline:
        visible_text = _read_screen_text(region)
        last_text = visible_text or last_text
        if not any(marker in visible_text for marker in popup_markers):
            return
        time.sleep(0.3)
    raise QQAutomationError(
        f"已找到客户 QQ {target_digits}，但无法确认已经进入该客户会话，已停止发送。"
        f"当前搜索区域文字：{last_text[:160] or '空'}"
    )


def _search_result_text_matches(visible_text: str, target_digits: str, customer_name: str) -> bool:
    if target_digits not in _digit_groups(visible_text):
        return False
    filtered_text = "\n".join(_search_result_candidate_lines(visible_text, target_digits))
    if not filtered_text:
        return False
    normalized_text = _normalize_compare_text(visible_text)
    normalized_customer = _normalize_compare_text(customer_name)
    if normalized_customer and normalized_customer in normalized_text:
        return True
    return any(marker in visible_text for marker in ("联系人", "我的好友", "来自"))


def _find_target_search_result_in_text_items(
    text_items: list[dict[str, Any]],
    target_digits: str,
    customer_name: str,
    window: dict[str, int],
) -> dict[str, int] | None:
    if not text_items:
        return None
    candidate_items = [
        item
        for item in text_items
        if target_digits in _digit_groups(item["text"])
        and not _is_search_result_excluded_line(item["text"])
        and not _is_probable_search_input_item(item, window)
    ]
    if not candidate_items:
        return None

    all_text = "\n".join(item["text"] for item in text_items)
    for item in candidate_items:
        local_text = _nearby_text_for_ocr_item(item, text_items)
        if _search_result_text_matches(local_text, target_digits, customer_name) or _search_result_text_matches(
            all_text,
            target_digits,
            customer_name,
        ):
            return {"center_x": int(item["center_x"]), "center_y": int(item["center_y"])}

    first_item = min(candidate_items, key=lambda item: (item["center_y"], item["center_x"]))
    if _search_result_text_matches(all_text, target_digits, customer_name):
        return {
            "center_x": int(first_item["center_x"]),
            "center_y": int(first_item["center_y"]),
        }
    return None


def _nearby_text_for_ocr_item(target_item: dict[str, Any], text_items: list[dict[str, Any]]) -> str:
    target_y = float(target_item["center_y"])
    nearby = [
        item["text"]
        for item in text_items
        if abs(float(item["center_y"]) - target_y) <= 55
        and not _is_search_result_excluded_line(item["text"])
    ]
    return "\n".join(nearby)


def _search_result_candidate_lines(visible_text: str, target_digits: str) -> list[str]:
    lines = [line.strip() for line in str(visible_text or "").splitlines() if line.strip()]
    return [
        line
        for line in lines
        if (target_digits in _digit_groups(line) or _search_result_line_has_contact_marker(line))
        and not _is_search_result_excluded_line(line)
    ]


def _search_result_line_has_contact_marker(line: str) -> bool:
    return any(marker in line for marker in ("联系人", "我的好友", "来自"))


def _is_search_result_excluded_line(line: str) -> bool:
    stripped = str(line or "").strip()
    if not stripped:
        return True
    excluded_markers = ("搜索", "进入综合搜索", "聊天记录", "查找用户", "群聊")
    if any(marker in stripped for marker in excluded_markers):
        return True
    return False


def _is_probable_search_input_item(item: dict[str, Any], window: dict[str, int]) -> bool:
    search_band_bottom = window["y"] + 90
    search_band_right = window["x"] + min(360, max(260, window["width"] // 3))
    return (
        window["x"] <= int(item.get("center_x", 0)) <= search_band_right
        and window["y"] <= int(item.get("center_y", 0)) <= search_band_bottom
    )


def _qq_search_results_region(window: dict[str, int]) -> dict[str, int]:
    return {
        "x": window["x"] + 40,
        "y": window["y"] + 40,
        "width": min(360, max(260, window["width"] // 3)),
        "height": min(260, max(180, window["height"] // 3)),
    }


def _qq_chat_header_region(window: dict[str, int]) -> dict[str, int]:
    return {
        "x": window["x"] + 250,
        "y": window["y"] + 35,
        "width": min(420, max(240, window["width"] // 3)),
        "height": 80,
    }


def _paste_text(text: str) -> None:
    pyperclip.copy(text)
    pyautogui.hotkey("command", "v")
    time.sleep(0.3)


def _attach_files(video_paths: list[Path], *, package_id: str = "") -> dict[str, Any]:
    staging = _create_file_staging_dir(video_paths, package_id=package_id)
    _attach_files_from_staging(staging["staging_dir"], staging["staging_file_count"])
    try:
        confirmed_file_count = _verify_qq_pending_files(video_paths)
    except QQAutomationError as exc:
        exc.details.setdefault("expected_file_count", len(video_paths))
        exc.details.setdefault("qq_staging_dir", staging["qq_staging_dir"])
        exc.details.setdefault("qq_staging_files", staging["qq_staging_files"])
        exc.details.setdefault("qq_staging_file_count", staging["qq_staging_file_count"])
        _write_qq_send_log(
            package_id,
            "attach_confirm_failed",
            expected_file_count=exc.details.get("expected_file_count"),
            confirmed_file_count=exc.details.get("confirmed_file_count"),
            staging_file_count=staging["staging_file_count"],
            staging_dir=str(staging["staging_dir"]),
        )
        raise
    expected_file_count = len(video_paths)
    if confirmed_file_count != expected_file_count:
        _write_qq_send_log(
            package_id,
            "attach_confirm_count_mismatch",
            expected_file_count=expected_file_count,
            staging_file_count=staging["staging_file_count"],
            confirmed_file_count=confirmed_file_count,
        )
        raise QQAutomationError(
            f"QQ 没有确认挂载全部视频：应挂载 {expected_file_count} 个，识别到 {confirmed_file_count} 个。"
            "已停止发送文案和回写 Windows，请检查 QQ 文件选择窗口或权限。",
            expected_file_count=expected_file_count,
            confirmed_file_count=confirmed_file_count,
            qq_staging_dir=staging["qq_staging_dir"],
            qq_staging_files=staging["qq_staging_files"],
            qq_staging_file_count=staging["qq_staging_file_count"],
        )
    result = {
        **staging,
        "qq_confirmed_file_count": confirmed_file_count,
    }
    _write_qq_send_log(
        package_id,
        "attach_confirmed",
        expected_file_count=expected_file_count,
        staging_file_count=staging["staging_file_count"],
        confirmed_file_count=confirmed_file_count,
        staging_dir=str(staging["staging_dir"]),
    )
    return result


def _attach_and_send_files(video_paths: list[Path], *, package_id: str = "") -> dict[str, Any]:
    if not video_paths:
        raise QQAutomationError("没有可发送的视频文件")
    attach_result = _attach_files(video_paths, package_id=package_id)
    _confirm_qq_file_send(expected_file_count=len(video_paths))
    return attach_result


def _send_files_via_finder_bulk(video_paths: list[Path], *, package_id: str = "") -> dict[str, Any]:
    if not video_paths:
        raise QQAutomationError("没有可发送的视频文件")

    _ensure_video_paths_ready(video_paths, send_method=QQ_SEND_METHOD_NAS_FINDER_BULK)
    groups = _group_video_paths_by_parent(video_paths)
    source_dirs = [str(group["parent"]) for group in groups]
    selected_file_count = sum(len(group["files"]) for group in groups)
    _write_qq_send_log(
        package_id,
        "finder_bulk_send_start",
        expected_file_count=len(video_paths),
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
    )

    for group in groups:
        _copy_finder_files_to_clipboard(group["parent"], group["files"])
        _focus_qq_chat_input()
        pyautogui.hotkey("command", "v")
        time.sleep(max(1.0, len(group["files"]) * 0.25))
        _write_qq_send_log(
            package_id,
            "finder_bulk_group_pasted",
            source_dir=str(group["parent"]),
            file_count=len(group["files"]),
            file_names=[path.name for path in group["files"]],
        )

    expected_file_count = len(video_paths)
    try:
        confirmed_file_count = _verify_qq_pending_files(video_paths, package_id=package_id)
    except QQAutomationError as exc:
        confirmed_file_count = _int_detail(exc.details.get("confirmed_file_count"), default=0)
        _write_qq_send_log(
            package_id,
            "finder_bulk_confirm_failed",
            expected_file_count=expected_file_count,
            confirmed_file_count=confirmed_file_count,
            selected_file_count=selected_file_count,
            source_dirs=source_dirs,
            visible_text=str(exc.details.get("visible_text") or "")[:300],
        )
        raise QQAutomationError(
            f"QQ 没有确认挂载全部视频：应挂载 {expected_file_count} 个，识别到 {confirmed_file_count} 个。"
            "已停止发送话术和回写 Windows，请检查 QQ 聊天框是否出现文件发送确认、"
            "macOS 屏幕录制/辅助功能权限，或 Finder 粘贴到 QQ 是否被拦截。",
            expected_file_count=expected_file_count,
            confirmed_file_count=confirmed_file_count,
            qq_send_method=QQ_SEND_METHOD_NAS_FINDER_BULK,
            qq_source_dirs=source_dirs,
            qq_selected_file_count=selected_file_count,
            visible_text=str(exc.details.get("visible_text") or "")[:300],
        ) from exc
    if confirmed_file_count != expected_file_count:
        _write_qq_send_log(
            package_id,
            "finder_bulk_confirm_count_mismatch",
            expected_file_count=expected_file_count,
            confirmed_file_count=confirmed_file_count,
            selected_file_count=selected_file_count,
            source_dirs=source_dirs,
        )
        raise QQAutomationError(
            f"QQ 没有确认挂载全部视频：应挂载 {expected_file_count} 个，识别到 {confirmed_file_count} 个。"
            "已停止发送话术和回写 Windows，请检查 NAS 挂载、Finder 文件选择或 QQ 粘贴状态。",
            expected_file_count=expected_file_count,
            confirmed_file_count=confirmed_file_count,
            qq_send_method=QQ_SEND_METHOD_NAS_FINDER_BULK,
            qq_source_dirs=source_dirs,
            qq_selected_file_count=selected_file_count,
        )

    _confirm_qq_file_send(expected_file_count=expected_file_count)
    _write_qq_send_log(
        package_id,
        "finder_bulk_send_complete",
        expected_file_count=expected_file_count,
        confirmed_file_count=confirmed_file_count,
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
    )
    return {
        "qq_send_method": QQ_SEND_METHOD_NAS_FINDER_BULK,
        "qq_confirmed_file_count": confirmed_file_count,
        "qq_source_dirs": source_dirs,
        "qq_selected_file_count": selected_file_count,
    }


def _ensure_video_paths_ready(video_paths: list[Path], *, send_method: str) -> None:
    for index, video_path in enumerate(video_paths, start=1):
        try:
            ensure_video_exists(video_path)
        except QQAutomationError as exc:
            raise QQAutomationError(
                f"第 {index} 个视频无法从 NAS 读取，已停止发送: {video_path}",
                expected_file_count=len(video_paths),
                confirmed_file_count=0,
                failed_file=str(video_path),
                failed_file_index=index,
                qq_send_method=send_method,
            ) from exc


def _int_detail(value: Any, *, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _group_video_paths_by_parent(video_paths: list[Path]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    group_by_parent: dict[Path, dict[str, Any]] = {}
    for video_path in video_paths:
        parent = video_path.parent
        group = group_by_parent.get(parent)
        if group is None:
            group = {"parent": parent, "files": []}
            group_by_parent[parent] = group
            groups.append(group)
        group["files"].append(video_path)
    return groups


def _source_dirs_from_video_paths(video_paths: list[Path]) -> list[str]:
    source_dirs: list[str] = []
    for video_path in video_paths:
        source_dir = str(video_path.parent)
        if source_dir not in source_dirs:
            source_dirs.append(source_dir)
    return source_dirs


def _plan_sized_file_batches(
    video_paths: list[Path],
    *,
    max_bytes: int | None = None,
    send_method: str = QQ_SEND_METHOD_NAS_FILE_URL_SIZED_BATCHES,
) -> dict[str, Any]:
    max_bytes = QQ_FILE_BATCH_MAX_BYTES if max_bytes is None else max_bytes
    if max_bytes <= 0:
        raise QQAutomationError("QQ 文件分批大小上限必须大于 0", qq_send_method=send_method)

    file_infos: list[dict[str, Any]] = []
    total_bytes = 0
    for index, video_path in enumerate(video_paths, start=1):
        try:
            size_bytes = int(video_path.stat().st_size)
        except OSError as exc:
            raise QQAutomationError(
                f"无法读取第 {index} 个视频大小，已停止发送: {video_path}",
                expected_file_count=len(video_paths),
                confirmed_file_count=0,
                failed_file=str(video_path),
                failed_file_index=index,
                qq_send_method=send_method,
                qq_file_batch_max_bytes=max_bytes,
            ) from exc
        total_bytes += size_bytes
        file_info = {
            "path": video_path,
            "file_index": index,
            "size_bytes": size_bytes,
        }
        file_infos.append(file_info)

    for file_info in file_infos:
        index = int(file_info["file_index"])
        video_path = Path(file_info["path"])
        size_bytes = int(file_info["size_bytes"])
        if size_bytes > max_bytes:
            raise QQAutomationError(
                f"第 {index} 个视频大小超过 QQ 非闪传安全线，已停止发送: {video_path}",
                expected_file_count=len(video_paths),
                confirmed_file_count=0,
                failed_file=str(video_path),
                failed_file_index=index,
                qq_send_method=send_method,
                qq_file_batch_max_bytes=max_bytes,
                qq_video_total_bytes=total_bytes,
                oversized_file_bytes=size_bytes,
            )

    batches: list[dict[str, Any]] = []
    current_files: list[dict[str, Any]] = []
    current_total = 0
    for file_info in file_infos:
        size_bytes = int(file_info["size_bytes"])
        if current_files and current_total + size_bytes > max_bytes:
            batches.append(_make_file_batch(len(batches) + 1, current_files, current_total))
            current_files = []
            current_total = 0
        current_files.append(file_info)
        current_total += size_bytes
    if current_files:
        batches.append(_make_file_batch(len(batches) + 1, current_files, current_total))

    return {
        "max_bytes": max_bytes,
        "total_bytes": total_bytes,
        "batches": batches,
        "batch_summaries": [_file_batch_summary(batch) for batch in batches],
    }


def _make_file_batch(batch_index: int, file_infos: list[dict[str, Any]], total_bytes: int) -> dict[str, Any]:
    return {
        "batch_index": batch_index,
        "files": [file_info["path"] for file_info in file_infos],
        "file_infos": list(file_infos),
        "file_count": len(file_infos),
        "total_bytes": total_bytes,
        "start_file_index": int(file_infos[0]["file_index"]),
        "end_file_index": int(file_infos[-1]["file_index"]),
    }


def _file_batch_summary(batch: dict[str, Any]) -> dict[str, Any]:
    files = [Path(path) for path in batch.get("files", [])]
    return {
        "batch_index": int(batch["batch_index"]),
        "start_file_index": int(batch["start_file_index"]),
        "end_file_index": int(batch["end_file_index"]),
        "file_count": int(batch["file_count"]),
        "total_bytes": int(batch["total_bytes"]),
        "file_names": [path.name for path in files],
    }


def _copy_finder_files_to_clipboard(parent_dir: Path, files: list[Path]) -> None:
    if not files:
        raise QQAutomationError("没有可通过 Finder 复制的视频文件")
    file_aliases = _applescript_alias_list(files)
    applescript = f'''
set parentAlias to (POSIX file "{_escape_applescript(str(parent_dir))}") as alias
set selectedItems to {{{file_aliases}}}
tell application "Finder"
    activate
    open parentAlias
    delay 0.5
    set selection to selectedItems
end tell
delay 0.2
tell application "System Events"
    keystroke "c" using {{command down}}
end tell
return "ok"
'''
    try:
        result = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as exc:
        error_text = (exc.stderr or exc.stdout or str(exc)).strip()
        raise QQAutomationError(
            f"Finder 未能从 NAS 目录复制视频文件: {parent_dir}。{error_text}",
            qq_send_method=QQ_SEND_METHOD_NAS_FINDER_BULK,
            qq_source_dirs=[str(parent_dir)],
            qq_selected_file_count=0,
        ) from exc
    if result.stdout.strip() != "ok":
        raise QQAutomationError(
            f"Finder 复制视频文件状态异常: {parent_dir}",
            qq_send_method=QQ_SEND_METHOD_NAS_FINDER_BULK,
            qq_source_dirs=[str(parent_dir)],
            qq_selected_file_count=0,
        )


def _send_files_via_chat_box_one_by_one(video_paths: list[Path], *, package_id: str = "") -> dict[str, Any]:
    if not video_paths:
        raise QQAutomationError("没有可发送的视频文件")

    _ensure_video_paths_ready(video_paths, send_method=QQ_SEND_METHOD_NAS_FILE_URL_SEQUENTIAL)
    source_dirs = _source_dirs_from_video_paths(video_paths)
    selected_file_count = len(video_paths)
    sent_count = 0
    _write_qq_send_log(
        package_id,
        "file_url_sequential_send_start",
        expected_file_count=len(video_paths),
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
    )
    try:
        for index, video_path in enumerate(video_paths, start=1):
            _send_single_file_via_chat_box(
                video_path,
                package_id=package_id,
                index=index,
                expected_file_count=len(video_paths),
            )
            sent_count += 1
    except QQAutomationError as exc:
        exc.details.setdefault("expected_file_count", len(video_paths))
        exc.details.setdefault("confirmed_file_count", sent_count)
        exc.details.setdefault("qq_send_method", QQ_SEND_METHOD_NAS_FILE_URL_SEQUENTIAL)
        exc.details.setdefault("qq_source_dirs", source_dirs)
        exc.details.setdefault("qq_selected_file_count", selected_file_count)
        _write_qq_send_log(
            package_id,
            "file_url_sequential_send_failed",
            expected_file_count=len(video_paths),
            confirmed_file_count=sent_count,
            failed_file=str(video_paths[sent_count]) if sent_count < len(video_paths) else "",
            error=str(exc),
        )
        raise

    result = {
        "qq_send_method": QQ_SEND_METHOD_NAS_FILE_URL_SEQUENTIAL,
        "qq_source_dirs": source_dirs,
        "qq_selected_file_count": selected_file_count,
        "qq_confirmed_file_count": sent_count,
    }
    _write_qq_send_log(
        package_id,
        "file_url_sequential_send_complete",
        expected_file_count=len(video_paths),
        confirmed_file_count=sent_count,
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
    )
    return result


def _send_files_via_chat_box_sized_batches(video_paths: list[Path], *, package_id: str = "") -> dict[str, Any]:
    if not video_paths:
        raise QQAutomationError("没有可发送的视频文件")

    send_method = QQ_SEND_METHOD_NAS_FILE_URL_SIZED_BATCHES
    _ensure_video_paths_ready(video_paths, send_method=send_method)
    source_dirs = _source_dirs_from_video_paths(video_paths)
    selected_file_count = len(video_paths)
    try:
        plan = _plan_sized_file_batches(video_paths, send_method=send_method)
    except QQAutomationError as exc:
        exc.details.setdefault("qq_source_dirs", source_dirs)
        exc.details.setdefault("qq_selected_file_count", selected_file_count)
        exc.details.setdefault("qq_file_batches", [])
        raise
    sent_count = 0
    _write_qq_send_log(
        package_id,
        "file_url_sized_batches_send_start",
        expected_file_count=len(video_paths),
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
        qq_file_batch_max_bytes=plan["max_bytes"],
        qq_video_total_bytes=plan["total_bytes"],
        qq_file_batches=plan["batch_summaries"],
    )
    try:
        for batch in plan["batches"]:
            _send_file_batch_via_chat_box(
                batch,
                package_id=package_id,
                expected_file_count=len(video_paths),
                confirmed_before_batch=sent_count,
            )
            sent_count += int(batch["file_count"])
    except QQAutomationError as exc:
        exc.details.setdefault("expected_file_count", len(video_paths))
        exc.details.setdefault("confirmed_file_count", sent_count)
        exc.details.setdefault("qq_send_method", send_method)
        exc.details.setdefault("qq_source_dirs", source_dirs)
        exc.details.setdefault("qq_selected_file_count", selected_file_count)
        exc.details.setdefault("qq_file_batch_max_bytes", plan["max_bytes"])
        exc.details.setdefault("qq_video_total_bytes", plan["total_bytes"])
        exc.details.setdefault("qq_file_batches", plan["batch_summaries"])
        failed_file = ""
        if sent_count < len(video_paths):
            failed_file = str(video_paths[sent_count])
        _write_qq_send_log(
            package_id,
            "file_url_sized_batches_send_failed",
            expected_file_count=len(video_paths),
            confirmed_file_count=sent_count,
            failed_file=failed_file,
            error=str(exc),
        )
        raise

    result = {
        "qq_send_method": send_method,
        "qq_source_dirs": source_dirs,
        "qq_selected_file_count": selected_file_count,
        "qq_confirmed_file_count": sent_count,
        "qq_file_batch_max_bytes": plan["max_bytes"],
        "qq_video_total_bytes": plan["total_bytes"],
        "qq_file_batches": plan["batch_summaries"],
    }
    _write_qq_send_log(
        package_id,
        "file_url_sized_batches_send_complete",
        expected_file_count=len(video_paths),
        confirmed_file_count=sent_count,
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
        qq_file_batch_max_bytes=plan["max_bytes"],
        qq_video_total_bytes=plan["total_bytes"],
        qq_file_batches=plan["batch_summaries"],
    )
    return result


def _prepare_files_via_chat_box_sized_batches(video_paths: list[Path], *, package_id: str = "") -> dict[str, Any]:
    if not video_paths:
        raise QQAutomationError("没有可准备发送的视频文件")

    send_method = QQ_PREPARE_METHOD_NAS_FILE_URL_SIZED_BATCHES
    _ensure_video_paths_ready(video_paths, send_method=send_method)
    source_dirs = _source_dirs_from_video_paths(video_paths)
    selected_file_count = len(video_paths)
    try:
        plan = _plan_sized_file_batches(video_paths, send_method=send_method)
    except QQAutomationError as exc:
        exc.details.setdefault("qq_source_dirs", source_dirs)
        exc.details.setdefault("qq_selected_file_count", selected_file_count)
        exc.details.setdefault("qq_file_batches", [])
        raise
    if len(plan["batches"]) > 1:
        raise QQAutomationError(
            f"资料包需要分 {len(plan['batches'])} 批准备，但 Mac 端不会自动点击 QQ 发送按钮，无法安全连续准备多批。"
            "请在 Windows 端拆分资料包，或由人工在 QQ 中手动处理。",
            expected_file_count=len(video_paths),
            confirmed_file_count=0,
            qq_send_method=send_method,
            qq_source_dirs=source_dirs,
            qq_selected_file_count=selected_file_count,
            qq_file_batch_max_bytes=plan["max_bytes"],
            qq_video_total_bytes=plan["total_bytes"],
            qq_file_batches=plan["batch_summaries"],
        )
    prepared_count = 0
    _write_qq_send_log(
        package_id,
        "prepare_only_file_batches_start",
        expected_file_count=len(video_paths),
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
        qq_file_batch_max_bytes=plan["max_bytes"],
        qq_video_total_bytes=plan["total_bytes"],
        qq_file_batches=plan["batch_summaries"],
    )
    try:
        for batch in plan["batches"]:
            _prepare_file_batch_via_chat_box(
                batch,
                package_id=package_id,
                expected_file_count=len(video_paths),
                confirmed_before_batch=prepared_count,
            )
            prepared_count += int(batch["file_count"])
    except QQAutomationError as exc:
        exc.details.setdefault("expected_file_count", len(video_paths))
        exc.details.setdefault("confirmed_file_count", prepared_count)
        exc.details.setdefault("qq_send_method", send_method)
        exc.details.setdefault("qq_source_dirs", source_dirs)
        exc.details.setdefault("qq_selected_file_count", selected_file_count)
        exc.details.setdefault("qq_file_batch_max_bytes", plan["max_bytes"])
        exc.details.setdefault("qq_video_total_bytes", plan["total_bytes"])
        exc.details.setdefault("qq_file_batches", plan["batch_summaries"])
        failed_file = ""
        if prepared_count < len(video_paths):
            failed_file = str(video_paths[prepared_count])
        _write_qq_send_log(
            package_id,
            "prepare_only_file_batches_failed",
            expected_file_count=len(video_paths),
            confirmed_file_count=prepared_count,
            failed_file=failed_file,
            error=str(exc),
        )
        raise

    result = {
        "qq_send_method": send_method,
        "qq_source_dirs": source_dirs,
        "qq_selected_file_count": selected_file_count,
        "qq_confirmed_file_count": prepared_count,
        "qq_file_batch_max_bytes": plan["max_bytes"],
        "qq_video_total_bytes": plan["total_bytes"],
        "qq_file_batches": plan["batch_summaries"],
    }
    _write_qq_send_log(
        package_id,
        "prepare_only_file_batches_complete",
        expected_file_count=len(video_paths),
        confirmed_file_count=prepared_count,
        selected_file_count=selected_file_count,
        source_dirs=source_dirs,
        qq_file_batch_max_bytes=plan["max_bytes"],
        qq_video_total_bytes=plan["total_bytes"],
        qq_file_batches=plan["batch_summaries"],
    )
    return result


def _prepare_file_batch_via_chat_box(
    batch: dict[str, Any],
    *,
    package_id: str,
    expected_file_count: int,
    confirmed_before_batch: int,
) -> None:
    batch_files = [Path(path) for path in batch["files"]]
    batch_index = int(batch["batch_index"])
    first_file_index = int(batch["start_file_index"])
    _write_qq_send_log(
        package_id,
        "prepare_only_file_batch_start",
        batch_index=batch_index,
        expected_file_count=expected_file_count,
        file_count=len(batch_files),
        total_bytes=int(batch["total_bytes"]),
        start_file_index=first_file_index,
        end_file_index=int(batch["end_file_index"]),
        file_names=[path.name for path in batch_files],
    )
    try:
        _copy_files_to_clipboard(batch_files)
    except QQAutomationError as exc:
        _write_qq_send_log(
            package_id,
            "prepare_only_file_batch_clipboard_failed",
            batch_index=batch_index,
            expected_file_count=expected_file_count,
            file_count=len(batch_files),
            file_names=[path.name for path in batch_files],
            error=str(exc),
        )
        raise QQAutomationError(
            f"无法复制第 {batch_index} 批视频到剪贴板: {batch_files[0]} 等 {len(batch_files)} 个文件",
            expected_file_count=expected_file_count,
            confirmed_file_count=confirmed_before_batch,
            failed_file=str(batch_files[0]) if batch_files else "",
            failed_file_index=first_file_index,
            failed_batch_index=batch_index,
            qq_send_method=QQ_PREPARE_METHOD_NAS_FILE_URL_SIZED_BATCHES,
            pasteboard_paths=exc.details.get("pasteboard_paths", []),
        ) from exc

    _focus_qq_chat_input()
    pyautogui.hotkey("command", "v")
    _wait_for_file_batch_ready(
        batch_files,
        package_id=package_id,
        batch_index=batch_index,
        expected_file_count=expected_file_count,
        confirmed_before_batch=confirmed_before_batch,
        first_file_index=first_file_index,
    )
    _assert_no_qq_file_batch_send_error(
        package_id=package_id,
        batch_index=batch_index,
        phase="before_send",
        video_paths=batch_files,
        expected_file_count=expected_file_count,
        confirmed_before_batch=confirmed_before_batch,
        first_file_index=first_file_index,
    )
    _write_qq_send_log(
        package_id,
        "prepare_only_file_batch_ready",
        batch_index=batch_index,
        expected_file_count=expected_file_count,
        confirmed_file_count=confirmed_before_batch + len(batch_files),
        file_count=len(batch_files),
        file_names=[path.name for path in batch_files],
    )


def _send_file_batch_via_chat_box(
    batch: dict[str, Any],
    *,
    package_id: str,
    expected_file_count: int,
    confirmed_before_batch: int,
) -> None:
    batch_files = [Path(path) for path in batch["files"]]
    batch_index = int(batch["batch_index"])
    first_file_index = int(batch["start_file_index"])
    _write_qq_send_log(
        package_id,
        "chatbox_file_batch_start",
        batch_index=batch_index,
        expected_file_count=expected_file_count,
        file_count=len(batch_files),
        total_bytes=int(batch["total_bytes"]),
        start_file_index=first_file_index,
        end_file_index=int(batch["end_file_index"]),
        file_names=[path.name for path in batch_files],
    )
    try:
        _copy_files_to_clipboard(batch_files)
    except QQAutomationError as exc:
        _write_qq_send_log(
            package_id,
            "file_url_batch_clipboard_failed",
            batch_index=batch_index,
            expected_file_count=expected_file_count,
            file_count=len(batch_files),
            file_names=[path.name for path in batch_files],
            error=str(exc),
        )
        raise QQAutomationError(
            f"无法复制第 {batch_index} 批视频到剪贴板: {batch_files[0]} 等 {len(batch_files)} 个文件",
            expected_file_count=expected_file_count,
            confirmed_file_count=confirmed_before_batch,
            failed_file=str(batch_files[0]) if batch_files else "",
            failed_file_index=first_file_index,
            failed_batch_index=batch_index,
            qq_send_method=QQ_SEND_METHOD_NAS_FILE_URL_SIZED_BATCHES,
            pasteboard_paths=exc.details.get("pasteboard_paths", []),
        ) from exc

    _focus_qq_chat_input()
    pyautogui.hotkey("command", "v")
    _wait_for_file_batch_ready(
        batch_files,
        package_id=package_id,
        batch_index=batch_index,
        expected_file_count=expected_file_count,
        confirmed_before_batch=confirmed_before_batch,
        first_file_index=first_file_index,
    )
    _assert_no_qq_file_batch_send_error(
        package_id=package_id,
        batch_index=batch_index,
        phase="before_send",
        video_paths=batch_files,
        expected_file_count=expected_file_count,
        confirmed_before_batch=confirmed_before_batch,
        first_file_index=first_file_index,
    )
    _send_prepared_message_now()
    _wait_for_file_batch_sent(
        batch_files,
        package_id=package_id,
        batch_index=batch_index,
        expected_file_count=expected_file_count,
        confirmed_before_batch=confirmed_before_batch,
        first_file_index=first_file_index,
    )
    _assert_no_qq_file_batch_send_error(
        package_id=package_id,
        batch_index=batch_index,
        phase="after_send",
        video_paths=batch_files,
        expected_file_count=expected_file_count,
        confirmed_before_batch=confirmed_before_batch,
        first_file_index=first_file_index,
    )
    _write_qq_send_log(
        package_id,
        "chatbox_file_batch_complete",
        batch_index=batch_index,
        expected_file_count=expected_file_count,
        confirmed_file_count=confirmed_before_batch + len(batch_files),
        file_count=len(batch_files),
        file_names=[path.name for path in batch_files],
    )


def _send_single_file_via_chat_box(
    video_path: Path,
    *,
    package_id: str,
    index: int,
    expected_file_count: int,
) -> None:
    _write_qq_send_log(
        package_id,
        "chatbox_single_file_start",
        file_index=index,
        expected_file_count=expected_file_count,
        file_name=video_path.name,
        file_path=str(video_path),
    )
    try:
        _copy_file_to_clipboard(video_path)
    except QQAutomationError as exc:
        _write_qq_send_log(
            package_id,
            "file_url_clipboard_failed",
            file_index=index,
            expected_file_count=expected_file_count,
            file_name=video_path.name,
            file_path=str(video_path),
            error=str(exc),
        )
        raise QQAutomationError(
            f"无法复制第 {index}/{expected_file_count} 个视频到剪贴板: {video_path}",
            expected_file_count=expected_file_count,
            confirmed_file_count=index - 1,
            failed_file=str(video_path),
            failed_file_index=index,
            qq_send_method=QQ_SEND_METHOD_NAS_FILE_URL_SEQUENTIAL,
            pasteboard_paths=exc.details.get("pasteboard_paths", []),
        ) from exc
    _focus_qq_chat_input()
    pyautogui.hotkey("command", "v")
    _wait_for_single_file_ready(video_path, package_id=package_id, index=index, expected_file_count=expected_file_count)
    _assert_no_qq_file_send_error(package_id=package_id, index=index, phase="before_send", video_path=video_path)
    _send_prepared_message_now()
    _wait_for_single_file_sent(video_path, package_id=package_id, index=index, expected_file_count=expected_file_count)
    _assert_no_qq_file_send_error(package_id=package_id, index=index, phase="after_send", video_path=video_path)
    _write_qq_send_log(
        package_id,
        "chatbox_single_file_complete",
        file_index=index,
        expected_file_count=expected_file_count,
        file_name=video_path.name,
    )


def _copy_file_to_clipboard(video_path: Path) -> None:
    _copy_files_to_clipboard([video_path])


def _copy_files_to_clipboard(video_paths: list[Path]) -> None:
    if not video_paths:
        raise QQAutomationError("没有可复制到剪贴板的视频文件", pasteboard_paths=[])
    try:
        pasteboard_paths = _write_file_urls_to_pasteboard(video_paths)
    except QQAutomationError:
        raise
    except Exception as exc:
        raise QQAutomationError(
            f"无法复制视频文件到剪贴板: {video_paths[0]} 等 {len(video_paths)} 个文件",
            pasteboard_paths=[],
        ) from exc

    expected_paths = [_normalize_pasteboard_path(video_path) for video_path in video_paths]
    normalized_paths = [_normalize_pasteboard_path(Path(path)) for path in pasteboard_paths]
    if normalized_paths != expected_paths:
        raise QQAutomationError(
            f"剪贴板没有写入当前批次视频文件: {video_paths[0]} 等 {len(video_paths)} 个文件",
            failed_file=str(video_paths[0]) if video_paths else "",
            expected_pasteboard_paths=expected_paths,
            pasteboard_paths=pasteboard_paths,
        )


def _write_single_file_url_to_pasteboard(video_path: Path) -> list[str]:
    return _write_file_urls_to_pasteboard([video_path])


def _write_file_urls_to_pasteboard(video_paths: list[Path]) -> list[str]:
    _require_macos_automation()
    pasteboard = _general_pasteboard()
    file_urls = [_file_url_for_path(video_path) for video_path in video_paths]
    pasteboard.clearContents()
    if not pasteboard.writeObjects_(file_urls):
        raise QQAutomationError(
            f"macOS 剪贴板拒绝写入视频文件 URL: {video_paths[0]} 等 {len(video_paths)} 个文件",
            failed_file=str(video_paths[0]) if video_paths else "",
            pasteboard_paths=[],
        )
    return _read_file_url_paths_from_pasteboard(pasteboard)


def _general_pasteboard():
    _require_macos_automation()
    return AppKit.NSPasteboard.generalPasteboard()


def _file_url_for_path(video_path: Path):
    _require_macos_automation()
    return AppKit.NSURL.fileURLWithPath_(str(video_path))


def _read_file_url_paths_from_pasteboard(pasteboard) -> list[str]:
    _require_macos_automation()
    urls = pasteboard.readObjectsForClasses_options_([AppKit.NSURL], {}) or []
    paths: list[str] = []
    for url in urls:
        try:
            is_file_url = bool(url.isFileURL())
            path = str(url.path()) if is_file_url else ""
        except Exception:
            continue
        if path:
            paths.append(path)
    return paths


def _normalize_pasteboard_path(video_path: Path) -> str:
    return str(video_path)


def _focus_qq_chat_input() -> None:
    activate_qq()
    window = _qq_main_window_bounds()
    if window is None:
        raise QQAutomationError("无法定位 QQ 主窗口，不能聚焦聊天输入框")
    pyautogui.click(window["x"] + max(420, window["width"] // 2), window["y"] + window["height"] - 90)
    time.sleep(0.2)


def _wait_for_single_file_ready(
    video_path: Path,
    *,
    package_id: str,
    index: int,
    expected_file_count: int,
) -> None:
    deadline = time.time() + 10.0
    last_text = ""
    while time.time() < deadline:
        status_text = _read_qq_file_send_status_text(phase="ready")
        if _qq_text_has_file_send_error(status_text, expected_file_name=video_path.name):
            _raise_file_send_error(video_path, package_id=package_id, index=index, phase="ready", visible_text=status_text)
        visible_text = _read_screen_text()
        last_text = visible_text or last_text
        if _extract_send_button_count(visible_text) == 1 or _count_confirmed_file_names(visible_text, [video_path.name]) == 1:
            return
        time.sleep(0.5)

    raise QQAutomationError(
        f"QQ 未确认第 {index}/{expected_file_count} 个视频已挂载到聊天框: {video_path.name}",
        expected_file_count=expected_file_count,
        confirmed_file_count=index - 1,
        failed_file=str(video_path),
        failed_file_index=index,
        visible_text=last_text[:300],
    )


def _wait_for_file_batch_ready(
    video_paths: list[Path],
    *,
    package_id: str,
    batch_index: int,
    expected_file_count: int,
    confirmed_before_batch: int,
    first_file_index: int,
) -> None:
    batch_file_count = len(video_paths)
    expected_names = [video_path.name for video_path in video_paths]
    deadline = time.time() + max(10.0, batch_file_count * 1.5)
    last_text = ""
    while time.time() < deadline:
        status_text = _read_qq_file_batch_status_text(phase="ready")
        if _qq_text_has_file_batch_send_error(status_text, expected_names=expected_names):
            _raise_file_batch_send_error(
                video_paths,
                package_id=package_id,
                batch_index=batch_index,
                phase="ready",
                visible_text=status_text,
                expected_file_count=expected_file_count,
                confirmed_before_batch=confirmed_before_batch,
                first_file_index=first_file_index,
            )
        visible_text = _read_screen_text()
        last_text = visible_text or last_text
        send_count = max(_extract_send_button_count(status_text) or 0, _extract_send_button_count(visible_text) or 0)
        confirmed_names = max(
            _count_confirmed_file_names(status_text, expected_names),
            _count_confirmed_file_names(visible_text, expected_names),
        )
        if send_count == batch_file_count or confirmed_names == batch_file_count:
            return
        time.sleep(0.5)

    raise QQAutomationError(
        f"QQ 未确认第 {batch_index} 批 {batch_file_count} 个视频已挂载到聊天框",
        expected_file_count=expected_file_count,
        confirmed_file_count=confirmed_before_batch,
        failed_file=str(video_paths[0]) if video_paths else "",
        failed_file_index=first_file_index,
        failed_batch_index=batch_index,
        visible_text=last_text[:300],
    )


def _wait_for_single_file_sent(
    video_path: Path,
    *,
    package_id: str,
    index: int,
    expected_file_count: int,
) -> None:
    deadline = time.time() + 12.0
    last_text = ""
    while time.time() < deadline:
        status_text = _read_qq_file_send_status_text(phase="sent")
        if _qq_text_has_file_send_error(status_text, expected_file_name=video_path.name):
            _raise_file_send_error(video_path, package_id=package_id, index=index, phase="sent", visible_text=status_text)
        visible_text = _read_screen_text()
        last_text = visible_text or last_text
        if _count_confirmed_file_names(visible_text, [video_path.name]) == 1 and _extract_send_button_count(visible_text) != 1:
            return
        time.sleep(0.6)

    raise QQAutomationError(
        f"QQ 未确认第 {index}/{expected_file_count} 个视频已经发送完成: {video_path.name}",
        expected_file_count=expected_file_count,
        confirmed_file_count=index - 1,
        failed_file=str(video_path),
        failed_file_index=index,
        visible_text=last_text[:300],
    )


def _wait_for_file_batch_sent(
    video_paths: list[Path],
    *,
    package_id: str,
    batch_index: int,
    expected_file_count: int,
    confirmed_before_batch: int,
    first_file_index: int,
) -> None:
    batch_file_count = len(video_paths)
    expected_names = [video_path.name for video_path in video_paths]
    deadline = time.time() + max(12.0, batch_file_count * 2.0)
    last_text = ""
    while time.time() < deadline:
        status_text = _read_qq_file_batch_status_text(phase="sent")
        if _qq_text_has_file_batch_send_error(status_text, expected_names=expected_names):
            _raise_file_batch_send_error(
                video_paths,
                package_id=package_id,
                batch_index=batch_index,
                phase="sent",
                visible_text=status_text,
                expected_file_count=expected_file_count,
                confirmed_before_batch=confirmed_before_batch,
                first_file_index=first_file_index,
            )
        visible_text = _read_screen_text()
        last_text = visible_text or last_text
        confirmed_names = max(
            _count_confirmed_file_names(status_text, expected_names),
            _count_confirmed_file_names(visible_text, expected_names),
        )
        send_count = max(_extract_send_button_count(status_text) or 0, _extract_send_button_count(visible_text) or 0)
        if confirmed_names > 0 and send_count != batch_file_count:
            return
        time.sleep(0.6)

    raise QQAutomationError(
        f"QQ 未确认第 {batch_index} 批 {batch_file_count} 个视频已经发送完成",
        expected_file_count=expected_file_count,
        confirmed_file_count=confirmed_before_batch,
        failed_file=str(video_paths[0]) if video_paths else "",
        failed_file_index=first_file_index,
        failed_batch_index=batch_index,
        visible_text=last_text[:300],
    )


def _assert_no_qq_file_send_error(
    *,
    package_id: str,
    index: int,
    phase: str,
    video_path: Path | None = None,
) -> None:
    visible_text = _read_qq_file_send_status_text(phase=phase)
    expected_file_name = video_path.name if video_path else ""
    if _qq_text_has_file_send_error(visible_text, expected_file_name=expected_file_name):
        _raise_file_send_error(video_path or Path(""), package_id=package_id, index=index, phase=phase, visible_text=visible_text)


def _assert_no_qq_file_batch_send_error(
    *,
    package_id: str,
    batch_index: int,
    phase: str,
    video_paths: list[Path],
    expected_file_count: int,
    confirmed_before_batch: int,
    first_file_index: int,
) -> None:
    visible_text = _read_qq_file_batch_status_text(phase=phase)
    if _qq_text_has_file_batch_send_error(visible_text, expected_names=[video_path.name for video_path in video_paths]):
        _raise_file_batch_send_error(
            video_paths,
            package_id=package_id,
            batch_index=batch_index,
            phase=phase,
            visible_text=visible_text,
            expected_file_count=expected_file_count,
            confirmed_before_batch=confirmed_before_batch,
            first_file_index=first_file_index,
        )


def _read_qq_file_send_status_text(*, phase: str) -> str:
    window = _qq_main_window_bounds()
    if window is None:
        return ""
    return _read_screen_text(_qq_file_send_status_region(window, phase=phase))


def _read_qq_file_batch_status_text(*, phase: str) -> str:
    texts = [
        _read_qq_file_send_status_text(phase=phase),
        _read_qq_accessibility_button_text(),
        _read_qq_accessibility_text(),
        _read_screen_text(),
    ]
    return "\n".join(text for text in texts if text)


def _qq_file_send_status_region(window: dict[str, int], *, phase: str) -> dict[str, int]:
    chat_left = window["x"] + min(max(360, window["width"] // 3), max(360, window["width"] - 360))
    right_padding = 20
    bottom = window["y"] + window["height"] - 35
    if phase in {"ready", "before_send"}:
        top = window["y"] + max(200, window["height"] - 300)
    else:
        top = window["y"] + max(130, int(window["height"] * 0.45))
    if top >= bottom:
        top = window["y"] + max(90, window["height"] - 220)
    return {
        "x": chat_left,
        "y": top,
        "width": max(260, window["x"] + window["width"] - chat_left - right_padding),
        "height": max(120, bottom - top),
    }


def _qq_text_has_file_send_error(visible_text: str, *, expected_file_name: str = "") -> bool:
    text = str(visible_text or "")
    if not expected_file_name:
        return False
    expected_file_text = _normalize_compare_text(expected_file_name)
    lines = [line for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        if expected_file_text not in _normalize_compare_text(line):
            continue
        current_file_block = "\n".join(lines[index : index + 3])
        if any(marker in current_file_block for marker in QQ_FILE_SEND_ERROR_MARKERS):
            return True
    return False


def _qq_text_has_file_batch_send_error(visible_text: str, *, expected_names: list[str]) -> bool:
    text = str(visible_text or "")
    normalized_expected_names = [_normalize_compare_text(expected_name) for expected_name in expected_names]
    normalized_text = _normalize_compare_text(text)
    has_current_file_name = any(expected_name and expected_name in normalized_text for expected_name in normalized_expected_names)
    if any(marker in text for marker in ("文件总大小超过", "转为闪传", "闪传发送")):
        return True
    if has_current_file_name and any(marker in text for marker in QQ_FILE_SEND_FLASH_MARKERS):
        return True
    if not expected_names:
        return False
    lines = [line for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        normalized_line = _normalize_compare_text(line)
        if not any(expected_name and expected_name in normalized_line for expected_name in normalized_expected_names):
            continue
        current_file_block = "\n".join(lines[index : index + 3])
        if any(marker in current_file_block for marker in QQ_FILE_SEND_ERROR_MARKERS):
            return True
    return False


def _raise_file_send_error(
    video_path: Path,
    *,
    package_id: str,
    index: int,
    phase: str,
    visible_text: str,
) -> None:
    _write_qq_send_log(
        package_id,
        "chatbox_file_send_error_marker",
        file_index=index,
        phase=phase,
        file_name=video_path.name if str(video_path) else "",
        visible_text=str(visible_text or "")[:300],
    )
    raise QQAutomationError(
        f"QQ 第 {index} 个视频发送出现闪送或异常提示，已停止后续发送和回写。",
        confirmed_file_count=index - 1,
        failed_file=str(video_path) if str(video_path) else "",
        failed_file_index=index,
        visible_text=str(visible_text or "")[:300],
    )


def _raise_file_batch_send_error(
    video_paths: list[Path],
    *,
    package_id: str,
    batch_index: int,
    phase: str,
    visible_text: str,
    expected_file_count: int,
    confirmed_before_batch: int,
    first_file_index: int,
) -> None:
    file_names = [video_path.name for video_path in video_paths]
    _write_qq_send_log(
        package_id,
        "chatbox_file_batch_send_error_marker",
        batch_index=batch_index,
        phase=phase,
        file_names=file_names,
        visible_text=str(visible_text or "")[:300],
    )
    raise QQAutomationError(
        f"QQ 第 {batch_index} 批视频发送出现闪传或异常提示，已停止后续发送和回写。",
        expected_file_count=expected_file_count,
        confirmed_file_count=confirmed_before_batch,
        failed_file=str(video_paths[0]) if video_paths else "",
        failed_file_index=first_file_index,
        failed_batch_index=batch_index,
        visible_text=str(visible_text or "")[:300],
    )


def _create_file_staging_dir(video_paths: list[Path], *, package_id: str) -> dict[str, Any]:
    if not video_paths:
        raise QQAutomationError("没有可加入发送目录的视频文件")

    safe_package_id = _safe_staging_name(package_id or "package")
    staging_dir = PACKAGE_STAGING_DIR / f"{int(time.time() * 1000)}-{safe_package_id}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    staging_files: list[str] = []
    for index, video_path in enumerate(video_paths, start=1):
        link_name = f"{index:02d}-{_safe_staging_name(video_path.name)}"
        link_path = staging_dir / link_name
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        link_path.symlink_to(video_path)
        staging_files.append(str(link_path))

    staging_file_count = len([path for path in staging_dir.iterdir() if path.is_file() or path.is_symlink()])
    if staging_file_count != len(video_paths):
        raise QQAutomationError(
            f"发送临时目录文件数量异常：应有 {len(video_paths)} 个，实际 {staging_file_count} 个。已停止发送。",
            expected_file_count=len(video_paths),
            qq_staging_dir=str(staging_dir),
            qq_staging_file_count=staging_file_count,
        )
    return {
        "qq_staging_dir": str(staging_dir),
        "qq_staging_files": staging_files,
        "qq_staging_file_count": staging_file_count,
        "staging_dir": staging_dir,
        "staging_file_count": staging_file_count,
    }


def _safe_staging_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value or "file")
    safe = "".join(char if char.isalnum() or char in "._- " else "_" for char in normalized).strip()
    return safe or "file"


def _attach_files_from_staging(staging_dir: Path, expected_file_count: int) -> None:
    activate_qq()
    _click_qq_file_button()
    _select_all_files_in_open_panel(staging_dir, expected_file_count)
    time.sleep(max(1.5, expected_file_count * 0.45))


def _click_qq_file_button() -> None:
    if _click_qq_file_button_by_accessibility():
        time.sleep(0.8)
        return

    window = _qq_main_window_bounds()
    if window is None:
        raise QQAutomationError("无法定位 QQ 主窗口，不能打开文件选择器")

    # In QQ 6.x for Mac the file button sits on the composer toolbar near the bottom-left of the chat pane.
    file_button_x = window["x"] + 401
    file_button_y = window["y"] + window["height"] - 174
    pyautogui.click(file_button_x, file_button_y)
    time.sleep(0.8)


def _click_qq_file_button_by_accessibility() -> bool:
    applescript = '''
tell application "System Events"
    tell process "QQ"
        repeat with theWindow in windows
            try
                set theButtons to every button of entire contents of theWindow whose description is "文件"
                if (count of theButtons) is greater than 0 then
                    click item 1 of theButtons
                    return "ok"
                end if
            end try
        end repeat
    end tell
end tell
return "missing"
'''
    try:
        result = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, check=True)
    except subprocess.SubprocessError:
        return False
    return result.stdout.strip() == "ok"


def _select_all_files_in_open_panel(staging_dir: Path, expected_file_count: int) -> None:
    applescript = f'''
tell application "System Events"
    keystroke "g" using {{command down, shift down}}
    delay 0.2
    set the clipboard to "{_escape_applescript(str(staging_dir))}"
    keystroke "v" using {{command down}}
    delay 0.2
    key code 36
    delay 0.8
    set expectedNames to {{{_applescript_string_list([path.name for path in _staging_file_paths(staging_dir)])}}}
    set foundCount to 0
    set deadline to (current date) + 4
    repeat while (current date) < deadline
        set foundCount to 0
        try
            set frontProcess to first process whose frontmost is true
            tell frontProcess
                repeat with expectedName in expectedNames
                    try
                        set matchedElements to every UI element of entire contents of front window whose name contains expectedName
                        if (count of matchedElements) > 0 then set foundCount to foundCount + 1
                    end try
                end repeat
            end tell
        end try
        if foundCount > 0 then exit repeat
        delay 0.2
    end repeat
    if foundCount = 0 then error "打开文件面板未显示 staging 目录里的视频文件"
    keystroke "a" using {{command down}}
    delay 0.5
    key code 36
end tell
'''
    try:
        subprocess.run(["osascript", "-e", applescript], check=True)
    except subprocess.CalledProcessError as exc:
        raise QQAutomationError(
            f"QQ 文件选择器未进入发送临时目录，无法确认会选择全部 {expected_file_count} 个视频。",
            expected_file_count=expected_file_count,
            qq_staging_dir=str(staging_dir),
            qq_staging_file_count=len(_staging_file_paths(staging_dir)),
        ) from exc
    time.sleep(0.8)


def _qq_main_window_bounds() -> dict[str, int] | None:
    _require_macos_automation()
    windows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID)
    candidates: list[dict[str, int]] = []
    for window in windows:
        if window.get("kCGWindowOwnerName") != "QQ":
            continue
        bounds = window.get("kCGWindowBounds") or {}
        width = int(bounds.get("Width") or 0)
        height = int(bounds.get("Height") or 0)
        if width < 700 or height < 500:
            continue
        candidates.append(
            {
                "x": int(bounds.get("X") or 0),
                "y": int(bounds.get("Y") or 0),
                "width": width,
                "height": height,
            }
        )
    if not candidates:
        return None
    return max(candidates, key=lambda item: item["width"] * item["height"])


def _verify_qq_pending_files(video_paths: list[Path], *, package_id: str = "") -> int:
    expected_file_count = len(video_paths)
    if expected_file_count <= 0:
        raise QQAutomationError("没有可校验的视频文件")

    expected_names = [video_path.name for video_path in video_paths]
    deadline = time.time() + max(8.0, expected_file_count * 1.5)
    last_text = ""
    last_detected_count = 0
    while time.time() < deadline:
        sources = _read_qq_pending_file_confirmation_sources()
        visible_text = _join_confirmation_sources(sources)
        last_text = visible_text or last_text
        confirmed_count = _count_confirmed_file_names(sources["status_region"], expected_names)
        send_count = max(
            (_extract_send_button_count(sources["status_region"]) or 0),
            (_extract_send_button_count(sources["accessibility_buttons"]) or 0),
        )
        last_detected_count = max(send_count, confirmed_count)
        _write_qq_send_log(
            package_id,
            "pending_files_confirmation_poll",
            expected_file_count=expected_file_count,
            confirmed_file_count=last_detected_count,
            send_button_count=send_count,
            file_name_count=confirmed_count,
            visible_text=visible_text[:300],
        )
        if send_count == expected_file_count or confirmed_count == expected_file_count:
            return expected_file_count
        time.sleep(0.6)

    detected_count = last_detected_count
    raise QQAutomationError(
        f"QQ 没有确认挂载全部视频：应挂载 {expected_file_count} 个，识别到 {detected_count} 个。"
        "已停止发送文案和回写 Windows，请检查 QQ 文件选择窗口或权限。",
        expected_file_count=expected_file_count,
        confirmed_file_count=detected_count,
        visible_text=last_text[:300],
    )


def _read_qq_pending_file_confirmation_sources() -> dict[str, str]:
    return {
        "status_region": _read_qq_file_send_status_text(phase="ready"),
        "accessibility_buttons": _read_qq_accessibility_button_text(),
        "accessibility_text": _read_qq_accessibility_text(),
        "full_screen": _read_screen_text(),
    }


def _join_confirmation_sources(sources: dict[str, str]) -> str:
    return "\n".join(text for text in sources.values() if text)


def _read_qq_accessibility_button_text() -> str:
    applescript = '''
tell application "System Events"
    tell process "QQ"
        set collectedText to {}
        repeat with theWindow in windows
            try
                set collectedText to collectedText & my buttonValues(theWindow)
            end try
        end repeat
    end tell
end tell
return my joinText(collectedText)

on buttonValues(rootElement)
    set valuesList to {}
    try
        set buttonElements to every button of entire contents of rootElement
        repeat with buttonElement in buttonElements
            try
                set elementName to name of buttonElement
                if elementName is not missing value and elementName is not "" then set end of valuesList to elementName as text
            end try
            try
                set elementDescription to description of buttonElement
                if elementDescription is not missing value and elementDescription is not "" then set end of valuesList to elementDescription as text
            end try
            try
                set elementValue to value of buttonElement
                if elementValue is not missing value and elementValue is not "" then set end of valuesList to elementValue as text
            end try
        end repeat
    end try
    return valuesList
end buttonValues

on joinText(valuesList)
    set oldDelimiters to AppleScript's text item delimiters
    set AppleScript's text item delimiters to linefeed
    set joinedText to valuesList as text
    set AppleScript's text item delimiters to oldDelimiters
    return joinedText
end joinText
'''
    try:
        result = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, timeout=4, check=True)
    except (subprocess.SubprocessError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip()


def _read_qq_accessibility_text() -> str:
    applescript = '''
tell application "System Events"
    tell process "QQ"
        set collectedText to {}
        repeat with theWindow in windows
            try
                set collectedText to collectedText & my textValues(theWindow)
            end try
        end repeat
    end tell
end tell
return my joinText(collectedText)

on textValues(rootElement)
    set valuesList to {}
    try
        set elementName to name of rootElement
        if elementName is not missing value and elementName is not "" then set end of valuesList to elementName as text
    end try
    try
        set elementValue to value of rootElement
        if elementValue is not missing value and elementValue is not "" then set end of valuesList to elementValue as text
    end try
    try
        set elementDescription to description of rootElement
        if elementDescription is not missing value and elementDescription is not "" then set end of valuesList to elementDescription as text
    end try
    try
        repeat with childElement in UI elements of rootElement
            set valuesList to valuesList & my textValues(childElement)
        end repeat
    end try
    return valuesList
end textValues

on joinText(valuesList)
    set oldDelimiters to AppleScript's text item delimiters
    set AppleScript's text item delimiters to linefeed
    set joinedText to valuesList as text
    set AppleScript's text item delimiters to oldDelimiters
    return joinedText
end joinText
'''
    try:
        result = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, timeout=4, check=True)
    except (subprocess.SubprocessError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip()


def _read_screen_text(region: dict[str, int] | None = None) -> str:
    return "\n".join(item["text"] for item in _read_screen_text_items(region))


def _read_screen_text_items(region: dict[str, int] | None = None) -> list[dict[str, Any]]:
    _require_macos_automation()
    objc.loadBundle("Vision", globals(), bundle_path="/System/Library/Frameworks/Vision.framework")
    rect = Quartz.CGRectInfinite
    region_x = 0
    region_y = 0
    region_width = 0
    region_height = 0
    if region:
        region_x = int(region["x"])
        region_y = int(region["y"])
        region_width = int(region["width"])
        region_height = int(region["height"])
        rect = Quartz.CGRectMake(
            region_x,
            region_y,
            region_width,
            region_height,
        )
    screenshot = Quartz.CGWindowListCreateImage(
        rect,
        Quartz.kCGWindowListOptionOnScreenOnly,
        Quartz.kCGNullWindowID,
        Quartz.kCGWindowImageDefault,
    )
    request = VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLanguages_(["zh-Hans", "en-US"])
    request.setUsesLanguageCorrection_(False)
    handler = VNImageRequestHandler.alloc().initWithCGImage_options_(screenshot, {})
    if not handler.performRequests_error_([request], None):
        return []

    items: list[dict[str, Any]] = []
    results = request.results() or []
    for observation in results:
        candidates = observation.topCandidates_(1)
        if candidates:
            text = str(candidates[0].string())
            bounding_box = observation.boundingBox()
            if region:
                x = region_x + float(bounding_box.origin.x) * region_width
                y = region_y + (1.0 - float(bounding_box.origin.y) - float(bounding_box.size.height)) * region_height
                width = float(bounding_box.size.width) * region_width
                height = float(bounding_box.size.height) * region_height
            else:
                x = y = width = height = 0.0
            items.append(
                {
                    "text": text,
                    "center_x": int(x + width / 2),
                    "center_y": int(y + height / 2),
                    "x": int(x),
                    "y": int(y),
                    "width": int(width),
                    "height": int(height),
                }
            )
    return items


def _count_confirmed_file_names(visible_text: str, expected_names: list[str]) -> int:
    normalized_text = _normalize_compare_text(visible_text)
    count = 0
    for expected_name in expected_names:
        if _normalize_compare_text(expected_name) in normalized_text:
            count += 1
    return count


def _extract_send_button_count(visible_text: str) -> int | None:
    import re

    normalized = visible_text.replace("（", "(").replace("）", ")")
    matches = re.findall(r"发送\s*[(]\s*(\d+)\s*[)]", normalized)
    if not matches:
        return None
    try:
        return max(int(match) for match in matches)
    except ValueError:
        return None


def _normalize_compare_text(value: str) -> str:
    return "".join(
        char.lower()
        for char in unicodedata.normalize("NFKC", value or "")
        if char.isalnum() or char in "._-"
    )


def _confirm_qq_file_send(expected_file_count: int) -> None:
    # QQ shows a modal such as "发送(8)" after files are pasted; Enter activates its default send button.
    time.sleep(max(1.5, expected_file_count * 0.25))
    pyautogui.hotkey("enter")
    time.sleep(max(1.2, expected_file_count * 0.25))


def _escape_applescript(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _applescript_string_list(values: list[str]) -> str:
    return ", ".join(f'"{_escape_applescript(value)}"' for value in values)


def _applescript_alias_list(paths: list[Path]) -> str:
    return ", ".join(f'(POSIX file "{_escape_applescript(str(path))}") as alias' for path in paths)


def _staging_file_paths(staging_dir: Path) -> list[Path]:
    return sorted(path for path in staging_dir.iterdir() if path.is_file() or path.is_symlink())


def _target_confirmation_text(clicked_name: str, search_text: str, chat_header_text: str) -> str:
    parts = [clicked_name, chat_header_text, search_text]
    return "\n".join(part for part in parts if part).strip()


def _target_confirmation_source(clicked_name: str, chat_header_text: str, search_text: str) -> str:
    if clicked_name:
        return "accessibility_search_result"
    if chat_header_text:
        return "chat_header_ocr"
    if search_text:
        return "search_result_ocr"
    return ""


def _extract_confirmed_target_digits(confirmation_text: str, target_digits: str) -> str:
    for digit_group in _digit_groups(confirmation_text):
        if digit_group == target_digits:
            return digit_group
    return ""


def _digit_groups(value: str) -> list[str]:
    import re

    return re.findall(r"\d+", str(value or ""))


def _with_staging_paths(resolved_videos: list[dict[str, Any]], staging_files: list[str]) -> list[dict[str, Any]]:
    updated: list[dict[str, Any]] = []
    for index, video in enumerate(resolved_videos):
        item = dict(video)
        if index < len(staging_files):
            item["qq_staging_path"] = staging_files[index]
        updated.append(item)
    return updated


def _write_qq_send_log(package_id: str, stage: str, **fields: Any) -> None:
    QQ_SEND_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "time": datetime.now(timezone.utc).isoformat(),
        "package_id": package_id,
        "stage": stage,
        **fields,
    }
    try:
        import json

        with QQ_SEND_LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    except OSError:
        return
