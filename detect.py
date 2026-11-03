"""조불 버튼 줄 인식.

chiaki 창 캡처(2036px 폭 기준으로 정규화)에서 화면 아래쪽의 흰 원을 찾고,
원 안의 검은 기호를 템플릿과 비교해 △○×□ 순서를 돌려준다.
"""
import os

import cv2
import numpy as np

REF_W, REF_H = 2036, 1542         # 템플릿을 뽑은 캡처 크기 (1018x771pt 창, 레티나 2x)
ROI = (1080, 1260, 400, 1640)     # y0, y1, x0, x1 (기준 캡처 좌표)
TITLE_PT = 28                     # macOS 창 제목 표시줄 높이
CIRCLE_AREA = (2800, 4800)        # 흰 원 하나의 면적 범위
GLYPH = 48                        # 기호 비교 해상도
NAMES = ('cross', 'circle', 'triangle', 'square')
TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')


def video_rect(w, h, scale):
    """창 캡처(w x h px, 레티나 배율 scale)에서 16:9 게임 화면이 들어간 영역. chiaki는 비율을 지켜 가운데에 그린다."""
    top = TITLE_PT * scale
    cw, ch = w, h - top
    vw, vh = min(cw, ch * 16 / 9), min(ch, cw * 9 / 16)
    return (cw - vw) / 2, top + (ch - vh) / 2, vw, vh


def normalize(frame):
    """창 크기가 달라도 게임 화면을 기준 캡처와 같은 위치·크기로 옮겨 놓는다."""
    h, w = frame.shape[:2]
    if (w, h) == (REF_W, REF_H):
        return frame
    x, y, vw, vh = video_rect(w, h, 2)
    rx, ry, rw, rh = video_rect(REF_W, REF_H, 2)
    video = frame[round(y):round(y + vh), round(x):round(x + vw)]
    canvas = np.zeros((REF_H, REF_W, 3), np.uint8)
    canvas[round(ry):round(ry) + round(rh), round(rx):round(rx) + round(rw)] = \
        cv2.resize(video, (round(rw), round(rh)))
    return canvas


def find_circles(frame):
    """아직 안 눌린(흰색) 버튼 원들의 바운딩 박스를 왼쪽부터 정렬해서 반환."""
    y0, y1, x0, x1 = ROI
    roi = frame[y0:y1, x0:x1]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = ((hsv[:, :, 2] > 215) & (hsv[:, :, 1] < 40)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if CIRCLE_AREA[0] <= cv2.contourArea(c) <= CIRCLE_AREA[1] and 0.8 < w / h < 1.25:
            boxes.append((x + x0, y + y0, w, h))
    boxes.sort()
    # 버튼 줄은 한 줄로 나란하다: y가 크게 어긋난 건 배경 잡음으로 버린다
    if boxes:
        ymed = np.median([b[1] for b in boxes])
        boxes = [b for b in boxes if abs(b[1] - ymed) < 15]
    return boxes


def glyph_mask(frame, box):
    """원 안쪽의 검은 기호만 이진화해서 GLYPH x GLYPH로."""
    x, y, w, h = box
    pad = int(w * 0.12)
    crop = cv2.cvtColor(frame[y + pad:y + h - pad, x + pad:x + w - pad], cv2.COLOR_BGR2GRAY)
    crop = cv2.resize(crop, (GLYPH, GLYPH))
    return (crop < 110).astype(np.uint8)


_templates = None


def templates():
    global _templates
    if _templates is None:
        _templates = {n: np.load(os.path.join(TEMPLATE_DIR, n + '.npy')) for n in NAMES}
    return _templates


def classify(mask):
    """IoU가 가장 높은 기호 이름과 점수."""
    best, score = None, -1.0
    for name, t in templates().items():
        inter = np.logical_and(mask, t).sum()
        union = np.logical_or(mask, t).sum() or 1
        iou = inter / union
        if iou > score:
            best, score = name, iou
    return best, score


def is_complete(boxes):
    """버튼 줄이 다 나타났는지. 줄은 화면 가운데 정렬이고 간격이 일정하다.
    나타나는 도중(오른쪽부터 하나씩 뜸)이나 일부만 눌린 상태는 중심이 어긋난다."""
    if len(boxes) < 2:
        return False
    centers = [x + w / 2 for x, _, w, _ in boxes]
    if abs(np.mean(centers) - REF_W / 2) > 25:
        return False
    gaps = np.diff(centers)
    return gaps.max() - gaps.min() < 12


def read_row(frame):
    """프레임에서 흰 버튼 줄을 읽는다. ([(name, score), ...] 왼쪽부터, 완성 여부)."""
    frame = normalize(frame)
    boxes = find_circles(frame)
    return [classify(glyph_mask(frame, b)) for b in boxes], is_complete(boxes)
