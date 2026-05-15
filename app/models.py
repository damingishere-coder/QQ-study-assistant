from typing import Any

from pydantic import BaseModel, Field


class TaskResultPayload(BaseModel):
    status: str = Field(..., description="允许值: 已发送 / 失败 / 跳过")
    note: str = Field(..., min_length=1, description="人工确认备注")
    final_message_text: str | None = Field(None, description="人工确认或编辑后的最终发送话术")


class WindowsCallbackPayload(BaseModel):
    task_id: int
    status: str
    note: str
    sent_at: str
    final_message_text: str | None = None
    mac_video_path: str | None = None


class QQPreparePayload(BaseModel):
    final_message_text: str = Field(..., min_length=1, description="页面编辑后的最终发送话术")


class QQSendPayload(BaseModel):
    confirm: bool = Field(..., description="必须为 true 才允许执行 QQ 最终发送")
    final_message_text: str = Field(..., min_length=1, description="页面编辑后的最终发送话术")
    note: str = Field("Mac 确认后发送成功", description="回写 Windows 的备注")


class QQPreparePackagePayload(BaseModel):
    package_id: str = Field(..., min_length=1)
    customer_id: int
    customer_name: str = Field(..., min_length=1)
    qq_number: str = Field(..., min_length=1)
    avatar_url: str | None = None
    task_date: str = Field(..., min_length=1)
    message_text: str = Field(..., min_length=1)
    windows_callback_url: str = Field(..., min_length=1)
    manual_confirm_required: bool = True
    send_mode: str = Field("prepare_only", min_length=1)
    videos: list[dict[str, Any]] = Field(default_factory=list)


class WindowsBaseUrlPayload(BaseModel):
    windows_base_url: str = Field(..., min_length=1, description="Windows 后台基础地址，例如 http://192.168.1.25:8765")


class PackageCallbackPayload(BaseModel):
    package_id: str
    customer_id: int
    customer_name: str
    task_date: str
    status: str
    note: str
    error_message: str | None = None
    sent_at: str
    final_message_text: str | None = None
    task_ids: list[int] = Field(default_factory=list)
    sent_video_ids: list[int] = Field(default_factory=list)
    sent_video_titles: list[str] = Field(default_factory=list)


class PackageManualResultPayload(BaseModel):
    status: str = Field(..., description="允许值: 已发送 / 失败")
    note: str | None = Field(None, description="人工确认备注")
    final_message_text: str | None = Field(None, description="实际发送的话术")
    error_message: str | None = Field(None, description="失败时的详细错误信息")


class CallbackRetryPayload(BaseModel):
    note: str = Field("Mac 重试回写已发送结果", description="重试回写 Windows 的备注")
    final_message_text: str | None = Field(None, description="最终发送话术，不传则使用资料包已保存的话术")


class PackageQueueStartPayload(BaseModel):
    confirm: bool = Field(..., description="必须为 true 才允许启动今日资料包队列发送")
    package_ids: list[str] = Field(default_factory=list, description="要发送的资料包 ID，按页面顺序执行")
    final_message_text_by_package_id: dict[str, str] = Field(
        default_factory=dict,
        description="每个资料包最终发送话术",
    )
    note: str = Field("Mac 队列自动发送成功", description="回写 Windows 的备注")


class TaskListResponse(BaseModel):
    ok: bool
    tasks: list[dict[str, Any]]


class PackageListResponse(BaseModel):
    ok: bool
    date: str | None = None
    packages: list[dict[str, Any]]
    windows_base_url: str | None = None
    last_refresh_error: str | None = None
