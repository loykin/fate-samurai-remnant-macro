"""조불 자동 반복 (PS5 Remote Play 직접 연결, chiaki 필요 없음).

  uv run python -u auto.py                      # 패널에서 골라서 시작
  uv run python -u auto.py --plan 땅=3,왕=2     # 바로 시작 (마음가짐: 땅 물 불 바람 왕)

창 위쪽 패널에서 마음가짐별로 만들 개수를 고르고 [시작]을 누르면, 땅→물→불→바람→왕 순서로
마음가짐 선택 → 시작 확인 → 버튼 줄 3라운드 자동 입력 → 결과 확인을 개수만큼 반복한다.
최대 개수는 메뉴 화면에서 읽은 재료 수로 계산한다 (땅·물·불·바람은 참피나무재, 왕은 섬잣나무재).
게임 화면이 예상한 상태가 아니면 버튼을 누르지 않고 멈춘다. 창에서 Q를 누르면 종료.
"""
import re
import threading
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import detect
from ocr import read_text
from ps5view import Client

MINDS = ('땅', '물', '불', '바람', '왕')
ROUND_N = ((3, 3, 4), (3, 3, 4), (4, 4, 5), (4, 4, 5), (6, 6, 6))   # 마음가짐별 라운드 버튼 개수
ROW_Y = (200, 277, 354, 431, 508)     # 메뉴 각 줄의 세로 중심 (1280x720 기준)
SYMBOL = {'cross': '×', 'circle': '○', 'triangle': '△', 'square': '□'}
MIN_SCORE = 0.75     # 기호 인식 신뢰도 하한
DELAY = 0.3          # 줄이 다 뜬 뒤 입력까지 (등장 연출 중 입력은 게임이 받지 않음)
GAP = 0.05           # 버튼 사이 간격
PANEL_H = 170
FONT = ImageFont.truetype('/System/Library/Fonts/AppleSDGothicNeo.ttc', 24)
FONT_S = ImageFont.truetype('/System/Library/Fonts/AppleSDGothicNeo.ttc', 19)


def ocr(img, y0, y1, x0, x1, fx=1.5):
    roi = cv2.resize(img[y0:y1, x0:x1], None, fx=fx, fy=fx)
    return ' '.join(read_text(cv2.imencode('.png', roi)[1].tobytes()))


# ------------------------------------------------------------ 화면 판정 (1280x720 프레임 기준)
def menu_visible(img):
    return '마음가짐' in ocr(img, 95, 140, 170, 530) and not confirm_visible(img)


def confirm_visible(img):
    return '시작하시' in ocr(img, 280, 340, 400, 880)


def result_visible(img):
    return '결정' in ocr(img, 660, 720, 1100, 1280, 2).replace(' ', '')


def result_name(img):
    return ocr(img, 505, 560, 380, 900)


