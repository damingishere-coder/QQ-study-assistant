# 开发记录

## 2026-05-11

### 当前项目核查

- 正确项目目录：`/Users/hyunl/QQStudyAssistantMac`
- 项目类型：Mac 本地 Python/FastAPI 服务
- 主要用途：从 Windows 后台拉取或接收学习资料任务，在 Mac QQ 中辅助/自动发送客户资料包，并把结果回写 Windows
- 当前目录原本不是 Git 仓库，本次整理会初始化 Git 基线

### 已有代码

- `app/main.py`：FastAPI 应用、Windows 配置、资料包同步、任务上传、发送回写、页面渲染。
- `app/storage.py`：任务 JSON、今日资料包缓存、本地状态合并、回写失败状态保留。
- `app/qq_automation.py`：QQ 激活、目标 QQ 搜索确认、视频路径解析、文件选择器、OCR 文件数量确认、发送流程。
- `app/models.py`：请求和响应模型。
- `app/templates/index.html`：Mac 发送操作台。
- `app/static/style.css`：页面样式。
- `tests/test_send_packages.py`：资料包状态保留、日期参数、回写保护、发送顺序等单元测试。

### 当前运行数据

- `inbox/tasks/` 中有本机历史任务 JSON。
- `inbox/videos/` 中有本机视频文件。
- `inbox/send_packages/today_send_packages.json` 当前日期为 `2026-05-11`，资料包列表为空。
- 这些都属于运行数据，不应提交到 Git。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`7 passed`。

### 本次文档整理

- 更新 `README.md`，总结真实项目功能、结构、API 和安全边界。
- 新增 `README_LOCAL_RUN.md`，记录本地启动、健康检查、Windows 地址配置和测试命令。
- 新增 `NEXT_STEPS.md`，列出后续优先事项。
- 新增 `AGENTS.md`，给后续 Codex 接手用。
- 扩展 `.gitignore`，排除 `.venv`、缓存、视频、任务 JSON、资料包缓存和本机配置。
- 在正确目录 `/Users/hyunl/QQStudyAssistantMac` 初始化 Git，并提交当前代码和文档基线。
