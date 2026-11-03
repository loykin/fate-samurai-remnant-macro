"""chiaki-ng 창 찾기 / 캡처 공용 함수."""
import subprocess
import tempfile
import os

import cv2
import Quartz


def find_chiaki_window():
    """화면에 떠 있는 chiaki-ng 메인 창의 (window id, bounds dict). 없으면 None."""
    windows = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID)
    best = None
    for w in windows:
        if 'chiaki' not in str(w.get('kCGWindowOwnerName', '')).lower():
            continue
        if w.get('kCGWindowLayer') != 0:
            continue
        b = dict(w['kCGWindowBounds'])
        if best is None or b['Width'] * b['Height'] > best[1]['Width'] * best[1]['Height']:
            best = (w['kCGWindowNumber'], b)
    return best


def grab(window_id, path=None):
    """창 하나를 캡처해서 BGR 이미지로 반환. path를 주면 그 파일로도 남긴다."""
    keep = path is not None
    if not keep:
        fd, path = tempfile.mkstemp(suffix='.png')
        os.close(fd)
    try:
        subprocess.run(['screencapture', '-x', '-o', '-l', str(window_id), path],
                       check=True, capture_output=True)
        return cv2.imread(path)
    finally:
        if not keep:
            os.unlink(path)
