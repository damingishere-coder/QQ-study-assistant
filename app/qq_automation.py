import subprocess
import time
import unicodedata
from pathlib import Path
from typing import Any

import objc
import pyautogui
import pyperclip
import Quartz

from .config import (
    DEFAULT_NAS_MOUNT_NAME,
    DEFAULT_NAS_UNC_PATH,
    DEFAULT_SENDER_QQ_NUMBER,
    DEFAULT_TARGET_QQ_NUMBER,
    PACKAGE_STAGING_DIR,
)


class QQAutomationError(RuntimeError):
    pass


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
    subprocess.run(["open", "-a", "QQ"], check=True)
    time.sleep(1.2)


def prepare_qq_message(task_data: dict[str, Any], final_message_text: str) -> dict[str, str]:
    video_path = resolve_video_path(task_data)
    ensure_video_exists(video_path)
    target_qq_number = str(task_data.get("target_qq_number") or task_data.get("qq_number") or DEFAULT_TARGET_QQ_NUMBER)
    customer_name = str(task_data.get("customer_name") or "").strip()
    sender_qq_number = str(task_data.get("sender_qq_number") or DEFAULT_SENDER_QQ_NUMBER)

    activate_qq()
    target_confirmation = _open_and_confirm_target_contact(target_qq_number, customer_name=customer_name)
    confirmed_file_count = _attach_files([video_path])

    return {
        "sender_qq_number": sender_qq_number,
        "target_qq_number": target_confirmation["target_qq_number"],
        "resolved_video_path": str(video_path),
        "qq_target_confirmed": target_confirmation["qq_target_confirmed"],
        "qq_target_customer_name": target_confirmation["qq_target_customer_name"],
        "qq_target_confirmation_text": target_confirmation["qq_target_confirmation_text"],
        "qq_expected_file_count": 1,
        "qq_confirmed_file_count": confirmed_file_count,
    }


def prepare_qq_package(package_data: dict[str, Any], final_message_text: str) -> dict[str, Any]:
    prepared = _resolve_package_videos(package_data)
    target_qq_number = str(package_data.get("target_qq_number") or package_data.get("qq_number") or DEFAULT_TARGET_QQ_NUMBER)
    customer_name = str(package_data.get("customer_name") or "").strip()
    sender_qq_number = str(package_data.get("sender_qq_number") or DEFAULT_SENDER_QQ_NUMBER)

    activate_qq()
    target_confirmation = _open_and_confirm_target_contact(target_qq_number, customer_name=customer_name)
    _attach_files([Path(video["resolved_video_path"]) for video in prepared])

    return {
        "sender_qq_number": sender_qq_number,
        "target_qq_number": target_confirmation["target_qq_number"],
        "qq_target_confirmed": target_confirmation["qq_target_confirmed"],
        "qq_target_customer_name": target_confirmation["qq_target_customer_name"],
        "qq_target_confirmation_text": target_confirmation["qq_target_confirmation_text"],
        "resolved_videos": prepared,
    }


