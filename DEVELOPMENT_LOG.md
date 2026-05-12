# 开发记录

## 2026-05-12

### QQ 多视频发送和目标确认修复

- `app/qq_automation.py`：为资料包发送创建 staging 目录，逐个建立视频 symlink，并记录 staging 文件数量。
- 发送前校验 `resolved_videos`、staging 文件数量和 QQ OCR/按钮确认数量；如果多视频只确认到 1 个，停止发送话术和 Windows 回写。
- QQ 目标确认不再只返回输入 QQ；发送前要求搜索结果精确包含目标 QQ，并读取当前会话标题确认客户或 QQ。
- 针对 QQ 搜索框未稳定输入的问题，搜索目标时先尝试辅助功能填入，再点击左侧搜索框，最后降级 `Command+F`，并用 OCR 确认目标 QQ 已出现在搜索区域。
- 搜索出联系人后新增明确点击确认步骤：优先用辅助功能点击精确 QQ 结果，如果搜索弹层未关闭则点击第一条联系人结果坐标。
- 自动发送前会读取“龙猫云机场”窗口状态；如果发送前为“已连接”，先点电源按钮断开 VPN，发送成功或失败后再恢复到已连接状态，不退出龙猫云程序。
- 新增 `inbox/send_packages/qq_send.log` 诊断日志，记录搜索、点击、会话确认、视频数量确认和失败阶段。
- `app/main.py` / `app/storage.py`：保存 QQ 确认数量、staging 目录信息、目标确认文本和失败详情。
- 旧版单任务 `/api/tasks/{task_id}/send-qq` 也增加目标 QQ 和视频数量确认保护，避免未 prepare 直接发送并回写。
- `app/templates/index.html`：页面显示资料包视频数、QQ 实际确认数、staging 文件数；多视频只确认到 1 个时高亮失败原因。
- `.gitignore`：忽略 `inbox/send_packages/*.log`。
- `tests/test_send_packages.py`：补充 QQ 搜索输入成功/失败、搜索结果点击、龙猫 VPN 断开/恢复分支测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`20 passed`。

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
