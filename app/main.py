import json
import subprocess
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import (
    ALLOWED_RESULT_STATUS,
    APP_NAME,
    APP_VERSION,
    DEFAULT_WINDOWS_BASE_URL,
    STATIC_DIR,
    TEMPLATES_DIR,
    DEFAULT_LOCAL_STATUS,
    ensure_directories,
)
from .models import (
    CallbackRetryPayload,
    PackageCallbackPayload,
    PackageListResponse,
    PackageManualResultPayload,
    PackageQueueStartPayload,
    QQPreparePayload,
    QQPreparePackagePayload,
    QQSendPayload,
    TaskListResponse,
    TaskResultPayload,
    WindowsBaseUrlPayload,
    WindowsCallbackPayload,
)
from .qq_automation import (
    QQAutomationError,
    build_package_send_plan,
    longmao_vpn_disabled_for_qq_send,
    prepare_and_send_qq_package,
    prepare_qq_message,
    prepare_qq_package,
    prepare_qq_package_for_manual_send,
    resolve_video_path,
    send_prepared_message,
)
from .storage import (
    get_today_package_store,
    list_tasks,
    list_today_packages,
    load_task,
    load_today_package,
    load_windows_base_url,
    normalize_windows_base_url,
    save_package_refresh_error,
    save_task,
    save_today_package,
    save_today_packages,
    upsert_today_package,
    save_windows_base_url,
    video_file_path,
)


ensure_directories()

app = FastAPI(title="Mac QQ Sender", version=APP_VERSION)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

WINDOWS_CONNECTION_ERROR_PREFIX = (
    "连接 Windows 后台失败，请确认 Windows 已启动 8765 服务，并且 Mac 能访问 "
    "http://192.168.1.25:8765/api/health"
)
LOCAL_TIMEZONE = timezone(timedelta(hours=8))
PACKAGE_QQ_NAS_FINDER_BULK_VERSION = "nas-finder-bulk-v1"
PACKAGE_QQ_FILE_URL_SEQUENTIAL_VERSION = "nas-file-url-sequential-v1"
PACKAGE_QQ_FILE_URL_SIZED_BATCHES_VERSION = "nas-file-url-sized-batches-v1"
PACKAGE_QQ_AUTO_SEND_VERSION = PACKAGE_QQ_FILE_URL_SIZED_BATCHES_VERSION
PACKAGE_QQ_RETRY_ALLOWED_VERSIONS = {
    PACKAGE_QQ_NAS_FINDER_BULK_VERSION,
    PACKAGE_QQ_FILE_URL_SEQUENTIAL_VERSION,
    PACKAGE_QQ_FILE_URL_SIZED_BATCHES_VERSION,
}
QUEUE_LOCK = threading.Lock()
SEND_PACKAGE_QUEUE_STATE: dict[str, Any] = {}