def prepare_and_send_qq_package(package_data: dict[str, Any], final_message_text: str) -> dict[str, Any]:
    resolved_videos = _resolve_package_videos(package_data)
    target_qq_number = str(package_data.get("target_qq_number") or package_data.get("qq_number") or DEFAULT_TARGET_QQ_NUMBER)
    customer_name = str(package_data.get("customer_name") or "").strip()
    sender_qq_number = str(package_data.get("sender_qq_number") or DEFAULT_SENDER_QQ_NUMBER)

    activate_qq()
    target_confirmation = _open_and_confirm_target_contact(target_qq_number, customer_name=customer_name)
    confirmed_file_count = _attach_and_send_files(
        [Path(video["resolved_video_path"]) for video in resolved_videos],
        package_id=str(package_data.get("package_id") or ""),
    )
    _paste_text(final_message_text)
    send_prepared_message()

    return {
        "sender_qq_number": sender_qq_number,
        "target_qq_number": target_confirmation["target_qq_number"],
        "qq_target_confirmed": target_confirmation["qq_target_confirmed"],
        "qq_target_customer_name": target_confirmation["qq_target_customer_name"],
        "qq_target_confirmation_text": target_confirmation["qq_target_confirmation_text"],
        "resolved_videos": resolved_videos,
        "sent_video_ids": _ids_from_resolved_videos(resolved_videos, "video_id"),
        "task_ids": _ids_from_resolved_videos(resolved_videos, "task_id"),
        "qq_send_status": "已发送",
        "qq_expected_file_count": len(resolved_videos),
        "qq_confirmed_file_count": confirmed_file_count,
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


def send_prepared_message() -> None:
    activate_qq()
    pyautogui.hotkey("enter")
    time.sleep(0.6)


def _open_and_confirm_target_contact(target_qq_number: str, *, customer_name: str = "") -> dict[str, Any]:
    target_digits = _digits_only(target_qq_number)
    if not target_digits:
        raise QQAutomationError("客户资料包缺少有效 QQ 号，已停止发送，避免误发给当前聊天窗口")

    window = _qq_main_window_bounds()
    if window is None:
        raise QQAutomationError("无法定位 QQ 主窗口，不能安全搜索并确认客户 QQ，已停止发送")

    _search_contact(target_digits)
    search_match = _wait_for_target_search_result(target_digits, customer_name, window)
    clicked_name = _click_target_search_result_by_accessibility(target_digits)
    if not clicked_name:
        pyautogui.click(search_match["center_x"], search_match["center_y"])
    time.sleep(1.0)
    _wait_until_search_result_closed(target_digits, window)
    chat_header_text = _read_screen_text(_qq_chat_header_region(window))
    if customer_name and _normalize_compare_text(customer_name) not in _normalize_compare_text(chat_header_text):
        raise QQAutomationError(
            f"QQ 已打开搜索结果，但聊天标题未识别到客户 {customer_name}，已停止发送，避免误发。"
        )

    return {
        "target_qq_number": target_digits,
        "qq_target_confirmed": True,
        "qq_target_customer_name": customer_name,
        "qq_target_confirmation_text": (clicked_name or chat_header_text)[:300],
    }


def _search_contact(target_qq_number: str) -> None:
    window = _qq_main_window_bounds()
    if window is not None:
        pyautogui.click(window["x"] + 140, window["y"] + 55)
        time.sleep(0.2)
    pyautogui.hotkey("command", "f")
    time.sleep(0.2)
    pyautogui.hotkey("command", "a")
    time.sleep(0.1)
    pyperclip.copy(target_qq_number)
    pyautogui.hotkey("command", "v")
    time.sleep(0.8)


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
        visible_text = _read_screen_text(region)
        last_text = visible_text or last_text
        if _search_result_text_matches(visible_text, target_digits, customer_name):
            return {
                "center_x": window["x"] + 135,
                "center_y": window["y"] + 110,
                "confirmation_text": visible_text[:300],
            }
        time.sleep(0.4)

    raise QQAutomationError(
        f"QQ 搜索结果里没有识别到目标 QQ {target_digits}"
        f"{' / ' + customer_name if customer_name else ''}，已停止发送，避免误发。"
        f"最后识别内容：{last_text[:160]}"
    )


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


def _wait_until_search_result_closed(target_digits: str, window: dict[str, int]) -> None:
    deadline = time.time() + 5.0
    region = _qq_search_results_region(window)
    last_text = ""
    while time.time() < deadline:
        visible_text = _read_screen_text(region)
        last_text = visible_text or last_text
        if target_digits not in _digits_only(visible_text) and "进入综合搜索" not in visible_text:
            return
        time.sleep(0.3)
    raise QQAutomationError(
        f"已找到客户 QQ {target_digits}，但无法确认已经进入该客户会话，已停止发送。"
        f"当前搜索区域文字：{last_text[:160] or '空'}"
    )


def _search_result_text_matches(visible_text: str, target_digits: str, customer_name: str) -> bool:
    if target_digits not in _digits_only(visible_text):
        return False
    normalized_text = _normalize_compare_text(visible_text)
    normalized_customer = _normalize_compare_text(customer_name)
    if normalized_customer and normalized_customer in normalized_text:
        return True
    return any(marker in visible_text for marker in ("联系人", "我的好友", "来自"))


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


def _attach_files(video_paths: list[Path], *, package_id: str = "") -> int:
    _attach_files_from_staging(_create_file_staging_dir(video_paths, package_id=package_id), len(video_paths))
    return _verify_qq_pending_files(video_paths)


def _attach_and_send_files(video_paths: list[Path], *, package_id: str = "") -> int:
    if not video_paths:
        raise QQAutomationError("没有可发送的视频文件")
    confirmed_file_count = _attach_files(video_paths, package_id=package_id)
    _confirm_qq_file_send(expected_file_count=len(video_paths))
    return confirmed_file_count


def _create_file_staging_dir(video_paths: list[Path], *, package_id: str) -> Path:
    if not video_paths:
        raise QQAutomationError("没有可加入发送目录的视频文件")

    safe_package_id = _safe_staging_name(package_id or "package")
    staging_dir = PACKAGE_STAGING_DIR / f"{int(time.time())}-{safe_package_id}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    for index, video_path in enumerate(video_paths, start=1):
        link_name = f"{index:02d}-{_safe_staging_name(video_path.name)}"
        link_path = staging_dir / link_name
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        link_path.symlink_to(video_path)
    return staging_dir


def _safe_staging_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value or "file")
    safe = "".join(char if char.isalnum() or char in "._- " else "_" for char in normalized).strip()
    return safe or "file"


