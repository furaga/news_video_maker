"""Codex CLI を使ったパイプライン実行。Claude SDK には依存しない。"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import TextIO

from dotenv import dotenv_values

PROJECT_DIR = Path(__file__).resolve().parents[2]
_IS_WINDOWS = os.name == "nt"
RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["success", "no_content", "failed"]},
        "summary": {"type": "string"},
    },
    "required": ["status", "summary"],
    "additionalProperties": False,
}


def _run_command(cmd: list[str], env: dict[str, str], log: TextIO,
                 *, input_text: str | None = None) -> int:
    log.flush()
    completed = subprocess.run(cmd, input=input_text, encoding="utf-8",
                               stdout=log, stderr=subprocess.STDOUT,
                               cwd=PROJECT_DIR, env=env, check=False)
    return completed.returncode


def _run_codex_phase(cmd: list[str], prompt: str, parameters: dict, phase: str,
                     temp: Path, env: dict[str, str], log: TextIO) -> str:
    # 各フェーズの結果を分け、前の結果を誤って読み込まない。
    result_path = temp / f"{phase}.json"
    phase_parameters = dict(parameters, phase=phase)
    encoded = json.dumps(phase_parameters, ensure_ascii=False)
    log.write(f"\n=== {datetime.now().isoformat()} {encoded} ===\n")
    exit_code = _run_command(
        [*cmd, "--output-last-message", str(result_path), "-"], env, log,
        input_text=prompt + "\n\n今回の実行パラメータ(JSON):\n" + encoded,
    )
    if exit_code:
        raise RuntimeError(f"Codex CLI ({phase}) exit={exit_code}")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    statuses = ("success", "no_content", "failed") if phase == "prepare" else ("success", "failed")
    if (not isinstance(result, dict) or result.get("status") not in statuses
            or not isinstance(result.get("summary"), str)):
        raise ValueError(f"Codex の最終結果が不正です ({phase})")
    log.write("\n[Result] " + json.dumps(result, ensure_ascii=False) + "\n")
    print(f"[Codex] {phase} {result['status']}: {result['summary']}", flush=True)
    return result["status"]


def _run_video_step(module: str, env: dict[str, str], log: TextIO, *args: str) -> None:
    log.write(f"\n=== {datetime.now().isoformat()} {module} ===\n")
    exit_code = _run_command([sys.executable, "-m", module, *args], env, log)
    if exit_code:
        raise RuntimeError(f"{module} exit={exit_code}")


async def run(dry_run: bool = False, from_stage: int = 1, run_id: str = "",
              publish_at: str = "", mode: str = "news") -> int:
    """既存パイプラインと同じ引数を受け、失敗時に非ゼロを返す。"""
    run_id = run_id or datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        print("[Error] run-id は英数字・ハイフン・アンダースコアのみ使用できます。")
        return 1
    env = os.environ.copy()
    settings = dotenv_values(PROJECT_DIR / ".env", encoding="utf-8-sig")
    for name in ("CODEX_BIN", "CODEX_MODEL", "CODEX_WINDOWS_SANDBOX", "FFMPEG_BIN_DIR"):
        if value := settings.get(name):
            env.setdefault(name, value)
    executable = shutil.which(env.get("CODEX_BIN") or "codex")
    if not executable:
        print("[Error] Codex CLI が見つかりません。PATH または CODEX_BIN を設定してください。")
        return 1
    windows_sandbox = env.get("CODEX_WINDOWS_SANDBOX") if _IS_WINDOWS else None
    if windows_sandbox and windows_sandbox not in {"elevated", "unelevated"}:
        print("[Error] CODEX_WINDOWS_SANDBOX には elevated または unelevated を指定してください。")
        return 1

    log_dir = PROJECT_DIR / "logs" / datetime.now().strftime("%Y%m%d")
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"pipeline_codex_{run_id}.log"
    env["PIPELINE_RUN_ID"] = run_id
    env["PYTHONIOENCODING"] = "utf-8"
    if ffmpeg_dir := env.get("FFMPEG_BIN_DIR"):
        bin_dir = PROJECT_DIR / ffmpeg_dir
        env["PATH"] = os.pathsep.join(filter(None, (str(bin_dir), env.get("PATH"))))
    # ツールのキャッシュも書き込み可能なプロジェクト配下に収める。
    cache_dir = PROJECT_DIR / ".cache" / "codex-tools"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for key, folder in (("UV_CACHE_DIR", "uv"), ("HF_HOME", "huggingface"),
                        ("TORCH_HOME", "torch")):
        env.setdefault(key, str(cache_dir / folder))
    parameters = dict(run_id=run_id, from_stage=from_stage, dry_run=dry_run,
                      publish_at=publish_at, mode=mode)
    try:
        prompt = (PROJECT_DIR / "prompts" / "codex_pipeline.md").read_text(encoding="utf-8")
        with (tempfile.TemporaryDirectory(prefix="codex-", dir=log_dir) as temp_dir,
              log_path.open("a", encoding="utf-8") as log):
            temp = Path(temp_dir)
            schema_path = temp / "schema.json"
            schema_path.write_text(json.dumps(RESULT_SCHEMA), encoding="utf-8")
            cmd = [executable, "--search", "--enable", "image_generation",
                   "--ask-for-approval", "never", "exec",
                   "--cd", str(PROJECT_DIR), "--sandbox", "workspace-write",
                   "-c", "sandbox_workspace_write.network_access=true",
                   "-c", 'shell_environment_policy.inherit="all"',
                   "--color", "never", "--output-schema", str(schema_path)]
            if windows_sandbox:
                cmd.extend(["-c", f'windows.sandbox="{windows_sandbox}"'])
            if env.get("CODEX_MODEL"):
                cmd.extend(["--model", env["CODEX_MODEL"]])
            print(f"[Codex] run_id={run_id} log={log_path}", flush=True)
            if from_stage <= 4:
                status = _run_codex_phase(cmd, prompt, parameters, "prepare", temp, env, log)
                if status != "success":
                    return 0 if status == "no_content" else 1
                # Playwright などのローカルツールはランナーが固定コマンドで起動する。
                _run_video_step("news_video_maker.video.composer", env, log,
                                "--require-generated-backgrounds")
            _run_video_step("news_video_maker.video.validator", env, log)
            validation_path = PROJECT_DIR / ".cache" / "pipeline" / run_id / "04_validation.json"
            validation = json.loads(validation_path.read_text(encoding="utf-8"))
            if (not isinstance(validation, dict) or validation.get("ok") is not True
                    or not isinstance(validation.get("frames"), list) or not validation["frames"]):
                raise ValueError("動画の技術チェックが完了していません。検証結果と ffmpeg / ffprobe を確認してください。")
            status = _run_codex_phase(cmd, prompt, parameters, "review", temp, env, log)
            return 0 if status == "success" else 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"[Error] Codex パイプライン: {exc}", flush=True)
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"\n[Error] {exc}\n")
        return 1
