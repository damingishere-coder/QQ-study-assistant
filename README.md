# QQ 学习资料发送助手 - Mac 发送服务

更新日期：2026-05-24

当前版本：1.1 QQ 发送模块全流程

## 项目定位

这是运行在 Mac 本地的 FastAPI 服务，负责接收 Windows 后台生成的学习资料发送任务，并辅助在 Mac QQ 中把客户资料包发送给对应 QQ 联系人。

当前项目已经不是空目录：已有后端 API、网页操作台、QQ 自动化模块、本地 JSON 存储和单元测试。运行数据保存在本机 `~/QQStudyAssistantMac/inbox/`，不会作为代码提交。

## 当前功能状态

- Mac 本地服务监听 `8766`，提供健康检查、网页操作台和 JSON API。
- 1.1 主流程为“QQ 发送模块全流程”：支持今日客户资料包、单客户自动发送、页面“全部发送”队列、准备 QQ 后人工确认、安全回写重试、龙猫云机场新版窗口点击点和 Docker Web/API 启动辅助。
- 可配置 Windows 后台地址，默认指向 `http://192.168.1.25:8765`。
- 支持从 Windows 拉取“今日客户资料包”，按客户展示待发送卡片。
- 支持新版资料包准备接口 `POST /api/qq/prepare-package`，以及旧版单任务上传接口 `POST /api/tasks`。
- 本地保存任务、资料包缓存、视频文件和发送状态。
- 网页可按客户头像/姓名切换当前资料卡片，可复制 QQ 号、复制/编辑话术、刷新今日名单、检查 Windows 连接、自动发送单个客户、全部发送今日待发送客户、准备 QQ、人工确认成功/失败并回写 Windows。
- 网页和 API 可在发送前预检 NAS 视频大小和 1.9GB 分批计划。
- QQ 自动发送流程会搜索目标 QQ、校验目标客户，按 1.9GB 安全线把 NAS 视频分批写入 macOS 文件 URL 剪贴板并粘贴到 QQ，点击 QQ 文件发送按钮，全部视频发送完成后再发送话术。
- 如果资料包按 1.9GB 安全线拆成多批，自动发送会逐批发送；队列遇到第一个失败客户会立即停止。
- 如果“龙猫云机场”发送前处于已连接状态，单客户自动发送会在该客户流程前临时断开并在结束后恢复；“全部发送”队列只在整轮开始前断开一次，所有客户处理完或遇错停止后再恢复，切换客户时不会重复开关。
- QQ 搜索目标时会优先尝试辅助功能填入搜索框，并用 OCR 确认目标 QQ 已出现在搜索区域；如果输入失败会停止发送。
- QQ 搜索到目标后会明确点击联系人结果进入会话；如果辅助功能点击后弹层未关闭，会改用联系人结果坐标点击。
- QQ 自动化会记录 NAS 来源目录、剪贴板视频数量、QQ 实际确认文件数量和目标会话确认文本。
- 只有目标 QQ 校验通过且视频数量完整确认后，才允许回写 Windows 为已发送。
- 如果 QQ 可能已发送但 Windows 回写失败，系统只允许在安全条件满足时重试回写，避免重复发送。

## 目录结构

```text
app/
  config.py              路径、默认配置、状态常量
  main.py                FastAPI 入口和全部 API 路由
  models.py              Pydantic 请求/响应模型
  qq_automation.py       QQ、macOS 剪贴板、Finder/AppleScript、OCR 自动化
  storage.py             本地 JSON 存储、资料包合并和状态保留
  static/style.css       网页样式
  templates/index.html   Mac 发送操作台页面
tests/
  test_send_packages.py  资料包、回写保护、QQ 自动化顺序等测试
requirements.txt         Python 依赖
README_LOCAL_RUN.md      本地安装、启动、测试说明
README_DOCKER.md         Docker 一键启动说明
Dockerfile               Docker 运行镜像定义
docker-compose.yml       Docker Compose 启动配置
DEVELOPMENT_LOG.md       开发进展记录
NEXT_STEPS.md            后续计划
AGENTS.md                Codex 接手说明
```

## 关键 API

