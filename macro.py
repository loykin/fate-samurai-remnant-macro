"""조불 자동 입력 매크로.

chiaki-ng 화면에서 버튼 줄을 읽고 순서대로 입력한다. Ctrl+C로 종료.
마음가짐(버튼 개수)과 상관없이, 줄이 화면 가운데에 다 나타난 순간 입력한다.

사용법:
  uv run python -u macro.py             # 실행
  uv run python -u macro.py --dry-run   # 입력 없이 인식 결과만 출력
"""
import argparse
import os
import signal
import time

import cv2

from capture import find_chiaki_window, grab
from detect import read_row
from inputsource import current as current_source, select as select_source, US
from keys import NotFocused, chiaki_pid, focus, frontmost_pid, press_sequence

SYMBOL = {'cross': '×', 'circle': '○', 'triangle': '△', 'square': '□'}
MIN_SCORE = 0.75     # 기호 인식 신뢰도 하한
RESET_GAP = 5.0      # 버튼 줄이 이만큼 안 보이면 새 조불로 보고 라운드 번호 초기화
DEBUG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'debug')

ap = argparse.ArgumentParser()
ap.add_argument('--dry-run', action='store_true')
ap.add_argument('--delay', type=float, default=0.3,
                help='줄이 다 뜬 뒤 입력까지 기다릴 초 (등장 연출 중 입력은 게임이 받지 않음)')
ap.add_argument('--debug', action='store_true', help='입력 직전/직후 화면을 debug/ 에 저장')
args = ap.parse_args()
if args.debug:
    os.makedirs(DEBUG_DIR, exist_ok=True)

win = find_chiaki_window()
pid = chiaki_pid()
if not win or not pid:
    raise SystemExit('chiaki-ng 창을 찾지 못했어요.')
wid = win[0]
# pkill 등 SIGTERM으로 꺼져도 입력 소스를 되돌리도록 Ctrl+C와 똑같이 처리
signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))

orig_source = None
if not args.dry_run:
    # 다른 앱(터미널 등)에서 실행하면 macOS가 포커스 뺏기를 막을 수 있어서, 안 되면 직접 클릭을 기다린다
    try:
        focus(pid)
    except NotFocused:
        print('chiaki 창을 한 번 클릭해 주세요...')
        while frontmost_pid() != pid:
            time.sleep(0.2)
    time.sleep(0.3)
    # 입력 소스는 앱마다 따로 기억되므로 chiaki가 앞에 있을 때 바꾼다
    if current_source() != US:
        orig_source = current_source()
        select_source(US)
    time.sleep(0.3)
print(f'대기 중 ({"dry-run" if args.dry_run else "입력 켬"}). Ctrl+C로 종료')

armed = True          # 입력 후에는 버튼 줄이 사라지거나 다른 줄이 뜰 때까지 다시 쏘지 않는다
fired = None          # 마지막으로 입력한 줄
rnd = 0
last_row = 0.0

try:
    while True:
        frame = grab(wid)
        now = time.time()
        row, complete = read_row(frame)

        if not row:
            armed = True
            if now - last_row > RESET_GAP:
                rnd = 0
            continue
        last_row = now
        if not complete or min(s for _, s in row) < MIN_SCORE:
            continue
        names = [n for n, _ in row]
        # 실패하면 빈 화면 없이 바로 다음 줄이 뜨므로, 줄이 바뀐 것도 새 라운드로 본다
        if not armed and names == fired:
            continue

        rnd += 1
        time.sleep(args.delay)
        if not args.dry_run:
            try:
                press_sequence(pid, names)
            except NotFocused:
                print('chiaki 창이 맨 앞이 아니라서 이번 라운드는 건너뜀 (창을 클릭해 주세요)')
        print(f'{rnd}라운드: {"".join(SYMBOL[n] for n in names)}  ({time.time() - now:.2f}초)')
        if args.debug:
            cv2.imwrite(os.path.join(DEBUG_DIR, f'{int(now)}_{rnd}_a.png'), frame)
            grab(wid, os.path.join(DEBUG_DIR, f'{int(now)}_{rnd}_b.png'))
        armed = False
        fired = names
except KeyboardInterrupt:
    print('\n종료')
finally:
    if orig_source:
        focus(pid)
        select_source(orig_source)
