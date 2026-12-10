"""外部サービスを呼ばずにCodex実行とスケジューラー連携を検証する。"""
import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from news_video_maker import pipeline_codex

spec = importlib.util.spec_from_file_location("scheduler_under_test", ROOT / "scripts/scheduler.py")
scheduler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scheduler)


class CodexPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "prompts").mkdir()
        (self.root / "prompts/codex_pipeline.md").write_text("手順", encoding="utf-8")
        self.addCleanup(patch.stopall)
        patch.object(pipeline_codex, "PROJECT_DIR", self.root).start()
        patch.object(pipeline_codex.shutil, "which", return_value="codex.exe").start()

    def fake_commands(self, status="success", code=0, write=True, *,
                      failing_video_step=None, valid_video=True, write_review=True):
        def execute(cmd, **kwargs):
            if cmd[0] == sys.executable:
                module = cmd[2]
                if module == failing_video_step:
                    return SimpleNamespace(returncode=1)
                if module == "news_video_maker.video.validator":
                    run_id = kwargs["env"]["PIPELINE_RUN_ID"]
                    run_dir = self.root / ".cache" / "pipeline" / run_id
                    run_dir.mkdir(parents=True, exist_ok=True)
                    (run_dir / "04_validation.json").write_text(
                        json.dumps({"ok": True, "frames": ["frame.png"] if valid_video else []}),
                        encoding="utf-8",
                    )
                return SimpleNamespace(returncode=0)
            self.cmd, self.kwargs = cmd, kwargs
            result_path = Path(cmd[cmd.index("--output-last-message") + 1])
            if write and (result_path.stem != "review" or write_review):
                result_path.write_text(json.dumps({"status": status, "summary": "結果"}),
                                       encoding="utf-8")
            return SimpleNamespace(returncode=code)
        return execute

    def commands_in_order(self, launch):
        commands = []
        for invocation in launch.call_args_list:
            cmd = invocation.args[0]
            if cmd[0] == sys.executable:
                commands.append(cmd[2:])
            else:
                params = json.loads(invocation.kwargs["input"].split("今回の実行パラメータ(JSON):\n")[1])
                commands.append(params["phase"])
        return commands

    def test_options_environment_and_stdin(self):
        original_id = os.environ.get("PIPELINE_RUN_ID")
        with patch.dict(os.environ, {
            "CODEX_MODEL": "configured-model", "CODEX_WINDOWS_SANDBOX": "unelevated",
        }), patch.object(pipeline_codex, "_IS_WINDOWS", True), \
                patch.object(pipeline_codex.subprocess, "run", side_effect=self.fake_commands()) as launch:
            self.assertEqual(asyncio.run(pipeline_codex.run(True, 3, "resume_1", "2026-10-01T00:00:00Z", "paper")), 0)
        self.assertEqual(self.commands_in_order(launch), [
            "prepare",
            ["news_video_maker.video.composer", "--require-generated-backgrounds"],
            ["news_video_maker.video.validator"],
            "review",
        ])
        self.assertIn("workspace-write", self.cmd)
        self.assertIn("configured-model", self.cmd)
        self.assertEqual(self.cmd[self.cmd.index("--enable") + 1], "image_generation")
        self.assertIn('windows.sandbox="unelevated"', self.cmd)
        self.assertEqual(self.cmd[-1], "-")
        self.assertEqual(self.kwargs["env"]["PIPELINE_RUN_ID"], "resume_1")
        self.assertEqual(os.environ.get("PIPELINE_RUN_ID"), original_id)
        params = json.loads(self.kwargs["input"].split("今回の実行パラメータ(JSON):\n")[1])
        self.assertEqual(params["from_stage"], 3)
        self.assertTrue(params["dry_run"])
        self.assertEqual(params["mode"], "paper")
        self.assertEqual(params["publish_at"], "2026-10-01T00:00:00Z")

    def test_failure_and_missing_result_are_not_success(self):
        for status, code, write, expected in [
            ("failed", 0, True, 1), ("success", 4, True, 1),
            ("success", 0, False, 1), ("invalid", 0, True, 1),
            ([], 0, True, 1), ("no_content", 0, True, 0),
        ]:
            with self.subTest(status=status, code=code, write=write), \
                    patch.object(pipeline_codex.subprocess, "run",
                                 side_effect=self.fake_commands(status, code, write)) as launch:
                self.assertEqual(asyncio.run(pipeline_codex.run(run_id="same_id")), expected)
                self.assertEqual(self.commands_in_order(launch), ["prepare"])

    def test_project_dotenv_loads_codex_settings_and_environment_takes_precedence(self):
        (self.root / ".env").write_text(
            'CODEX_MODEL=dotenv-model\nCODEX_WINDOWS_SANDBOX=unelevated\nFFMPEG_BIN_DIR=video-tools\n',
            encoding="utf-8-sig",
        )
        for overrides, expected_model in (({}, "dotenv-model"), ({"CODEX_MODEL": "explicit"}, "explicit")):
            with self.subTest(overrides=overrides), patch.dict(os.environ, overrides, clear=True), \
                    patch.object(pipeline_codex, "_IS_WINDOWS", True), \
                    patch.object(pipeline_codex.subprocess, "run", side_effect=self.fake_commands("no_content")):
                self.assertEqual(asyncio.run(pipeline_codex.run(dry_run=True, run_id="dotenv")), 0)
                self.assertEqual(self.cmd[self.cmd.index("--model") + 1], expected_model)
                self.assertIn('windows.sandbox="unelevated"', self.cmd)
                self.assertEqual(self.kwargs["env"]["PATH"].split(os.pathsep)[0], str(self.root / "video-tools"))
                self.assertNotIn("CODEX_WINDOWS_SANDBOX", os.environ)

    def test_stage_five_starts_by_revalidating_existing_video(self):
        with patch.object(pipeline_codex.subprocess, "run", side_effect=self.fake_commands()) as launch:
            self.assertEqual(asyncio.run(pipeline_codex.run(from_stage=5)), 0)
        self.assertEqual(self.commands_in_order(launch), [["news_video_maker.video.validator"], "review"])

    def test_composer_failure_stops_before_validation_or_review(self):
        composer = "news_video_maker.video.composer"
        with patch.object(pipeline_codex.subprocess, "run",
                          side_effect=self.fake_commands(failing_video_step=composer)) as launch:
            self.assertEqual(asyncio.run(pipeline_codex.run()), 1)
        self.assertEqual(self.commands_in_order(launch), ["prepare", [composer, "--require-generated-backgrounds"]])

    def test_validator_without_frames_stops_before_review(self):
        with patch.object(pipeline_codex.subprocess, "run",
                          side_effect=self.fake_commands(valid_video=False)) as launch:
            self.assertEqual(asyncio.run(pipeline_codex.run(from_stage=5)), 1)
        self.assertEqual(self.commands_in_order(launch), [["news_video_maker.video.validator"]])

    def test_missing_review_result_does_not_reuse_prepare_result(self):
        with patch.object(pipeline_codex.subprocess, "run", side_effect=self.fake_commands(write_review=False)):
            self.assertEqual(asyncio.run(pipeline_codex.run()), 1)

    def test_invalid_id_and_missing_cli_do_not_launch(self):
        with patch.object(pipeline_codex.subprocess, "run") as launch:
            self.assertEqual(asyncio.run(pipeline_codex.run(run_id="../escape")), 1)
            with patch.object(pipeline_codex.shutil, "which", return_value=None):
                self.assertEqual(asyncio.run(pipeline_codex.run(run_id="valid")), 1)
            launch.assert_not_called()

    def test_invalid_windows_sandbox_does_not_launch(self):
        with patch.dict(os.environ, {"CODEX_WINDOWS_SANDBOX": "invalid"}), \
                patch.object(pipeline_codex, "_IS_WINDOWS", True), \
                patch.object(pipeline_codex.subprocess, "run") as launch:
            self.assertEqual(asyncio.run(pipeline_codex.run()), 1)
            launch.assert_not_called()