- `GET /api/health`：Mac 服务健康检查。
- `GET/POST /api/windows/config`：读取或保存 Windows 后台地址。
- `GET /api/windows/health`：从 Mac 检查 Windows 后台连通性。
- `GET /api/today-send-packages`：读取本地今日资料包缓存。
- `GET /api/today-send-packages/refresh`：从 Windows 同步指定日期资料包。
- `POST /api/tasks`：旧版单任务上传入口。
- `GET /api/tasks`：列出本地单任务。
- `POST /api/tasks/{task_id}/result`：旧版单任务状态回写。
- `POST /api/tasks/{task_id}/prepare-qq`：旧版单任务准备 QQ。
- `POST /api/tasks/{task_id}/send-qq`：旧版单任务最终发送当前仍安全禁用，返回 403。
- `POST /api/qq/prepare-package`：新版 Windows 资料包准备入口，接收资料包 JSON 并准备 QQ。
- `POST /api/send-packages/{package_id}/prepare-qq`：本地缓存资料包准备 QQ。
- `POST /api/send-packages/{package_id}/manual-result`：人工确认成功/失败后回写 Windows。
- `GET /api/send-packages/{package_id}/send-plan`：只读预检资料包 NAS 视频大小和分批计划，不触发 QQ。
- `POST /api/send-packages/{package_id}/send-qq`：自动发送单个资料包并回写 Windows。
- `POST /api/send-packages/queue/start`：按页面顺序启动今日待发送资料包队列。
- `GET /api/send-packages/queue/{queue_id}`：读取队列进度和失败原因。
- `POST /api/send-packages/{package_id}/retry-callback`：在安全记录满足时只重试 Windows 回写。

## 本地运行

详见 `README_LOCAL_RUN.md`。最短路径：

```bash
cd /Users/hyunl/QQStudyAssistantMac
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8766
```

打开：

```text
http://127.0.0.1:8766/
```

## Docker 启动

Docker Desktop 启动后，可在项目根目录执行：

```bash
docker compose up -d --build
```

访问：

```text
http://127.0.0.1:8766/
```

详见 `README_DOCKER.md`。Docker 方式用于 Web/API 启动和运行环境管理；真实 Mac QQ 自动化仍依赖宿主机 QQ、macOS 权限和本地启动方式。

## 当前验证

2026-05-24 已运行：

```bash
./.venv/bin/python -m pytest -q
```

结果：`59 passed`。

## 1.0 发布范围

- 今日资料包刷新、页面客户切换、分批预检、单客户自动发送和“全部发送”队列。
- NAS 视频按 1.9GB 安全线分批写入 macOS 文件 URL 剪贴板，批次发送异常会停止后续话术和 Windows 回写。
- 目标 QQ 与视频数量完整确认后才允许回写 Windows；回写失败可在安全记录完整时只重试回写。
- 龙猫 VPN 在单客户自动发送时按客户临时断开/恢复；“全部发送”队列只在整轮开始和结束各切换一次。

## 1.1 发布范围

- 以 Mac 页面“今日客户资料包”为当前主入口，覆盖刷新资料包、客户切换、发送前分批预检、单客户自动发送、“全部发送”队列、人工确认和回写失败安全重试。
- QQ 发送模块按 1.9GB 安全线把 NAS 视频分批写入 macOS 文件 URL 剪贴板，逐批确认 QQ 文件数量，全部视频确认完成后再发送话术和回写 Windows。
- 龙猫云机场新版页面使用窗口相对坐标点击“快速连接/断开连接”，并识别新版按钮文案，降低窗口移动后点错风险。
- Docker 文件保留为 Web/API 启动和资料包查看辅助；真实 QQ 自动化仍以 Mac 本地启动方式为准。
- 本机运行缓存已清理：`inbox/videos/*` 不属于版本内容，后续由 Windows/NAS 流程重新生成或引用。

## 重要安全边界

QQ 自动化会真实操作本机 QQ，页面“自动发送”和“全部发送”会点击 QQ 文件发送按钮和消息发送键。开发时优先运行单元测试；这些测试对 QQ 自动化和 Windows 回写做了 mock。

如果多视频资料包只被 QQ 确认到 1 个视频，系统会停止发送话术和 Windows 回写，并在页面显示实际确认数量。

QQ 号确认不能只依赖输入值；发送前必须从 QQ 搜索结果和当前会话标题拿到可确认的目标信息。
