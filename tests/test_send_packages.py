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
                        return 2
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
                    },
                ),
                patch.object(qq_automation, "_attach_and_send_files", side_effect=record("attach_and_send_files")),
                patch.object(qq_automation, "_paste_text", side_effect=record("paste_text")),
                patch.object(qq_automation, "send_prepared_message", side_effect=record("send_text")),
            ):
                result = qq_automation.prepare_and_send_qq_package(package_data, "hello")

        self.assertEqual(events, ["activate", "confirm_target", "attach_and_send_files", "paste_text", "send_text"])
        self.assertEqual(result["qq_expected_file_count"], 2)
        self.assertEqual(result["qq_confirmed_file_count"], 2)


if __name__ == "__main__":
    unittest.main()
