# 本地运行说明

更新日期：2026-05-24

当前版本：1.1 QQ 发送模块全流程

## 环境要求

- macOS
- Python 3.12，本机当前 `.venv` 使用 Python 3.12
- QQ for Mac 已安装并登录
- 如使用 NAS 路径，Finder 需要先挂载 `smb://MiaoMiaoBox/摇杆驱动装置`
- Terminal 或运行 Python 的程序需要 macOS 辅助功能权限
- Windows 后台服务需在局域网可访问，默认端口是 `8765`

## 安装依赖

```bash
cd /Users/hyunl/QQStudyAssistantMac
python3 -m venv .venv
source .venv/bin/activate
pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt
```

## 启动 Mac 服务

```bash
cd /Users/hyunl/QQStudyAssistantMac
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8766
```

浏览器打开：

```text
http://127.0.0.1:8766/
```

也可以使用 Docker Desktop 一键启动 Web/API 服务，详见 `README_DOCKER.md`。Docker 启动不会替代本地启动；真实 QQ 自动化联调仍建议使用本地方式。

局域网 Windows 访问时，先查 Mac IP：

```bash
ipconfig getifaddr en0
ipconfig getifaddr en1
```

然后访问：

```text
http://Mac局域网IP:8766/
```

## 健康检查

```bash
curl http://127.0.0.1:8766/api/health
```

预期返回：

```json
{"ok":true,"service":"mac_qq_sender","version":"1.1"}
```

## Windows 后台地址

默认地址写在 `app/config.py`：

```text
http://192.168.1.25:8765
```

本机可通过页面保存实际 Windows 地址，保存后会写入 `windows_config.json`。这个文件属于本机配置，已在 `.gitignore` 中忽略。

也可以通过 API 更新：

```bash
curl -X POST http://127.0.0.1:8766/api/windows/config \
  -H 'Content-Type: application/json' \
  -d '{"windows_base_url":"http://192.168.1.25:8765"}'
```

检查 Windows 连通性：

```bash
curl http://127.0.0.1:8766/api/windows/health
```

## 拉取今日资料包

页面点击“刷新今日名单”，或直接调用：

```bash
curl 'http://127.0.0.1:8766/api/today-send-packages/refresh'
```

指定日期：

```bash
curl 'http://127.0.0.1:8766/api/today-send-packages/refresh?date=2026-05-11'
```

本地缓存写入：

```text
inbox/send_packages/today_send_packages.json
```

该运行数据不会提交到 Git。

## 运行测试

```bash
cd /Users/hyunl/QQStudyAssistantMac
source .venv/bin/activate
python -m pytest -q
```

2026-05-24 当前结果：`59 passed`。

## QQ 自动发送前检查

1. QQ 已登录，且能搜索到目标客户 QQ。
2. macOS 已给 Terminal 或 Python 辅助功能权限。
3. 如果资料包视频来自 NAS UNC 路径，Finder 已挂载对应 SMB 共享。
4. 页面上的客户、QQ 号、话术和视频列表都已人工核对。
5. 页面可通过客户头像/名字切换当前资料卡片；视频列表和发送详情默认折叠，展开后再核对。
6. 页面会显示发送前分批预检；也可打开 `/api/send-packages/{package_id}/send-plan` 确认当前 NAS 视频大小、总大小、1.9GB 上限和分批范围。
7. “自动发送”会真实操作 QQ：搜索并确认客户 QQ、粘贴视频、点击 QQ 文件发送按钮、发送话术并回写 Windows。
8. 如果“龙猫云机场”发送前处于已连接状态，单客户“自动发送”会在该客户流程前断开 VPN 并在结束后恢复；“全部发送”只在整轮开始前断开一次，所有客户处理完或遇错停止后再恢复，切换客户时不会重复开关。
9. “全部发送”会按页面顺序逐个客户执行自动发送，遇到第一个失败客户立即停止，后续客户不会继续发送。
10. “准备 QQ”仍是备用流程，只搜索客户、粘贴单批视频和话术；人工在 QQ 中最终发送后，再点“我已人工发送成功”回写 Windows。

QQ 自动化诊断日志写入：

```text
inbox/send_packages/qq_send.log
```

该日志属于运行数据，不提交 Git。

## 常见问题

- `Connection refused`：Windows 后台未启动、IP 不对，或 Mac 无法访问 Windows 端口。
- `视频文件不存在`：NAS 未挂载，或 Windows 传来的路径在 Mac 上无法解析。
- `无法定位 QQ 主窗口`：QQ 未启动、未登录，或窗口尺寸/权限导致无法识别。
- `QQ 搜索框没有成功输入目标 QQ`：QQ 搜索框没有获得焦点或 OCR 未识别到输入内容；重新点开 QQ 主窗口后重试，必要时检查辅助功能权限。
- `无法确认 龙猫云机场 是否已断开`：系统没有从龙猫窗口 OCR 到“已连接/未连接”，会停止发送，避免 VPN 状态不明时发送 QQ 视频。
- `QQ 没有确认挂载全部视频`：QQ 没有确认当前批次或完整视频数量，系统会停止发送话术和回写；发送流程会检查当前批次是否出现 `发送(N)`、文件名、闪传或异常提示。
- `无法复制第 N/M 个视频到剪贴板`：系统未能把当前 NAS 视频作为 macOS 文件 URL 写入剪贴板；先确认 NAS 文件能在 Finder 中打开，并确认 Terminal/Python 有辅助功能权限。
- `第 N 个视频大小超过 QQ 非闪传安全线`：单个视频超过 1.9GB，QQ 可能强制转闪传；系统会发送前停止，不会发送话术或回写 Windows。
- `已有 QQ 发送队列正在运行`：同一时间只允许一个今日资料包队列，避免多个线程同时操作 QQ。
- `Finder 未能从 NAS 目录复制视频文件`：系统会用完整视频路径交给 Finder 复制；如果仍失败，先确认 Finder 能直接打开对应 `/Volumes/...` 视频文件，以及 Terminal/Python 拥有自动化和辅助功能权限。
- `QQ 第 N 批视频出现闪传或异常提示`：QQ 当前发送区域或弹窗显示文件总大小超过、闪传发送、闪送、发送异常、发送失败或重新发送时，系统会停止后续批次、话术和回写。
- `安全规则已禁用服务端自动点击 QQ 最终发送按钮`：说明调用了旧版单任务最终发送接口；今日资料包请使用页面“自动发送”或“全部发送”。
- `当前会话标题未识别到客户`：QQ 搜索结果或会话标题无法证明已进入目标客户，系统会停止发送，避免误发。
