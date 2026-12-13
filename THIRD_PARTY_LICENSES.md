# Third-Party Licenses & Notices

This project includes or depends on the following third-party open-source software and pretrained model weights. When redistributing source or binary builds of this software, retain `LICENSE`, `THIRD_PARTY_LICENSES.md`, `dmfont/LICENSE`, and `dmfont/NOTICE` (plus `LicenseRef-PdfiumThirdParty.txt` bundled inside `pypdfium2_raw` for binary distributions).

---

## 1. Included Source Code

### DM-Font (Inference-only subset in `dmfont/`)
- **Source**: https://github.com/clovaai/dmfont
- **Copyright**: Copyright (c) 2020-present NAVER Corp.
- **License**: MIT License
- **Files**: `dmfont/LICENSE`, `dmfont/NOTICE`
- **Notes**: Only the MIT-licensed Korean inference modules (`models/` and `datasets/kor_decompose.py`) are included. Upstream training/evaluation scripts, `weights_init` (adopted from NVlabs/FUNIT under CC BY-NC-SA 4.0), and `ssim.py` (`pytorch-msssim`) are **not** included in this repository or its binary releases.

---

## 2. Runtime Dependencies

| Package | License | Project URL |
|---|---|---|
| **PyTorch** (`torch`) | BSD-3-Clause | https://github.com/pytorch/pytorch |
| **pypdfium2** / **PDFium** | Apache-2.0 or BSD-3-Clause (PDFium: BSD-3-Clause + third-party notices) | https://github.com/pypdfium2-team/pypdfium2 |
| **fontTools** (`fonttools`) | MIT License | https://github.com/fonttools/fonttools |
| **Pillow** | MIT-CMU (Historical Permission Notice and Disclaimer) | https://github.com/python-pillow/Pillow |
| **NumPy** (`numpy`) | BSD-3-Clause | https://github.com/numpy/numpy |

> **Build-only tool**: **PyInstaller** (GPL-2.0-or-later with Bootloader Exception — the bootloader exception permits building and distributing executables under any license, including MIT and commercial software).
>
> **Developer-only utility**: `make_latin_form.py` (not used at runtime and not bundled in releases) optionally imports `PyMuPDF` (AGPL-3.0 / commercial) only if you regenerate the blank Latin PDF form from scratch.

---

## 3. External Pretrained Model Checkpoint (Downloaded at First Run)

### `korean-handwriting.pth`
- **Source**: https://github.com/clovaai/dmfont/releases/tag/v1.0.0
- **Distribution**: Not bundled in this git repository or default GitHub Releases; downloaded directly from `clovaai/dmfont` on first execution and verified via `MODEL_SHA256.txt`.
- **License / Provenance Notes**:
  - The `clovaai/dmfont` repository is MIT-licensed, though the release asset `korean-handwriting.pth` does not carry a separate standalone model license file.
  - Upstream training code (`dmfont/train.py`) used `weights_init` from NVlabs/FUNIT (CC BY-NC-SA 4.0) during model weight initialization.
  - Per `clovaai/dmfont`, the Korean-handwriting training dataset was built from **UhBee fonts (어비 폰트)** (`http://uhbeefont.com/`), which permit free personal and commercial use of the fonts (print, web, video, BI/CI, etc.) while prohibiting paid sale of the font files themselves.
  - Users planning high-risk commercial uses (e.g., selling generated font files directly or large-scale enterprise redistribution) should review these provenance notes independently.
