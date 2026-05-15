# QQ 学习资料自动分发助手 - Mac 发送服务

更新日期：2026-05-15

## 项目定位

这是运行在 Mac 本地的 FastAPI 服务，负责接收 Windows 后台生成的学习资料发送任务，并辅助在 Mac QQ 中把客户资料包发送给对应 QQ 联系人。

当前项目已经不是空目录：已有后端 API、网页操作台、QQ 自动化模块、本地 JSON 存储和单元测试。运行数据保存在本机 `~/QQStudyAssistantMac/inbox/`，不会作为代码提交。

## 当前功能状态

- Mac 本地服务监听 `8766`，提供健康检查、网页操作台和 JSON API。
- 可配置 Windows 后台地址，默认指向 `http://192.168.1.25:8765`。
- 支持从 Windows 拉取“今日客户资料包”，按客户展示待发送卡片。
- 支持旧版单任务上传接口：Windows 通过 `multipart/form-data` 上传 `task_json` 和 `video_file`。
- 本地保存任务、资料包缓存、视频文件和发送状态。
- 网页可复制 QQ 号、复制/编辑话术、刷新今日名单、检查 Windows 连接、自动发送单个资料包、队列发送今日待发资料包、重试回写。
- QQ 自动化会搜索目标 QQ、校验目标客户，发送前按 1.9GB 安全线把 NAS 视频分批写入 macOS 文件 URL 剪贴板并粘贴到 QQ，确认当前批次正常发送后再继续后续批次和话术。
- QQ 搜索目标时会优先尝试辅助功能填入搜索框，并用 OCR 确认目标 QQ 已出现在搜索区域；如果输入失败会停止发送。
- QQ 搜索到目标后会明确点击联系人结果进入会话；如果辅助功能点击后弹层未关闭，会改用联系人结果坐标点击。
- 点击自动发送后，如果“龙猫云机场”发送前处于“已连接”，系统会先临时断开 VPN，QQ 发送成功或失败后再恢复连接，不退出龙猫云程序。
- QQ 自动化会记录 NAS 来源目录、剪贴板视频数量、QQ 实际确认文件数量和目标会话确认文本。
- 只有目标 QQ 校验通过且视频数量完整确认后，才允许回写 Windows。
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
- `POST /api/tasks/{task_id}/send-qq`：旧版单任务确认发送并回写。
- `POST /api/send-packages/{package_id}/prepare-qq`：资料包准备 QQ。
- `POST /api/send-packages/{package_id}/send-qq`：资料包自动发送并回写。
- `POST /api/send-packages/queue/start`：按页面顺序启动今日待发资料包队列。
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

## 当前验证

2026-05-15 已运行：

```bash
./.venv/bin/python -m pytest -q
```

结果：`52 passed`。

## 重要安全边界

QQ 自动化会真实操作本机 QQ。没有明确确认前，不要随意运行会触发真实发送的接口。开发时优先运行单元测试；这些测试对 QQ 自动化和 Windows 回写做了 mock。

如果多视频资料包只被 QQ 确认到 1 个视频，系统会停止发送话术和 Windows 回写，并在页面显示实际确认数量。

QQ 号确认不能只依赖输入值；发送前必须从 QQ 搜索结果和当前会话标题拿到可确认的目标信息。
