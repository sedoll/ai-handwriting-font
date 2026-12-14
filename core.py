from __future__ import annotations

import gc
import os
import re
import sys
from collections import deque
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from download_model import MODEL_NAME, ensure_model, find_existing_model, resource_root

APP_VERSION = "1.1.1"


def resource_path(name: str) -> Path:
    return resource_root() / name


DMFONT = resource_path("dmfont")

MM = 72 / 25.4
A4_W, A4_H = 595.2756, 841.8898
MARK_CENTER = 10 * MM      # 정렬 마크 중심의 용지 가장자리로부터 거리
MARK_SIZE = 18.14

LEADS = list("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ")
VOWELS = list("ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ")
TAILS = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
SYMBOLS = list(",.?!:;'\"()[]{}<>/\\-_+=*&%#@~^|") + list("₩$€℃·…“”‘’")
UPPER_DIGITS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
LATIN = UPPER_DIGITS + list("abcdefghijklmnopqrstuvwxyz`")

NG_TAIL = 21               # TAILS.index("ㅇ")
RING_ZONE_TOP = 62         # 128px 캔버스에서 받침이 놓이는 영역의 시작 행
RING_MIN_HOLE = 30         # 이보다 작은 빈 공간은 ㅇ의 안쪽으로 보지 않음

INK_LEVEL = 145            # 양식에서 글씨로 볼 밝기
MODEL_LEVEL = 205          # AI 출력에서 글씨로 볼 밝기
UNITS_PER_PIXEL = 8        # 128px 글리프의 1픽셀 = 8 폰트 단위
OUTLINE_TOLERANCE = 2.4    # 외곽선 단순화 허용 오차 (폰트 단위)

CELL_ZOOM = 4              # 기호·영문 칸 렌더링 배율
SYMBOL_BASELINE_PT = 80.55 # 기호 작성 영역 위쪽에서 회색 기준선까지의 거리
LATIN_BASELINE_MM = 18     # 작성 영역 위쪽에서 기준선까지의 거리 (make_latin_form.py와 동일)
LATIN_CAP_HEIGHT = 680     # 대문자 높이를 맞출 폰트 단위 값
CELL_SPECK, CELL_MIN_INK = 8, 40
SIDE_BEARING = 48
# 꼬리가 기준선 아래로 내려가지 않는 글자. 페이지별 실제 기준선을 잴 때 사용.
BASELINE_CHARS = set("ABCDEFGHIKLMNOPRSTUVWXYZ012678acemnorsuvwxz")


class Cancelled(Exception):
    """Raised from a progress callback to stop font generation."""


def _noop_progress(n: int, s: str) -> None:
    pass


