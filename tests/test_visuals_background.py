"""Chromium で背景画像の上下端が動画に収まることを確認する。"""

import base64
import io
import re
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from playwright.async_api import Error as PlaywrightError

from news_video_maker.video import visuals


_TOP_COLOR = (255, 0, 191)
_BOTTOM_COLOR = (0, 255, 128)


def _portrait_background() -> str:
    # 本番の生成画像と同程度のサイズで、長い data URL も検証する。
    width, height = 768, 1152
    pixels = np.random.default_rng(0).integers(0, 256, (height, width, 3), dtype=np.uint8)
    image = Image.fromarray(pixels)
    image.paste(_TOP_COLOR, (0, 0, width, 58))
    image.paste(_BOTTOM_COLOR, (0, height - 58, width, height))
    png = io.BytesIO()
    image.save(png, format="PNG")
    return "data:image/png;base64," + base64.b64encode(png.getvalue()).decode("ascii")


class VisualBackgroundTests(unittest.TestCase):
    def setUp(self):
        # レイアウトの検証に外部フォントの読み込みは不要。
        for name in ("_SUBTITLE_TEMPLATE", "_CTA_TEMPLATE"):
            template = getattr(visuals, name)
            local_template = re.sub(r'<link\b[^>]+https://fonts\.googleapis\.com/[^>]*>\n', "", template)
            self.enterContext(patch.object(visuals, name, local_template))
        self.background = _portrait_background()
        self.duration = 0.2

    def _render_clip(self, *, cta: bool = False, **options):
        try:
            if cta:
                return visuals.generate_cta_clip(self.background, self.duration, **options)
            return visuals.generate_subtitle_clip(
                "背景画像", ["字幕"], [self.duration], self.background, self.duration, **options
            )
        except PlaywrightError as exc:
            if "Executable doesn't exist" in str(exc):
                self.skipTest("Playwright Chromium がインストールされていません")
            raise

    def test_fit_keeps_top_and_bottom_edges_through_animation(self):
        for cta in (False, True):
            with self.subTest(cta=cta), self._render_clip(
                cta=cta, background_fit="contain", show_ai_label=True
            ) as clip:
                for time in (0, self.duration - 0.5 / visuals.FPS):
                    with self.subTest(time=time):
                        frame = clip.get_frame(time)
                        # 周辺のぼかしには白い文字がなく、ラベルだけが白く描画される。
                        self.assertGreater(np.count_nonzero((frame[588:644, 48:228] == 255).all(axis=2)), 100)
                        picture = frame[560:1440]
                        top = (picture == _TOP_COLOR).all(axis=2)
                        bottom = (picture == _BOTTOM_COLOR).all(axis=2)
                        self.assertGreater(np.count_nonzero(top), 1000)
                        self.assertGreater(np.count_nonzero(bottom), 1000)
                        top_edge = np.flatnonzero(top.any(axis=1))[0]
                        bottom_edge = np.flatnonzero(bottom.any(axis=1))[-1]
                        width = top.sum(axis=1).max()
                        self.assertAlmostEqual(width / (bottom_edge - top_edge + 1), 2 / 3, delta=0.02)

    def test_default_still_crops_portrait_to_fill_the_window(self):
        with self._render_clip() as clip:
            frame = clip.get_frame(0)
            picture = frame[560:1440, 280:800]
            self.assertFalse(np.any((picture == _TOP_COLOR).all(axis=2)))
            self.assertFalse(np.any((picture == _BOTTOM_COLOR).all(axis=2)))
