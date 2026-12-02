"""macOS system-rendered selection ring; other platforms use canvas fallback."""
import ctypes
import io
import sys


def circle_cursor_image(diameter):
    from PIL import Image, ImageDraw
    diameter = max(8, min(160, round(diameter)))
    size = diameter + 10
    # Retina representation, with logical size set independently in NSImage.
    image = Image.new('RGBA', (size*2, size*2))
    draw = ImageDraw.Draw(image)
    center = size
    radius = diameter
    box = (center-radius, center-radius, center+radius, center+radius)
    draw.ellipse(box, outline='#101010', width=4)
    inner = tuple(v+1 if i<2 else v-1 for i,v in enumerate(box))
    draw.ellipse(inner, outline='#ffffff', width=2)
    for color, width in (('#101010',4),('#ffffff',2)):
        draw.line((center-6,center,center+6,center),fill=color,width=width)
        draw.line((center,center-6,center,center+6),fill=color,width=width)
    return image, size


class NativeCircleCursor:
    def __init__(self):
        self.available = False
        self.active = False
        self.cursors = {}
        if sys.platform != 'darwin':
            return
        try:
            self.appkit = ctypes.CDLL('/System/Library/Frameworks/AppKit.framework/AppKit')
            self.objc = ctypes.CDLL('/usr/lib/libobjc.A.dylib')
            self.objc.objc_getClass.argtypes = [ctypes.c_char_p]
            self.objc.objc_getClass.restype = ctypes.c_void_p
            self.objc.sel_registerName.argtypes = [ctypes.c_char_p]
            self.objc.sel_registerName.restype = ctypes.c_void_p
            self.address = ctypes.cast(self.objc.objc_msgSend, ctypes.c_void_p).value
            self.available = True
        except (OSError, AttributeError):
            pass

    def call(self, result, receiver, method, types=(), args=()):
        signature = ctypes.CFUNCTYPE(result, ctypes.c_void_p, ctypes.c_void_p, *types)
        return signature(self.address)(receiver, self.objc.sel_registerName(method.encode()), *args)

    def cls(self, name):
        return self.objc.objc_getClass(name.encode())

    def show(self, diameter):
        if not self.available:
            return False
        try:
            diameter = max(8,min(160,round(diameter)))
            if diameter not in self.cursors:
                class Pair(ctypes.Structure):
                    _fields_ = [('x',ctypes.c_double),('y',ctypes.c_double)]
                image, size = circle_cursor_image(diameter)
                png = io.BytesIO(); image.save(png,format='PNG')
                data = png.getvalue()
                buffer = ctypes.create_string_buffer(data)
                nsdata = self.call(ctypes.c_void_p,self.cls('NSData'),'dataWithBytes:length:',
                                   (ctypes.c_void_p,ctypes.c_size_t),(ctypes.cast(buffer,ctypes.c_void_p),len(data)))
                nsimage = self.call(ctypes.c_void_p,self.cls('NSImage'),'alloc')
                nsimage = self.call(ctypes.c_void_p,nsimage,'initWithData:',(ctypes.c_void_p,),(nsdata,))
                if not nsimage:
                    return False
                self.call(None,nsimage,'setSize:',(Pair,),(Pair(size,size),))
                cursor = self.call(ctypes.c_void_p,self.cls('NSCursor'),'alloc')
                cursor = self.call(ctypes.c_void_p,cursor,'initWithImage:hotSpot:',
                                   (ctypes.c_void_p,Pair),(nsimage,Pair(size/2,size/2)))
                self.call(None,nsimage,'release')
                if not cursor:
                    return False
                self.cursors[diameter] = cursor
            self.call(None,self.cursors[diameter],'set')
            self.active = True
            return True
        except (OSError, ValueError, TypeError, AttributeError):
            self.available = False
            return False

    def restore(self):
        if self.active:
            cursor = self.call(ctypes.c_void_p,self.cls('NSCursor'),'arrowCursor')
            self.call(None,cursor,'set')
            self.active = False