class SchedulerTests(unittest.TestCase):
    def test_slot_forwards_codex_and_failure(self):
        with patch.object(scheduler.subprocess, "run", return_value=SimpleNamespace(returncode=1)) as launch, \
                patch.object(scheduler, "_notify_error"):
            self.assertFalse(scheduler._run_pipeline_for_slot(datetime(2026, 10, 1, tzinfo=timezone.utc), "paper", False, "codex"))
        cmd = launch.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--engine") + 1], "codex")
        self.assertEqual(cmd[cmd.index("--publish-at") + 1], "2026-10-01T00:00:00Z")

    def test_dry_run_never_generates(self):
        with patch.object(scheduler.subprocess, "run") as launch:
            self.assertTrue(scheduler._run_pipeline_for_slot(datetime.now(timezone.utc), "news", True, "codex"))
            launch.assert_not_called()

    def test_all_slots_attempted_and_failure_retained(self):
        slots = [datetime(2026, 10, 1, tzinfo=timezone.utc)] * 2
        with patch.object(scheduler, "_get_youtube_service"), \
                patch.object(scheduler, "_get_scheduled_publish_times", return_value=[]), \
                patch.object(scheduler, "_find_missing_slots", return_value=slots), \
                patch.object(scheduler, "_run_pipeline_for_slot", side_effect=[False, True]) as launch:
            self.assertFalse(scheduler.check_and_fill({"schedule": {"publish_times": ["08:00"]}}, False, "codex"))
            self.assertEqual(launch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
