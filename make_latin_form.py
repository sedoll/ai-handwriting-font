"""영문·숫자 작성 양식 PDF를 만듭니다 (Windows 글꼴 사용, 개발자 전용 유틸리티).

이미 생성된 `AI손글씨제작_영문숫자_작성양식.pdf`가 저장소에 포함되어 있으므로
일반 사용자는 이 스크립트를 실행할 필요가 없습니다. 양식을 직접 재생성할 때만
별도로 `pip install PyMuPDF` 후 실행하세요.

칸 배치는 core.py의 _extract_latin_pages()와 맞물려 있으므로 함께 수정해야 합니다.
"""
import pymupdf as fitz

from core import A4_H, A4_W, LATIN, LATIN_BASELINE_MM, MARK_CENTER, MARK_SIZE, MM, UPPER_DIGITS

OUT = "AI손글씨제작_영문숫자_작성양식.pdf"
HANGUL_FONT = r"C:\Windows\Fonts\malgun.ttf"
LABEL_FONT = r"C:\Windows\Fonts\consola.ttf"   # l·I·1, O·0 구분이 잘 되는 글꼴

COLS, ROWS, GAP = 6, 6, 3 * MM
BAND_H, BOX_OFFSET = 9 * MM, 11 * MM
X_HEIGHT_MM = 9                                # 기준선 위 x-높이 안내선

INK = (0.07, 0.09, 0.07)
BAND = (0.949, 0.933, 0.902)
BORDER = (0.741, 0.714, 0.667)
GUIDE = (0.906, 0.886, 0.851)
RED = (0.91, 0.25, 0.2)
MUTED = (0.39, 0.42, 0.39)


def marker(page, cx, cy):
    r = MARK_SIZE / 2
    page.draw_rect(fitz.Rect(cx - r, cy - r, cx + r, cy + r), color=None, fill=(0, 0, 0))
    page.draw_rect(fitz.Rect(cx - 3.3, cy - 3.3, cx + 3.3, cy + 3.3), color=None, fill=(1, 1, 1))


def draw_page(doc, chars, number):
    page = doc.new_page(width=A4_W, height=A4_H)
    W, H = page.rect.width, page.rect.height
    page.insert_font(fontname="ko", fontfile=HANGUL_FONT)
    page.insert_font(fontname="la", fontfile=LABEL_FONT)
    c = MARK_CENTER
    for x, y in ((c, c), (W - c, c), (c, H - c), (W - c, H - c)):
        marker(page, x, y)
    page.insert_text((48, 46), "AI 손글씨 제작 — 영문·숫자 학습 양식", fontname="ko", fontsize=14, color=INK)
    page.insert_text((W - 118, 46), f"LATIN {number:02d} / 02", fontname="la", fontsize=10, color=RED)

    left, right, top, bottom = 16 * MM, W - 16 * MM, 27 * MM, H - 18 * MM
    cw = (right - left - GAP * (COLS - 1)) / COLS
    ch = (bottom - top - GAP * (ROWS - 1)) / ROWS
    for j, c in enumerate(chars):
        row, col = divmod(j, COLS)
        x, y = left + col * (cw + GAP), top + row * (ch + GAP)
        page.draw_rect(fitz.Rect(x, y, x + cw, y + BAND_H), color=None, fill=BAND)
        page.insert_text((x + cw / 2 - 6, y + BAND_H - 7), c, fontname="la", fontsize=19, color=INK)
        page.draw_rect(fitz.Rect(x, y + BOX_OFFSET, x + cw, y + ch), color=BORDER, width=0.8)
        baseline = y + BOX_OFFSET + (LATIN_BASELINE_MM + 2) * MM
        page.draw_line((x + 4, baseline), (x + cw - 4, baseline), color=GUIDE, width=0.6)
        x_height = baseline - X_HEIGHT_MM * MM
        page.draw_line((x + 4, x_height), (x + cw - 4, x_height), color=GUIDE, width=0.35, dashes="[2 2] 0")
    page.insert_text((48, H - 28),
                     "회색 실선이 기준선, 점선이 소문자 높이입니다. g j p q y 꼬리는 기준선 아래로 내려 쓰세요.",
                     fontname="ko", fontsize=8, color=MUTED)


def main():
    doc = fitz.open()
    draw_page(doc, UPPER_DIGITS, 1)
    draw_page(doc, LATIN[36:], 2)
    doc.subset_fonts()
    doc.save(OUT, garbage=4, deflate=True)
    print("saved", OUT)


if __name__ == "__main__":
    main()