def _attach_files_from_staging(staging_dir: Path, expected_file_count: int) -> None:
    activate_qq()
    _click_qq_file_button()
    _select_all_files_in_open_panel(staging_dir)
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


def _select_all_files_in_open_panel(staging_dir: Path) -> None:
    applescript = f'''
tell application "System Events"
    keystroke "g" using {{command down, shift down}}
    delay 0.2
    keystroke "{_escape_applescript(str(staging_dir))}"
    delay 0.2
    key code 36
    delay 0.8
    keystroke "a" using {{command down}}
    delay 0.2
    key code 36
end tell
'''
    subprocess.run(["osascript", "-e", applescript], check=True)
    time.sleep(0.8)


def _qq_main_window_bounds() -> dict[str, int] | None:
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


def _verify_qq_pending_files(video_paths: list[Path]) -> int:
    expected_file_count = len(video_paths)
    if expected_file_count <= 0:
        raise QQAutomationError("没有可校验的视频文件")

    expected_names = [video_path.name for video_path in video_paths]
    deadline = time.time() + max(8.0, expected_file_count * 1.5)
    last_text = ""
    while time.time() < deadline:
        visible_text = _read_screen_text()
        last_text = visible_text or last_text
        confirmed_count = _count_confirmed_file_names(visible_text, expected_names)
        send_count = _extract_send_button_count(visible_text)
        if send_count == expected_file_count or confirmed_count == expected_file_count:
            return expected_file_count
        time.sleep(0.6)

    detected_count = max(_extract_send_button_count(last_text) or 0, _count_confirmed_file_names(last_text, expected_names))
    raise QQAutomationError(
        f"QQ 没有确认挂载全部视频：应挂载 {expected_file_count} 个，识别到 {detected_count} 个。"
        "已停止发送文案和回写 Windows，请检查 QQ 文件选择窗口或权限。"
    )


def _read_screen_text(region: dict[str, int] | None = None) -> str:
    objc.loadBundle("Vision", globals(), bundle_path="/System/Library/Frameworks/Vision.framework")
    rect = Quartz.CGRectInfinite
    if region:
        rect = Quartz.CGRectMake(
            int(region["x"]),
            int(region["y"]),
            int(region["width"]),
            int(region["height"]),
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
        return ""

    lines: list[str] = []
    results = request.results() or []
    for observation in results:
        candidates = observation.topCandidates_(1)
        if candidates:
            lines.append(str(candidates[0].string()))
    return "\n".join(lines)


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
