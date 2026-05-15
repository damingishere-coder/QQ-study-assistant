# Codex 接手说明

更新日期：2026-05-12

## 先读这个

正确项目目录是：

```text
/Users/hyunl/QQStudyAssistantMac
```

这是 Mac 本地 FastAPI 服务，不是空仓库。它负责连接 Windows 后台、展示今日客户资料包，并通过 Mac QQ 自动化发送视频和话术。

## 接手第一步

每次开始前先运行：

```bash
cd /Users/hyunl/QQStudyAssistantMac
git status --short --branch --untracked-files=all
find . -maxdepth 3 \
  \( -path './.venv' -o -path './.pytest_cache' -o -path './app/__pycache__' -o -path './tests/__pycache__' -o -path './inbox/videos' \) -prune \
  -o -print | sort
```

如果 Git 仓库存在，继续在当前目录维护版本；如果仓库意外缺失，先确认 `.gitignore`，再初始化并提交代码/文档基线。

## 必读文件

- `README.md`：项目真实功能和 API 总览。
- `README_LOCAL_RUN.md`：本地安装、启动、健康检查、测试。
- `DEVELOPMENT_LOG.md`：当前进展和验证记录。
- `NEXT_STEPS.md`：后续优先事项。
- `app/main.py`：FastAPI 路由和核心发送/回写流程。
- `app/qq_automation.py`：真实操作 QQ 的自动化逻辑，改动前务必小心。
- `tests/test_send_packages.py`：当前测试覆盖面。

## 当前验证命令

```bash
cd /Users/hyunl/QQStudyAssistantMac
./.venv/bin/python -m pytest -q
```

当前已知结果：`24 passed`。

## 不要提交这些内容

- `.venv/`
- `.pytest_cache/`
- `__pycache__/`
- `.DS_Store`
- `windows_config.json`
- `inbox/tasks/*.json`
- `inbox/videos/*`
- `inbox/send_packages/*.json`
- `inbox/send_packages/*.log`
- `inbox/send_packages/staging/`

这些是本机环境、运行缓存、真实任务或视频数据。

## 安全原则

- QQ 自动化会真实点击和发送，不要在用户未要求时主动触发真实发送。
- 修改发送流程后，先跑单元测试，再让用户决定是否做真实 QQ 联调。
- 不能在目标 QQ 未确认、视频数量未完整确认时回写 Windows 为已发送。
- 多视频资料包如果 QQ 只确认到 1 个视频，必须停止发送话术和回写。
- QQ 号确认不能只信任输入值，必须从 QQ 搜索结果和当前会话标题得到确认信息。
- 回写失败时要保留本地状态，避免重复发送。
- 只有新版多视频自动发送记录里目标 QQ 和视频数量都确认完整时，才允许只重试回写。

## 文档维护

每次完成实质变更后：

1. 更新 `DEVELOPMENT_LOG.md`。
2. 如运行方式变化，更新 `README_LOCAL_RUN.md`。
3. 如下一步计划变化，更新 `NEXT_STEPS.md`。
4. 保持文档和真实代码状态一致。
