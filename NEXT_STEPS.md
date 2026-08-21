# 下一步计划

更新日期：2026-05-24

## 优先级最高

1. 1.1 QQ 发送模块全流程的代码、测试和文档提交后，保持 Git 基线干净。
2. 保持运行数据不进 Git：`.venv`、`.pytest_cache`、`inbox/tasks/*.json`、`inbox/videos/*`、`inbox/send_packages/*.json`、`windows_config.json`。
3. 做一次 1.1 受控端到端验收：刷新今日资料包、单客户自动发送、Mac 页面“全部发送”、回写失败重试。
4. 做一次受控 QQ 多视频真实联调，重点确认 AppKit 文件剪贴板按 1.9GB 分批发送、队列级 VPN 只切换一次、队列遇错停止和 Windows 回写。
5. 如后续决定长期使用 Docker 做日常 Web/API 启动，再补一次容器内接口冒烟验收；真实 QQ 自动化仍以 Mac 本地启动方式验收。

## 产品和流程

- 明确当前主流程是否以 Mac 页面“全部发送”为准，Windows 主动推送 `POST /api/qq/prepare-package` 是否继续作为辅助入口。
- 确认真实发送时的视频顺序、话术顺序、QQ 确认数量、单批大小上限、队列级 VPN 断开/恢复、队列失败停止和 Windows 回写字段是否完全符合 Windows 后台预期。
- 给 Windows 后台地址增加更清晰的页面提示，避免连错 IP。
- 为 QQ 自动化失败场景补充页面级操作指引。

## 技术改进

- 增加更多 API 层测试，尤其是 `/api/windows/config`、`/api/tasks`、`/api/tasks/{task_id}/result`。
- 把 FastAPI app 初始化和路径配置改成更易测试的结构，减少测试时对真实 `~/QQStudyAssistantMac` 的依赖。
- 根据 `inbox/send_packages/qq_send.log` 的真实联调结果，继续优化 QQ 搜索、会话标题 OCR 和 NAS 文件剪贴板分批发送确认；下一次真实联调重点看 `file_url_sized_batches_send_*`、批次 `发送(N)` 和闪传弹窗拦截。
- 考虑增加 `windows_config.example.json`，让配置格式更直观，但不要提交真实本机配置。
- Docker 启动方式已补齐；如仍需要更短命令，可再增加 `Makefile` 统一 `run`、`docker-run`、`test`、`health`。

## 风险和注意事项

- QQ 自动化会真实操作本机 QQ，任何改动都要避免误发。
- Windows 已发送回写必须在目标 QQ 已确认、视频数量完整确认后执行。
- 多视频资料包如果 QQ 只确认到 1 个视频，必须停止发送话术和回写。
- QQ 号确认不能只信任输入值，必须从 QQ 搜索结果和当前会话标题得到确认信息。
- “全部发送”应整轮只管理一次龙猫 VPN，切换客户时不要重复恢复再断开。
- 页面“自动发送”和“全部发送”会真实点击 QQ 发送按钮；未做真实联调前不要随意点击。
- 如果 QQ 已发送但 Windows 回写失败，只能在安全记录完整时重试回写，不能重复发送。
- NAS 路径依赖 Finder 挂载 SMB，共享名变化会影响视频解析和 macOS 文件剪贴板写入。
- Docker 容器不能直接操作宿主机 QQ 和 macOS 辅助功能；可用于 Web/API、健康检查和资料包查看，真实发送仍用本地启动。
- 本地 `inbox` 里可能有真实客户数据和视频，不要提交。
