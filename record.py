"""조불 화면을 연속 캡처해서 frames/ 에 저장한다 (버튼 템플릿 만들기용).

사용법: uv run python record.py [초=25]
"""
import os
import sys
import time

from capture import find_chiaki_window, grab

seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 25
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'frames')
os.makedirs(out, exist_ok=True)

win = find_chiaki_window()
if not win:
    sys.exit('chiaki-ng 창을 찾지 못했어요.')
wid, bounds = win
print(f'chiaki 창 {wid} {int(bounds["Width"])}x{int(bounds["Height"])}, {seconds:.0f}초 녹화 시작')

start = time.time()
n = 0
while time.time() - start < seconds:
    t = time.time() - start
    grab(wid, os.path.join(out, f'{n:04d}_{t:06.2f}.png'))
    n += 1
print(f'{n}장 저장: {out}')
