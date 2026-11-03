"""macOS 입력 소스 전환.

한글 입력기가 켜져 있으면 chiaki가 I 키(△)를 'ㅑ'로 받아 버튼으로 인식하지 못한다.
매크로가 도는 동안만 U.S. 자판으로 바꾸고, 끝나면 원래대로 돌려놓는다.
"""
import ctypes
import ctypes.util

_carbon = ctypes.cdll.LoadLibrary(ctypes.util.find_library('Carbon'))
_cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library('CoreFoundation'))

_cf.CFStringCreateWithCString.restype = ctypes.c_void_p
_cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
_cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
_cf.CFDictionaryCreate.restype = ctypes.c_void_p
_cf.CFDictionaryCreate.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                                   ctypes.POINTER(ctypes.c_void_p), ctypes.c_long,
                                   ctypes.c_void_p, ctypes.c_void_p]
_cf.CFArrayGetCount.restype = ctypes.c_long
_cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
_cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
_cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
_cf.CFRelease.argtypes = [ctypes.c_void_p]

_carbon.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
_carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
_carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_carbon.TISCreateInputSourceList.restype = ctypes.c_void_p
_carbon.TISCreateInputSourceList.argtypes = [ctypes.c_void_p, ctypes.c_bool]
_carbon.TISSelectInputSource.argtypes = [ctypes.c_void_p]

_UTF8 = 0x08000100
_PROP_ID = ctypes.c_void_p.in_dll(_carbon, 'kTISPropertyInputSourceID')
_KEY_CB = ctypes.c_void_p.in_dll(_cf, 'kCFTypeDictionaryKeyCallBacks')
_VAL_CB = ctypes.c_void_p.in_dll(_cf, 'kCFTypeDictionaryValueCallBacks')

US = 'com.apple.keylayout.US'


def current():
    src = _carbon.TISCopyCurrentKeyboardInputSource()
    sid = _carbon.TISGetInputSourceProperty(src, _PROP_ID)
    buf = ctypes.create_string_buffer(256)
    _cf.CFStringGetCString(sid, buf, 256, _UTF8)
    _cf.CFRelease(src)
    return buf.value.decode()


def select(source_id):
    """입력 소스 ID로 전환. 성공하면 True."""
    key = ctypes.c_void_p(_PROP_ID.value)
    val = ctypes.c_void_p(_cf.CFStringCreateWithCString(None, source_id.encode(), _UTF8))
    d = _cf.CFDictionaryCreate(None, ctypes.byref(key), ctypes.byref(val), 1,
                               ctypes.addressof(_KEY_CB), ctypes.addressof(_VAL_CB))
    lst = _carbon.TISCreateInputSourceList(d, False)
    ok = False
    if lst and _cf.CFArrayGetCount(lst) > 0:
        ok = _carbon.TISSelectInputSource(_cf.CFArrayGetValueAtIndex(lst, 0)) == 0
    for p in (lst, d, val.value):
        if p:
            _cf.CFRelease(p)
    return ok
