# 开发记录

## 2026-05-24

### 1.1 QQ 发送模块全流程整理

- `app/config.py` / `tests/test_send_packages.py`：服务版本升为 `1.1`，健康检查契约同步更新。
- `README.md` / `README_LOCAL_RUN.md` / `README_DOCKER.md` / `NEXT_STEPS.md`：当前版本统一命名为 `1.1 QQ 发送模块全流程`，保留 Docker 作为 Web/API 启动辅助，明确真实 QQ 自动化仍以 Mac 本地启动为准。
- 清理本机运行缓存：删除 `inbox/videos/*` 视频文件，以及 `.DS_Store`、`__pycache__`、`.pytest_cache` 等无业务价值缓存；未删除 Docker 相关文件。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`59 passed`。

## 2026-05-23

### 龙猫云机场新版页面点击点更新

- `app/qq_automation.py`：龙猫 VPN 开启/关闭点击点改为按当前“龙猫云机场”窗口位置计算，锁定新版页面底部蓝色“快速连接/断开连接”按钮中心附近，窗口移动后仍使用窗口内相对坐标点击。
- VPN 状态识别补充新版按钮文案：“快速连接”识别为未连接，“断开连接”识别为已连接。
- `tests/test_send_packages.py`：新增窗口相对点击点和新版按钮文案识别回归测试。

### Docker 启动重试验证

