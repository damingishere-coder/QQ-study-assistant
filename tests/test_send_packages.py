import json
import tempfile
import unittest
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
                "qq_auto_send_version": "multi-file-v3",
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

    def test_qq_verification_failure_does_not_callback_windows(self) -> None:
        import app.main as main
        from app.models import QQSendPayload
        from app.qq_automation import QQAutomationError

        package_data = {
            "package_id": "pkg-2",
            "customer_id": 2,
            "qq_number": "10002",
            "task_date": "2026-05-11",
            "local_status": "待发送",
            "videos": [{"video_id": 10, "source_file_path": "/tmp/missing.mp4"}],
        }

        saved_packages: list[dict] = []
        callback = Mock()

        def fake_save(_package_id: str, updated: dict) -> None:
            saved_packages.append(dict(updated))

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package", side_effect=fake_save),
            patch.object(main, "prepare_and_send_qq_package", side_effect=QQAutomationError("只识别到 0 个视频")),
            patch.object(main, "_post_package_callback", callback),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.send_package_qq(
                    "pkg-2",
                    QQSendPayload(confirm=True, final_message_text="hello", note="test"),
                )

        self.assertEqual(raised.exception.status_code, 400)
        callback.assert_not_called()
        self.assertEqual(saved_packages[-1]["qq_send_status"], "发送失败")
        self.assertEqual(saved_packages[-1]["qq_expected_file_count"], 1)
        self.assertEqual(saved_packages[-1]["qq_confirmed_file_count"], 0)

    def test_partial_video_confirmation_records_detected_count_and_does_not_callback(self) -> None:
        import app.main as main
        from app.models import QQSendPayload
        from app.qq_automation import QQAutomationError

        package_data = {
            "package_id": "pkg-partial",
            "customer_id": 20,
            "qq_number": "20020",
            "task_date": "2026-05-12",
            "local_status": "待发送",
            "videos": [
                {"video_id": 201, "source_file_path": "/tmp/a.mp4"},
                {"video_id": 202, "source_file_path": "/tmp/b.mp4"},
            ],
        }
        saved_packages: list[dict] = []
        callback = Mock()

        def fake_save(_package_id: str, updated: dict) -> None:
            saved_packages.append(dict(updated))

        send_error = QQAutomationError(
            "QQ 没有确认挂载全部视频：应挂载 2 个，识别到 1 个。",
            expected_file_count=2,
            confirmed_file_count=1,
            qq_staging_dir="/tmp/staging",
            qq_staging_files=["/tmp/staging/01-a.mp4", "/tmp/staging/02-b.mp4"],
            qq_staging_file_count=2,
        )

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package", side_effect=fake_save),
            patch.object(main, "prepare_and_send_qq_package", side_effect=send_error),
            patch.object(main, "_post_package_callback", callback),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.send_package_qq(
                    "pkg-partial",
                    QQSendPayload(confirm=True, final_message_text="hello", note="test"),
                )

        self.assertEqual(raised.exception.status_code, 400)
        callback.assert_not_called()
        self.assertEqual(saved_packages[-1]["qq_send_status"], "发送失败")
        self.assertEqual(saved_packages[-1]["qq_expected_file_count"], 2)
        self.assertEqual(saved_packages[-1]["qq_confirmed_file_count"], 1)
        self.assertEqual(saved_packages[-1]["qq_staging_file_count"], 2)
        self.assertEqual(saved_packages[-1]["qq_staging_files"], ["/tmp/staging/01-a.mp4", "/tmp/staging/02-b.mp4"])

    def test_legacy_task_send_requires_prepared_target_confirmation(self) -> None:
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

        self.assertEqual(raised.exception.status_code, 400)
        send_prepared.assert_not_called()
        callback.assert_not_called()

    def test_verified_send_callbacks_windows_after_video_send_then_text(self) -> None:
        import app.main as main
        from app.models import QQSendPayload

        package_data = {
            "package_id": "pkg-3",
            "customer_id": 3,
            "qq_number": "10003",
            "task_date": "2026-05-11",
            "local_status": "待发送",
            "videos": [
                {"video_id": 11, "task_id": 21, "source_file_path": "/tmp/a.mp4"},
                {"video_id": 12, "task_id": 22, "source_file_path": "/tmp/b.mp4"},
            ],
        }
        sent_result = {
            "sender_qq_number": "3769018317",
            "target_qq_number": "10003",
            "qq_target_confirmed": True,
            "qq_target_customer_name": "客户C",
            "qq_target_confirmation_text": "客户C 10003",
            "resolved_videos": [
                {"video_id": 11, "task_id": 21, "resolved_video_path": "/tmp/a.mp4"},
                {"video_id": 12, "task_id": 22, "resolved_video_path": "/tmp/b.mp4"},
            ],
            "qq_send_status": "已发送",
            "qq_expected_file_count": 2,
            "qq_confirmed_file_count": 2,
        }
        response = Mock()
        response.status_code = 200
        saved_packages: list[dict] = []

        def fake_save(_package_id: str, updated: dict) -> None:
            saved_packages.append(dict(updated))

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package", side_effect=fake_save),
            patch.object(main, "prepare_and_send_qq_package", return_value=sent_result),
            patch.object(main, "_post_package_callback", return_value=response) as callback,
        ):
            result = main.send_package_qq(
                "pkg-3",
                QQSendPayload(confirm=True, final_message_text="hello", note="test"),
            )

        callback.assert_called_once()
        self.assertIn(b"qq_confirmed_file_count", result.body)
        self.assertEqual(saved_packages[-1]["local_status"], "已发送")
        self.assertEqual(saved_packages[-1]["callback_status"], "已回写")
        self.assertEqual(saved_packages[-1]["qq_expected_file_count"], 2)
        self.assertEqual(saved_packages[-1]["qq_confirmed_file_count"], 2)
        self.assertTrue(saved_packages[-1]["qq_target_confirmed"])

    def test_unconfirmed_target_does_not_callback_windows(self) -> None:
        import app.main as main
        from app.models import QQSendPayload

        package_data = {
            "package_id": "pkg-5",
            "customer_id": 5,
            "qq_number": "10005",
            "task_date": "2026-05-11",
            "local_status": "待发送",
            "videos": [{"video_id": 51, "task_id": 61, "source_file_path": "/tmp/a.mp4"}],
        }
        sent_result = {
            "sender_qq_number": "3769018317",
            "target_qq_number": "10005",
            "qq_target_confirmed": False,
            "resolved_videos": [{"video_id": 51, "task_id": 61, "resolved_video_path": "/tmp/a.mp4"}],
            "qq_send_status": "已发送",
            "qq_expected_file_count": 1,
            "qq_confirmed_file_count": 1,
        }
        saved_packages: list[dict] = []
        callback = Mock()

        def fake_save(_package_id: str, updated: dict) -> None:
            saved_packages.append(dict(updated))

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package", side_effect=fake_save),
            patch.object(main, "prepare_and_send_qq_package", return_value=sent_result),
            patch.object(main, "_post_package_callback", callback),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.send_package_qq(
                    "pkg-5",
                    QQSendPayload(confirm=True, final_message_text="hello", note="test"),
                )

        self.assertEqual(raised.exception.status_code, 500)
        callback.assert_not_called()
        self.assertFalse(saved_packages[-1]["qq_target_confirmed"])

    def test_mismatched_target_qq_does_not_callback_windows(self) -> None:
        import app.main as main
        from app.models import QQSendPayload

        package_data = {
            "package_id": "pkg-6",
            "customer_id": 6,
            "qq_number": "10006",
            "task_date": "2026-05-11",
            "local_status": "待发送",
            "videos": [{"video_id": 71, "task_id": 81, "source_file_path": "/tmp/a.mp4"}],
        }
        sent_result = {
            "sender_qq_number": "3769018317",
            "target_qq_number": "99999",
            "qq_target_confirmed": True,
            "resolved_videos": [{"video_id": 71, "task_id": 81, "resolved_video_path": "/tmp/a.mp4"}],
            "qq_send_status": "已发送",
            "qq_expected_file_count": 1,
            "qq_confirmed_file_count": 1,
        }
        saved_packages: list[dict] = []
        callback = Mock()

        def fake_save(_package_id: str, updated: dict) -> None:
            saved_packages.append(dict(updated))

        with (
            patch.object(main, "load_today_package", return_value=dict(package_data)),
            patch.object(main, "save_today_package", side_effect=fake_save),
            patch.object(main, "prepare_and_send_qq_package", return_value=sent_result),
            patch.object(main, "_post_package_callback", callback),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.send_package_qq(
                    "pkg-6",
                    QQSendPayload(confirm=True, final_message_text="hello", note="test"),
                )

        self.assertEqual(raised.exception.status_code, 500)
        callback.assert_not_called()
        self.assertEqual(saved_packages[-1]["target_qq_number"], "99999")


class QQAutomationTests(unittest.TestCase):
    def test_package_auto_send_sends_files_before_text(self) -> None:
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
                    if name == "attach_and_send_files":
                        return {
                            "qq_confirmed_file_count": 2,
                            "qq_staging_dir": "/tmp/staging",
                            "qq_staging_file_count": 2,
                            "qq_staging_files": ["/tmp/staging/01-a.mp4", "/tmp/staging/02-b.mp4"],
                        }
                    return None

                return inner

            with (
                patch.object(qq_automation, "_longmao_vpn_disabled_for_qq_send"),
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
                patch.object(qq_automation, "_attach_and_send_files", side_effect=record("attach_and_send_files")),
                patch.object(qq_automation, "_paste_text", side_effect=record("paste_text")),
                patch.object(qq_automation, "_send_prepared_message_now", side_effect=record("send_text")),
            ):
                result = qq_automation.prepare_and_send_qq_package(package_data, "hello")

        self.assertEqual(events, ["activate", "confirm_target", "attach_and_send_files", "paste_text", "send_text"])
        self.assertEqual(result["qq_expected_file_count"], 2)
        self.assertEqual(result["qq_confirmed_file_count"], 2)
        self.assertEqual(
            [video["qq_staging_path"] for video in result["resolved_videos"]],
            ["/tmp/staging/01-a.mp4", "/tmp/staging/02-b.mp4"],
        )

    def test_package_auto_send_passes_all_video_paths_to_attach(self) -> None:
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

            def fake_attach(video_paths: list[Path], **_kwargs):
                captured_paths.extend(video_paths)
                return {
                    "qq_confirmed_file_count": 3,
                    "qq_staging_dir": "/tmp/staging",
                    "qq_staging_file_count": 3,
                    "qq_staging_files": ["/tmp/staging/01-a.mp4", "/tmp/staging/02-b.mp4", "/tmp/staging/03-c.mp4"],
                }

            with (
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
                patch.object(qq_automation, "_attach_and_send_files", side_effect=fake_attach),
                patch.object(qq_automation, "_paste_text"),
                patch.object(qq_automation, "_send_prepared_message_now"),
            ):
                result = qq_automation.prepare_and_send_qq_package(package_data, "hello")

        self.assertEqual(captured_paths, [first_video, second_video, third_video])
        self.assertEqual(result["qq_expected_file_count"], 3)
        self.assertEqual(result["qq_staging_file_count"], 3)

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

    def test_attach_and_send_stops_before_text_when_only_one_video_confirmed(self) -> None:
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
                    "_attach_and_send_files",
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
                    qq_automation.prepare_and_send_qq_package(package_data, "hello")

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
        wait_calls: list[str] = []

        def fake_wait(_target_digits, _window):
            wait_calls.append("wait")
            if len(wait_calls) == 1:
                raise qq_automation.QQAutomationError("still open")

        with (
            patch.object(qq_automation, "_click_target_search_result_by_accessibility", return_value="大明同学（1057850460）"),
            patch.object(qq_automation, "_wait_until_search_result_closed", side_effect=fake_wait),
            patch.object(qq_automation.pyautogui, "click", side_effect=lambda x, y: clicks.append((x, y))),
            patch.object(qq_automation, "_write_qq_send_log"),
            patch.object(qq_automation.time, "sleep"),
        ):
            result = qq_automation._click_confirmed_target_search_result(
                "1057850460",
                search_match,
                window,
                "pkg-search",
            )

        self.assertEqual(result["click_method"], "coordinate_search_result")
        self.assertEqual(clicks, [(190, 205)])
        self.assertEqual(wait_calls, ["wait", "wait"])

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
        self.assertEqual(qq_automation._longmao_vpn_state_from_text("龙猫云机场\n未连接"), "disconnected")
        self.assertEqual(qq_automation._longmao_vpn_state_from_text("龙猫云机场"), "unknown")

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