def choose_300():
    chosen, seen, i = [], set(), 0
    while len(chosen) < 300:
        l, v, t = (i * 7 + i // 29) % 19, (i * 11 + i // 17) % 21, (i * 13 + i // 23) % 28
        if (l, v, t) not in seen:
            seen.add((l, v, t))
            chosen.append(chr(0xAC00 + l * 588 + v * 28 + t))
        i += 1
    return chosen


def _regions(mask):
    """Yield each 4-connected group of True pixels as a list of (y,x)."""
    h, w = mask.shape
    seen = np.zeros_like(mask, bool)
    for y, x in zip(*np.nonzero(mask)):
        if seen[y, x]:
            continue
        q = deque([(y, x)])
        seen[y, x] = 1
        pts = []
        while q:
            cy, cx = q.popleft()
            pts.append((cy, cx))
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = 1
                    q.append((ny, nx))
        yield pts


def _remove_specks(mask, minimum=7):
    for pts in _regions(mask):
        if len(pts) < minimum:
            for py, px in pts:
                mask[py, px] = 0
    return mask


def _drop_guides(ink, max_thickness):
    """Erase printed guide lines that a high-contrast scan turned black."""
    for axis, length in ((1, ink.shape[1]), (0, ink.shape[0])):
        full = ink.sum(axis) >= 0.9 * length
        i = 0
        while i < len(full):
            if not full[i]:
                i += 1
                continue
            j = i
            while j < len(full) and full[j]:
                j += 1
            if j - i <= max_thickness:
                if axis == 1:
                    ink[i:j] = False
                else:
                    ink[:, i:j] = False
            i = j
    return ink


def _drop_strays(ink):
    """Remove small marks far from the writing so they cannot inflate the crop."""
    parts = sorted(_regions(ink), key=len, reverse=True)
    if len(parts) < 2:
        return ink
    total = sum(map(len, parts))
    covered, top, left, bottom, right = 0, 10**6, 10**6, -1, -1
    body = 0
    for body, pts in enumerate(parts, 1):
        ys = [p[0] for p in pts]
        xs = [p[1] for p in pts]
        top, bottom = min(top, min(ys)), max(bottom, max(ys))
        left, right = min(left, min(xs)), max(right, max(xs))
        covered += len(pts)
        if covered >= 0.8 * total:
            break
    margin = 0.12 * max(ink.shape)
    for pts in parts[body:]:
        if len(pts) >= 0.1 * total:
            continue
        if all(y < top - margin or y > bottom + margin or x < left - margin or x > right + margin for y, x in pts):
            for y, x in pts:
                ink[y, x] = 0
    return ink


def _clean_normalize(arr: np.ndarray, zoom=2.5):
    """Return the 128px model input and how many font units one PDF point became."""
    ink = _drop_strays(_drop_guides(_remove_specks(arr < INK_LEVEL, 18), round(2 * zoom)))
    ys, xs = np.nonzero(ink)
    if len(xs) < 80:
        raise ValueError("비어 있거나 너무 흐린 칸입니다.")
    crop = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    scale = min(106 / crop.shape[1], 106 / crop.shape[0])
    nw, nh = max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale))
    glyph = Image.fromarray(np.where(crop, 0, 255).astype("uint8")).resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("L", (128, 128), 255)
    out.paste(glyph, ((128 - nw) // 2, (128 - nh) // 2))
    return out, scale * UNITS_PER_PIXEL * zoom


def _find_marks(img, zoom, page_width):
    """Locate the four corner marks; return pixel centres TL, TR, BL, BR, or None."""
    h, w = img.shape
    span = int(min(w, h) * 0.16)
    size = MARK_SIZE * zoom * page_width / A4_W
    found = []
    for x0, y0 in ((0, 0), (w - span, 0), (0, h - span), (w - span, h - span)):
        best = None
        for pts in _regions(img[y0:y0 + span, x0:x0 + span] < 128):
            if len(pts) < 0.3 * size * size:
                continue
            arr = np.array(pts)
            y1, x1 = arr.min(0)
            y2, x2 = arr.max(0) + 1
            bh, bw = y2 - y1, x2 - x1
            if not (0.6 * size <= bw <= 1.5 * size and 0.6 * size <= bh <= 1.5 * size) or abs(bw - bh) > 0.25 * max(bw, bh):
                continue
            fill = len(pts) / (bw * bh)
            if not 0.6 <= fill <= 0.97:
                continue
            score = abs(fill - 0.865) + abs(bw - size) / size
            if best is None or score < best[0]:
                best = (score, x0 + (x1 + x2) / 2, y0 + (y1 + y2) / 2)
        if best is None:
            return None
        found.append(best[1:])
    return found


def _render_page_gray(doc: pdfium.PdfDocument, page_index: int, zoom: float):
    """Render a PDF page to an 8-bit grayscale ndarray and return (img, width_pt, height_pt)."""
    page = doc[page_index]
    try:
        W, H = page.get_size()
        bitmap = page.render(scale=zoom, grayscale=True)
        try:
            pil_img = bitmap.to_pil().convert("L")
            img = np.asarray(pil_img, dtype=np.uint8).copy()
        finally:
            bitmap.close()
        return img, float(W), float(H)
    finally:
        page.close()


def _aligned_gray(doc: pdfium.PdfDocument, page_index: int, zoom: float):
    """Render a page and straighten it onto the A4 form using the corner marks.

    Returns (image, width, height) in PDF points. Pages without four readable
    marks, and pages that are already in place, are returned as rendered.
    """
    img, W, H = _render_page_gray(doc, page_index, zoom)
    marks = _find_marks(img, zoom, W)
    if marks is None:
        return img, W, H
    c = MARK_CENTER
    target = [(x * zoom, y * zoom) for x, y in ((c, c), (A4_W - c, c), (c, A4_H - c), (A4_W - c, A4_H - c))]
    drift = max(abs(a - t) for m, g in zip(marks, target) for a, t in zip(m, g))
    if abs(W - A4_W) < 0.5 and abs(H - A4_H) < 0.5 and drift < 1:
        return img, W, H
    A, b = [], []
    for (x, y), (u, v) in zip(target, marks):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        b += [u, v]
    size = (round(A4_W * zoom), round(A4_H * zoom))
    warped = Image.fromarray(img).transform(
        size, Image.Transform.PERSPECTIVE, tuple(np.linalg.solve(A, b)), Image.Resampling.BICUBIC, fillcolor=255
    )
    return np.asarray(warped), A4_W, A4_H


def _form_crops(doc: pdfium.PdfDocument, page_index: int, cols=4, rows=5, gap_mm=5, inset_x_mm=3, zoom=2.5):
    """Return each cell's writing area, row by row."""
    img, W, H = _aligned_gray(doc, page_index, zoom)
    left, right, top, bottom = 16 * MM, W - 16 * MM, H - 27 * MM, 18 * MM
    gap = gap_mm * MM
    cw = (right - left - gap * (cols - 1)) / cols
    ch = (top - bottom - gap * (rows - 1)) / rows
    crops = []
    for j in range(cols * rows):
        row, col = divmod(j, cols)
        x = left + col * (cw + gap)
        y = top - (row + 1) * ch - row * gap
        x0 = (x + inset_x_mm * MM) * zoom
        x1 = (x + cw - inset_x_mm * MM) * zoom
        yt = (H - (y + ch - 11 * MM) + 2 * MM) * zoom
        yb = (H - y - 2 * MM) * zoom
        crops.append(img[int(yt):int(yb), int(x0):int(x1)])
    return crops


def _save_sheet(images, cols, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("L", (cols * 150, (len(images) + cols - 1) // cols * 150), 255)
    for i, im in enumerate(images):
        sheet.paste(im, ((i % cols) * 150 + 11, (i // cols) * 150 + 11))
    sheet.save(path)


def _thumbnail(ink):
    im = Image.fromarray(np.where(ink, 0, 255).astype("uint8"))
    im.thumbnail((128, 128), Image.Resampling.LANCZOS)
    return im


def _extract_hangul_pages(doc: pdfium.PdfDocument, offset: int, preview_dir: Path | None = None, progress=_noop_progress):
    """Extract 300 hangul cells from 15 pages starting at `offset`."""
    chars = choose_300()
    result = []
    scales = []
    for p in range(15):
        progress(1 + (p * 3) // 15, f"한글 300자 추출 중 ({p + 1}/15쪽)")
        for j, crop in enumerate(_form_crops(doc, p + offset)):
            char = chars[p * 20 + j]
            try:
                glyph, scale = _clean_normalize(crop)
            except ValueError as e:
                raise ValueError(f"작성 {p + 1}쪽 {j + 1}번째 칸 '{char}': {e}") from None
            result.append((char, glyph))
            scales.append(scale)
    if preview_dir:
        _save_sheet([im for _, im in result], 10, preview_dir / "300자_추출검수표.png")
    return result, float(np.median(scales))


def extract_pdf(pdf_path: str, preview_dir: Path | None = None, progress=_noop_progress):
    """Return ([(char, 128px image)...], font units per PDF point of the writer's hangul)."""
    doc = pdfium.PdfDocument(pdf_path)
    try:
        if len(doc) not in (15, 16, 17, 18, 19, 20):
            raise ValueError("작성 양식 PDF의 쪽수가 맞지 않습니다. 통합 작성 양식 20쪽(표지 제외 19쪽, 기존 18쪽/16쪽 양식도 호환)이어야 합니다.")
        offset = 1 if len(doc) % 2 == 0 else 0
        return _extract_hangul_pages(doc, offset, preview_dir, progress)
    finally:
        doc.close()


def _extract_symbol_pages(doc: pdfium.PdfDocument, start_page: int, units_per_pt: float, preview_dir: Path | None = None, progress=_noop_progress):
    """Return (char, gray, ink, baseline row, font units per pixel), at the hangul's writing scale."""
    result = []
    unit = units_per_pt / CELL_ZOOM
    baseline = round(SYMBOL_BASELINE_PT * CELL_ZOOM)
    for p in range(2):
        progress(4, f"기호 40개 추출 중 ({p + 1}/2쪽)")
        for j, crop in enumerate(_form_crops(doc, start_page + p, zoom=CELL_ZOOM)):
            char = SYMBOLS[p * 20 + j]
            ink = _remove_specks(crop < INK_LEVEL, CELL_SPECK)
            if ink.sum() < CELL_MIN_INK:
                raise ValueError(f"기호 양식 {p + 1}쪽 {j + 1}번째 칸 '{char}': 비어 있거나 너무 흐린 칸입니다.")
            result.append((char, crop, ink, baseline, unit))
    if preview_dir:
        _save_sheet([_thumbnail(ink) for _, _, ink, _, _ in result], 10, preview_dir / "40개_기호_추출검수표.png")
    return result


def _extract_latin_pages(doc: pdfium.PdfDocument, start_page: int, preview_dir: Path | None = None, progress=_noop_progress):
    """Return (char, gray, ink, baseline row, font units per pixel) for every written cell.

    Letters share one scale so their relative sizes stay as written, and the
    baseline is measured per page so a slightly shifted scan still lines up.
    """
    pages = []
    for p, chars in enumerate((UPPER_DIGITS, LATIN[36:])):
        progress(4, f"영문·숫자 추출 중 ({p + 1}/2쪽)")
        cells = []
        for c, crop in zip(chars, _form_crops(doc, start_page + p, 6, 6, 3, 2, CELL_ZOOM)):
            ink = _remove_specks(crop < INK_LEVEL, CELL_SPECK)
            if ink.sum() >= CELL_MIN_INK:
                rows = np.nonzero(ink.any(1))[0]
                cells.append((c, crop, ink, int(rows[0]), int(rows[-1]) + 1))
        bottoms = [bottom for c, _, _, _, bottom in cells if c in BASELINE_CHARS]
        baseline = int(np.median(bottoms)) if len(bottoms) >= 5 else round(LATIN_BASELINE_MM * MM * CELL_ZOOM)
        pages.append((cells, baseline))
    if not pages[0][0] and not pages[1][0]:
        return []
    caps = [pages[0][1] - top for _, _, _, top, _ in pages[0][0]]
    if not caps:
        raise ValueError("영문·숫자 1쪽(대문자·숫자)에 작성된 글씨를 찾지 못했습니다. 대문자·숫자 페이지를 작성했는지 확인해 주세요.")
    unit = LATIN_CAP_HEIGHT / max(1, float(np.median(caps)))
    result = [(c, crop, ink, baseline, unit) for cells, baseline in pages for c, crop, ink, _, _ in cells]
    if preview_dir:
        _save_sheet([_thumbnail(ink) for _, _, ink, _, _ in result], 10, preview_dir / "영문숫자_추출검수표.png")
    return result


def extract_latin_pdf(pdf_path: str, preview_dir: Path | None = None, progress=_noop_progress):
    doc = pdfium.PdfDocument(pdf_path)
    try:
        if len(doc) != 2:
            raise ValueError("영문·숫자 양식 PDF는 2쪽이어야 합니다.")
        return _extract_latin_pages(doc, 0, preview_dir, progress)
    finally:
        doc.close()


def extract_combined_pdf(pdf_path: str, preview_dir: Path | None = None, progress=_noop_progress):
    doc = pdfium.PdfDocument(pdf_path)
    try:
        n_pages = len(doc)
        if n_pages not in (15, 16, 17, 18, 19, 20):
            raise ValueError("통합 작성 양식은 표지 포함 20쪽(표지 제외 19쪽, 기존 18쪽/16쪽 양식도 호환)이어야 합니다.")
        offset = 1 if n_pages % 2 == 0 else 0
        hangul, units_per_pt = _extract_hangul_pages(doc, offset, preview_dir, progress)
        symbols = _extract_symbol_pages(doc, offset + 15, units_per_pt, preview_dir, progress) if n_pages >= 17 else []
        latin = _extract_latin_pages(doc, offset + 17, preview_dir, progress) if n_pages >= 19 else []
        return hangul, symbols, latin
    finally:
        doc.close()


def _ensure_dmfont_path():
    dmfont_str = str(DMFONT)
    if dmfont_str not in sys.path:
        sys.path.insert(0, dmfont_str)


def require_model() -> Path:
    model_path = find_existing_model()
    if model_path is None:
        raise FileNotFoundError(
            f"AI 모델 파일({MODEL_NAME})이 없습니다. 인터넷에 연결된 상태에서 다시 시도하거나 download_model.py를 실행해 받아 주세요."
        )
    return model_path


def make_model(device="cpu", model_path: Path | None = None):
    import torch

    _ensure_dmfont_path()
    from datasets import kor_decompose as kor
    from models.ma_core import MACore

    path = model_path or require_model()
    m = MACore(
        1, 32, 1,
        comp_enc={"norm": "none", "activ": "relu", "pad_type": "zero", "sa": {"C_qk_ratio": 0.5, "n_heads": 2, "area": False, "ffn_mult": 2}},
        dec={"norm": "IN", "activ": "relu", "pad_type": "zero"},
        n_comps=kor.N_COMPONENTS,
        n_comp_types=3,
        language="kor",
    )
    ck = torch.load(path, map_location="cpu", weights_only=True)
    m.load_state_dict(ck["generator_ema"])
    return m.to(device).eval()


def _generate(samples, dst: Path, progress, device, model_path: Path | None = None):
    import torch

    _ensure_dmfont_path()
    from datasets import kor_decompose as kor

    model = make_model(device, model_path)
    style = lambda n: torch.zeros(n, dtype=torch.long, device=device)
    try:
        with torch.inference_mode():
            for start in range(0, 300, 32):
                batch = samples[start:start + 32]
                x = torch.stack([torch.from_numpy(np.asarray(im).copy()).float().unsqueeze(0).div(127.5).sub(1) for _, im in batch]).to(device)
                comps = torch.tensor([kor.decompose(c) for c, _ in batch], dtype=torch.long, device=device)
                model.encode_write(style(len(batch)), comps, x, reset_dynamic_memory=(start == 0))
                progress(5 + int(min(start + 32, 300) / 300 * 10), "필체 특징 분석")
            chars = [chr(c) for c in range(0xAC00, 0xD7A4)]
            for start in range(0, len(chars), 128):
                batch = chars[start:start + 128]
                comps = torch.tensor([kor.decompose(c) for c in batch], dtype=torch.long, device=device)
                out = model.read_decode(style(len(batch)), comps).clamp(-1, 1).add(1).mul(127.5).byte().cpu().numpy()
                for c, a in zip(batch, out):
                    Image.fromarray(a[0]).save(dst / f"{ord(c):04X}.png")
                progress(15 + int(min(start + 128, len(chars)) / len(chars) * 65), f"한글 생성 {min(start + 128, len(chars)):,}/11,172")
    finally:
        del model
        gc.collect()
        if device == "cuda" and torch.cuda.is_available():
            torch.cuda.empty_cache()


def generate_bitmaps(samples, dst: Path, progress=_noop_progress, model_path: Path | None = None):
    """Generate every syllable, on the GPU when there is one and on the CPU otherwise."""
    import torch

    _ensure_dmfont_path()
    dst.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(min(8, max(1, os.cpu_count() or 1)))
    if torch.cuda.is_available():
        progress(5, f"GPU로 생성합니다: {torch.cuda.get_device_name(0)}")
        try:
            return _generate(samples, dst, progress, "cuda", model_path)
        except RuntimeError:
            torch.cuda.empty_cache()
            gc.collect()
            progress(5, "GPU를 쓸 수 없어 CPU로 다시 진행합니다")
    _generate(samples, dst, progress, "cpu", model_path)


def _has_ring(mask):
    """True if ink encloses a real hole in the final-consonant area."""
    h, w = mask.shape
    for pts in _regions(~mask):
        if len(pts) < RING_MIN_HOLE:
            continue
        if any(y in (0, h - 1) or x in (0, w - 1) for y, x in pts):
            continue
        if sum(y for y, _ in pts) / len(pts) >= RING_ZONE_TOP:
            return True
    return False


def _grow(mask):
    out = mask.copy()
    out[1:] |= mask[:-1]
    out[:-1] |= mask[1:]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def _close_ring(gray, mask):
    """Close a broken ㅇ final consonant.

    The model usually draws the whole ring, but the part that comes out faint
    falls off the fixed threshold. First recover that faint ink, then bridge
    whatever gap is left. Only the final-consonant area is ever touched.
    """
    if _has_ring(mask):
        return mask
    zone = np.zeros_like(mask)
    zone[RING_ZONE_TOP:] = True
    for threshold in (215, 225, 235, 245, 252):
        candidate = _remove_specks(mask | (zone & (gray < threshold)))
        if _has_ring(candidate):
            return candidate
    grown = mask
    for radius in range(1, 6):
        grown = _grow(grown)
        closed = grown
        for _ in range(radius):
            closed = ~_grow(~closed)
        candidate = mask | (closed & zone)
        if _has_ring(candidate):
            return candidate
    return mask


# 칸의 네 모서리(왼위=8, 오른위=4, 오른아래=2, 왼아래=1) 중 잉크인 조합별로, 잉크를
# 오른쪽에 두고 지나가는 선분(시작 변 → 끝 변). 변: 0=위, 1=오른쪽, 2=아래, 3=왼쪽.
_SEGMENTS = {
    1: [(3, 2)], 2: [(2, 1)], 3: [(3, 1)], 4: [(1, 0)], 5: [(3, 0), (1, 2)], 6: [(2, 0)], 7: [(3, 0)],
    8: [(0, 3)], 9: [(0, 2)], 10: [(0, 1), (2, 3)], 11: [(0, 1)], 12: [(1, 3)], 13: [(1, 2)], 14: [(2, 3)],
}


def _trace(field, level):
    """Marching squares over pixel centres; yields closed loops with ink on the right."""
    f = np.pad(field, 1, constant_values=255.0)
    inside = f < level
    case = inside[:-1, :-1] * 8 + inside[:-1, 1:] * 4 + inside[1:, 1:] * 2 + inside[1:, :-1]
    links = {}
    for r, c, kind in zip(*np.nonzero((case > 0) & (case < 15)), case[(case > 0) & (case < 15)]):
        r, c = int(r), int(c)
        edges = (("h", r, c), ("v", r, c + 1), ("h", r + 1, c), ("v", r, c))
        for a, b in _SEGMENTS[int(kind)]:
            links[edges[a]] = edges[b]
    height = field.shape[0]

    def point(edge):
        axis, r, c = edge
        v0 = f[r, c]
        v1 = f[r, c + 1] if axis == "h" else f[r + 1, c]
        t = (level - v0) / (v1 - v0) if v1 != v0 else 0.5
        col, row = (c + t, r) if axis == "h" else (c, r + t)
        return col - 0.5, height - (row - 0.5)

    while links:
        start, edge = links.popitem()
        loop = [point(start)]
        while edge != start:
            loop.append(point(edge))
            edge = links.pop(edge)
        yield np.array(loop)


def _simplify(loop, tolerance):
    """Douglas-Peucker for a closed loop."""
    n = len(loop)
    keep = np.zeros(n, bool)
    keep[0] = True
    far = int(np.hypot(*(loop - loop[0]).T).argmax())
    keep[far] = True
    stack = [(0, far), (far, n)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        p = loop[a]
        seg = loop[b % n] - p
        length = float(np.hypot(*seg))
        rel = loop[a + 1:b] - p
        d = np.abs(rel[:, 0] * seg[1] - rel[:, 1] * seg[0]) / length if length else np.hypot(*rel.T)
        i = int(d.argmax())
        if d[i] > tolerance:
            i += a + 1
            keep[i] = True
            stack += [(a, i), (i, b)]
    return loop[keep]


def _outline(gray, mask, unit=UNITS_PER_PIXEL, rows_below_baseline=13, x_origin=0, level=MODEL_LEVEL):
    """Build a smooth TrueType outline following the gray levels around the mask."""
    gray = gray.astype(float)
    field = np.where(mask, np.minimum(gray, level - 1), np.maximum(gray, level + 1))
    field[mask & (gray >= level)] = level - 100     # 복구로 추가된 획이 실제 두께를 갖도록
    pen = TTGlyphPen(None)
    for loop in _trace(field, level):
        pts = _simplify(loop, OUTLINE_TOLERANCE / unit)
        if len(pts) < 3:
            continue
        out = []
        for x, y in pts:
            p = (round((x - x_origin) * unit), round((y - rows_below_baseline) * unit))
            if not out or out[-1] != p:
                out.append(p)
        if len(out) >= 2 and out[0] == out[-1]:
            out.pop()
        if len(out) < 3:
            continue
        pen.qCurveTo(*out, None)
        pen.closePath()
    return pen.glyph()


def _glyph(path, ng_tail=False):
    gray = np.asarray(Image.open(path).convert("L"))
    mask = _remove_specks(gray < MODEL_LEVEL)
    return _outline(gray, _close_ring(gray, mask) if ng_tail else mask)


def _proportional(gray, mask, unit, rows_below_baseline):
    """Outline a form cell with its advance fitted to the ink instead of a full-width cell."""
    cols = np.nonzero(mask.any(0))[0]
    if not len(cols):
        return TTGlyphPen(None).glyph(), 512
    width = (int(cols[-1]) - int(cols[0]) + 1) * unit
    return _outline(gray, mask, unit, rows_below_baseline, int(cols[0]) - SIDE_BEARING / unit, INK_LEVEL), round(width + 2 * SIDE_BEARING)


def check_output(path):
    """Fail before the long generation if the TTF cannot be written."""
    p = Path(path)
    existed = p.exists()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "ab"):
            pass
    except OSError as e:
        raise ValueError(f"TTF를 저장할 수 없습니다. 폰트가 사용 중이거나 폴더 권한이 없는지 확인해 주세요.\n{p}") from e
    if not existed:
        p.unlink()


def build_ttf(bitmap_dir: Path, out_path: str, family: str, symbols=None, progress=_noop_progress, latin=None):
    symbols = symbols or []
    latin = latin or []
    cells = symbols + latin
    extra_names = [f"uni{ord(c):04X}" for c, *_ in cells]
    blank = TTGlyphPen(None).glyph()
    order = [".notdef", "space"] + extra_names + [f"uni{c:04X}" for c in range(0xAC00, 0xD7A4)]
    glyphs = {".notdef": blank, "space": blank}
    advances = {".notdef": 1024, "space": 340 if latin else 512}
    extra_cmap = {}
    ascent, descent = 920, 104
    for c, gray, ink, baseline, unit in cells:
        name = f"uni{ord(c):04X}"
        glyphs[name], advances[name] = _proportional(gray, ink, unit, ink.shape[0] - baseline)
        extra_cmap[ord(c)] = name
        rows = np.nonzero(ink.any(1))[0]
        if len(rows):
            ascent = max(ascent, int(np.ceil((baseline - int(rows[0])) * unit)))
            descent = max(descent, int(np.ceil((int(rows[-1]) + 1 - baseline) * unit)))
    for i, cp in enumerate(range(0xAC00, 0xD7A4), 1):
        name = f"uni{cp:04X}"
        glyphs[name] = _glyph(bitmap_dir / f"{cp:04X}.png", (cp - 0xAC00) % 28 == NG_TAIL)
        advances[name] = 1024
        if i % 250 == 0:
            progress(80 + int(i / 11172 * 19), f"폰트 외곽선 {i:,}/11,172")
    safe = re.sub(r"[^A-Za-z0-9]", "", family)
    if len(safe) < 3:
        safe = "MyHandwritingAI"
    fb = FontBuilder(1024, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({32: "space", **extra_cmap, **{c: f"uni{c:04X}" for c in range(0xAC00, 0xD7A4)}})
    fb.setupGlyf(glyphs)
    glyf = fb.font["glyf"]
    # 렌더러는 hmtx의 왼쪽 여백(LSB)으로 글리프 위치를 정하므로 실제 xMin과 같아야 합니다.
    fb.setupHorizontalMetrics({n: (a, getattr(glyf[n], "xMin", 0) or 0) for n, a in advances.items()})
    fb.setupHorizontalHeader(ascent=ascent, descent=-descent)
    fb.setupNameTable({
        "familyName": family,
        "styleName": "Regular",
        "fullName": family,
        "psName": safe + "-Regular",
        "uniqueFontIdentifier": safe + "-1.0",
        "version": "Version 1.000",
    })
    # 한글(HWP) 등 한국어 로캘 프로그램이 폰트 이름을 정상 인식하도록 한국어(0x0412) name 레코드 추가
    name_tbl = fb.font["name"]
    for nid, val in ((1, family), (2, "Regular"), (4, family), (6, safe + "-Regular")):
        name_tbl.setName(val, nid, 3, 1, 0x0412)
    # 한글(HWP) 등에서 한글 지원 폰트로 분류하도록 Korean Wansung 코드페이지(비트 19, 0x00080000) + Latin 1(0x00000001) 설정
    fb.setupOS2(
        sTypoAscender=ascent,
        sTypoDescender=-descent,
        usWinAscent=ascent,
        usWinDescent=descent,
        fsSelection=0x0040,
        ulCodePageRange1=0x00080001,
        achVendID="AIHF",
    )
    fb.setupPost()
    fb.setupMaxp()
    temp = f"{out_path}.tmp"
    try:
        fb.save(temp)
        os.replace(temp, out_path)
    except Exception:
        Path(temp).unlink(missing_ok=True)
        raise
    progress(100, "완료")


def preview_folder(out_path) -> Path:
    p = Path(out_path)
    return p.with_name(p.stem + "_검수")


def run_all(pdf_path, out_path, family, work: Path, progress=_noop_progress, latin_pdf=None):
    check_output(out_path)
    model_path = find_existing_model()
    if model_path is None:
        model_path = ensure_model(progress=lambda pct, msg: progress(min(4, pct // 25), msg))
    preview = preview_folder(out_path)
    progress(1, "통합 PDF에서 글씨 추출 중")
    samples, symbols, latin = extract_combined_pdf(pdf_path, preview, progress)
    if latin_pdf:
        latin = extract_latin_pdf(latin_pdf, preview, progress)
    progress(5, "AI 모델 불러오기")
    glyph_dir = work / "glyphs"
    generate_bitmaps(samples, glyph_dir, progress, model_path)
    build_ttf(glyph_dir, out_path, family, symbols, progress, latin)