- 重新执行 `docker compose up -d --build`，仍停在拉取 Docker Hub 官方基础镜像 `python:3.12-slim` 的授权阶段。
- 直接访问 `https://auth.docker.io/token` 仍 20 秒超时；本机没有缓存 `python:3.12-slim`，因此当前无法完成容器镜像构建。
- `docker compose ps -a` 确认没有启动失败后残留的项目容器。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
docker compose config --quiet
./.venv/bin/python -m pytest -q
```

结果：Compose 配置通过，`57 passed`。待 Docker Hub 网络恢复后重试 `docker compose up -d --build`。

## 2026-05-21

### Docker 一键启动支持

- 新增 `Dockerfile`、`docker-compose.yml`、`.env.example`、`.dockerignore` 和 `README_DOCKER.md`，识别项目入口为 FastAPI `app.main:app`，Docker 默认以 `uvicorn` 监听 `8766`。
- `app/config.py`：支持用环境变量覆盖应用根目录、inbox/静态模板路径、Windows 后台地址、Windows 配置文件位置和默认 QQ/NAS 配置，Docker 默认使用 `/app` 与挂载目录，本地默认路径保持不变。
- `app/qq_automation.py`：macOS AppKit/Quartz/pyautogui 依赖改为运行时检查；Docker 容器可启动 Web/API 和健康检查，触发真实 QQ 自动化时返回明确错误，本地 macOS 自动化逻辑保持不变。
- `README.md` / `README_LOCAL_RUN.md`：补充 Docker 启动入口和真实 QQ 自动化仍建议本地运行的边界。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`57 passed`。

```bash
docker compose config --quiet
```

结果：Compose 配置通过。当前机器访问 `auth.docker.io/token` 超时，Docker 镜像构建停在拉取 `python:3.12-slim` 基础镜像授权阶段，待 Docker Hub 网络恢复后重试 `docker compose up -d --build`。

## 2026-05-16

### 1.0.0 正式版整理

- `app/config.py` / `tests/test_send_packages.py`：服务版本升为 `1.0.0`，健康检查契约同步更新。
- `README.md` / `README_LOCAL_RUN.md` / `NEXT_STEPS.md`：补齐 1.0 发布范围、当前验证结果和真实发送安全边界。
- 1.0 主流程确认：今日资料包刷新、客户切换、发送前分批预检、单客户自动发送、“全部发送”队列、准备 QQ 后人工确认、Windows 安全回写和回写失败重试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`57 passed`。

### Mac 页面恢复一键全部发送

- `app/main.py`：恢复资料包 `POST /api/send-packages/{package_id}/send-qq` 和 `POST /api/send-packages/queue/start`，页面点击后可按客户顺序自动发送并回写 Windows；队列遇到第一个失败客户立即停止；“全部发送”队列现在只在整轮开始前断开一次龙猫 VPN，全部客户处理完或遇错停止后再恢复。
- `app/qq_automation.py`：恢复资料包自动发送底层动作，按 1.9GB 分批写入文件 URL 剪贴板，确认当前批次后点击 QQ 文件发送按钮，全部视频发送后再发送话术；单客户自动发送仍独立管理 VPN，队列内客户发送复用队列外层 VPN 状态。
- `app/templates/index.html` / `app/static/style.css`：发送台顶部新增“全部发送”按钮，客户卡片新增“自动发送”按钮和队列进度轮询；保留“准备 QQ”和人工成功/失败回写作为备用流程。
- `tests/test_send_packages.py`：更新页面渲染、单客户自动发送、队列顺序发送、队列级 VPN 只包一次和视频确认失败停发回归测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`57 passed`。

## 2026-05-15

### Windows 新接口和人工确认发送闭环

- `app/main.py` / `app/models.py`：新增 `POST /api/qq/prepare-package`，接收 Windows 新版资料包 JSON 并落入本地队列；准备成功返回 `prepared_count`，准备失败会按 Windows 要求回写 `status=失败`、`error_message`、任务 ID、视频 ID 和视频标题。
- `app/main.py`：新增 `POST /api/send-packages/{package_id}/manual-result`，人工确认成功后回写客户姓名、任务 ID、视频 ID、视频标题、发送时间和最终话术；成功回写前要求目标 QQ 和完整视频数量已确认，人工失败时回写失败原因。
- `app/qq_automation.py`：新增 `prepare_qq_package_for_manual_send` 和 prepare-only 单批粘贴流程，只打开 QQ、确认客户、粘贴视频和话术，不点击 QQ 最终发送按钮；需要多批时停止准备并回写失败，避免为了连续批次自动点击 QQ 文件发送。
- `app/main.py` / 页面：旧版单任务最终发送、资料包 `send-qq`、今日队列启动均改为 403 安全禁用；网页按钮改为“准备 QQ”“我已人工发送成功”“发送失败”。
- `app/storage.py`：本地资料包状态支持 `prepare_only`、人工确认回写失败后的安全重试。
- `tests/test_send_packages.py`：覆盖健康检查契约、新 prepare-package、失败回写、人工成功/失败回写、自动发送接口禁用和手动准备不触发最终发送。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`57 passed`。

### NAS 分批发送预检和运行方法可见化

- `app/qq_automation.py`：新增只读资料包发送计划构建，复用真实发送的 1.9GB 原序分批算法，只解析路径和读取文件大小，不激活 QQ、不写剪贴板。
- `app/main.py` / 页面：`GET /api/health` 返回当前 QQ 资料包发送方法；新增 `GET /api/send-packages/{package_id}/send-plan`，页面资料卡显示发送前分批预检、总大小、批次数、上限和每批文件范围。
- `tests/test_send_packages.py`：新增健康检查方法字段、8 个视频按大小拆成 2 批、预检读取失败不触发 QQ 发送的回归测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`56 passed`。

### 今日发送台客户切换和卡片折叠

- `app/templates/index.html` / `app/static/style.css`：页面标题显示当前资料日期；人工确认流程下方新增客户头像/姓名切换条，点击客户后只显示该客户资料卡片；非当前卡片同步使用 `hidden` 属性和样式隐藏，避免旧 CSS 缓存时列表不切换。
- 客户资料卡片改为紧凑摘要，发送状态、回写详情和全部视频默认折叠，拉开客户选择区和资料卡间距，减少多客户列表滚动距离；队列发送仍按全部待发送客户处理。
- `tests/test_send_packages.py`：新增首页渲染回归测试，覆盖客户 tab、非当前资料卡初始隐藏和 CSS 版本参数。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`53 passed`。

### QQ 视频按大小分批发送，避免闪传

- `app/qq_automation.py`：资料包自动发送主流程升级为 `nas-file-url-sized-batches-v1`；发送前读取每个 NAS 视频大小，按 1.9GB 安全线上限保持原顺序贪心分批，单个视频超过上限时发送前停止。
- 每批视频会一次性写入 macOS 文件 URL 剪贴板并校验路径顺序，再粘贴到 QQ；如果 QQ 当前发送区域或弹窗出现 `文件总大小超过`、`闪传发送`、`闪送`、`发送异常`、`发送失败`、`重新发送`，立即停止后续批次、话术和 Windows 回写。
- `app/main.py` / `app/storage.py` / 页面：成功和失败记录新增批次大小上限、总大小、批次列表和失败批次/文件序号；安全回写重试允许 `nas-file-url-sized-batches-v1`，仍要求目标 QQ 已确认且视频数量完整。
- `tests/test_send_packages.py`：新增分批算法、多文件 pasteboard 顺序校验、批次发送顺序、第二批闪传停发、超大单文件发送前停发和批次闪传文案识别测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q tests/test_send_packages.py
```

结果：`52 passed`。

### NAS 文件剪贴板逐个发送修复