def _parse_task_json(raw_task_json: str) -> dict[str, Any]:
    try:
        task_data = json.loads(raw_task_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"task_json 不是合法 JSON: {exc.msg}") from exc

    if not isinstance(task_data, dict):
        raise HTTPException(status_code=400, detail="task_json 必须是 JSON 对象")

    required_fields = [
        "task_id",
        "customer_name",
        "qq_number",
        "video_title",
        "message_text",
        "windows_callback_url",
    ]
    missing_fields = [field for field in required_fields if not task_data.get(field)]
    if missing_fields:
        raise HTTPException(status_code=400, detail=f"缺少字段: {', '.join(missing_fields)}")

    try:
        task_data["task_id"] = int(task_data["task_id"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="task_id 必须为整数") from exc

    return task_data


def _read_upload_bytes(upload: UploadFile) -> bytes:
    content = upload.file.read()
    if not content:
        raise HTTPException(status_code=400, detail="video_file 不能为空")
    return content


def _now_iso() -> str:
    return datetime.now(LOCAL_TIMEZONE).replace(tzinfo=None).isoformat(timespec="seconds")


def _format_bytes(size_bytes: Any) -> str:
    try:
        value = int(size_bytes or 0)
    except (TypeError, ValueError):
        value = 0
    if value < 1_000_000:
        return f"{value / 1_000:.1f} KB"
    if value < 1_000_000_000:
        return f"{value / 1_000_000:.1f} MB"
    return f"{value / 1_000_000_000:.3f} GB"


def _windows_url(windows_base_url: str, path: str) -> str:
    base_url = normalize_windows_base_url(windows_base_url)
    return urljoin(f"{base_url}/", path.lstrip("/"))


def _today_packages_params(package_date: str | None) -> dict[str, str] | None:
    selected_date = str(package_date or "").strip()
    if not selected_date:
        return None
    return {"date": selected_date}


def _windows_connection_error(exc: requests.RequestException) -> str:
    return f"{WINDOWS_CONNECTION_ERROR_PREFIX}。具体错误: {exc}"


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _digits_only(value: Any) -> str:
    return "".join(char for char in str(value or "") if char.isdigit())


def _sent_video_ids(package_data: dict[str, Any]) -> list[int]:
    sent_ids: list[int] = []
    videos = package_data.get("videos")
    if not isinstance(videos, list):
        return sent_ids
    for video in videos:
        if not isinstance(video, dict):
            continue
        video_id = _safe_int(video.get("video_id") or video.get("video_library_id"))
        if video_id is not None:
            sent_ids.append(video_id)
    return sent_ids


def _sent_video_titles(package_data: dict[str, Any]) -> list[str]:
    titles: list[str] = []
    videos = package_data.get("videos")
    if not isinstance(videos, list):
        return titles
    for video in videos:
        if not isinstance(video, dict):
            continue
        title = str(video.get("video_title") or video.get("file_name") or "").strip()
        if title:
            titles.append(title)
    return titles


def _task_ids(package_data: dict[str, Any]) -> list[int]:
    task_ids: list[int] = []
    videos = package_data.get("videos")
    if not isinstance(videos, list):
        return task_ids
    for video in videos:
        if not isinstance(video, dict):
            continue
        task_id = _safe_int(video.get("task_id"))
        if task_id is not None:
            task_ids.append(task_id)
    return task_ids


def _default_callback_url(package_data: dict[str, Any], windows_base_url: str) -> str:
    callback_url = package_data.get("windows_callback_url")
    if callback_url:
        return str(callback_url)
    return _windows_url(windows_base_url, "/api/send-package-result")


def _decorate_send_plan_for_display(plan: dict[str, Any]) -> dict[str, Any]:
    decorated = dict(plan)
    decorated["qq_file_batch_max_text"] = _format_bytes(plan.get("qq_file_batch_max_bytes"))
    decorated["qq_video_total_text"] = _format_bytes(plan.get("qq_video_total_bytes"))
    decorated["qq_file_batch_count"] = len(plan.get("qq_file_batches") or [])

    videos = []
    for video in plan.get("videos") or []:
        decorated_video = dict(video)
        decorated_video["size_text"] = _format_bytes(video.get("size_bytes"))
        videos.append(decorated_video)
    decorated["videos"] = videos

    batches = []
    for batch in plan.get("qq_file_batches") or []:
        decorated_batch = dict(batch)
        decorated_batch["total_text"] = _format_bytes(batch.get("total_bytes"))
        batches.append(decorated_batch)
    decorated["qq_file_batches"] = batches
    return decorated


def _package_send_plan_response(package_data: dict[str, Any]) -> dict[str, Any]:
    plan = build_package_send_plan(package_data)
    decorated = _decorate_send_plan_for_display(plan)
    return {
        "ok": True,
        "package_id": str(package_data.get("package_id") or ""),
        **decorated,
    }


def _packages_with_send_plans(packages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decorated_packages = []
    for package in packages:
        decorated = dict(package)
        try:
            decorated["send_plan"] = _package_send_plan_response(package)
            decorated["send_plan_error"] = ""
        except QQAutomationError as exc:
            decorated["send_plan"] = None
            decorated["send_plan_error"] = str(exc)
        decorated_packages.append(decorated)
    return decorated_packages


def _build_package_callback_payload(
    package_data: dict[str, Any],
    *,
    status: str,
    note: str,
    sent_at: str,
    final_message_text: str | None,
    error_message: str | None = None,
) -> PackageCallbackPayload:
    package_id = package_data.get("package_id")
    if package_id is None or str(package_id) == "":
        raise HTTPException(status_code=400, detail="资料包缺少 package_id，无法回写 Windows")
    customer_id = _safe_int(package_data.get("customer_id"))
    if customer_id is None:
        raise HTTPException(status_code=400, detail="资料包缺少 customer_id，无法回写 Windows")
    task_date = str(package_data.get("task_date") or package_data.get("date") or "")
    if not task_date:
        raise HTTPException(status_code=400, detail="资料包缺少 task_date/date，无法回写 Windows")

    return PackageCallbackPayload(
        package_id=str(package_id),
        customer_id=customer_id,
        customer_name=str(package_data.get("customer_name") or ""),
        task_date=task_date,
        status=status,
        note=note,
        error_message=error_message,
        sent_at=sent_at,
        final_message_text=final_message_text,
        task_ids=_task_ids(package_data),
        sent_video_ids=_sent_video_ids(package_data),
        sent_video_titles=_sent_video_titles(package_data),
    )


def _post_package_callback(package_data: dict[str, Any], payload: PackageCallbackPayload) -> requests.Response:
    windows_base_url = load_windows_base_url()
    callback_url = _default_callback_url(package_data, windows_base_url)
    response = requests.post(callback_url, json=payload.model_dump(exclude_none=True), timeout=15)
    response.raise_for_status()
    return response


def _normalize_uploaded_package(payload: QQPreparePackagePayload) -> dict[str, Any]:
    package_data = payload.model_dump()
    package_data["package_id"] = str(package_data["package_id"])
    package_data["date"] = package_data["task_date"]
    package_data["local_status"] = DEFAULT_LOCAL_STATUS
    package_data["callback_status"] = ""
    package_data["last_callback_error"] = ""
    package_data["qq_send_status"] = "待准备"
    package_data["qq_prepare_status"] = ""
    package_data["final_message_text"] = package_data.get("message_text") or ""
    package_data["manual_confirm_required"] = True
    package_data["send_mode"] = "prepare_only"
    videos = []
    for index, video in enumerate(package_data.get("videos") or [], start=1):
        if not isinstance(video, dict):
            raise HTTPException(status_code=400, detail=f"第 {index} 个视频必须是 JSON 对象")
        video_item = dict(video)
        video_item.setdefault("source_file_path", video_item.get("mac_video_path") or "")
        video_item.setdefault("file_name", Path(str(video_item.get("mac_video_path") or video_item.get("source_file_path") or "")).name)
        videos.append(video_item)
    if not videos:
        raise HTTPException(status_code=400, detail="资料包 videos 不能为空")
    package_data["videos"] = videos
    return package_data


def _save_package_prepare_failure(
    package_id: str,
    package_data: dict[str, Any],
    *,
    exc: Exception,
    prepared_at: str,
    final_message_text: str,
) -> None:
    error_details = getattr(exc, "details", {})
    package_data["local_status"] = DEFAULT_LOCAL_STATUS
    package_data["qq_prepare_status"] = "准备失败"
    package_data["qq_send_status"] = "准备失败"
    package_data["qq_send_error"] = str(exc)
    package_data["qq_send_attempt_at"] = prepared_at
    package_data["final_message_text"] = final_message_text
    package_data["manual_confirm_required"] = True
    package_data["send_mode"] = "prepare_only"
    package_data["qq_expected_file_count"] = _safe_int(error_details.get("expected_file_count")) or len(package_data.get("videos") or [])
    package_data["qq_confirmed_file_count"] = (
        _safe_int(error_details.get("confirmed_file_count"))
        if error_details.get("confirmed_file_count") is not None
        else (_safe_int(package_data.get("qq_confirmed_file_count")) or 0)
    )
    for source_key, target_key in (
        ("qq_send_method", "qq_send_method"),
        ("qq_source_dirs", "qq_source_dirs"),
        ("qq_selected_file_count", "qq_selected_file_count"),
        ("qq_file_batch_max_bytes", "qq_file_batch_max_bytes"),
        ("qq_video_total_bytes", "qq_video_total_bytes"),
        ("qq_file_batches", "qq_file_batches"),
        ("failed_batch_index", "qq_failed_batch_index"),
        ("failed_file_index", "qq_failed_file_index"),
        ("target_qq_number", "target_qq_number"),
        ("confirmation_text", "qq_target_confirmation_text"),
    ):
        if error_details.get(source_key) is not None:
            package_data[target_key] = error_details.get(source_key)
    save_today_package(package_id, package_data)


def _save_manual_prepare_success(
    package_id: str,
    package_data: dict[str, Any],
    *,
    prepared: dict[str, Any],
    prepared_at: str,
    final_message_text: str,
) -> None:
    package_data["local_status"] = DEFAULT_LOCAL_STATUS
    package_data["qq_prepare_status"] = "已准备"
    package_data["qq_prepared_at"] = prepared_at
    package_data["qq_send_status"] = "待人工发送"
    package_data["final_message_text"] = final_message_text
    package_data["resolved_videos"] = prepared["resolved_videos"]
    package_data["target_qq_number"] = prepared["target_qq_number"]
    package_data["sender_qq_number"] = prepared["sender_qq_number"]
    package_data["qq_target_confirmed"] = prepared.get("qq_target_confirmed")
    package_data["qq_target_customer_name"] = prepared.get("qq_target_customer_name") or package_data.get("customer_name") or ""
    package_data["qq_target_confirmation_text"] = prepared.get("qq_target_confirmation_text") or ""
    package_data["qq_target_confirmation_source"] = prepared.get("qq_target_confirmation_source") or ""
    package_data["qq_auto_send_version"] = ""
    package_data["qq_send_method"] = prepared.get("qq_send_method") or "prepare_only"
    package_data["qq_expected_file_count"] = prepared.get("qq_expected_file_count") or len(package_data.get("videos") or [])
    package_data["qq_confirmed_file_count"] = prepared.get("qq_confirmed_file_count") or 0
    package_data["qq_source_dirs"] = prepared.get("qq_source_dirs") or []
    package_data["qq_selected_file_count"] = prepared.get("qq_selected_file_count") or 0
    package_data["qq_file_batch_max_bytes"] = prepared.get("qq_file_batch_max_bytes") or 0
    package_data["qq_video_total_bytes"] = prepared.get("qq_video_total_bytes") or 0
    package_data["qq_file_batches"] = prepared.get("qq_file_batches") or []
    package_data["qq_failed_batch_index"] = None
    package_data["qq_failed_file_index"] = None
    package_data["qq_send_error"] = ""
    package_data["manual_confirm_required"] = True
    package_data["send_mode"] = "prepare_only"
    save_today_package(package_id, package_data)


def _post_failure_callback_best_effort(
    package_data: dict[str, Any],
    *,
    note: str,
    error_message: str,
    sent_at: str,
) -> str:
    try:
        callback_payload = _build_package_callback_payload(
            package_data,
            status="失败",
            note=note,
            sent_at=sent_at,
            final_message_text=None,
            error_message=error_message,
        )
        _post_package_callback(package_data, callback_payload)
    except Exception as callback_exc:
        return str(callback_exc)
    return ""


def _validate_manual_success_ready(package_data: dict[str, Any]) -> None:
    if not package_data.get("qq_target_confirmed"):
        raise HTTPException(status_code=400, detail="资料包尚未完成目标 QQ 确认，不能回写 Windows 为已发送。")
    if _digits_only(package_data.get("target_qq_number")) != _digits_only(package_data.get("qq_number")):
        raise HTTPException(status_code=400, detail="资料包记录的目标 QQ 与客户 QQ 不一致，不能回写 Windows 为已发送。")
    expected_count = len(package_data.get("videos") or [])
    prepared_expected_count = _safe_int(package_data.get("qq_expected_file_count")) or expected_count
    confirmed_count = _safe_int(package_data.get("qq_confirmed_file_count")) or 0
    if expected_count <= 0 or prepared_expected_count != expected_count or confirmed_count != expected_count:
        raise HTTPException(
            status_code=400,
            detail=(
                f"资料包视频数量未完整确认：应准备 {expected_count} 个，"
                f"记录应准备 {prepared_expected_count} 个，已确认 {confirmed_count} 个，不能回写 Windows 为已发送。"
            ),
        )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": APP_NAME, "version": APP_VERSION}


@app.get("/api/windows/config")
def get_windows_config() -> dict[str, Any]:
    windows_base_url = load_windows_base_url()
    return {
        "ok": True,
        "windows_base_url": windows_base_url,
        "health_url": _windows_url(windows_base_url, "/api/health"),
        "today_send_packages_url": _windows_url(windows_base_url, "/api/today-send-packages"),
        "default_callback_url": _windows_url(windows_base_url, "/api/send-package-result"),
    }


@app.post("/api/windows/config")
def update_windows_config(payload: WindowsBaseUrlPayload) -> dict[str, Any]:
    windows_base_url = save_windows_base_url(payload.windows_base_url)
    return {
        "ok": True,
        "windows_base_url": windows_base_url,
        "message": "Windows 后台地址已保存",
    }


@app.get("/api/windows/health")
def check_windows_health(windows_base_url: str | None = None) -> dict[str, Any]:
    configured_base_url = save_windows_base_url(windows_base_url) if windows_base_url else load_windows_base_url()
    health_url = _windows_url(configured_base_url, "/api/health")
    try:
        response = requests.get(health_url, timeout=8)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=_windows_connection_error(exc)) from exc

    try:
        payload = response.json()
    except ValueError:
        payload = {"raw": response.text[:500]}

    return {
        "ok": True,
        "windows_base_url": configured_base_url,
        "health_url": health_url,
        "status_code": response.status_code,
        "windows_response": payload,
        "message": "Windows 后台健康检查通过",
    }


@app.get("/api/today-send-packages", response_model=PackageListResponse)
def get_today_send_packages() -> dict[str, Any]:
    data = get_today_package_store()
    return {
        "ok": bool(data.get("ok", True)),
        "date": data.get("date") or None,
        "packages": list_today_packages(),
        "windows_base_url": data.get("windows_base_url") or load_windows_base_url(),
        "last_refresh_error": data.get("last_refresh_error") or None,
    }


@app.get("/api/today-send-packages/refresh", response_model=PackageListResponse)
def refresh_today_send_packages(windows_base_url: str | None = None, date: str | None = None) -> dict[str, Any]:
    configured_base_url = save_windows_base_url(windows_base_url) if windows_base_url else load_windows_base_url()
    today_url = _windows_url(configured_base_url, "/api/today-send-packages")
    try:
        response = requests.get(today_url, params=_today_packages_params(date), timeout=20)
        response.raise_for_status()
    except requests.RequestException as exc:
        error_message = _windows_connection_error(exc)
        save_package_refresh_error(error_message, windows_base_url=configured_base_url)
        raise HTTPException(status_code=502, detail=error_message) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        error_message = f"Windows 今日客户资料包接口返回的不是合法 JSON。具体错误: {exc}"
        save_package_refresh_error(error_message, windows_base_url=configured_base_url)
        raise HTTPException(status_code=502, detail=error_message) from exc

    if not isinstance(payload, dict):
        error_message = "Windows 今日客户资料包接口返回格式错误：顶层必须是 JSON 对象。"
        save_package_refresh_error(error_message, windows_base_url=configured_base_url)
        raise HTTPException(status_code=502, detail=error_message)

    if payload.get("ok") is not True:
        error_message = f"Windows 今日客户资料包接口返回失败: {payload}"
        save_package_refresh_error(error_message, windows_base_url=configured_base_url)
        raise HTTPException(status_code=502, detail=error_message)

    packages = payload.get("packages")
    if not isinstance(packages, list):
        error_message = "Windows 今日客户资料包接口返回格式错误：packages 必须是数组。"
        save_package_refresh_error(error_message, windows_base_url=configured_base_url)
        raise HTTPException(status_code=502, detail=error_message)

    fetched_at = _now_iso()
    save_today_packages(
        packages,
        package_date=str(payload.get("date") or ""),
        windows_base_url=configured_base_url,
        fetched_at=fetched_at,
    )

    return {
        "ok": True,
        "date": str(payload.get("date") or ""),
        "packages": list_today_packages(),
        "windows_base_url": configured_base_url,
        "last_refresh_error": None,
    }


@app.get("/api/send-packages/{package_id}/send-plan")
def get_package_send_plan(package_id: str) -> dict[str, Any]:
    try:
        package_data = load_today_package(package_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        return _package_send_plan_response(package_data)
    except QQAutomationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/tasks")
def upload_task(task_json: str = Form(...), video_file: UploadFile = File(...)) -> dict[str, Any]:
    task_data = _parse_task_json(task_json)

    requested_name = task_data.get("file_name") or video_file.filename or "upload.bin"
    target_video_path = video_file_path(task_data["task_id"], requested_name)
    video_bytes = _read_upload_bytes(video_file)
    target_video_path.write_bytes(video_bytes)

    task_data["file_name"] = requested_name
    task_data["mac_video_path"] = str(target_video_path)
    task_data["local_status"] = DEFAULT_LOCAL_STATUS
    task_data["received_at"] = datetime.now(timezone.utc).isoformat()

    save_task(task_data["task_id"], task_data)

    return {
        "ok": True,
        "task_id": task_data["task_id"],
        "mac_video_path": str(target_video_path),
        "message": "任务已保存到 Mac 队列",
    }


@app.get("/api/tasks", response_model=TaskListResponse)
def get_tasks() -> dict[str, Any]:
    return {"ok": True, "tasks": list_tasks()}


def _update_task_result(task_id: int, payload: TaskResultPayload) -> dict[str, Any]:
    if payload.status not in ALLOWED_RESULT_STATUS:
        raise HTTPException(
            status_code=400,
            detail=f"status 必须是以下值之一: {', '.join(sorted(ALLOWED_RESULT_STATUS))}",
        )

    try:
        task_data = load_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    sent_at = datetime.now(timezone.utc).isoformat()
    callback_payload = WindowsCallbackPayload(
        task_id=task_id,
        status=payload.status,
        note=payload.note,
        sent_at=sent_at,
        final_message_text=payload.final_message_text,
        mac_video_path=task_data.get("resolved_video_path") or task_data.get("mac_video_path"),
    )

    callback_url = task_data.get("windows_callback_url")
    if not callback_url:
        raise HTTPException(status_code=400, detail="任务缺少 windows_callback_url，无法回写 Windows")

    try:
        response = requests.post(
            callback_url,
            json=callback_payload.model_dump(),
            timeout=15,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        task_data["last_callback_error"] = str(exc)
        task_data["last_callback_attempt_at"] = sent_at
        save_task(task_id, task_data)
        raise HTTPException(
            status_code=502,
            detail=(
                f"回写 Windows 失败: {exc}。请确认 Windows 后台 http://192.168.1.25:8765 "
                "正在运行，并且 Mac 能访问 /api/send-result。QQ 可能已经发送，请修好 Windows 后重试回写。"
            ),
        ) from exc

    task_data["local_status"] = payload.status
    task_data["last_note"] = payload.note
    task_data["last_sent_at"] = sent_at
    if payload.final_message_text is not None:
        task_data["final_message_text"] = payload.final_message_text
    task_data["last_callback_error"] = ""
    save_task(task_id, task_data)

    return {
        "ok": True,
        "task_id": task_id,
        "status": payload.status,
        "note": payload.note,
        "callback_status_code": response.status_code,
        "message": "结果已回写 Windows，并更新本地任务状态",
    }


@app.post("/api/tasks/{task_id}/result")
def mark_task_result(task_id: int, payload: TaskResultPayload) -> JSONResponse:
    return JSONResponse(_update_task_result(task_id, payload))


@app.post("/api/tasks/{task_id}/prepare-qq")
def prepare_task_qq(task_id: int, payload: QQPreparePayload) -> dict[str, Any]:
    try:
        task_data = load_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        prepared = prepare_qq_message(task_data, payload.final_message_text)
    except QQAutomationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"准备 QQ 发送失败: {exc}") from exc

    task_data["final_message_text"] = payload.final_message_text
    task_data["resolved_video_path"] = prepared["resolved_video_path"]
    task_data["target_qq_number"] = prepared["target_qq_number"]
    task_data["sender_qq_number"] = prepared["sender_qq_number"]
    task_data["qq_target_confirmed"] = prepared.get("qq_target_confirmed")
    task_data["qq_target_customer_name"] = prepared.get("qq_target_customer_name") or task_data.get("customer_name") or ""
    task_data["qq_target_confirmation_text"] = prepared.get("qq_target_confirmation_text") or ""
    task_data["qq_target_confirmation_source"] = prepared.get("qq_target_confirmation_source") or ""
    task_data["qq_expected_file_count"] = prepared.get("qq_expected_file_count") or 1
    task_data["qq_confirmed_file_count"] = prepared.get("qq_confirmed_file_count") or 0
    task_data["qq_staging_dir"] = prepared.get("qq_staging_dir") or ""
    task_data["qq_staging_file_count"] = prepared.get("qq_staging_file_count") or 0
    task_data["qq_prepare_status"] = "已准备"
    task_data["qq_prepared_at"] = datetime.now(timezone.utc).isoformat()
    save_task(task_id, task_data)

    return {
        "ok": True,
        "task_id": task_id,
        "message": "QQ 已准备好，请确认后发送",
        **prepared,
    }


@app.post("/api/tasks/{task_id}/send-qq")
def send_task_qq(task_id: int, payload: QQSendPayload) -> JSONResponse:
    raise HTTPException(
        status_code=403,
        detail="安全规则已禁用服务端自动点击 QQ 最终发送按钮。请在 QQ 中人工发送后用结果回写接口确认。",
    )


def _send_task_qq_legacy(task_id: int, payload: QQSendPayload) -> JSONResponse:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="confirm 必须为 true，才允许执行 QQ 最终发送")

    try:
        task_data = load_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not task_data.get("qq_target_confirmed"):
        raise HTTPException(status_code=400, detail="任务尚未完成 QQ 目标确认，请先点击准备 QQ。")
    if _digits_only(task_data.get("target_qq_number")) != _digits_only(task_data.get("qq_number")):
        raise HTTPException(status_code=400, detail="任务记录的目标 QQ 与任务 QQ 不一致，已停止发送和回写。")
    expected_count = _safe_int(task_data.get("qq_expected_file_count")) or 1
    confirmed_count = _safe_int(task_data.get("qq_confirmed_file_count")) or 0
    if expected_count <= 0 or confirmed_count != expected_count:
        raise HTTPException(
            status_code=400,
            detail=f"任务视频数量未完整确认：应发送 {expected_count} 个，记录为 {confirmed_count} 个，已停止发送和回写。",
        )

    try:
        send_prepared_message()
    except Exception as exc:
        task_data["qq_send_error"] = str(exc)
        task_data["qq_send_attempt_at"] = datetime.now(timezone.utc).isoformat()
        save_task(task_id, task_data)
        raise HTTPException(status_code=500, detail=f"QQ 最终发送失败: {exc}") from exc

    result = _update_task_result(
        task_id,
        TaskResultPayload(
            status="已发送",
            note=payload.note,
            final_message_text=payload.final_message_text,
        ),
    )
    return JSONResponse({**result, "message": "QQ 已确认自动发送，结果已回写 Windows"})


@app.post("/api/send-packages/{package_id}/prepare-qq")
def prepare_package_qq(package_id: str, payload: QQPreparePayload) -> dict[str, Any]:
    try:
        package_data = load_today_package(package_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        prepared = prepare_qq_package_for_manual_send(package_data, payload.final_message_text)
    except QQAutomationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"准备 QQ 资料包发送失败: {exc}") from exc

    _save_manual_prepare_success(
        package_id,
        package_data,
        prepared=prepared,
        prepared_at=_now_iso(),
        final_message_text=payload.final_message_text,
    )

    return {
        "ok": True,
        "package_id": package_id,
        "customer_name": package_data.get("customer_name") or "",
        "prepared_count": prepared.get("qq_confirmed_file_count") or len(package_data.get("videos") or []),
        "message": "已准备发送，请在 Mac 端人工确认 QQ 最终发送",
        **prepared,
    }


@app.post("/api/qq/prepare-package")
def prepare_windows_package(payload: QQPreparePackagePayload) -> dict[str, Any]:
    package_data = _normalize_uploaded_package(payload)
    package_id = str(package_data["package_id"])
    upsert_today_package(package_id, package_data)
    final_message_text = package_data.get("message_text") or ""
    prepared_at = _now_iso()

    try:
        prepared = prepare_qq_package_for_manual_send(package_data, final_message_text)
    except QQAutomationError as exc:
        try:
            current_package = load_today_package(package_id)
        except FileNotFoundError:
            current_package = package_data
        _save_package_prepare_failure(
            package_id,
            current_package,
            exc=exc,
            prepared_at=prepared_at,
            final_message_text=final_message_text,
        )
        callback_error = _post_failure_callback_best_effort(
            current_package,
            note="Mac 端准备 QQ 发送失败",
            error_message=str(exc),
            sent_at=prepared_at,
        )
        if callback_error:
            current_package["last_callback_error"] = callback_error
            current_package["last_callback_attempt_at"] = prepared_at
            save_today_package(package_id, current_package)
        detail = f"准备 QQ 资料包发送失败: {exc}"
        if callback_error:
            detail = f"{detail}；同时回写 Windows 失败: {callback_error}"
        raise HTTPException(status_code=400, detail=detail) from exc
    except Exception as exc:
        try:
            current_package = load_today_package(package_id)
        except FileNotFoundError:
            current_package = package_data
        _save_package_prepare_failure(
            package_id,
            current_package,
            exc=exc,
            prepared_at=prepared_at,
            final_message_text=final_message_text,
        )
        callback_error = _post_failure_callback_best_effort(
            current_package,
            note="Mac 端准备 QQ 发送失败",
            error_message=str(exc),
            sent_at=prepared_at,
        )
        if callback_error:
            current_package["last_callback_error"] = callback_error
            current_package["last_callback_attempt_at"] = prepared_at
            save_today_package(package_id, current_package)
        detail = f"准备 QQ 资料包发送失败: {exc}"
        if callback_error:
            detail = f"{detail}；同时回写 Windows 失败: {callback_error}"
        raise HTTPException(status_code=500, detail=detail) from exc

    current_package = load_today_package(package_id)
    _save_manual_prepare_success(
        package_id,
        current_package,
        prepared=prepared,
        prepared_at=prepared_at,
        final_message_text=final_message_text,
    )

    return {
        "ok": True,
        "package_id": package_id,
        "customer_name": package_data.get("customer_name") or "",
        "prepared_count": prepared.get("qq_confirmed_file_count") or len(package_data.get("videos") or []),
        "message": "已准备发送，请在 Mac 端人工确认 QQ 最终发送",
    }


def _mark_package_callback_failed(
    package_id: str,
    package_data: dict[str, Any],
    *,
    error: str,
    sent_at: str,
    final_message_text: str,
    note: str,
) -> None:
    package_data["local_status"] = DEFAULT_LOCAL_STATUS
    package_data["qq_send_status"] = "QQ可能已发送"
    package_data["last_note"] = note
    package_data["last_sent_at"] = sent_at
    package_data["final_message_text"] = final_message_text
    package_data["last_callback_error"] = error
    package_data["last_callback_attempt_at"] = sent_at
    save_today_package(package_id, package_data)


def _mark_package_callback_success(
    package_id: str,
    package_data: dict[str, Any],
    *,
    response: requests.Response,
    sent_at: str,
    final_message_text: str,
    note: str,
) -> dict[str, Any]:
    package_data["local_status"] = "已发送"
    package_data["qq_send_status"] = "已发送"
    package_data["callback_status"] = "已回写"
    package_data["last_note"] = note
    package_data["last_sent_at"] = sent_at
    package_data["final_message_text"] = final_message_text
    package_data["last_callback_error"] = ""
    package_data["last_callback_attempt_at"] = sent_at
    save_today_package(package_id, package_data)
    return {
        "ok": True,
        "package_id": package_id,
        "status": "已发送",
        "callback_status_code": response.status_code,
        "message": "QQ 已确认发送，结果已回写 Windows",
    }


def _save_package_send_failure(
    package_id: str,
    package_data: dict[str, Any],
    *,
    exc: Exception,
    sent_at: str,
    final_message_text: str,
) -> None:
    error_details = getattr(exc, "details", {})
    package_data["qq_send_error"] = str(exc)
    package_data["qq_send_attempt_at"] = sent_at
    package_data["qq_send_status"] = "发送失败"
    package_data["qq_expected_file_count"] = (
        _safe_int(error_details.get("expected_file_count"))
        or len(package_data.get("videos") or [])
    )
    package_data["qq_confirmed_file_count"] = (
        _safe_int(error_details.get("confirmed_file_count"))
        if error_details.get("confirmed_file_count") is not None
        else (_safe_int(package_data.get("qq_confirmed_file_count")) or 0)
    )
    if error_details.get("qq_staging_dir"):
        package_data["qq_staging_dir"] = error_details.get("qq_staging_dir")
    if error_details.get("qq_staging_file_count") is not None:
        package_data["qq_staging_file_count"] = error_details.get("qq_staging_file_count")
    if error_details.get("qq_staging_files"):
        package_data["qq_staging_files"] = error_details.get("qq_staging_files")
    if error_details.get("qq_send_method"):
        package_data["qq_send_method"] = error_details.get("qq_send_method")
        package_data["qq_auto_send_version"] = error_details.get("qq_send_method")
    if error_details.get("qq_source_dirs"):
        package_data["qq_source_dirs"] = error_details.get("qq_source_dirs")
    if error_details.get("qq_selected_file_count") is not None:
        package_data["qq_selected_file_count"] = error_details.get("qq_selected_file_count")
    if error_details.get("qq_file_batch_max_bytes") is not None:
        package_data["qq_file_batch_max_bytes"] = error_details.get("qq_file_batch_max_bytes")
    if error_details.get("qq_video_total_bytes") is not None:
        package_data["qq_video_total_bytes"] = error_details.get("qq_video_total_bytes")
    if error_details.get("qq_file_batches") is not None:
        package_data["qq_file_batches"] = error_details.get("qq_file_batches")
    if error_details.get("failed_batch_index") is not None:
        package_data["qq_failed_batch_index"] = error_details.get("failed_batch_index")
    if error_details.get("failed_file_index") is not None:
        package_data["qq_failed_file_index"] = error_details.get("failed_file_index")
    if error_details.get("target_qq_number"):
        package_data["target_qq_number"] = error_details.get("target_qq_number")
    if error_details.get("confirmation_text"):
        package_data["qq_target_confirmation_text"] = error_details.get("confirmation_text")
    package_data["final_message_text"] = final_message_text
    save_today_package(package_id, package_data)


def _send_package_qq_and_callback(
    package_id: str,
    payload: QQSendPayload,
    *,
    manage_vpn: bool = True,
) -> dict[str, Any]:
    try:
        package_data = load_today_package(package_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    sent_at = _now_iso()
    try:
        sent_result = prepare_and_send_qq_package(package_data, payload.final_message_text, manage_vpn=manage_vpn)
    except QQAutomationError as exc:
        _save_package_send_failure(package_id, package_data, exc=exc, sent_at=sent_at, final_message_text=payload.final_message_text)
        raise HTTPException(status_code=400, detail=f"QQ 自动发送失败，未回写 Windows: {exc}") from exc
    except Exception as exc:
        _save_package_send_failure(package_id, package_data, exc=exc, sent_at=sent_at, final_message_text=payload.final_message_text)
        raise HTTPException(status_code=500, detail=f"QQ 自动发送失败，未回写 Windows: {exc}") from exc

    package_data["qq_send_attempt_at"] = sent_at
    package_data["qq_send_status"] = sent_result.get("qq_send_status") or "已发送"
    package_data["final_message_text"] = payload.final_message_text
    package_data["resolved_videos"] = sent_result["resolved_videos"]
    package_data["target_qq_number"] = sent_result["target_qq_number"]
    package_data["sender_qq_number"] = sent_result["sender_qq_number"]
    package_data["qq_target_confirmed"] = bool(sent_result.get("qq_target_confirmed"))
    package_data["qq_target_customer_name"] = sent_result.get("qq_target_customer_name") or package_data.get("customer_name") or ""
    package_data["qq_target_confirmation_text"] = sent_result.get("qq_target_confirmation_text") or ""
    package_data["qq_target_confirmation_source"] = sent_result.get("qq_target_confirmation_source") or ""
    package_data["qq_auto_send_version"] = PACKAGE_QQ_AUTO_SEND_VERSION
    package_data["qq_send_method"] = sent_result.get("qq_send_method") or PACKAGE_QQ_AUTO_SEND_VERSION
    package_data["qq_expected_file_count"] = sent_result.get("qq_expected_file_count") or len(package_data.get("videos") or [])
    package_data["qq_confirmed_file_count"] = sent_result.get("qq_confirmed_file_count") or 0
    package_data["qq_staging_dir"] = sent_result.get("qq_staging_dir") or ""
    package_data["qq_staging_file_count"] = sent_result.get("qq_staging_file_count") or 0
    package_data["qq_staging_files"] = [
        video.get("qq_staging_path")
        for video in sent_result.get("resolved_videos", [])
        if isinstance(video, dict) and video.get("qq_staging_path")
    ]
    package_data["qq_source_dirs"] = sent_result.get("qq_source_dirs") or []
    package_data["qq_selected_file_count"] = sent_result.get("qq_selected_file_count") or 0
    package_data["qq_file_batch_max_bytes"] = sent_result.get("qq_file_batch_max_bytes") or 0
    package_data["qq_video_total_bytes"] = sent_result.get("qq_video_total_bytes") or 0
    package_data["qq_file_batches"] = sent_result.get("qq_file_batches") or []
    package_data["qq_failed_batch_index"] = None
    package_data["qq_failed_file_index"] = None
    package_data["qq_send_error"] = ""
    save_today_package(package_id, package_data)

    if not package_data["qq_target_confirmed"]:
        raise HTTPException(
            status_code=500,
            detail="QQ 自动发送流程没有返回目标客户确认结果，已停止回写 Windows，避免误标完成。",
        )
    if _digits_only(package_data.get("target_qq_number")) != _digits_only(package_data.get("qq_number")):
        raise HTTPException(
            status_code=500,
            detail="QQ 自动发送流程返回的目标 QQ 与资料包 QQ 不一致，已停止回写 Windows，避免误标完成。",
        )
    expected_count = len(package_data.get("videos") or [])
    confirmed_count = _safe_int(package_data.get("qq_confirmed_file_count")) or 0
    if expected_count <= 0 or confirmed_count != expected_count:
        raise HTTPException(
            status_code=500,
            detail=f"QQ 自动发送流程没有确认完整视频数量：应发送 {expected_count} 个，记录为 {confirmed_count} 个，已停止回写 Windows。",
        )

    callback_payload = _build_package_callback_payload(
        package_data,
        status="已发送",
        note=payload.note,
        sent_at=sent_at,
        final_message_text=payload.final_message_text,
    )
    try:
        response = _post_package_callback(package_data, callback_payload)
    except requests.RequestException as exc:
        error_message = str(exc)
        _mark_package_callback_failed(
            package_id,
            package_data,
            error=error_message,
            sent_at=sent_at,
            final_message_text=payload.final_message_text,
            note=payload.note,
        )
        raise HTTPException(
            status_code=502,
            detail=f"QQ 可能已经发送成功，但 Windows 回写失败。具体错误: {exc}",
        ) from exc

    result = _mark_package_callback_success(
        package_id,
        package_data,
        response=response,
        sent_at=sent_at,
        final_message_text=payload.final_message_text,
        note=payload.note,
    )
    return {
        **result,
        "resolved_videos": sent_result["resolved_videos"],
        "qq_send_status": package_data.get("qq_send_status"),
        "qq_expected_file_count": package_data.get("qq_expected_file_count"),
        "qq_confirmed_file_count": package_data.get("qq_confirmed_file_count"),
        "qq_send_method": package_data.get("qq_send_method"),
        "qq_source_dirs": package_data.get("qq_source_dirs"),
        "qq_selected_file_count": package_data.get("qq_selected_file_count"),
        "qq_file_batch_max_bytes": package_data.get("qq_file_batch_max_bytes"),
        "qq_video_total_bytes": package_data.get("qq_video_total_bytes"),
        "qq_file_batches": package_data.get("qq_file_batches"),
    }


@app.post("/api/send-packages/{package_id}/send-qq")
def send_package_qq(package_id: str, payload: QQSendPayload) -> JSONResponse:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="confirm 必须为 true，才允许执行 QQ 最终发送")
    return JSONResponse(_send_package_qq_and_callback(package_id, payload))


@app.post("/api/send-packages/{package_id}/manual-result")
def mark_package_manual_result(package_id: str, payload: PackageManualResultPayload) -> JSONResponse:
    if payload.status not in {"已发送", "失败"}:
        raise HTTPException(status_code=400, detail="status 必须是 已发送 或 失败")

    try:
        package_data = load_today_package(package_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    final_message_text = payload.final_message_text or package_data.get("final_message_text") or package_data.get("message_text") or ""
    sent_at = _now_iso()
    if payload.status == "已发送":
        _validate_manual_success_ready(package_data)
        note = payload.note or "Mac 端人工确认发送成功"
        error_message = None
    else:
        note = payload.note or "Mac 端人工确认发送失败"
        error_message = payload.error_message or note

    callback_payload = _build_package_callback_payload(
        package_data,
        status=payload.status,
        note=note,
        sent_at=sent_at,
        final_message_text=final_message_text if payload.status == "已发送" else None,
        error_message=error_message,
    )
    try:
        response = _post_package_callback(package_data, callback_payload)
    except requests.RequestException as exc:
        package_data["last_callback_error"] = str(exc)
        package_data["last_callback_attempt_at"] = sent_at
        package_data["last_note"] = note
        package_data["final_message_text"] = final_message_text
        if payload.status == "已发送":
            package_data["qq_send_status"] = "人工确认已发送，回写失败"
        else:
            package_data["qq_send_status"] = "人工确认失败，回写失败"
            package_data["qq_send_error"] = error_message
        save_today_package(package_id, package_data)
        raise HTTPException(status_code=502, detail=f"回写 Windows 失败: {exc}") from exc

    package_data["local_status"] = payload.status
    package_data["callback_status"] = "已回写"
    package_data["last_callback_error"] = ""
    package_data["last_callback_attempt_at"] = sent_at
    package_data["last_note"] = note
    package_data["last_sent_at"] = sent_at
    package_data["final_message_text"] = final_message_text
    package_data["qq_send_status"] = "已人工发送" if payload.status == "已发送" else "人工确认失败"
    if payload.status == "失败":
        package_data["qq_send_error"] = error_message
    save_today_package(package_id, package_data)

    return JSONResponse(
        {
            "ok": True,
            "package_id": package_id,
            "status": payload.status,
            "callback_status_code": response.status_code,
            "message": "人工确认结果已回写 Windows",
        }
    )


def _queue_snapshot() -> dict[str, Any]:
    with QUEUE_LOCK:
        return dict(SEND_PACKAGE_QUEUE_STATE)


def _set_queue_state(**updates: Any) -> None:
    with QUEUE_LOCK:
        SEND_PACKAGE_QUEUE_STATE.update(updates)
        SEND_PACKAGE_QUEUE_STATE["updated_at"] = _now_iso()


def _queue_is_running() -> bool:
    with QUEUE_LOCK:
        return SEND_PACKAGE_QUEUE_STATE.get("status") == "running"


def _run_send_package_queue(queue_id: str, payload: PackageQueueStartPayload) -> None:
    succeeded: list[dict[str, Any]] = []
    failed: dict[str, Any] | None = None
    package_ids = [str(package_id) for package_id in payload.package_ids]
    try:
        with longmao_vpn_disabled_for_qq_send(queue_id):
            for index, package_id in enumerate(package_ids):
                remaining = package_ids[index + 1 :]
                _set_queue_state(current_package_id=package_id, remaining_package_ids=remaining)
                final_message_text = payload.final_message_text_by_package_id.get(package_id) or ""
                if not final_message_text.strip():
                    failed = {
                        "package_id": package_id,
                        "status_code": 400,
                        "error": "资料包缺少最终发送话术，队列已停止。",
                    }
                    _set_queue_state(status="failed", failed=failed, remaining_package_ids=remaining)
                    return
                try:
                    result = _send_package_qq_and_callback(
                        package_id,
                        QQSendPayload(confirm=True, final_message_text=final_message_text, note=payload.note),
                        manage_vpn=False,
                    )
                except HTTPException as exc:
                    failed = {
                        "package_id": package_id,
                        "status_code": exc.status_code,
                        "error": str(exc.detail),
                    }
                    _set_queue_state(status="failed", failed=failed, remaining_package_ids=remaining)
                    return
                except Exception as exc:
                    failed = {
                        "package_id": package_id,
                        "status_code": 500,
                        "error": str(exc),
                    }
                    _set_queue_state(status="failed", failed=failed, remaining_package_ids=remaining)
                    return

                succeeded.append(
                    {
                        "package_id": package_id,
                        "message": result.get("message"),
                        "qq_confirmed_file_count": result.get("qq_confirmed_file_count"),
                    }
                )
                _set_queue_state(succeeded=succeeded)
    except QQAutomationError as exc:
        _set_queue_state(
            status="failed",
            failed={
                "package_id": None,
                "status_code": 400,
                "error": str(exc),
            },
            remaining_package_ids=package_ids,
        )
        return
    except Exception as exc:
        _set_queue_state(
            status="failed",
            failed={
                "package_id": None,
                "status_code": 500,
                "error": str(exc),
            },
            remaining_package_ids=package_ids,
        )
        return

    _set_queue_state(
        status="completed",
        current_package_id=None,
        remaining_package_ids=[],
        succeeded=succeeded,
        failed=None,
        completed_at=_now_iso(),
    )


@app.post("/api/send-packages/queue/start")
def start_send_package_queue(payload: PackageQueueStartPayload) -> dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="confirm 必须为 true，才允许启动 QQ 队列发送")
    package_ids = [str(package_id) for package_id in payload.package_ids if str(package_id).strip()]
    if not package_ids:
        raise HTTPException(status_code=400, detail="队列至少需要 1 个资料包")
    if _queue_is_running():
        raise HTTPException(status_code=409, detail="已有 QQ 发送队列正在运行，请等待完成后再启动。")

    known_packages = {str(package.get("package_id")): package for package in list_today_packages(include_completed=True)}
    missing_ids = [package_id for package_id in package_ids if package_id not in known_packages]
    if missing_ids:
        raise HTTPException(status_code=404, detail=f"资料包不存在: {', '.join(missing_ids)}")

    queue_id = uuid.uuid4().hex
    now = _now_iso()
    with QUEUE_LOCK:
        SEND_PACKAGE_QUEUE_STATE.clear()
        SEND_PACKAGE_QUEUE_STATE.update(
            {
                "ok": True,
                "queue_id": queue_id,
                "status": "running",
                "started_at": now,
                "updated_at": now,
                "package_ids": package_ids,
                "current_package_id": None,
                "remaining_package_ids": package_ids,
                "succeeded": [],
                "failed": None,
                "total_packages": len(package_ids),
                "total_videos": sum(len(known_packages[package_id].get("videos") or []) for package_id in package_ids),
            }
        )

    worker = threading.Thread(target=_run_send_package_queue, args=(queue_id, payload), daemon=True)
    worker.start()
    return {
        "ok": True,
        "queue_id": queue_id,
        "status": "running",
        "message": "QQ 今日资料包队列已启动",
    }


@app.get("/api/send-packages/queue/{queue_id}")
def get_send_package_queue(queue_id: str) -> dict[str, Any]:
    state = _queue_snapshot()
    if not state or state.get("queue_id") != queue_id:
        raise HTTPException(status_code=404, detail="QQ 发送队列不存在或已被新队列覆盖")
    return {"ok": True, **state}


@app.post("/api/send-packages/{package_id}/retry-callback")
def retry_package_callback(package_id: str, payload: CallbackRetryPayload) -> JSONResponse:
    try:
        package_data = load_today_package(package_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not package_data.get("qq_target_confirmed"):
        raise HTTPException(
            status_code=400,
            detail="这个资料包没有记录到“目标 QQ 已确认”，不能直接重试回写。请重新准备 QQ，并由人工确认最终发送结果。",
        )

    expected_count = len(package_data.get("videos") or [])
    confirmed_count = _safe_int(package_data.get("qq_confirmed_file_count")) or 0
    if expected_count <= 0 or confirmed_count != expected_count:
        raise HTTPException(
            status_code=400,
            detail=f"资料包视频数量未确认完整：应准备 {expected_count} 个，记录为 {confirmed_count} 个。请重新准备 QQ，并由人工确认最终发送结果。",
        )

    sent_at = str(package_data.get("last_sent_at") or _now_iso())
    final_message_text = payload.final_message_text or package_data.get("final_message_text") or package_data.get("message_text") or ""
    callback_payload = _build_package_callback_payload(
        package_data,
        status="已发送",
        note=payload.note,
        sent_at=sent_at,
        final_message_text=final_message_text,
    )
    attempt_at = _now_iso()
    try:
        response = _post_package_callback(package_data, callback_payload)
    except requests.RequestException as exc:
        package_data["last_callback_error"] = str(exc)
        package_data["last_callback_attempt_at"] = attempt_at
        package_data["qq_send_status"] = package_data.get("qq_send_status") or "QQ可能已发送"
        save_today_package(package_id, package_data)
        raise HTTPException(
            status_code=502,
            detail=f"QQ 可能已经发送成功，但 Windows 回写失败。具体错误: {exc}",
        ) from exc

    result = _mark_package_callback_success(
        package_id,
        package_data,
        response=response,
        sent_at=sent_at,
        final_message_text=final_message_text,
        note=payload.note,
    )
    return JSONResponse({**result, "message": "重试回写成功，资料包已标记完成"})


@app.post("/api/tasks/{task_id}/open-folder")
def open_task_folder(task_id: int) -> dict[str, Any]:
    try:
        task_data = load_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        video_path = resolve_video_path(task_data)
    except QQAutomationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        subprocess.run(["open", "-R", str(video_path)], check=True)
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=500, detail=f"打开文件夹失败: {exc}") from exc

    return {"ok": True, "task_id": task_id, "message": "已在 Finder 中定位视频文件"}


@app.post("/api/tasks/{task_id}/open-file")
def open_task_file(task_id: int) -> dict[str, Any]:
    try:
        task_data = load_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        video_path = resolve_video_path(task_data)
    except QQAutomationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        subprocess.run(["open", str(video_path)], check=True)
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=500, detail=f"打开视频文件失败: {exc}") from exc

    return {"ok": True, "task_id": task_id, "message": "已打开视频文件"}


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    package_store = get_today_package_store()
    windows_base_url = load_windows_base_url()
    packages = _packages_with_send_plans(list_today_packages())
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "request": request,
            "packages": packages,
            "package_date": package_store.get("date") or "",
            "selected_package_date": package_store.get("date") or datetime.now(LOCAL_TIMEZONE).date().isoformat(),
            "last_refresh_error": package_store.get("last_refresh_error") or "",
            "last_fetched_at": package_store.get("fetched_at") or "",
            "windows_base_url": windows_base_url,
            "windows_health_url": _windows_url(windows_base_url, "/api/health"),
            "today_packages_url": _windows_url(windows_base_url, "/api/today-send-packages"),
            "default_callback_url": _windows_url(windows_base_url, "/api/send-package-result"),
            "allowed_status": sorted(ALLOWED_RESULT_STATUS),
        },
    )
