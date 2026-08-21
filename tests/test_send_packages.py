import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch


class StorageTests(unittest.TestCase):
    def test_refresh_empty_windows_list_keeps_local_sent_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store_path = Path(tmpdir) / "today_send_packages.json"
            sent_package = {
                "package_id": "pkg-1",
                "customer_id": 1,
                "customer_name": "客户A",
                "qq_number": "10001",
                "task_date": "2026-05-11",
                "date": "2026-05-11",
                "local_status": "已发送",
                "callback_status": "已回写",
                "qq_send_status": "已发送",
                "qq_auto_send_version": "chatbox-sequential-v1",
                "qq_expected_file_count": 2,
                "qq_confirmed_file_count": 2,
                "videos": [
                    {"video_id": 1, "source_file_path": "/tmp/a.mp4"},
                    {"video_id": 2, "source_file_path": "/tmp/b.mp4"},
                ],
            }
            store_path.write_text(
                json.dumps(
                    {
                        "ok": True,
                        "date": "2026-05-11",
                        "windows_base_url": "http://windows",
                        "fetched_at": "old",
                        "last_refresh_error": "",
                        "packages": [sent_package],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            import app.storage as storage

            with patch.object(storage, "TODAY_SEND_PACKAGES_FILE", store_path):
                storage.save_today_packages(
                    [],
                    package_date="2026-05-11",
                    windows_base_url="http://windows",
                    fetched_at="new",
                )
                packages = storage.list_today_packages()

            self.assertEqual(len(packages), 1)
            self.assertEqual(packages[0]["package_id"], "pkg-1")
            self.assertEqual(packages[0]["local_status"], "已发送")
            self.assertEqual(packages[0]["qq_confirmed_file_count"], 2)


class SendPackageApiTests(unittest.TestCase):
    def test_health_reports_mac_sender_contract(self) -> None:
        import app.main as main

        result = main.health()

        self.assertEqual(
            result,
            {"ok": True, "service": "mac_qq_sender", "version": "1.1"},
        )

    def test_package_send_plan_splits_by_original_order_and_size_limit(self) -> None:
        import app.main as main

        with tempfile.TemporaryDirectory() as tmpdir:
            sizes = [
                48_715_302,
                88_134_398,
                1_561_229_270,
                59_714_564,
                78_023_969,
                32_146_388,
                285_439_662,
                530_064_957,
            ]
            videos = []
            for index, size in enumerate(sizes, start=1):
                video_path = Path(tmpdir) / f"{index}.mp4"
                with video_path.open("wb") as f:
                    f.truncate(size)
                videos.append({"video_id": index, "source_file_path": str(video_path)})

            package_data = {
                "package_id": "pkg-plan",
                "customer_id": 1,
                "qq_number": "10001",
                "videos": videos,
            }

            with patch.object(main, "load_today_package", return_value=package_data):
                result = main.get_package_send_plan("pkg-plan")

        self.assertTrue(result["ok"])
        self.assertEqual(result["qq_send_method"], "nas-file-url-sized-batches-v1")
        self.assertEqual(result["qq_file_batch_max_bytes"], 1_900_000_000)
        self.assertEqual(result["qq_video_total_bytes"], sum(sizes))
        self.assertEqual(result["qq_selected_file_count"], 8)
        self.assertEqual(
            [(batch["start_file_index"], batch["end_file_index"]) for batch in result["qq_file_batches"]],
            [(1, 6), (7, 8)],
        )

    def test_package_send_plan_size_failure_does_not_call_qq_sender(self) -> None:
        import app.main as main

        package_data = {
            "package_id": "pkg-plan-missing",
            "customer_id": 1,
            "qq_number": "10001",
            "videos": [{"video_id": 1, "source_file_path": "\\\\MiaoMiaoBox\\摇杆驱动装置\\missing-video.mp4"}],
        }

        with (
            patch.object(main, "load_today_package", return_value=package_data),
            patch.object(main, "prepare_and_send_qq_package") as send_qq,
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.get_package_send_plan("pkg-plan-missing")

        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("视频文件不存在", str(raised.exception.detail))
        send_qq.assert_not_called()

    def test_index_renders_customer_tabs_with_hidden_inactive_package(self) -> None:
        import app.main as main
        from starlette.requests import Request

        packages = [
            {
                "package_id": "pkg-a",
                "customer_id": 1,
                "customer_name": "客户A",
                "qq_number": "10001",
                "local_status": "待发送",
                "video_count": 2,
                "video_sources_text": "第 1 批视频",
                "videos": [],
            },
            {
                "package_id": "pkg-b",
                "customer_id": 2,
                "customer_name": "客户B",
                "qq_number": "10002",
                "local_status": "待发送",
                "video_count": 1,
                "video_sources_text": "第 2 批视频",
                "videos": [],
            },
        ]
        request = Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/",
                "headers": [],
                "query_string": b"",
                "server": ("testserver", 80),
                "scheme": "http",
                "client": ("testclient", 50000),
            }
        )

        with (
            patch.object(main, "get_today_package_store", return_value={"date": "2026-05-15", "fetched_at": "now"}),
            patch.object(main, "load_windows_base_url", return_value="http://windows"),
            patch.object(main, "list_today_packages", return_value=packages),
        ):
            response = main.index(request)
            html = response.body.decode("utf-8")

        self.assertIn('/static/style.css?v=20260516-auto-send', html)
        self.assertIn('id="queue-send-button"', html)
        self.assertIn("全部发送", html)
        self.assertIn("function startPackageQueue()", html)
        self.assertIn("function sendPackage(packageId)", html)
        self.assertIn("package-send-button", html)
        self.assertIn('role="tablist"', html)
        self.assertIn('id="customer-tab-pkg-a"', html)
        self.assertIn('id="package-card-pkg-a"', html)
        self.assertIn('class="package-card"', html)
        self.assertIn('id="package-card-pkg-b"', html)
        self.assertIn('class="package-card hidden-package"', html)
        self.assertIn("hidden", html.split('id="package-card-pkg-b"', 1)[1].split(">", 1)[0])
        self.assertNotIn("onclick='selectPackageCard", html)
        self.assertIn("setupCustomerTabs();", html)

    def test_prepare_package_upserts_prepares_and_waits_for_manual_confirmation(self) -> None:
        import app.main as main
        from app.models import QQPreparePackagePayload

        payload = QQPreparePackagePayload(
            package_id="2026-05-15-1",
            customer_id=1,
            customer_name="张三",
            qq_number="123456",
            avatar_url="https://q1.qlogo.cn/g?b=qq&nk=123456&s=100",
            task_date="2026-05-15",
            message_text="发送话术",
            windows_callback_url="http://windows/api/send-package-result",
            manual_confirm_required=True,
            send_mode="prepare_only",
            videos=[
                {
                    "task_id": 123,
                    "video_id": 88,
                    "video_title": "视频标题",
                    "file_name": "xxx.mp4",
                    "mac_video_path": "/tmp/xxx.mp4",
                }
            ],
        )
        prepared = {
            "sender_qq_number": "3769018317",
            "target_qq_number": "123456",
            "qq_target_confirmed": True,
            "qq_target_customer_name": "张三",
            "qq_target_confirmation_text": "张三 123456",
            "qq_target_confirmation_source": "test",
            "resolved_videos": [{"task_id": 123, "video_id": 88, "resolved_video_path": "/tmp/xxx.mp4"}],
            "qq_send_status": "待人工发送",
            "qq_send_method": "prepare-only-nas-file-url-sized-batches-v1",
            "qq_expected_file_count": 1,
            "qq_confirmed_file_count": 1,
            "qq_source_dirs": ["/tmp"],
            "qq_selected_file_count": 1,
            "qq_file_batch_max_bytes": 1_900_000_000,
            "qq_video_total_bytes": 10,
            "qq_file_batches": [],
        }
        saved: list[dict] = []

        def fake_upsert(_package_id: str, package_data: dict) -> None:
            saved.append(dict(package_data))

        with (
            patch.object(main, "upsert_today_package", side_effect=fake_upsert) as upsert,
            patch.object(main, "load_today_package", side_effect=lambda _package_id: dict(saved[-1])),
            patch.object(main, "save_today_package", side_effect=lambda _package_id, package_data: saved.append(dict(package_data))) as save,
            patch.object(main, "prepare_qq_package_for_manual_send", return_value=prepared) as prepare,
            patch.object(main, "_now_iso", return_value="2026-05-15T20:30:00"),
        ):
            result = main.prepare_windows_package(payload)

        self.assertTrue(result["ok"])
        self.assertEqual(result["package_id"], "2026-05-15-1")
        self.assertEqual(result["customer_name"], "张三")
        self.assertEqual(result["prepared_count"], 1)
        self.assertIn("人工确认", result["message"])
        upsert.assert_called_once()
        prepare.assert_called_once()
        save.assert_called_once()
        self.assertEqual(saved[-1]["qq_send_status"], "待人工发送")
        self.assertEqual(saved[-1]["qq_prepare_status"], "已准备")
        self.assertEqual(saved[-1]["manual_confirm_required"], True)
        self.assertEqual(saved[-1]["send_mode"], "prepare_only")

    def test_prepare_package_failure_posts_failure_callback(self) -> None:
        import app.main as main
        from app.models import QQPreparePackagePayload
        from app.qq_automation import QQAutomationError

        payload = QQPreparePackagePayload(
            package_id="2026-05-15-1",
            customer_id=1,
            customer_name="张三",
            qq_number="123456",
            task_date="2026-05-15",
            message_text="发送话术",
            windows_callback_url="http://windows/api/send-package-result",
            videos=[{"task_id": 123, "video_id": 88, "video_title": "视频标题", "mac_video_path": "/tmp/xxx.mp4"}],
        )
        saved: list[dict] = []
        callback_response = Mock()
        callback_response.status_code = 200
        callback_response.raise_for_status.return_value = None

        def fake_upsert(_package_id: str, package_data: dict) -> None:
            saved.append(dict(package_data))

        with (
            patch.object(main, "upsert_today_package", side_effect=fake_upsert),
            patch.object(main, "load_today_package", side_effect=lambda _package_id: dict(saved[-1])),
            patch.object(main, "save_today_package", side_effect=lambda _package_id, package_data: saved.append(dict(package_data))),
            patch.object(main, "prepare_qq_package_for_manual_send", side_effect=QQAutomationError("QQ 搜索失败")),
            patch.object(main, "load_windows_base_url", return_value="http://windows"),
            patch.object(main.requests, "post", return_value=callback_response) as post,
            patch.object(main, "_now_iso", return_value="2026-05-15T20:30:00"),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.prepare_windows_package(payload)

        self.assertEqual(raised.exception.status_code, 400)
        post.assert_called_once()
        callback_payload = post.call_args.kwargs["json"]
        self.assertEqual(callback_payload["status"], "失败")
        self.assertEqual(callback_payload["customer_name"], "张三")
        self.assertEqual(callback_payload["error_message"], "QQ 搜索失败")
        self.assertEqual(callback_payload["task_ids"], [123])
        self.assertEqual(callback_payload["sent_video_ids"], [88])
        self.assertEqual(callback_payload["sent_video_titles"], ["视频标题"])
        self.assertEqual(saved[-1]["qq_prepare_status"], "准备失败")

    def test_manual_success_callbacks_windows_with_customer_and_video_titles(self) -> None:
        import app.main as main
        from app.models import PackageManualResultPayload

        package_data = {
            "package_id": "2026-05-15-1",
            "customer_id": 1,
            "customer_name": "张三",
            "qq_number": "123456",
            "target_qq_number": "123456",
            "qq_target_confirmed": True,
            "qq_expected_file_count": 1,
            "qq_confirmed_file_count": 1,
            "task_date": "2026-05-15",
            "windows_callback_url": "http://windows/api/send-package-result",
            "message_text": "发送话术",
            "videos": [{"task_id": 123, "video_id": 88, "video_title": "视频标题", "mac_video_path": "/tmp/xxx.mp4"}],
        }
        response = Mock()
        response.status_code = 200
        response.raise_for_status.return_value = None
        saved: list[dict] = []

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package", side_effect=lambda _package_id, package_data: saved.append(dict(package_data))),
            patch.object(main, "load_windows_base_url", return_value="http://windows"),
            patch.object(main.requests, "post", return_value=response) as post,
            patch.object(main, "_now_iso", return_value="2026-05-15T20:30:00"),
        ):
            result = main.mark_package_manual_result(
                "2026-05-15-1",
                PackageManualResultPayload(status="已发送", final_message_text="实际发送的话术"),
            )

        self.assertIn(b"ok", result.body)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["package_id"], "2026-05-15-1")
        self.assertEqual(payload["customer_id"], 1)
        self.assertEqual(payload["customer_name"], "张三")
        self.assertEqual(payload["task_date"], "2026-05-15")
        self.assertEqual(payload["status"], "已发送")
        self.assertEqual(payload["note"], "Mac 端人工确认发送成功")
        self.assertEqual(payload["sent_at"], "2026-05-15T20:30:00")
        self.assertEqual(payload["final_message_text"], "实际发送的话术")
        self.assertEqual(payload["task_ids"], [123])
        self.assertEqual(payload["sent_video_ids"], [88])
        self.assertEqual(payload["sent_video_titles"], ["视频标题"])
        self.assertNotIn("error_message", payload)
        self.assertEqual(saved[-1]["local_status"], "已发送")
        self.assertEqual(saved[-1]["qq_send_status"], "已人工发送")

    def test_manual_success_requires_prepared_target_and_video_count(self) -> None:
        import app.main as main
        from app.models import PackageManualResultPayload

        package_data = {
            "package_id": "2026-05-15-1",
            "customer_id": 1,
            "customer_name": "张三",
            "qq_number": "123456",
            "task_date": "2026-05-15",
            "windows_callback_url": "http://windows/api/send-package-result",
            "videos": [{"task_id": 123, "video_id": 88, "video_title": "视频标题"}],
            "qq_target_confirmed": False,
            "qq_expected_file_count": 1,
            "qq_confirmed_file_count": 0,
        }

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package") as save,
            patch.object(main.requests, "post") as post,
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.mark_package_manual_result(
                    "2026-05-15-1",
                    PackageManualResultPayload(status="已发送", final_message_text="实际发送的话术"),
                )

        self.assertEqual(raised.exception.status_code, 400)
        post.assert_not_called()
        save.assert_not_called()

    def test_manual_failure_callbacks_windows_with_error_message(self) -> None:
        import app.main as main
        from app.models import PackageManualResultPayload

        package_data = {
            "package_id": "2026-05-15-1",
            "customer_id": 1,
            "customer_name": "张三",
            "task_date": "2026-05-15",
            "windows_callback_url": "http://windows/api/send-package-result",
            "videos": [{"task_id": 123, "video_id": 88, "video_title": "视频标题"}],
        }
        response = Mock()
        response.status_code = 200
        response.raise_for_status.return_value = None

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package"),
            patch.object(main, "load_windows_base_url", return_value="http://windows"),
            patch.object(main.requests, "post", return_value=response) as post,
            patch.object(main, "_now_iso", return_value="2026-05-15T20:30:00"),
        ):
            main.mark_package_manual_result(
                "2026-05-15-1",
                PackageManualResultPayload(status="失败", note="发送失败", error_message="用户取消发送"),
            )

        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["status"], "失败")
        self.assertEqual(payload["note"], "发送失败")
        self.assertEqual(payload["error_message"], "用户取消发送")
        self.assertEqual(payload["sent_video_titles"], ["视频标题"])
        self.assertNotIn("final_message_text", payload)

    def test_auto_send_endpoint_sends_and_callbacks_windows(self) -> None:
        import app.main as main
        from app.models import QQSendPayload

        package_data = {
            "package_id": "pkg-send",
            "customer_id": 1,
            "customer_name": "张三",
            "qq_number": "123456",
            "task_date": "2026-05-16",
            "windows_callback_url": "http://windows/api/send-package-result",
            "videos": [{"task_id": 123, "video_id": 88, "video_title": "视频标题", "source_file_path": "/tmp/a.mp4"}],
        }
        sent_result = {
            "sender_qq_number": "3769018317",
            "target_qq_number": "123456",
            "qq_target_confirmed": True,
            "qq_target_customer_name": "张三",
            "qq_target_confirmation_text": "张三 123456",
            "qq_target_confirmation_source": "test",
            "resolved_videos": [{"task_id": 123, "video_id": 88, "resolved_video_path": "/tmp/a.mp4"}],
            "qq_send_status": "已发送",
            "qq_send_method": "nas-file-url-sized-batches-v1",
            "qq_expected_file_count": 1,
            "qq_confirmed_file_count": 1,
            "qq_source_dirs": ["/tmp"],
            "qq_selected_file_count": 1,
            "qq_file_batch_max_bytes": 1_900_000_000,
            "qq_video_total_bytes": 10,
            "qq_file_batches": [],
        }
        response = Mock()
        response.status_code = 200
        response.raise_for_status.return_value = None
        saved: list[dict] = []

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package", side_effect=lambda _package_id, package_data: saved.append(dict(package_data))),
            patch.object(main, "prepare_and_send_qq_package", return_value=sent_result) as auto_send,
            patch.object(main, "load_windows_base_url", return_value="http://windows"),
            patch.object(main.requests, "post", return_value=response) as post,
            patch.object(main, "_now_iso", return_value="2026-05-16T10:30:00"),
        ):
            result = main.send_package_qq(
                "pkg-send",
                QQSendPayload(confirm=True, final_message_text="hello", note="Mac 自动发送成功"),
            )

        self.assertIn(b"ok", result.body)
        auto_send.assert_called_once()
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["status"], "已发送")
        self.assertEqual(payload["note"], "Mac 自动发送成功")
        self.assertEqual(payload["sent_video_ids"], [88])
        self.assertEqual(saved[-1]["local_status"], "已发送")
        self.assertEqual(saved[-1]["qq_send_method"], "nas-file-url-sized-batches-v1")

    def test_refresh_packages_passes_selected_date_to_windows(self) -> None:
        import app.main as main

        response = Mock()
        response.json.return_value = {
            "ok": True,
            "date": "2026-05-12",
            "packages": [],
        }
        response.raise_for_status.return_value = None

        with (
            patch.object(main, "load_windows_base_url", return_value="http://windows"),
            patch.object(main.requests, "get", return_value=response) as request_get,
            patch.object(main, "save_today_packages"),
            patch.object(main, "list_today_packages", return_value=[]),
        ):
            result = main.refresh_today_send_packages(date="2026-05-12")

        request_get.assert_called_once_with(
            "http://windows/api/today-send-packages",
            params={"date": "2026-05-12"},
            timeout=20,
        )
        self.assertEqual(result["date"], "2026-05-12")

    def test_legacy_task_send_endpoint_is_disabled_by_safety_rule(self) -> None:
        import app.main as main
        from app.models import QQSendPayload

        task_data = {
            "task_id": 900,
            "qq_number": "90090",
            "local_status": "待发送",
            "windows_callback_url": "http://windows/callback",
            "qq_target_confirmed": False,
        }
        callback = Mock()
        send_prepared = Mock()

        with (
            patch.object(main, "load_task", return_value=dict(task_data)),
            patch.object(main, "save_task"),
            patch.object(main, "send_prepared_message", send_prepared),
            patch.object(main.requests, "post", callback),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.send_task_qq(
                    900,
                    QQSendPayload(confirm=True, final_message_text="hello", note="test"),
                )

        self.assertEqual(raised.exception.status_code, 403)
        send_prepared.assert_not_called()
        callback.assert_not_called()

    def test_package_queue_start_sends_packages_in_order_and_records_completion(self) -> None:
        import app.main as main
        from app.models import PackageQueueStartPayload

        sent: list[tuple[str, str]] = []

        vpn_events: list[tuple[str, str]] = []

        @contextmanager
        def fake_vpn_guard(package_id: str):
            vpn_events.append(("vpn_start", package_id))
            yield
            vpn_events.append(("vpn_end", package_id))

        def fake_send(package_id: str, payload: main.QQSendPayload, *, manage_vpn: bool = True):
            sent.append((package_id, payload.final_message_text, manage_vpn))
            return {"message": "ok", "qq_confirmed_file_count": 8}

        payload = PackageQueueStartPayload(
            confirm=True,
            package_ids=["pkg-a", "pkg-b", "pkg-c"],
            final_message_text_by_package_id={"pkg-a": "a", "pkg-b": "b", "pkg-c": "c"},
            note="queue",
        )
        packages = [
            {"package_id": "pkg-a", "videos": [{"video_id": 1}]},
            {"package_id": "pkg-b", "videos": [{"video_id": 2}]},
            {"package_id": "pkg-c", "videos": [{"video_id": 3}]},
        ]

        with (
            patch.object(main, "_send_package_qq_and_callback", side_effect=fake_send),
            patch.object(main, "longmao_vpn_disabled_for_qq_send", side_effect=fake_vpn_guard),
            patch.object(main, "_now_iso", return_value="now"),
            patch.object(main, "list_today_packages", return_value=packages),
            patch.object(main.threading.Thread, "start"),
        ):
            main.SEND_PACKAGE_QUEUE_STATE.clear()
            response = main.start_send_package_queue(payload)
            main._run_send_package_queue(response["queue_id"], payload)
            state = main.get_send_package_queue(response["queue_id"])

        self.assertEqual(sent, [("pkg-a", "a", False), ("pkg-b", "b", False), ("pkg-c", "c", False)])
        self.assertEqual(vpn_events, [("vpn_start", response["queue_id"]), ("vpn_end", response["queue_id"])])
        self.assertEqual(state["status"], "completed")
        self.assertEqual(len(state["succeeded"]), 3)
        main.SEND_PACKAGE_QUEUE_STATE.clear()


class QQAutomationTests(unittest.TestCase):
    def test_package_manual_prepare_prepares_files_and_text_without_final_send(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            first_video = Path(tmpdir) / "a.mp4"
            second_video = Path(tmpdir) / "b.mp4"
            first_video.write_bytes(b"a")
            second_video.write_bytes(b"b")
            events: list[str] = []
            package_data = {
                "package_id": "pkg-4",
                "qq_number": "10004",
                "videos": [
                    {"video_id": 1, "task_id": 1, "source_file_path": str(first_video)},
                    {"video_id": 2, "task_id": 2, "source_file_path": str(second_video)},
                ],
            }

            def record(name: str):
                def inner(*_args, **_kwargs):
                    events.append(name)
                    if name == "prepare_files_sized_batches":
                        return {
                            "qq_confirmed_file_count": 2,
                            "qq_send_method": "prepare-only-nas-file-url-sized-batches-v1",
                            "qq_source_dirs": [tmpdir],
                            "qq_selected_file_count": 2,
                            "qq_file_batch_max_bytes": 1_900_000_000,
                            "qq_video_total_bytes": 2,
                            "qq_file_batches": [
                                {
                                    "batch_index": 1,
                                    "start_file_index": 1,
                                    "end_file_index": 2,
                                    "file_count": 2,
                                    "total_bytes": 2,
                                    "file_names": ["a.mp4", "b.mp4"],
                                }
                            ],
                        }
                    return None

                return inner

            with (
                patch.object(qq_automation, "activate_qq", side_effect=record("activate")),
                patch.object(
                    qq_automation,
                    "_open_and_confirm_target_contact",
                    side_effect=lambda *_args, **_kwargs: events.append("confirm_target")
                    or {
                        "target_qq_number": "10004",
                        "qq_target_confirmed": True,
                        "qq_target_customer_name": "",
                        "qq_target_confirmation_text": "10004",
                        "qq_target_confirmation_source": "test",
                    },
                ),
                patch.object(qq_automation, "_prepare_files_via_chat_box_sized_batches", side_effect=record("prepare_files_sized_batches")),
                patch.object(qq_automation, "_paste_text", side_effect=record("paste_text")),
                patch.object(qq_automation, "_send_prepared_message_now", side_effect=record("send_text")),
            ):
                result = qq_automation.prepare_qq_package_for_manual_send(package_data, "hello")

        self.assertEqual(events, ["activate", "confirm_target", "prepare_files_sized_batches", "paste_text"])
        self.assertEqual(result["qq_expected_file_count"], 2)
        self.assertEqual(result["qq_confirmed_file_count"], 2)
        self.assertEqual(result["qq_send_status"], "待人工发送")
        self.assertEqual(result["qq_send_method"], "prepare-only-nas-file-url-sized-batches-v1")
        self.assertEqual(result["qq_file_batch_max_bytes"], 1_900_000_000)
        self.assertEqual(len(result["qq_file_batches"]), 1)

    def test_package_manual_prepare_passes_all_video_paths_to_attach(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            first_video = Path(tmpdir) / "a.mp4"
            second_video = Path(tmpdir) / "b.mp4"
            third_video = Path(tmpdir) / "c.mp4"
            for video_path in (first_video, second_video, third_video):
                video_path.write_bytes(b"video")
            captured_paths: list[Path] = []
            package_data = {
                "package_id": "pkg-all",
                "qq_number": "30030",
                "videos": [
                    {"video_id": 1, "source_file_path": str(first_video)},
                    {"video_id": 2, "source_file_path": str(second_video)},
                    {"video_id": 3, "source_file_path": str(third_video)},
                ],
            }

            def fake_send_files(video_paths: list[Path], **_kwargs):
                captured_paths.extend(video_paths)
                return {
                    "qq_confirmed_file_count": 3,
                    "qq_send_method": "prepare-only-nas-file-url-sized-batches-v1",
                    "qq_source_dirs": [tmpdir],
                    "qq_selected_file_count": 3,
                    "qq_file_batch_max_bytes": 1_900_000_000,
                    "qq_video_total_bytes": 15,
                    "qq_file_batches": [
                        {
                            "batch_index": 1,
                            "start_file_index": 1,
                            "end_file_index": 3,
                            "file_count": 3,
                            "total_bytes": 15,
                            "file_names": ["a.mp4", "b.mp4", "c.mp4"],
                        }
                    ],
                }

            with (
                patch.object(qq_automation, "activate_qq"),
                patch.object(
                    qq_automation,
                    "_open_and_confirm_target_contact",
                    return_value={
                        "target_qq_number": "30030",
                        "qq_target_confirmed": True,
                        "qq_target_customer_name": "",
                        "qq_target_confirmation_text": "30030",
                        "qq_target_confirmation_source": "test",
                    },
                ),
                patch.object(qq_automation, "_prepare_files_via_chat_box_sized_batches", side_effect=fake_send_files),
                patch.object(qq_automation, "_paste_text"),
                patch.object(qq_automation, "_send_prepared_message_now"),
            ):
                result = qq_automation.prepare_qq_package_for_manual_send(package_data, "hello")

        self.assertEqual(captured_paths, [first_video, second_video, third_video])
        self.assertEqual(result["qq_expected_file_count"], 3)
        self.assertEqual(result["qq_selected_file_count"], 3)
        self.assertEqual(result["qq_video_total_bytes"], 15)

    def test_prepare_only_rejects_multiple_batches_without_final_send_click(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / f"{index}.mp4" for index in range(4)]
            for video in videos:
                video.write_bytes(b"x" * 4)
            with (
                patch.object(qq_automation, "QQ_FILE_BATCH_MAX_BYTES", 8),
                patch.object(qq_automation, "_copy_files_to_clipboard") as copy_files,
                patch.object(qq_automation.pyautogui, "hotkey") as hotkey,
            ):
                with self.assertRaises(qq_automation.QQAutomationError) as raised:
                    qq_automation._prepare_files_via_chat_box_sized_batches(videos, package_id="pkg-prepare")

        self.assertIn("不会自动点击 QQ 发送按钮", str(raised.exception))
        self.assertEqual(raised.exception.details["qq_send_method"], "prepare-only-nas-file-url-sized-batches-v1")
        self.assertEqual(len(raised.exception.details["qq_file_batches"]), 2)
        copy_files.assert_not_called()
        hotkey.assert_not_called()

    def test_group_video_paths_by_parent_preserves_order(self) -> None:
        import app.qq_automation as qq_automation

        videos = [
            Path("/nas/a/1.mp4"),
            Path("/nas/b/2.mp4"),
            Path("/nas/a/3.mp4"),
        ]

        groups = qq_automation._group_video_paths_by_parent(videos)

        self.assertEqual([group["parent"] for group in groups], [Path("/nas/a"), Path("/nas/b")])
        self.assertEqual(groups[0]["files"], [Path("/nas/a/1.mp4"), Path("/nas/a/3.mp4")])
        self.assertEqual(groups[1]["files"], [Path("/nas/b/2.mp4")])

    def test_plan_sized_file_batches_keeps_small_total_together(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / f"{index}.mp4" for index in range(3)]
            for video in videos:
                video.write_bytes(b"x")

            plan = qq_automation._plan_sized_file_batches(videos, max_bytes=10)

        self.assertEqual(plan["total_bytes"], 3)
        self.assertEqual([batch["file_count"] for batch in plan["batches"]], [3])
        self.assertEqual(plan["batch_summaries"][0]["file_names"], ["0.mp4", "1.mp4", "2.mp4"])

    def test_plan_sized_file_batches_splits_in_original_order(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            sizes = [4, 4, 3, 2, 5]
            videos = [Path(tmpdir) / f"{index}.mp4" for index in range(len(sizes))]
            for video, size in zip(videos, sizes):
                video.write_bytes(b"x" * size)

            plan = qq_automation._plan_sized_file_batches(videos, max_bytes=8)

        self.assertEqual(plan["total_bytes"], sum(sizes))
        self.assertEqual([batch["file_count"] for batch in plan["batches"]], [2, 2, 1])
        self.assertEqual([(batch["start_file_index"], batch["end_file_index"]) for batch in plan["batches"]], [(1, 2), (3, 4), (5, 5)])
        self.assertEqual([batch["total_bytes"] for batch in plan["batches"]], [8, 5, 5])

    def test_plan_sized_file_batches_rejects_single_oversized_video(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / "a.mp4", Path(tmpdir) / "b.mp4"]
            videos[0].write_bytes(b"x" * 3)
            videos[1].write_bytes(b"x" * 9)

            with self.assertRaises(qq_automation.QQAutomationError) as raised:
                qq_automation._plan_sized_file_batches(videos, max_bytes=8)

        self.assertEqual(raised.exception.details["failed_file"], str(videos[1]))
        self.assertEqual(raised.exception.details["failed_file_index"], 2)
        self.assertEqual(raised.exception.details["oversized_file_bytes"], 9)

    def test_finder_bulk_single_folder_copies_once_and_sends_once(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / f"{index}.mp4" for index in range(3)]
            for video in videos:
                video.write_bytes(b"video")
            copied_groups: list[tuple[Path, list[str]]] = []
            hotkeys: list[tuple[str, ...]] = []

            with (
                patch.object(
                    qq_automation,
                    "_copy_finder_files_to_clipboard",
                    side_effect=lambda parent, files: copied_groups.append((parent, [path.name for path in files])),
                ),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey", side_effect=lambda *keys: hotkeys.append(tuple(keys))),
                patch.object(qq_automation, "_verify_qq_pending_files", return_value=3),
                patch.object(qq_automation, "_confirm_qq_file_send"),
                patch.object(qq_automation, "_write_qq_send_log"),
                patch.object(qq_automation.time, "sleep"),
            ):
                result = qq_automation._send_files_via_finder_bulk(videos, package_id="pkg-bulk")

        self.assertEqual(copied_groups, [(Path(tmpdir), ["0.mp4", "1.mp4", "2.mp4"])])
        self.assertEqual(hotkeys, [("command", "v")])
        self.assertEqual(result["qq_confirmed_file_count"], 3)
        self.assertEqual(result["qq_selected_file_count"], 3)

    def test_finder_bulk_cross_folder_pastes_each_folder_but_sends_once(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            first_dir = Path(tmpdir) / "a"
            second_dir = Path(tmpdir) / "b"
            first_dir.mkdir()
            second_dir.mkdir()
            videos = [first_dir / "1.mp4", second_dir / "2.mp4", first_dir / "3.mp4"]
            for video in videos:
                video.write_bytes(b"video")
            copied_groups: list[list[str]] = []
            confirm_send = Mock()

            with (
                patch.object(
                    qq_automation,
                    "_copy_finder_files_to_clipboard",
                    side_effect=lambda _parent, files: copied_groups.append([path.name for path in files]),
                ),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey"),
                patch.object(qq_automation, "_verify_qq_pending_files", return_value=3),
                patch.object(qq_automation, "_confirm_qq_file_send", confirm_send),
                patch.object(qq_automation, "_write_qq_send_log"),
                patch.object(qq_automation.time, "sleep"),
            ):
                qq_automation._send_files_via_finder_bulk(videos, package_id="pkg-bulk")

        self.assertEqual(copied_groups, [["1.mp4", "3.mp4"], ["2.mp4"]])
        confirm_send.assert_called_once_with(expected_file_count=3)

    def test_finder_bulk_count_mismatch_stops_before_send(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / "a.mp4", Path(tmpdir) / "b.mp4"]
            for video in videos:
                video.write_bytes(b"video")
            confirm_send = Mock()

            with (
                patch.object(qq_automation, "_copy_finder_files_to_clipboard"),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey"),
                patch.object(qq_automation, "_verify_qq_pending_files", return_value=1),
                patch.object(qq_automation, "_confirm_qq_file_send", confirm_send),
                patch.object(qq_automation, "_write_qq_send_log"),
                patch.object(qq_automation.time, "sleep"),
            ):
                with self.assertRaises(qq_automation.QQAutomationError) as raised:
                    qq_automation._send_files_via_finder_bulk(videos, package_id="pkg-bulk")

        confirm_send.assert_not_called()
        self.assertEqual(raised.exception.details["confirmed_file_count"], 1)
        self.assertEqual(raised.exception.details["qq_send_method"], "nas-finder-bulk-v1")

    def test_finder_bulk_confirmation_error_keeps_finder_diagnostics(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / "a.mp4", Path(tmpdir) / "b.mp4"]
            for video in videos:
                video.write_bytes(b"video")

            with (
                patch.object(qq_automation, "_copy_finder_files_to_clipboard"),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey"),
                patch.object(
                    qq_automation,
                    "_verify_qq_pending_files",
                    side_effect=qq_automation.QQAutomationError(
                        "OCR failed",
                        expected_file_count=2,
                        confirmed_file_count=0,
                        visible_text="",
                    ),
                ),
                patch.object(qq_automation, "_confirm_qq_file_send"),
                patch.object(qq_automation, "_write_qq_send_log"),
                patch.object(qq_automation.time, "sleep"),
            ):
                with self.assertRaises(qq_automation.QQAutomationError) as raised:
                    qq_automation._send_files_via_finder_bulk(videos, package_id="pkg-bulk")

        self.assertEqual(raised.exception.details["confirmed_file_count"], 0)
        self.assertEqual(raised.exception.details["qq_send_method"], "nas-finder-bulk-v1")
        self.assertEqual(raised.exception.details["qq_selected_file_count"], 2)
        self.assertEqual(raised.exception.details["qq_source_dirs"], [tmpdir])
        self.assertIn("屏幕录制/辅助功能权限", str(raised.exception))

    def test_verify_pending_files_uses_accessibility_send_button_count(self) -> None:
        import app.qq_automation as qq_automation

        videos = [Path(f"/tmp/{index}.mp4") for index in range(8)]

        with (
            patch.object(
                qq_automation,
                "_read_qq_pending_file_confirmation_sources",
                return_value={
                    "status_region": "",
                    "accessibility_buttons": "取消\n发送(8)",
                    "accessibility_text": "",
                    "full_screen": "",
                },
            ),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "time", side_effect=[0.0, 1.0]),
            patch.object(qq_automation.time, "sleep"),
        ):
            confirmed_count = qq_automation._verify_qq_pending_files(videos, package_id="pkg-bulk")

        self.assertEqual(confirmed_count, 8)

    def test_verify_pending_files_uses_status_region_file_names(self) -> None:
        import app.qq_automation as qq_automation

        videos = [Path("/tmp/a.mp4"), Path("/tmp/b.mp4")]

        with (
            patch.object(
                qq_automation,
                "_read_qq_pending_file_confirmation_sources",
                return_value={
                    "status_region": "a.mp4\nb.mp4",
                    "accessibility_buttons": "",
                    "accessibility_text": "",
                    "full_screen": "",
                },
            ),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "time", side_effect=[0.0, 1.0]),
            patch.object(qq_automation.time, "sleep"),
        ):
            confirmed_count = qq_automation._verify_qq_pending_files(videos, package_id="pkg-bulk")

        self.assertEqual(confirmed_count, 2)

    def test_verify_pending_files_does_not_sum_names_across_sources(self) -> None:
        import app.qq_automation as qq_automation

        videos = [Path("/tmp/a.mp4"), Path("/tmp/b.mp4")]

        with (
            patch.object(
                qq_automation,
                "_read_qq_pending_file_confirmation_sources",
                return_value={
                    "status_region": "a.mp4",
                    "accessibility_buttons": "",
                    "accessibility_text": "b.mp4",
                    "full_screen": "",
                },
            ),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "time", side_effect=[0.0, 1.0, 9.0]),
            patch.object(qq_automation.time, "sleep"),
        ):
            with self.assertRaises(qq_automation.QQAutomationError) as raised:
                qq_automation._verify_qq_pending_files(videos, package_id="pkg-bulk")

        self.assertEqual(raised.exception.details["confirmed_file_count"], 1)

    def test_finder_copy_uses_full_posix_file_aliases(self) -> None:
        import app.qq_automation as qq_automation

        scripts: list[str] = []

        def fake_run(command, **_kwargs):
            scripts.append(command[-1])
            result = Mock()
            result.stdout = "ok\n"
            return result

        files = [
            Path("/Volumes/摇杆驱动装置/新2025/1 - 25年3月之前/1094395519360870992.MP4"),
            Path("/Volumes/摇杆驱动装置/新2025/1 - 25年3月之前/289101273181679245.mp4"),
        ]

        with patch.object(qq_automation.subprocess, "run", side_effect=fake_run):
            qq_automation._copy_finder_files_to_clipboard(files[0].parent, files)

        script = scripts[0]
        self.assertIn('POSIX file "/Volumes/摇杆驱动装置/新2025/1 - 25年3月之前/1094395519360870992.MP4"', script)
        self.assertIn('POSIX file "/Volumes/摇杆驱动装置/新2025/1 - 25年3月之前/289101273181679245.mp4"', script)
        self.assertNotIn("file (expectedName as text) of targetFolder", script)

    def test_create_file_staging_dir_links_every_video(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            staging_root = Path(tmpdir) / "staging"
            first_video = Path(tmpdir) / "a.mp4"
            second_video = Path(tmpdir) / "b.mp4"
            first_video.write_bytes(b"a")
            second_video.write_bytes(b"b")

            with (
                patch.object(qq_automation, "PACKAGE_STAGING_DIR", staging_root),
                patch.object(qq_automation.time, "time", return_value=12345),
            ):
                result = qq_automation._create_file_staging_dir([first_video, second_video], package_id="pkg x")

            self.assertEqual(result["qq_staging_file_count"], 2)
            self.assertEqual(len(result["qq_staging_files"]), 2)
            self.assertTrue(Path(result["qq_staging_files"][0]).is_symlink())
            self.assertEqual(Path(result["qq_staging_files"][0]).resolve(), first_video.resolve())
            self.assertTrue(Path(result["qq_staging_files"][1]).is_symlink())
            self.assertEqual(Path(result["qq_staging_files"][1]).resolve(), second_video.resolve())

    def test_copy_file_to_clipboard_writes_and_verifies_single_file_url(self) -> None:
        import app.qq_automation as qq_automation

        video_path = Path("/Volumes/摇杆驱动装置/新2025/a.mp4")
        fake_pasteboard = Mock()
        fake_file_url = Mock()

        with (
            patch.object(qq_automation, "_general_pasteboard", return_value=fake_pasteboard),
            patch.object(qq_automation, "_file_url_for_path", return_value=fake_file_url),
            patch.object(qq_automation, "_read_file_url_paths_from_pasteboard", return_value=[str(video_path)]),
        ):
            qq_automation._copy_file_to_clipboard(video_path)

        fake_pasteboard.clearContents.assert_called_once()
        fake_pasteboard.writeObjects_.assert_called_once_with([fake_file_url])

    def test_copy_file_to_clipboard_rejects_mismatched_pasteboard_path(self) -> None:
        import app.qq_automation as qq_automation

        video_path = Path("/Volumes/摇杆驱动装置/新2025/a.mp4")
        fake_pasteboard = Mock()
        fake_file_url = Mock()

        with (
            patch.object(qq_automation, "_general_pasteboard", return_value=fake_pasteboard),
            patch.object(qq_automation, "_file_url_for_path", return_value=fake_file_url),
            patch.object(qq_automation, "_read_file_url_paths_from_pasteboard", return_value=["/tmp/other.mp4"]),
        ):
            with self.assertRaises(qq_automation.QQAutomationError) as raised:
                qq_automation._copy_file_to_clipboard(video_path)

        self.assertEqual(raised.exception.details["failed_file"], str(video_path))
        self.assertEqual(raised.exception.details["pasteboard_paths"], ["/tmp/other.mp4"])

    def test_copy_file_to_clipboard_rejects_pasteboard_write_failure(self) -> None:
        import app.qq_automation as qq_automation

        video_path = Path("/Volumes/摇杆驱动装置/新2025/a.mp4")
        fake_pasteboard = Mock()
        fake_pasteboard.writeObjects_.return_value = False

        with (
            patch.object(qq_automation, "_general_pasteboard", return_value=fake_pasteboard),
            patch.object(qq_automation, "_file_url_for_path", return_value=Mock()),
        ):
            with self.assertRaises(qq_automation.QQAutomationError) as raised:
                qq_automation._copy_file_to_clipboard(video_path)

        self.assertEqual(raised.exception.details["failed_file"], str(video_path))
        self.assertEqual(raised.exception.details["pasteboard_paths"], [])

    def test_copy_files_to_clipboard_writes_and_verifies_file_urls_in_order(self) -> None:
        import app.qq_automation as qq_automation

        video_paths = [
            Path("/Volumes/摇杆驱动装置/新2025/a.mp4"),
            Path("/Volumes/摇杆驱动装置/新2025/b.mp4"),
        ]
        fake_pasteboard = Mock()
        fake_file_urls = [Mock(), Mock()]

        with (
            patch.object(qq_automation, "_general_pasteboard", return_value=fake_pasteboard),
            patch.object(qq_automation, "_file_url_for_path", side_effect=fake_file_urls),
            patch.object(qq_automation, "_read_file_url_paths_from_pasteboard", return_value=[str(path) for path in video_paths]),
        ):
            qq_automation._copy_files_to_clipboard(video_paths)

        fake_pasteboard.clearContents.assert_called_once()
        fake_pasteboard.writeObjects_.assert_called_once_with(fake_file_urls)

    def test_copy_files_to_clipboard_rejects_mismatched_file_url_order(self) -> None:
        import app.qq_automation as qq_automation

        video_paths = [
            Path("/Volumes/摇杆驱动装置/新2025/a.mp4"),
            Path("/Volumes/摇杆驱动装置/新2025/b.mp4"),
        ]
        fake_pasteboard = Mock()

        with (
            patch.object(qq_automation, "_general_pasteboard", return_value=fake_pasteboard),
            patch.object(qq_automation, "_file_url_for_path", side_effect=[Mock(), Mock()]),
            patch.object(qq_automation, "_read_file_url_paths_from_pasteboard", return_value=[str(video_paths[1]), str(video_paths[0])]),
        ):
            with self.assertRaises(qq_automation.QQAutomationError) as raised:
                qq_automation._copy_files_to_clipboard(video_paths)

        self.assertEqual(raised.exception.details["failed_file"], str(video_paths[0]))
        self.assertEqual(raised.exception.details["expected_pasteboard_paths"], [str(path) for path in video_paths])
        self.assertEqual(raised.exception.details["pasteboard_paths"], [str(video_paths[1]), str(video_paths[0])])

    def test_send_files_via_chat_box_sends_each_video_in_order(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / f"{name}.mp4" for name in ("a", "b", "c")]
            for video in videos:
                video.write_bytes(b"video")
            sent_files: list[str] = []

            with (
                patch.object(qq_automation, "_copy_file_to_clipboard", side_effect=lambda path: sent_files.append(path.name)),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey"),
                patch.object(qq_automation, "_wait_for_single_file_ready"),
                patch.object(qq_automation, "_assert_no_qq_file_send_error"),
                patch.object(qq_automation, "_send_prepared_message_now"),
                patch.object(qq_automation, "_wait_for_single_file_sent"),
                patch.object(qq_automation, "_write_qq_send_log"),
            ):
                result = qq_automation._send_files_via_chat_box_one_by_one(videos, package_id="pkg-chatbox")

        self.assertEqual(sent_files, ["a.mp4", "b.mp4", "c.mp4"])
        self.assertEqual(result["qq_confirmed_file_count"], 3)
        self.assertEqual(result["qq_send_method"], "nas-file-url-sequential-v1")
        self.assertEqual(result["qq_selected_file_count"], 3)
        self.assertEqual(result["qq_source_dirs"], [tmpdir])

    def test_send_files_via_chat_box_clipboard_failure_stops_before_paste(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / "a.mp4", Path(tmpdir) / "b.mp4"]
            for video in videos:
                video.write_bytes(b"video")
            focus_chat = Mock()
            hotkey = Mock()

            with (
                patch.object(
                    qq_automation,
                    "_copy_file_to_clipboard",
                    side_effect=qq_automation.QQAutomationError(
                        "bad pasteboard",
                        failed_file=str(videos[0]),
                        pasteboard_paths=[],
                    ),
                ),
                patch.object(qq_automation, "_focus_qq_chat_input", focus_chat),
                patch.object(qq_automation.pyautogui, "hotkey", hotkey),
                patch.object(qq_automation, "_write_qq_send_log"),
            ):
                with self.assertRaises(qq_automation.QQAutomationError) as raised:
                    qq_automation._send_files_via_chat_box_one_by_one(videos, package_id="pkg-clip")

        focus_chat.assert_not_called()
        hotkey.assert_not_called()
        self.assertEqual(raised.exception.details["confirmed_file_count"], 0)
        self.assertEqual(raised.exception.details["failed_file_index"], 1)
        self.assertEqual(raised.exception.details["qq_send_method"], "nas-file-url-sequential-v1")

    def test_send_files_via_chat_box_second_video_failure_records_sent_count(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / "a.mp4", Path(tmpdir) / "b.mp4"]
            for video in videos:
                video.write_bytes(b"video")

            def fake_copy(video_path: Path) -> None:
                if video_path.name == "b.mp4":
                    raise qq_automation.QQAutomationError("bad pasteboard", pasteboard_paths=[])

            with (
                patch.object(qq_automation, "_copy_file_to_clipboard", side_effect=fake_copy),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey"),
                patch.object(qq_automation, "_wait_for_single_file_ready"),
                patch.object(qq_automation, "_assert_no_qq_file_send_error"),
                patch.object(qq_automation, "_send_prepared_message_now"),
                patch.object(qq_automation, "_wait_for_single_file_sent"),
                patch.object(qq_automation, "_write_qq_send_log"),
            ):
                with self.assertRaises(qq_automation.QQAutomationError) as raised:
                    qq_automation._send_files_via_chat_box_one_by_one(videos, package_id="pkg-clip")

        self.assertEqual(raised.exception.details["confirmed_file_count"], 1)
        self.assertEqual(raised.exception.details["failed_file_index"], 2)
        self.assertEqual(raised.exception.details["qq_selected_file_count"], 2)

    def test_send_files_via_chat_box_sized_batches_sends_batches_in_order(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            sizes = [4, 4, 4, 4]
            videos = [Path(tmpdir) / f"{index}.mp4" for index in range(len(sizes))]
            for video, size in zip(videos, sizes):
                video.write_bytes(b"x" * size)
            sent_batches: list[list[str]] = []

            with (
                patch.object(qq_automation, "QQ_FILE_BATCH_MAX_BYTES", 8),
                patch.object(qq_automation, "_copy_files_to_clipboard", side_effect=lambda paths: sent_batches.append([path.name for path in paths])),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey"),
                patch.object(qq_automation, "_wait_for_file_batch_ready"),
                patch.object(qq_automation, "_assert_no_qq_file_batch_send_error"),
                patch.object(qq_automation, "_send_prepared_message_now"),
                patch.object(qq_automation, "_wait_for_file_batch_sent"),
                patch.object(qq_automation, "_write_qq_send_log"),
            ):
                result = qq_automation._send_files_via_chat_box_sized_batches(videos, package_id="pkg-sized")

        self.assertEqual(sent_batches, [["0.mp4", "1.mp4"], ["2.mp4", "3.mp4"]])
        self.assertEqual(result["qq_confirmed_file_count"], 4)
        self.assertEqual(result["qq_send_method"], "nas-file-url-sized-batches-v1")
        self.assertEqual(result["qq_file_batch_max_bytes"], 8)
        self.assertEqual(result["qq_video_total_bytes"], 16)
        self.assertEqual([batch["file_count"] for batch in result["qq_file_batches"]], [2, 2])

    def test_send_files_via_chat_box_sized_batches_second_batch_flash_stops_send(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / f"{index}.mp4" for index in range(4)]
            for video in videos:
                video.write_bytes(b"x" * 4)

            def fake_wait_ready(paths: list[Path], **kwargs) -> None:
                if [path.name for path in paths] == ["2.mp4", "3.mp4"]:
                    raise qq_automation.QQAutomationError(
                        "QQ 第 2 批视频发送出现闪传或异常提示，已停止后续发送和回写。",
                        expected_file_count=4,
                        confirmed_file_count=2,
                        failed_file=str(paths[0]),
                        failed_file_index=3,
                        failed_batch_index=2,
                    )

            with (
                patch.object(qq_automation, "QQ_FILE_BATCH_MAX_BYTES", 8),
                patch.object(qq_automation, "_copy_files_to_clipboard"),
                patch.object(qq_automation, "_focus_qq_chat_input"),
                patch.object(qq_automation.pyautogui, "hotkey"),
                patch.object(qq_automation, "_wait_for_file_batch_ready", side_effect=fake_wait_ready),
                patch.object(qq_automation, "_assert_no_qq_file_batch_send_error"),
                patch.object(qq_automation, "_send_prepared_message_now"),
                patch.object(qq_automation, "_wait_for_file_batch_sent"),
                patch.object(qq_automation, "_write_qq_send_log"),
            ):
                with self.assertRaises(qq_automation.QQAutomationError) as raised:
                    qq_automation._send_files_via_chat_box_sized_batches(videos, package_id="pkg-sized")

        self.assertEqual(raised.exception.details["confirmed_file_count"], 2)
        self.assertEqual(raised.exception.details["failed_batch_index"], 2)
        self.assertEqual(raised.exception.details["failed_file_index"], 3)
        self.assertEqual(raised.exception.details["qq_file_batch_max_bytes"], 8)
        self.assertEqual([batch["file_count"] for batch in raised.exception.details["qq_file_batches"]], [2, 2])

    def test_send_files_via_chat_box_sized_batches_oversized_file_stops_before_paste(self) -> None:
        import app.qq_automation as qq_automation

        with tempfile.TemporaryDirectory() as tmpdir:
            videos = [Path(tmpdir) / "a.mp4", Path(tmpdir) / "b.mp4"]
            videos[0].write_bytes(b"x" * 3)
            videos[1].write_bytes(b"x" * 9)
            copy_files = Mock()
            focus_chat = Mock()

            with (
                patch.object(qq_automation, "QQ_FILE_BATCH_MAX_BYTES", 8),
                patch.object(qq_automation, "_copy_files_to_clipboard", copy_files),
                patch.object(qq_automation, "_focus_qq_chat_input", focus_chat),
            ):
                with self.assertRaises(qq_automation.QQAutomationError) as raised:
                    qq_automation._send_files_via_chat_box_sized_batches(videos, package_id="pkg-sized")

        copy_files.assert_not_called()
        focus_chat.assert_not_called()
        self.assertEqual(raised.exception.details["confirmed_file_count"], 0)
        self.assertEqual(raised.exception.details["failed_file_index"], 2)
        self.assertEqual(raised.exception.details["qq_selected_file_count"], 2)
        self.assertEqual(raised.exception.details["qq_file_batch_max_bytes"], 8)

    def test_chatbox_file_ready_ignores_old_resend_text_outside_current_file_status(self) -> None:
        import app.qq_automation as qq_automation

        video_path = Path("/tmp/current-video.mp4")
        status_text = "旧文件.zip\n发送失败\n重新发送\ncurrent-video.mp4\n发送(1)"

        with (
            patch.object(qq_automation, "_read_qq_file_send_status_text", return_value=status_text),
            patch.object(qq_automation, "_read_screen_text", return_value="current-video.mp4\n发送(1)"),
            patch.object(qq_automation.time, "time", side_effect=[0.0, 1.0]),
            patch.object(qq_automation.time, "sleep"),
        ):
            qq_automation._wait_for_single_file_ready(
                video_path,
                package_id="pkg-chatbox",
                index=1,
                expected_file_count=2,
            )

    def test_chatbox_file_resend_text_with_current_file_still_stops_send(self) -> None:
        import app.qq_automation as qq_automation

        video_path = Path("/tmp/current-video.mp4")

        with (
            patch.object(qq_automation, "_read_qq_file_send_status_text", return_value="current-video.mp4\n重新发送"),
            patch.object(qq_automation, "_write_qq_send_log"),
        ):
            with self.assertRaises(qq_automation.QQAutomationError) as raised:
                qq_automation._wait_for_single_file_ready(
                    video_path,
                    package_id="pkg-chatbox",
                    index=1,
                    expected_file_count=2,
                )

        self.assertIn("第 1 个视频发送出现", str(raised.exception))
        self.assertEqual(raised.exception.details["failed_file_index"], 1)

    def test_chatbox_file_batch_detects_flash_transfer_modal(self) -> None:
        import app.qq_automation as qq_automation

        self.assertTrue(
            qq_automation._qq_text_has_file_batch_send_error(
                "发送给 大明同学\n文件总大小超过2GB，为你转为闪传发送。\n闪传发送",
                expected_names=["a.mp4", "b.mp4"],
            )
        )

    def test_chatbox_file_batch_ignores_old_resend_outside_current_files(self) -> None:
        import app.qq_automation as qq_automation

        self.assertFalse(
            qq_automation._qq_text_has_file_batch_send_error(
                "old.zip\n发送失败\n重新发送\ncurrent-a.mp4\ncurrent-b.mp4\n发送(2)",
                expected_names=["current-a.mp4", "current-b.mp4"],
            )
        )

    def test_auto_send_stops_before_text_and_callback_when_video_confirmation_fails(self) -> None:
        import app.main as main
        import app.qq_automation as qq_automation
        from app.models import QQSendPayload
        from app.qq_automation import QQAutomationError

        with tempfile.TemporaryDirectory() as tmpdir:
            first_video = Path(tmpdir) / "a.mp4"
            second_video = Path(tmpdir) / "b.mp4"
            first_video.write_bytes(b"a")
            second_video.write_bytes(b"b")
            package_data = {
                "package_id": "pkg-flash",
                "customer_id": 30,
                "qq_number": "30030",
                "task_date": "2026-05-14",
                "local_status": "待发送",
                "videos": [
                    {"video_id": 1, "source_file_path": str(first_video)},
                    {"video_id": 2, "source_file_path": str(second_video)},
                ],
            }
            saved_packages: list[dict] = []
            callback = Mock()
            paste_text = Mock()
            send_text = Mock()

            def fake_save(_package_id: str, updated: dict) -> None:
                saved_packages.append(dict(updated))

            with (
                patch.object(main, "load_today_package", return_value=dict(package_data)),
                patch.object(main, "save_today_package", side_effect=fake_save),
                patch.object(main, "_post_package_callback", callback),
                patch.object(qq_automation, "_longmao_vpn_disabled_for_qq_send"),
                patch.object(qq_automation, "activate_qq"),
                patch.object(
                    qq_automation,
                    "_open_and_confirm_target_contact",
                    return_value={
                        "target_qq_number": "30030",
                        "qq_target_confirmed": True,
                        "qq_target_customer_name": "",
                        "qq_target_confirmation_text": "30030",
                        "qq_target_confirmation_source": "test",
                    },
                ),
                patch.object(
                    qq_automation,
                    "_send_files_via_chat_box_sized_batches",
                    side_effect=QQAutomationError(
                        "QQ 没有确认挂载全部视频：应挂载 2 个，识别到 1 个。",
                        expected_file_count=2,
                        confirmed_file_count=1,
                        qq_send_method="nas-file-url-sized-batches-v1",
                        qq_source_dirs=[tmpdir],
                        qq_selected_file_count=2,
                    ),
                ),
                patch.object(qq_automation, "_paste_text", paste_text),
                patch.object(qq_automation, "_send_prepared_message_now", send_text),
                patch.object(qq_automation, "_write_qq_send_log"),
            ):
                with self.assertRaises(main.HTTPException) as raised:
                    main.send_package_qq(
                        "pkg-flash",
                        QQSendPayload(confirm=True, final_message_text="hello", note="test"),
                    )

        self.assertEqual(raised.exception.status_code, 400)
        callback.assert_not_called()
        paste_text.assert_not_called()
        send_text.assert_not_called()
        self.assertEqual(saved_packages[-1]["qq_send_status"], "发送失败")
        self.assertEqual(saved_packages[-1]["qq_expected_file_count"], 2)
        self.assertEqual(saved_packages[-1]["qq_confirmed_file_count"], 1)
        self.assertEqual(saved_packages[-1]["qq_send_method"], "nas-file-url-sized-batches-v1")

    def test_manual_prepare_stops_before_text_when_only_one_video_confirmed(self) -> None:
        import app.qq_automation as qq_automation
        from app.qq_automation import QQAutomationError

        with tempfile.TemporaryDirectory() as tmpdir:
            first_video = Path(tmpdir) / "a.mp4"
            second_video = Path(tmpdir) / "b.mp4"
            first_video.write_bytes(b"a")
            second_video.write_bytes(b"b")
            package_data = {
                "package_id": "pkg-one",
                "qq_number": "40040",
                "videos": [
                    {"video_id": 1, "source_file_path": str(first_video)},
                    {"video_id": 2, "source_file_path": str(second_video)},
                ],
            }

            with (
                patch.object(qq_automation, "_longmao_vpn_disabled_for_qq_send"),
                patch.object(qq_automation, "activate_qq"),
                patch.object(
                    qq_automation,
                    "_open_and_confirm_target_contact",
                    return_value={
                        "target_qq_number": "40040",
                        "qq_target_confirmed": True,
                        "qq_target_customer_name": "",
                        "qq_target_confirmation_text": "40040",
                        "qq_target_confirmation_source": "test",
                    },
                ),
                patch.object(
                    qq_automation,
                    "_prepare_files_via_chat_box_sized_batches",
                    side_effect=QQAutomationError(
                        "只确认到 1 个视频",
                        expected_file_count=2,
                        confirmed_file_count=1,
                    ),
                ),
                patch.object(qq_automation, "_paste_text") as paste_text,
                patch.object(qq_automation, "_send_prepared_message_now") as send_text,
            ):
                with self.assertRaises(QQAutomationError) as raised:
                    qq_automation.prepare_qq_package_for_manual_send(package_data, "hello")

        paste_text.assert_not_called()
        send_text.assert_not_called()
        self.assertEqual(raised.exception.details["confirmed_file_count"], 1)

    def test_search_contact_uses_sidebar_search_box_and_confirms_input(self) -> None:
        import app.qq_automation as qq_automation

        window = {"x": 0, "y": 0, "width": 1200, "height": 800}
        clicked: list[tuple[int, int]] = []
        hotkeys: list[tuple[str, ...]] = []
        clipboard_values: list[str] = []

        def fake_read_screen_text(_region=None):
            if clipboard_values:
                return "Q 搜索\n1057850460\n大明同学"
            return "Q 搜索\n大明同学"

        with (
            patch.object(qq_automation, "_set_qq_search_field_by_accessibility", return_value=False),
            patch.object(qq_automation, "_read_screen_text", side_effect=fake_read_screen_text),
            patch.object(qq_automation.pyautogui, "click", side_effect=lambda x, y: clicked.append((x, y))),
            patch.object(qq_automation.pyautogui, "hotkey", side_effect=lambda *keys: hotkeys.append(tuple(keys))),
            patch.object(qq_automation.pyperclip, "copy", side_effect=lambda value: clipboard_values.append(value)),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "sleep"),
        ):
            qq_automation._search_contact("1057850460", window=window, package_id="pkg-search")

        self.assertEqual(clicked, [(140, 70)])
        self.assertIn(("command", "a"), hotkeys)
        self.assertIn(("command", "v"), hotkeys)
        self.assertEqual(clipboard_values, ["1057850460"])

    def test_search_contact_fails_fast_when_input_is_not_visible(self) -> None:
        import app.qq_automation as qq_automation

        window = {"x": 0, "y": 0, "width": 1200, "height": 800}
        with (
            patch.object(qq_automation, "_set_qq_search_field_by_accessibility", return_value=False),
            patch.object(qq_automation, "_read_screen_text", return_value="Q 搜索\n大明同学\nHyun"),
            patch.object(qq_automation.pyautogui, "click"),
            patch.object(qq_automation.pyautogui, "hotkey"),
            patch.object(qq_automation.pyperclip, "copy"),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "sleep"),
        ):
            with self.assertRaises(qq_automation.QQAutomationError) as raised:
                qq_automation._search_contact("1057850460", window=window, package_id="pkg-search")

        self.assertIn("搜索框没有成功输入", str(raised.exception))
        self.assertEqual(raised.exception.details["target_qq_number"], "1057850460")

    def test_click_confirmed_target_result_falls_back_to_coordinate_click(self) -> None:
        import app.qq_automation as qq_automation

        window = {"x": 0, "y": 0, "width": 1200, "height": 800}
        search_match = {
            "center_x": 190,
            "center_y": 205,
            "confirmation_text": "联系人\n大明同学（1057850460）\n来自：我的好友",
        }
        clicks: list[tuple[int, int]] = []
        pressed: list[str] = []
        wait_calls: list[str] = []

        def fake_wait(_target_digits, _window, timeout=5.0):
            wait_calls.append("wait")
            if len(wait_calls) <= 2:
                raise qq_automation.QQAutomationError("still open")

        with (
            patch.object(qq_automation, "_click_target_search_result_by_accessibility", return_value="大明同学（1057850460）"),
            patch.object(qq_automation, "_wait_until_search_result_closed", side_effect=fake_wait),
            patch.object(qq_automation.pyautogui, "click", side_effect=lambda x, y: clicks.append((x, y))),
            patch.object(qq_automation.pyautogui, "press", side_effect=lambda key: pressed.append(key)),
            patch.object(qq_automation.pyautogui, "doubleClick"),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "sleep"),
        ):
            result = qq_automation._click_confirmed_target_search_result(
                "1057850460",
                search_match,
                window,
                "pkg-search",
            )

        self.assertEqual(result["click_method"], "coordinate_search_result_enter")
        self.assertEqual(clicks, [(135, 173)])
        self.assertEqual(pressed, ["enter"])
        self.assertEqual(wait_calls, ["wait", "wait", "wait"])

    def test_click_confirmed_target_result_double_clicks_raw_point_as_last_fallback(self) -> None:
        import app.qq_automation as qq_automation

        window = {"x": 0, "y": 0, "width": 1200, "height": 800}
        search_match = {
            "center_x": 190,
            "center_y": 205,
            "confirmation_text": "联系人\n大明同学（1057850460）\n来自：我的好友",
        }
        clicks: list[tuple[int, int]] = []
        double_clicks: list[tuple[int, int]] = []
        wait_calls: list[str] = []

        def fake_wait(_target_digits, _window, timeout=5.0):
            wait_calls.append("wait")
            if len(wait_calls) <= 2:
                raise qq_automation.QQAutomationError("still open")

        with (
            patch.object(qq_automation, "_click_target_search_result_by_accessibility", return_value=""),
            patch.object(qq_automation, "_wait_until_search_result_closed", side_effect=fake_wait),
            patch.object(qq_automation.pyautogui, "click", side_effect=lambda x, y: clicks.append((x, y))),
            patch.object(qq_automation.pyautogui, "press"),
            patch.object(qq_automation.pyautogui, "doubleClick", side_effect=lambda x, y: double_clicks.append((x, y))),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "sleep"),
        ):
            result = qq_automation._click_confirmed_target_search_result(
                "1057850460",
                search_match,
                window,
                "pkg-search",
            )

        self.assertEqual(result["click_method"], "coordinate_search_result_double_click")
        self.assertEqual(clicks, [(135, 173)])
        self.assertEqual(double_clicks, [(135, 205)])
        self.assertEqual(wait_calls, ["wait", "wait", "wait"])

    def test_search_result_click_point_does_not_move_into_search_input(self) -> None:
        import app.qq_automation as qq_automation

        window = {"x": 0, "y": 20, "width": 1200, "height": 800}
        search_match = {"center_x": 190, "center_y": 135}

        click_point = qq_automation._search_result_click_point(search_match, window)

        self.assertEqual(click_point["x"], 135)
        self.assertEqual(click_point["text_x"], 190)
        self.assertEqual(click_point["raw_y"], 135)
        self.assertEqual(click_point["text_y"], 120)
        self.assertEqual(click_point["y_offset"], 32)
        self.assertEqual(click_point["min_y"], 120)
        self.assertEqual(click_point["y"], 120)

    def test_longmao_vpn_context_disconnects_and_restores_connected_state(self) -> None:
        import app.qq_automation as qq_automation

        events: list[str] = []

        def fake_set_connected(connected: bool) -> None:
            events.append("connect" if connected else "disconnect")

        with (
            patch.object(qq_automation, "_longmao_vpn_connection_state", return_value="connected"),
            patch.object(qq_automation, "_set_longmao_vpn_connected", side_effect=fake_set_connected),
            patch.object(qq_automation, "_write_qq_send_log"),
        ):
            with qq_automation._longmao_vpn_disabled_for_qq_send("pkg-vpn"):
                events.append("send")

        self.assertEqual(events, ["disconnect", "send", "connect"])

    def test_longmao_vpn_context_restores_after_send_error(self) -> None:
        import app.qq_automation as qq_automation

        events: list[str] = []

        def fake_set_connected(connected: bool) -> None:
            events.append("connect" if connected else "disconnect")

        with (
            patch.object(qq_automation, "_longmao_vpn_connection_state", return_value="connected"),
            patch.object(qq_automation, "_set_longmao_vpn_connected", side_effect=fake_set_connected),
            patch.object(qq_automation, "_write_qq_send_log"),
        ):
            with self.assertRaises(RuntimeError):
                with qq_automation._longmao_vpn_disabled_for_qq_send("pkg-vpn"):
                    events.append("send")
                    raise RuntimeError("send failed")

        self.assertEqual(events, ["disconnect", "send", "connect"])

    def test_longmao_state_from_text(self) -> None:
        import app.qq_automation as qq_automation

        self.assertEqual(qq_automation._longmao_vpn_state_from_text("龙猫云机场\n已连接\n日本 09"), "connected")
        self.assertEqual(qq_automation._longmao_vpn_state_from_text("龙猫云机场\n断开连接\n日本 06"), "connected")
        self.assertEqual(qq_automation._longmao_vpn_state_from_text("龙猫云机场\n未连接"), "disconnected")
        self.assertEqual(qq_automation._longmao_vpn_state_from_text("龙猫云机场\n快速连接\n日本 06"), "disconnected")
        self.assertEqual(qq_automation._longmao_vpn_state_from_text("龙猫云机场"), "unknown")

    def test_longmao_power_button_click_point_tracks_window_position(self) -> None:
        import app.qq_automation as qq_automation

        window = {"x": 184, "y": 0, "width": 1292, "height": 1176}

        click_point = qq_automation._longmao_power_button_click_point(window)

        self.assertEqual(click_point, {"x": 900, "y": 1090})

    def test_click_longmao_power_button_uses_current_window_relative_point(self) -> None:
        import app.qq_automation as qq_automation

        clicked: list[tuple[int, int]] = []
        window = {"x": 20, "y": 30, "width": 1000, "height": 800}

        with (
            patch.object(qq_automation, "_activate_longmao_vpn"),
            patch.object(qq_automation, "_longmao_window_bounds", return_value=window),
            patch.object(qq_automation.pyautogui, "click", side_effect=lambda x, y: clicked.append((x, y))),
            patch.object(qq_automation.time, "sleep"),
        ):
            qq_automation._click_longmao_power_button()

        self.assertEqual(clicked, [(574, 744)])

    def test_target_confirmation_requires_real_confirmed_qq_text(self) -> None:
        import app.qq_automation as qq_automation

        with (
            patch.object(qq_automation, "_qq_main_window_bounds", return_value={"x": 0, "y": 0, "width": 900, "height": 700}),
            patch.object(qq_automation, "_search_contact"),
            patch.object(
                qq_automation,
                "_wait_for_target_search_result",
                return_value={"center_x": 100, "center_y": 100, "confirmation_text": "联系人 客户A"},
            ),
            patch.object(qq_automation, "_click_confirmed_target_search_result", return_value={"clicked_name": "客户A", "click_method": "test"}),
            patch.object(qq_automation, "_read_screen_text", return_value="客户A"),
        ):
            with self.assertRaises(qq_automation.QQAutomationError):
                qq_automation._open_and_confirm_target_contact("50050", customer_name="客户A", package_id="pkg-confirm")

    def test_target_confirmation_uses_header_or_search_exact_digits(self) -> None:
        import app.qq_automation as qq_automation

        with (
            patch.object(qq_automation, "_qq_main_window_bounds", return_value={"x": 0, "y": 0, "width": 900, "height": 700}),
            patch.object(qq_automation, "_search_contact"),
            patch.object(
                qq_automation,
                "_wait_for_target_search_result",
                return_value={"center_x": 100, "center_y": 100, "confirmation_text": "联系人 客户A 60060"},
            ),
            patch.object(
                qq_automation,
                "_click_confirmed_target_search_result",
                return_value={"clicked_name": "客户A 60060", "click_method": "test"},
            ),
            patch.object(qq_automation, "_read_screen_text", return_value="客户A 60060"),
        ):
            result = qq_automation._open_and_confirm_target_contact("60060", customer_name="客户A", package_id="pkg-confirm")

        self.assertEqual(result["target_qq_number"], "60060")
        self.assertTrue(result["qq_target_confirmed"])


if __name__ == "__main__":
    unittest.main()