- `app/qq_automation.py`：资料包自动发送主流程切换为 `nas-file-url-sequential-v1`，不再依赖 Finder 前台多选和 `Command+C`；每个 NAS 视频会通过 AppKit `NSPasteboard` 写入单个文件 URL，并在写入后校验剪贴板路径。
- 自动发送改为逐个视频复制到剪贴板、粘贴到 QQ、确认 `发送(1)`/当前文件名、检查闪送或发送异常、再发送下一个；所有视频成功后才发送话术并回写 Windows。
- `app/main.py` / `app/storage.py`：新版发送记录和安全回写重试支持 `nas-file-url-sequential-v1`，仍要求目标 QQ 已确认且视频数量完整。
- `tests/test_send_packages.py`：新增 pasteboard 写入/校验失败、逐个发送顺序、第二个视频失败记录已发送数量等回归测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q tests/test_send_packages.py
```

结果：`42 passed`。

## 2026-05-14

### QQ 批量挂载识别 0 个修复

- `app/qq_automation.py`：Finder 批量发送粘贴后，不再只依赖全屏 OCR 确认 `发送(N)`；新增 QQ 文件发送区域 OCR 和 QQ 辅助功能按钮文本作为放行确认来源，并记录辅助功能可见文本辅助排查，避免 QQ 已弹出发送确认但全屏 OCR 读不到时误判为 0 个。
- `app/qq_automation.py`：Finder 批量流程现在会捕获挂载确认异常，并把 `nas-finder-bulk-v1`、NAS 来源目录、Finder 已选中文件数、最后可见文本写入失败详情，页面和本地记录能准确说明“Finder 已粘贴，QQ 确认失败”。
- `tests/test_send_packages.py`：新增回归测试覆盖辅助功能 `发送(8)` 计数、局部发送区域文件名计数、不同来源文件名不叠加误算，以及确认异常时保留 Finder/NAS 诊断信息。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`37 passed`。

### Finder NAS 文件查找修复

- `app/qq_automation.py`：Finder 批量复制 NAS 视频时，不再用 `file name of folder` 按文件名查找；改为把每个完整 POSIX 视频路径转成 Finder alias 后一次性设为 selection，避免中文 NAS 目录或 Finder 名称索引导致“Finder 未找到文件”。
- `tests/test_send_packages.py`：新增 AppleScript 生成回归测试，确保 Finder 复制使用完整 POSIX file alias。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`33 passed`。

### NAS Finder 批量直发和今日队列

- `app/qq_automation.py`：资料包自动发送主流程切换为 `nas-finder-bulk-v1`，按视频父目录分组，通过 Finder 从 NAS 目录一次选中复制同目录视频，再粘贴到 QQ 并用 `发送(N)`/文件名 OCR 确认总数量。
- 新流程不创建本地视频缓存；成功记录 `qq_send_method`、`qq_source_dirs`、`qq_selected_file_count`，继续以目标 QQ 确认和视频数量确认作为 Windows 回写前置条件。
- `app/main.py` / `app/models.py`：新增 `/api/send-packages/queue/start` 和 `/api/send-packages/queue/{queue_id}`，今日队列按页面顺序串行发送，遇到第一个失败客户立即停止。
- `app/templates/index.html`：新增“发送今日待发送队列”按钮和队列轮询；队列运行时禁用单客户自动发送按钮。
- `tests/test_send_packages.py`：新增 NAS 路径分组、Finder 批量复制、跨目录粘贴、数量不完整保护、队列成功和队列失败停止测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`32 passed`。

### QQ 第一个视频误报闪送异常修复

- `app/qq_automation.py`：逐个发送视频时，不再用全屏 OCR 判断“闪送/异常/重新发送”，改为只读取 QQ 当前发送状态区域，避免聊天记录或旁边窗口里的历史 `重新发送` 文本误拦截第一个视频。
- `闪送`、`发送异常`、`发送失败`、`重新发送` 必须和当前视频文件名同时出现在发送状态区域时才判定为当前视频异常；否则走发送确认超时保护，不回写 Windows。
- `tests/test_send_packages.py`：新增历史聊天 `重新发送` 不拦截当前视频、当前视频 `重新发送` 仍拦截的回归测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`26 passed`。

### QQ 搜索结果点击位置修正

- `app/qq_automation.py`：坐标 fallback 点击联系人搜索结果时，将点击点从 OCR/辅助功能识别中心上移 32px，并保留搜索框下方安全边界，避免点回搜索输入框。
- 坐标 fallback 的横向点击点改为联系人卡片左侧稳定区域，避开 QQ 号文本和聊天记录区域。
- 如果坐标点击后 QQ 搜索弹层仍未关闭，会继续尝试按 Enter 打开当前高亮联系人；仍未进入会话时，再对原始识别中心做一次双击兜底。
- 资料包自动发送不再通过 QQ 文件选择器批量发送，改为逐个把原始视频文件粘贴到聊天框发送，避免触发闪送/接收异常路径。
- 如果逐个发送过程中 OCR 识别到“闪送”“发送异常”“发送失败”“重新发送”，立即停止后续视频、话术和 Windows 回写。
- QQ 发送日志新增原始点击坐标、调整后点击坐标、上移偏移量和安全边界，方便真实联调复盘。
- `tests/test_send_packages.py`：更新坐标 fallback 单测，并新增 Enter 兜底、双击兜底、聊天框逐个发送、闪送异常保护和靠近搜索框时的边界保护测试。

### 已验证

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

结果：`24 passed`。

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
