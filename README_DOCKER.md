# Docker 一键启动说明

更新日期：2026-05-24

## 项目类型识别

这是一个 FastAPI 项目。判断依据：

- `app/main.py` 中定义了 `app = FastAPI(...)`。
- `README_LOCAL_RUN.md` 的本地启动命令是 `uvicorn app.main:app --host 0.0.0.0 --port 8766`。
- 项目提供 `/api/health`、网页操作台和 JSON API。

Docker 启动命令因此使用：

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8766
```

## 前提

- 已安装并启动 Docker Desktop。
- 在项目根目录执行命令：`/Users/hyunl/QQStudyAssistantMac`。
- 如需修改 Windows 后台地址或端口，先复制环境变量模板：

```bash
cp .env.example .env
```

然后编辑 `.env`。不要把真实 API Key 写进代码或提交到 Git。

## 启动

```bash
cd /Users/hyunl/QQStudyAssistantMac
docker compose up -d --build
```

Mac 本机访问：

```text
http://127.0.0.1:8766/
```

同一局域网 Windows 访问 Mac 上的 Docker 服务：

```text
http://Mac局域网IP:8766/
```

如果是在 Windows Docker Desktop 上做 Web/API 调试，Windows 本机访问：

```text
http://127.0.0.1:8766/
```

## 停止

```bash
docker compose down
```

## 查看日志

```bash
docker compose logs -f
```

## 重新构建

```bash
docker compose build --no-cache
docker compose up -d
```

## 进入容器

```bash
docker compose exec app bash
```

## 健康检查

```bash
curl http://127.0.0.1:8766/api/health
```

预期返回：

```json
{"ok":true,"service":"mac_qq_sender","version":"1.1"}
```

## 挂载目录

Docker Compose 会挂载这些目录：

- `./inbox:/app/inbox`：项目真实任务、资料包缓存、视频和 QQ 发送日志。
- `./data:/app/data`：预留输入数据目录，并持久化 Docker 下页面保存的 `windows_config.json`。
- `./output:/app/output`：预留输出目录。
- `./logs:/app/logs`：预留日志目录。

这些目录里的真实运行数据不要提交到 Git。

## Mac 适配说明

- 没有写 `platform: linux/amd64`，Apple Silicon 会默认使用可用的 arm64 镜像。
- 容器访问 Mac 本机服务时使用 `host.docker.internal`，例如 `OLLAMA_BASE_URL=http://host.docker.internal:11434`。
- Dockerfile 和 Compose 没有写死 Windows 盘符或本机绝对路径。
- 当前 Docker 方式适合启动 Web/API、健康检查、资料包查看和非 GUI 接口调试。真实 QQ 自动化依赖 Mac 宿主机 QQ、AppKit/Quartz、辅助功能权限和屏幕识别，触发真实发送前仍建议使用 `README_LOCAL_RUN.md` 的 Mac 本地启动方式。

## 常见报错

- `Cannot connect to the Docker daemon`：Docker Desktop 没启动。
- `port is already allocated`：本机 `8766` 被占用，改 `.env` 里的 `QQ_ASSISTANT_PORT`，例如 `8767`。
- `连接 Windows 后台失败`：检查 `.env` 里的 `QQ_ASSISTANT_WINDOWS_BASE_URL`，确认容器能访问 Windows 后台 IP 和端口。
- `当前运行环境缺少 macOS QQ 自动化依赖`：容器不能直接操作 Mac QQ。用 Docker 做 Web/API 启动和调试，真实 QQ 发送请切回本地启动。
- 构建依赖下载失败：确认网络可访问 Docker Hub 和 PyPI，然后执行 `docker compose build --no-cache`。如果日志里出现 `auth.docker.io/token` 超时，说明当前网络无法拉取 Python 官方基础镜像，需要恢复 Docker Hub 访问后重试。

启动失败时先看：

```bash
docker compose logs -f
```
