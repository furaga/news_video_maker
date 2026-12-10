import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from news_video_maker.video import composer


class ComposerBackgroundTests(unittest.TestCase):
    def test_requires_an_image_for_every_section_before_starting_tts(self):
        script = composer.VideoScript(
            title="Test",
            source_url="",
            total_duration_sec=2.0,
            sections=[
                composer.ScriptSection("hook", "最初の場面", "", 1.0),
                composer.ScriptSection("main", "次の場面", "", 1.0),
            ],
        )
        with tempfile.TemporaryDirectory() as directory:
            image_dir = Path(directory)
            codex_dir = image_dir / "codex"
            codex_dir.mkdir()
            Image.new("RGB", (20, 20), "red").save(codex_dir / "bg_00.png")
            Image.new("RGB", (20, 20), "blue").save(image_dir / "bg_01.png")
            with patch.object(composer, "IMAGES_DIR", image_dir), patch.object(composer, "synthesize") as tts:
                with self.assertRaisesRegex(FileNotFoundError, "bg_01.png"):
                    composer.compose_video(
                        script, image_dir / "video.mp4", require_generated_backgrounds=True
                    )
            tts.assert_not_called()

    def test_loads_pngs_in_section_order(self):
        with tempfile.TemporaryDirectory() as directory:
            image_dir = Path(directory)
            paths = [image_dir / f"bg_{index:02d}.png" for index in range(2)]
            Image.new("RGB", (20, 20), "blue").save(paths[1])
            Image.new("RGB", (20, 20), "red").save(paths[0])

            backgrounds = composer._load_generated_backgrounds(2, image_dir)

            self.assertEqual(len(backgrounds), len(paths))
            for background, path in zip(backgrounds, paths, strict=True):
                prefix, encoded = background.split(",", 1)
                self.assertEqual(prefix, "data:image/png;base64")
                self.assertEqual(base64.b64decode(encoded), path.read_bytes())

    def test_rejects_mislabeled_png(self):
        with tempfile.TemporaryDirectory() as directory:
            image_dir = Path(directory)
            Image.new("RGB", (20, 20), "red").save(image_dir / "bg_00.png", format="JPEG")

            with self.assertRaisesRegex(ValueError, "bg_00.png"):
                composer._load_generated_backgrounds(1, image_dir)
