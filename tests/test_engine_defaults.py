"""個別実行と定期実行で既定のエンジンと明示指定を検証する。"""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import run_pipeline, scheduler


class EngineDefaultsTests(unittest.TestCase):
    def test_pipeline_defaults_to_codex_and_accepts_claude(self):
        codex_run = Mock()
        claude_run = Mock()
        pipelines = {
            "news_video_maker.pipeline_codex": SimpleNamespace(run=codex_run),
            "news_video_maker.pipeline": SimpleNamespace(run=claude_run),
        }
        cases = [([], codex_run), (["--engine", "claude"], claude_run)]
        for options, expected_run in cases:
            with (
                self.subTest(options=options),
                patch.dict(sys.modules, pipelines),
                patch.object(sys, "argv", ["run_pipeline.py", "--dry-run", *options]),
                patch.object(run_pipeline.anyio, "run", return_value=0) as execute,
            ):
                with self.assertRaises(SystemExit) as result:
                    run_pipeline.main()
                self.assertEqual(result.exception.code, 0)
                execute.assert_called_once_with(expected_run, True, 1, "", "", "news")

    def test_scheduler_defaults_to_codex_and_accepts_claude(self):
        cases = [([], "codex"), (["--engine", "claude"], "claude")]
        for options, expected_engine in cases:
            with (
                self.subTest(options=options),
                patch.object(sys, "argv", ["scheduler.py", "--once", "--dry-run", *options]),
                patch.object(scheduler, "check_and_fill", return_value=True) as fill,
            ):
                with self.assertRaises(SystemExit) as result:
                    scheduler.main()
                self.assertEqual(result.exception.code, 0)
                self.assertEqual(fill.call_args.args[1:], (True, expected_engine))
