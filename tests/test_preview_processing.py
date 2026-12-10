import unittest

from PIL import Image, ImageDraw

from rbc_app import PREVIEW_MODES, prepare_preview


class PreviewProcessingTests(unittest.TestCase):
    def test_preview_modes_preserve_source_and_dimensions(self):
        source = Image.new('RGB', (8, 12), (90, 90, 90))
        ImageDraw.Draw(source).line((0, 5, 7, 5), fill=(65, 65, 65))
        original = source.tobytes()
        for mode in PREVIEW_MODES:
            with self.subTest(mode=mode):
                preview = prepare_preview(source, mode, False, 0, 1)
                self.assertEqual(preview.size, source.size)
                self.assertEqual(preview.mode, 'L')
                self.assertEqual(source.tobytes(), original)
                self.assertLess(preview.getpixel((4, 5)), preview.getpixel((4, 4)))
        self.assertEqual(prepare_preview(source, 'Original', True, 0, 1).getpixel((4, 5)), 190)
        self.assertEqual(prepare_preview(source, 'Original', False, 0, 1).tobytes(),
                         source.convert('L').tobytes())

    def test_flatten_background_reduces_slow_drift_while_retaining_dark_streaks(self):
        source = Image.new('L', (10, 360))
        source.putdata([80 + y // 4 - (20 if y in (100, 250) else 0)
                        for y in range(360) for _ in range(10)])
        preview = prepare_preview(source, 'Flatten background', False, 0, 1)
        self.assertEqual(preview.getpixel((4, 99)), preview.getpixel((4, 249)))
        for y in (100, 250):
            self.assertLess(preview.getpixel((4, y)), preview.getpixel((4, y - 1)))


if __name__ == '__main__':
    unittest.main()
