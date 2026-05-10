# 下一步计划

更新日期：2026-05-11

## 优先级最高

1. 保持 Git 基线干净，只提交代码、测试和文档。
2. 保持运行数据不进 Git：`.venv`、`.pytest_cache`、`inbox/tasks/*.json`、`inbox/videos/*`、`inbox/send_packages/*.json`、`windows_config.json`。
3. 和 Windows 后台做一次端到端联调：刷新今日资料包、发送、回写、回写失败重试。

## 产品和流程

- 明确当前主流程是否以“今日客户资料包”为准，旧版单任务接口是否继续保留。
- 确认真实发送时的视频顺序、话术顺序和 Windows 回写字段是否完全符合 Windows 后台预期。
- 给 Windows 后台地址增加更清晰的页面提示，避免连错 IP。
- 为 QQ 自动化失败场景补充页面级操作指引。

## 技术改进

- 增加更多 API 层测试，尤其是 `/api/windows/config`、`/api/tasks`、`/api/tasks/{task_id}/result`。
- 把 FastAPI app 初始化和路径配置改成更易测试的结构，减少测试时对真实 `~/QQStudyAssistantMac` 的依赖。
- 给 QQ 自动化增加更明确的日志文件，方便复盘每次发送失败原因。
- 考虑增加 `windows_config.example.json`，让配置格式更直观，但不要提交真实本机配置。
- 增加启动脚本或 `Makefile`，统一 `run`、`test`、`health` 命令。

## 风险和注意事项

- QQ 自动化会真实操作本机 QQ，任何改动都要避免误发。
- Windows 回写必须在目标 QQ 已确认、视频数量已确认完整后执行。
- 如果 QQ 已发送但 Windows 回写失败，只能在安全记录完整时重试回写，不能重复发送。
- NAS 路径依赖 Finder 挂载 SMB，共享名变化会影响视频解析。
- 本地 `inbox` 里可能有真实客户数据和视频，不要提交。
