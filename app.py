from __future__ import annotations

import os
import queue
import re
import tempfile
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from core import APP_VERSION, Cancelled, preview_folder, run_all
from download_model import user_cache_dir

LICENSE_INFO = f"""AI 손글씨 제작 v{APP_VERSION}

• 프로그램 라이선스: MIT License (Copyright (c) 2026 sedoll)
• AI 모델 구조: DM-Font 추론부 (MIT License, NAVER Corp.)
• PDF 렌더링: pypdfium2 / PDFium (Apache-2.0 / BSD-3-Clause)
• 폰트 생성·이미지·추론: fontTools(MIT), Pillow(MIT-CMU), NumPy(BSD-3), PyTorch(BSD-3)

[상업적 이용 안내 요약]
1. 본 프로그램 코드와 배포판은 MIT 라이선스 조건(저작권·라이선스 고지 유지)하에 개인·상업적 이용, 수정, 재배포가 가능합니다.
2. 본인이 직접 작성한 손글씨로 생성한 TTF 폰트는 본 프로젝트 측에서 개인·상업적 이용에 별도 제한을 두지 않습니다.
3. 다만 최초 실행 시 내려받는 사전학습 모델(korean-handwriting.pth)은 NAVER CLOVA DM-Font 공개 체크포인트(어비 폰트 기반 학습)이며 별도 라이선스가 명시되어 있지 않습니다. 폰트 파일 자체를 유료 판매하거나 대규모 기업 프로젝트에 사용할 경우 별도 검토를 권장합니다.
4. 타인의 폰트나 손글씨를 무단 모사·스캔해 제작하지 마십시오.

자세한 내용은 함께 제공되는 LICENSE, THIRD_PARTY_LICENSES.md 및 README.md를 참고하세요.
"""


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    return cleaned or "나의손글씨_AI"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"AI 손글씨 제작 v{APP_VERSION}")
        self.geometry("780x630")
        self.minsize(740, 600)
        self.resizable(True, False)

        self.pdf = tk.StringVar()
        self.latin = tk.StringVar()
        self.out = tk.StringVar()
        self.family = tk.StringVar(value="나의손글씨 AI")
        self.status = tk.StringVar(value="한글 300자와 기호 40자가 들어 있는 통합 PDF를 선택해 주세요.")

        self.events: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.running = False
        self.closing = False

        self.configure(bg="#f4f0e7")
        self.ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll()

    def ui(self):
        top = tk.Frame(self, bg="#171612", height=94)
        top.pack(fill="x")
        top.pack_propagate(False)
        tk.Label(
            top, text="AI 손글씨 제작", bg="#171612", fg="white", font=("Malgun Gothic", 22, "bold")
        ).pack(anchor="w", padx=28, pady=(16, 0))
        tk.Label(
            top,
            text=f"v{APP_VERSION} · DM-Font 기반 로컬 실행 · 완성형 한글 11,172자 + 기호 + 영문·숫자",
            bg="#171612",
            fg="#bbb5aa",
            font=("Malgun Gothic", 10),
        ).pack(anchor="w", padx=30, pady=4)

        body = tk.Frame(self, bg="#f4f0e7", padx=32, pady=24)
        body.pack(fill="both", expand=True)

        self.row(body, "통합 작성 PDF", self.pdf, self.pick_pdf, 0, "PDF 선택")
        self.row(body, "영문·숫자 PDF (선택)", self.latin, self.pick_latin, 1, "PDF 선택", clear_cmd=self.clear_latin)
        self.row(body, "저장할 TTF", self.out, self.pick_out, 2, "저장 위치")

        tk.Label(body, text="폰트 이름", bg="#f4f0e7", font=("Malgun Gothic", 10, "bold")).grid(
            row=3, column=0, sticky="w", pady=12
        )
        ttk.Entry(body, textvariable=self.family, width=56).grid(row=3, column=1, columnspan=2, sticky="ew", padx=(12, 0))

        note = (
            "최초 1회 AI 모델(약 192MB)을 자동 다운로드하며, 이후에는 인터넷 없이 오프라인으로 동작합니다.\n"
            "NVIDIA GPU가 있으면 자동으로 사용하며, CPU만 사용할 경우 약 10~30분 소요됩니다.\n"
            "추출 결과 검수 이미지는 TTF와 같은 폴더의 '_검수' 폴더에 저장됩니다."
        )
        tk.Label(
            body,
            text=note,
            bg="#fff8df",
            fg="#5c4b16",
            justify="left",
            anchor="w",
            padx=14,
            pady=10,
            font=("Malgun Gothic", 9),
        ).grid(row=4, column=0, columnspan=4, sticky="ew", pady=(16, 12))

        self.bar = ttk.Progressbar(body, maximum=100, length=650)
        self.bar.grid(row=5, column=0, columnspan=4, sticky="ew", pady=8)

        tk.Label(body, textvariable=self.status, bg="#f4f0e7", fg="#514c45", font=("Malgun Gothic", 10)).grid(
            row=6, column=0, columnspan=4, sticky="w"
        )

        footer = tk.Frame(body, bg="#f4f0e7")
        footer.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(20, 0))

        ttk.Button(footer, text="라이선스 · 안내", command=self.show_license).pack(side="left")
        self.btn = ttk.Button(footer, text="AI 폰트 만들기", command=self.start)
        self.btn.pack(side="right")
        self.stop_btn = ttk.Button(footer, text="취소", command=self.request_cancel, state="disabled")
        self.stop_btn.pack(side="right", padx=(0, 10))

        body.columnconfigure(1, weight=1)

    def row(self, p, label, var, cmd, r, button, clear_cmd=None):
        tk.Label(p, text=label, bg="#f4f0e7", font=("Malgun Gothic", 10, "bold")).grid(
            row=r, column=0, sticky="w", pady=10
        )
        colspan = 1 if clear_cmd else 2
        ttk.Entry(p, textvariable=var, width=52).grid(row=r, column=1, columnspan=colspan, sticky="ew", padx=(12, 8))
        if clear_cmd:
            ttk.Button(p, text="지우기", width=7, command=clear_cmd).grid(row=r, column=2, padx=(0, 6))
        ttk.Button(p, text=button, width=10, command=cmd).grid(row=r, column=3)

    def pick_pdf(self):
        p = filedialog.askopenfilename(filetypes=[("PDF 문서", "*.pdf")])
        if p:
            self.pdf.set(p)
            if not self.out.get().strip():
                fname = _safe_filename(self.family.get().replace(" ", "_"))
                self.out.set(str(Path(p).with_name(f"{fname}.ttf")))

    def pick_latin(self):
        p = filedialog.askopenfilename(filetypes=[("PDF 문서", "*.pdf")])
        if p:
            self.latin.set(p)

    def clear_latin(self):
        self.latin.set("")

    def pick_out(self):
        p = filedialog.asksaveasfilename(defaultextension=".ttf", filetypes=[("TrueType Font", "*.ttf")])
        if p:
            self.out.set(p)

    def show_license(self):
        messagebox.showinfo("라이선스 및 이용 안내", LICENSE_INFO)

    def progress(self, n, s):
        if self.cancel.is_set():
            raise Cancelled
        self.events.put(("progress", n, s))

    def poll(self):
        try:
            while True:
                self.handle(*self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def handle(self, kind, *args):
        if kind == "progress":
            self.bar.configure(value=args[0])
            self.status.set(args[1])
            return
        self.running = False
        self.btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        if self.closing:
            self.destroy()
            return
        if kind == "done":
            out_path = Path(args[0])
            open_dir = messagebox.askyesno(
                "완료",
                f"폰트가 생성되었습니다.\n\n"
                f"{out_path}\n\n"
                f"추출 검수 이미지: {preview_folder(out_path)}\n\n"
                f"TTF 파일을 우클릭해 '설치' 또는 '모든 사용자용으로 설치'를 선택하세요.\n\n"
                f"저장 폴더를 지금 열까요?",
            )
            if open_dir and hasattr(os, "startfile"):
                try:
                    os.startfile(out_path.parent)
                except OSError:
                    pass
        elif kind == "cancelled":
            self.bar.configure(value=0)
            self.status.set("취소되었습니다.")
        else:
            messagebox.showerror("오류", f"생성하지 못했습니다.\n\n{args[0]}")

    def start(self):
        pdf_path = self.pdf.get().strip()
        latin_path = self.latin.get().strip()
        out_path = self.out.get().strip()

        if not pdf_path or not Path(pdf_path).is_file():
            messagebox.showwarning("확인", "작성 완료 PDF를 선택해 주세요.")
            return
        if latin_path and not Path(latin_path).is_file():
            messagebox.showwarning("확인", "영문·숫자 PDF를 찾을 수 없습니다.")
            return
        if not out_path:
            messagebox.showwarning("확인", "TTF 저장 위치를 선택해 주세요.")
            return

        self.cancel.clear()
        self.running = True
        self.bar.configure(value=0)
        self.btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")

        family = self.family.get().strip() or "나의손글씨 AI"
        job = (pdf_path, out_path, family, latin_path or None)
        threading.Thread(target=self.worker, args=job, daemon=True).start()

    def request_cancel(self):
        self.cancel.set()
        self.stop_btn.configure(state="disabled")
        self.status.set("취소하는 중입니다…")

    def on_close(self):
        if not self.running:
            self.destroy()
            return
        if messagebox.askyesno("종료", "폰트 생성을 취소하고 종료할까요?"):
            self.closing = True
            self.request_cancel()

    def worker(self, pdf, out, family, latin):
        try:
            with tempfile.TemporaryDirectory(prefix="ai-handfont-") as td:
                run_all(pdf, out, family, Path(td), self.progress, latin)
            self.events.put(("done", out))
        except Cancelled:
            self.events.put(("cancelled",))
        except Exception as e:
            msg = str(e).strip() or f"{type(e).__name__} 오류가 발생했습니다."
            try:
                log_dir = user_cache_dir()
                log_dir.mkdir(parents=True, exist_ok=True)
                (log_dir / "last_error.log").write_text(traceback.format_exc(), encoding="utf-8")
            except OSError:
                pass
            self.events.put(("error", msg))


if __name__ == "__main__":
    App().mainloop()
