"""chiaki-ng 에 키 입력 보내기 (chiaki-ng 기본 키 매핑 기준).

chiaki는 백그라운드로 보낸 이벤트(CGEventPostToPid)는 무시하므로,
창을 앞으로 띄운 뒤 HID 이벤트로 보낸다. 손쉬운 사용 권한이 필요하다.
"""
import subprocess
import time

import AppKit
import Quartz

from inputsource import US, current as current_source, select as select_source

# macOS 가상 키코드
KEYCODE = {
    # chiaki-ng Settings → Keys 를 전부 일반 글자 키로 바꿔 둔 기준
    # (Return·Backspace·방향키 등은 chiaki 메뉴와 Mac이 가로챌 수 있어서 쓰지 않음)
    'cross': 38, 'circle': 40, 'square': 32, 'triangle': 34,    # J K U I
    'up': 16, 'down': 4, 'left': 5, 'right': 45,                # Y H G N
    'l2': 18, 'l1': 19, 'r1': 20, 'r2': 21,                     # 1 2 3 4
    'l3': 23, 'r3': 22,                                         # 5 6
    'options': 31, 'touchpad': 17,                              # O T
    # 스틱 (chiaki는 키를 누르는 동안 해당 방향 끝까지 기울인 것으로 보낸다)
    'ls_yp': 13, 'ls_yn': 1, 'ls_xn': 0, 'ls_xp': 2,            # W S A D
    'rs_yp': 15, 'rs_yn': 9, 'rs_xn': 12, 'rs_xp': 14,          # R V Q E
}


class NotFocused(Exception):
    """chiaki가 맨 앞 창이 아니다: HID 이벤트가 다른 앱으로 새어 나가므로 멈춘다."""


def frontmost_pid():
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return app.processIdentifier() if app else None


def key(name, down, pid=None):
    # 누름은 chiaki가 맨 앞일 때만 보낸다. 떼기는 눌린 키가 남지 않도록 항상 보낸다.
    if down and pid is not None and frontmost_pid() != pid:
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        raise NotFocused(f'{name} 누르기 직전, 맨 앞 앱: {app.localizedName() if app else None}')
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateKeyboardEvent(None, KEYCODE[name], down))


HOLD = 0.05   # 누르고 있는 시간: 너무 짧으면 chiaki가 상태 전송 사이에 놓칠 수 있다
GAP = 0.05    # 버튼 사이 간격


def chiaki_pid():
    for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID):
        if 'chiaki' in str(w.get('kCGWindowOwnerName', '')).lower() and w.get('kCGWindowLayer') == 0:
            return w['kCGWindowOwnerPID']
    return None


def focus(pid, timeout=3.0):
    """chiaki가 맨 앞이 아니면 앞으로 띄운다. 최근 macOS는 activate만으로는 포커스를
    못 뺏어올 때가 있어서 AppleScript activate로 다시 시도하고, 실제로 맨 앞이 될 때까지 기다린다."""
    if frontmost_pid() == pid:
        return
    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    app.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
    deadline = time.time() + timeout
    tried_open = False
    while time.time() < deadline:
        time.sleep(0.1)
        if frontmost_pid() == pid:
            time.sleep(0.15)
            return
        if not tried_open:
            subprocess.run(['osascript', '-e', f'tell application id "{app.bundleIdentifier()}" to activate'], check=False, capture_output=True)
            tried_open = True
    raise NotFocused('chiaki 창을 앞으로 가져오지 못함')


def tap(name):
    code = KEYCODE[name]
    for down in (True, False):
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateKeyboardEvent(None, code, down))
        time.sleep(HOLD if down else GAP)


def press_sequence(pid, names):
    focus(pid)
    # 글자 키(J K U I…)는 한글 입력 상태면 'ㅓㅏㅕㅑ'로 들어가 chiaki가 무시하므로 매번 영문으로 맞춘다
    if current_source() != US:
        select_source(US)
        time.sleep(0.15)
    for n in names:
        tap(n)
