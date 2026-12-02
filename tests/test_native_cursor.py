import unittest
from unittest.mock import patch
from native_cursor import NativeCircleCursor, circle_cursor_image

class NativeCursorTests(unittest.TestCase):
    def test_cursor_images_have_retina_size_and_transparent_margins(self):
        for diameter in [8,24,160]:
            image,logical=circle_cursor_image(diameter)
            self.assertEqual(image.size,(logical*2,logical*2))
            self.assertEqual(logical,diameter+10)
            self.assertEqual(image.getpixel((0,0))[3],0)
            self.assertGreater(image.getpixel((logical,logical))[3],0)

    def test_other_platforms_fall_back_without_loading_appkit(self):
        with patch('native_cursor.sys.platform','win32'),patch('native_cursor.ctypes.CDLL') as library:
            cursor=NativeCircleCursor()
            self.assertFalse(cursor.available)
            self.assertFalse(cursor.show(24))
            cursor.restore()
            library.assert_not_called()
