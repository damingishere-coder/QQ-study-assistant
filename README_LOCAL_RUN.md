# 本地运行说明

更新日期：2026-05-12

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
{"ok":true,"service":"mac_qq_sender","version":"0.1.0"}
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

2026-05-12 当前结果：`20 passed`。

## QQ 自动发送前检查

1. QQ 已登录，且能搜索到目标客户 QQ。
2. macOS 已给 Terminal 或 Python 辅助功能权限。
3. 如果资料包视频来自 NAS UNC 路径，Finder 已挂载对应 SMB 共享。
4. 页面上的客户、QQ 号、话术和视频列表都已人工核对。
5. 页面显示的“资料包视频数”和“QQ 已确认数”必须一致，尤其多视频资料包不能只确认到 1 个。
6. 如果“龙猫云机场”发送前显示“已连接”，自动发送会临时点击电源按钮断开 VPN；发送完成或失败后会恢复连接。
7. 只有点击页面确认按钮后才会触发真实 QQ 操作。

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
- `QQ 没有确认挂载全部视频`：文件选择器未成功添加全部视频，系统会停止发送话术和回写。
- `当前会话标题未识别到客户`：QQ 搜索结果或会话标题无法证明已进入目标客户，系统会停止发送，避免误发。