def cursor_row(img):
    """선택된 줄은 배경이 밝다 (선택 약 220, 나머지 약 30)."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    v = [g[y - 20:y + 20, 120:560].mean() for y in ROW_Y]
    i = int(np.argmax(v))
    return i if v[i] > 150 else None


def read_counts(img):
    """메뉴의 각 줄 '필요/보유' (예: 1/42). 못 읽은 줄은 None."""
    out = []
    for y in ROW_Y:
        m = re.search(r'(\d+)\s*/\s*(\d+)', ocr(img, y - 35, y + 35, 450, 615, 2))
        out.append((int(m.group(1)), int(m.group(2))) if m else None)
    return out


def normalize_video(frame):
    """16:9 화면 전체를 detect.py 기준 캡처(chiaki 창) 안의 게임 화면 위치로 옮긴다."""
    rx, ry, rw, rh = detect.video_rect(detect.REF_W, detect.REF_H, 2)
    canvas = np.zeros((detect.REF_H, detect.REF_W, 3), np.uint8)
    canvas[round(ry):round(ry) + round(rh), round(rx):round(rx) + round(rw)] = \
        cv2.resize(frame, (round(rw), round(rh)))
    return canvas


# ------------------------------------------------------------ 자동 반복
class Auto:
    def __init__(self, c):
        self.c = c
        self.plan = [0] * 5            # 마음가짐별 만들 개수
        self.counts = [None] * 5       # 메뉴에서 읽은 (필요, 보유)
        self.running = False
        self.stop_flag = threading.Event()
        self.mind = 0                  # 지금 만드는 마음가짐
        self.done = 0
        self.target = 0
        self.tally = {}
        self.status = '마음가짐별 개수를 고르고 [시작]'

    def group(self, i):
        """같은 재료를 쓰는 마음가짐들 (땅·물·불·바람은 참피나무재, 왕은 섬잣나무재)."""
        return (4,) if i == 4 else (0, 1, 2, 3)

    def max_for(self, i):
        """다른 마음가짐에 이미 배정한 재료를 빼고, i에 더 배정할 수 있는 최대 개수."""
        cn = self.counts[i]
        if not cn or not cn[0]:
            return 0
        used = sum(self.plan[j] * (self.counts[j][0] if self.counts[j] else 1)
                   for j in self.group(i) if j != i)
        return max(0, (cn[1] - used) // cn[0])

    def set_plan(self, i, n):
        self.plan[i] = max(0, min(n, self.max_for(i)))

    def frame(self):
        img = self.c.frame()
        while img is None:
            time.sleep(0.1)
            img = self.c.frame()
        return img

    def wait_for(self, check, timeout):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout and not self.stop_flag.is_set():
            img = self.frame()
            if check(img):
                return img
            time.sleep(0.2)
        return None

    def refresh(self):
        img = self.frame()
        if menu_visible(img):
            self.counts = read_counts(img)
            for i in range(5):               # 재료가 줄었으면 배정도 줄인다
                self.set_plan(i, self.plan[i])

    def start(self):
        if self.running or not sum(self.plan):
            return
        self.stop_flag.clear()
        self.running, self.done, self.target, self.tally = True, 0, sum(self.plan), {}
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            for i in range(5):
                self.mind = i
                while self.plan[i] > 0 and not self.stop_flag.is_set():
                    why = self.craft_once()
                    if why:
                        self.status = f'멈춤: {why}'
                        return
                    self.done += 1
                    self.plan[i] -= 1
            self.status = '정지함' if self.stop_flag.is_set() else f'{self.done}개 완료'
        finally:
            self.running = False
            self.refresh()              # 끝난 뒤 남은 재료 수를 다시 읽는다

    def craft_once(self):
        c = self.c
        tag = f'{MINDS[self.mind]} (남은 {self.plan[self.mind]})'
        self.status = f'{tag}: 메뉴 확인'
        img = self.wait_for(menu_visible, 20)
        if img is None:
            return '마음가짐 선택 화면이 아니에요'
        self.counts = read_counts(img)
        cn = self.counts[self.mind]
        if not cn or cn[1] < cn[0]:
            return f'{MINDS[self.mind]} 재료가 부족해요'
        for _ in range(8):                  # 고른 마음가짐 줄로 커서를 옮긴다
            row = cursor_row(img)
            if row == self.mind:
                break
            if row is None:
                return '메뉴 커서를 못 찾았어요'
            c.button('down' if row < self.mind else 'up')
            time.sleep(0.5)
            img = self.frame()
        else:
            return '커서를 옮기지 못했어요'
        c.button('cross')
        if self.wait_for(confirm_visible, 5) is None:
            return '시작 확인창이 안 떴어요'
        c.button('cross')                   # '예' (기본 선택)
        self.status = f'{tag}: 조불 중'
        fired, rounds, t0, last = None, 0, time.monotonic(), None
        while time.monotonic() - t0 < 60 and not self.stop_flag.is_set():
            img = self.frame()
            row, complete = detect.read_row(normalize_video(img))
            if not row:
                fired = None
                # 글자 읽기는 느려서 버튼 줄이 없을 때만 결과 화면인지 본다
                if rounds and result_visible(img):
                    break
                continue
            names = [n for n, _ in row]
            # 줄이 나타나는 도중에는 가운데 몇 개만 먼저 하얗게 잡혀서 '가운데 정렬·같은 간격'만으로는
            # 다 뜬 줄로 착각한다(6개 중 가운데 2개 등). 이번 라운드 개수만큼 보이고,
            # 같은 줄을 두 번 연속으로 읽었을 때만 누른다.
            want = ROUND_N[self.mind][min(rounds, 2)]
            good = complete and min(s for _, s in row) >= MIN_SCORE
            if not good or names != (last or [None])[0]:
                last = (names, time.monotonic()) if good else None
                continue
            # 개수가 예상과 다르면(게임 쪽 개수가 바뀐 경우 대비) 1.2초 동안 그대로일 때만 누른다
            if names == fired or (len(names) != want and time.monotonic() - last[1] < 1.2):
                continue
            time.sleep(DELAY)
            for n in names:
                c.button(n)
                time.sleep(GAP)
            rounds += 1
            fired = names
            self.status = f'{tag}: {rounds}라운드 {"".join(SYMBOL[n] for n in names)}'
        img = self.wait_for(result_visible, 20)
        if img is None:
            return '결과 화면이 안 떴어요'
        name = result_name(img)
        grade = re.split(r'[·•・]', name)[-1].strip()      # '비사문천상·극상품' → '극상품'
        self.tally[grade] = self.tally.get(grade, 0) + 1
        print(f'{self.done + 1}/{self.target} {MINDS[self.mind]}: {name}', flush=True)
        c.button('cross')
        if self.wait_for(menu_visible, 20) is None:
            return '결과 뒤 메뉴로 돌아오지 않았어요'
        return None


# ------------------------------------------------------------ 위쪽 패널
class Panel:
    COL_W = 251          # 5칸 x 251 = 1255px (1280px 화면 안에 들어가게)

    def __init__(self, auto):
        self.a = auto
        self.buttons = []

    def draw(self, img):
        a = self.a
        h, w = img.shape[:2]
        pil = Image.new('RGB', (w, PANEL_H), (24, 20, 18))
        d = ImageDraw.Draw(pil)
        self.buttons = []

        def button(x, y, bw, label, action, on=False, enabled=True, bh=36):
            fill = (214, 170, 80) if on else ((60, 52, 46) if enabled else (40, 36, 33))
            d.rounded_rectangle((x, y, x + bw, y + bh), 8, fill=fill)
            tw = d.textlength(label, font=FONT_S)
            d.text((x + (bw - tw) / 2, y + (bh - 22) / 2), label, font=FONT_S,
                   fill=(20, 16, 12) if on else ((235, 225, 210) if enabled else (110, 100, 90)))
            if enabled:
                self.buttons.append(((x, y, x + bw, y + bh), action))

        idle = not a.running
        # 1줄: 재료와 남는 개수
        def left(group):
            cn = a.counts[group[0]]
            if not cn:
                return None
            return cn[1] - sum(a.plan[j] * (a.counts[j][0] if a.counts[j] else 1) for j in group)
        texts = []
        if a.counts[0]:
            texts.append(f'참피나무재 {a.counts[0][1]}개 (배정 후 {left((0, 1, 2, 3))}개 남음, 땅·물·불·바람 공용)')
        if a.counts[4]:
            texts.append(f'섬잣나무재 {a.counts[4][1]}개 (배정 후 {left((4,))}개 남음, 왕 전용)')
        d.text((14, 12), '   '.join(texts) or '재료: 조불 메뉴 화면에서 [새로고침]', font=FONT_S, fill=(200, 190, 170))
        button(w - 250, 6, 110, '새로고침', ('refresh',), enabled=idle)
        if idle:
            button(w - 132, 6, 120, f'시작 ({sum(a.plan)}개)', ('start',), on=True, enabled=sum(a.plan) > 0)
        else:
            button(w - 132, 6, 120, '정지', ('stop',))

        # 2~3줄: 마음가짐별 개수
        for i, m in enumerate(MINDS):
            x = 12 + i * self.COL_W
            now = a.running and a.mind == i
            right = x + self.COL_W - 8
            d.rounded_rectangle((x, 50, right, 136), 10, fill=(56, 44, 26) if now else (34, 30, 27))
            d.text((x + 12, 56), m, font=FONT, fill=(214, 170, 80) if i == 4 else (235, 225, 210))
            d.text((x + 76, 56), f'{a.plan[i]}개', font=FONT, fill=(255, 255, 255))
            mx = f'최대 {a.max_for(i)}'
            d.text((right - 12 - d.textlength(mx, font=FONT_S), 62), mx, font=FONT_S, fill=(150, 140, 125))
            bx = x + 8
            for label, act, bw in (('-', ('add', i, -1), 38), ('+', ('add', i, 1), 38),
                                   ('+10', ('add', i, 10), 50), ('최대', ('max', i), 54), ('0', ('zero', i), 34)):
                button(bx, 94, bw, label, act, enabled=idle)
                bx += bw + 4

        tally = '  '.join(f'{k} {v}' for k, v in a.tally.items())
        prog = f'진행 {a.done}/{a.target}  ' if a.target else ''
        d.text((14, 142), prog + a.status + (f'   [{tally}]' if tally else ''), font=FONT_S, fill=(200, 190, 170))
        return np.vstack([cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR), img])

    def click(self, event, x, y, *_):
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        a = self.a
        for (x0, y0, x1, y1), act in self.buttons:
            if x0 <= x <= x1 and y0 <= y <= y1:
                if act[0] == 'add':
                    a.set_plan(act[1], a.plan[act[1]] + act[2])
                elif act[0] == 'max':
                    a.set_plan(act[1], a.max_for(act[1]))
                elif act[0] == 'zero':
                    a.plan[act[1]] = 0
                elif act[0] == 'refresh':
                    threading.Thread(target=a.refresh, daemon=True).start()
                elif act[0] == 'start':
                    a.start()
                elif act[0] == 'stop':
                    a.stop_flag.set()
                return


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', help='바로 시작할 개수, 예: 땅=3,물=2,왕=1 (재료가 모자라면 최대 개수까지)')
    args = ap.parse_args()
    print('PS5 연결 중...')
    for k in range(8):          # 직전 세션이 PS5에서 정리될 때까지 '다른 세션 연결 중'이 잠깐 남는다
        c = Client()
        try:
            c.start()
            break
        except RuntimeError as e:
            if 'Another Remote Play' not in str(e) or k == 7:
                raise
            print('직전 연결이 아직 남아 있어서 5초 뒤 다시 시도')
            time.sleep(5)
    print('연결됨. 창에서 Q를 누르면 종료')
    auto = Auto(c)
    panel = Panel(auto)

    def first():
        if args.plan:
            # 결과 화면에 멈춰 있으면 결정을 눌러 메뉴로 돌아간 뒤 재료를 읽는다
            img = auto.wait_for(lambda im: menu_visible(im) or result_visible(im), 30)
            if img is not None and result_visible(img):
                c.button('cross')
                auto.wait_for(menu_visible, 20)
        auto.refresh()
        if args.plan:
            for part in args.plan.split(','):
                m, n = part.split('=')
                auto.set_plan(MINDS.index(m.strip()), int(n))
            auto.start()
    threading.Thread(target=first, daemon=True).start()
    cv2.namedWindow('Fate 조불')
    cv2.setMouseCallback('Fate 조불', panel.click)
    try:
        while not c.closed.is_set():
            img = c.frame()
            if img is not None:
                cv2.imshow('Fate 조불', panel.draw(img))
            if cv2.waitKey(15) & 0xFF == ord('q'):
                break
    finally:
        auto.stop_flag.set()
        c.close()
        time.sleep(1.0)       # 세션 스레드가 disconnect를 보낼 시간


if __name__ == '__main__':
    main()
