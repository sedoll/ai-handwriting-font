from __future__ import annotations
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from core import run_all

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title("AI 손글씨 제작"); self.geometry("760x555"); self.resizable(False,False)
        self.pdf=tk.StringVar(); self.out=tk.StringVar(); self.family=tk.StringVar(value="나의손글씨 AI"); self.status=tk.StringVar(value="한글 300자와 기호 40자가 들어 있는 통합 PDF를 선택해 주세요.")
        self.configure(bg="#f4f0e7"); self.ui()
    def ui(self):
        top=tk.Frame(self,bg="#171612",height=92);top.pack(fill="x");top.pack_propagate(False)
        tk.Label(top,text="AI 손글씨 제작",bg="#171612",fg="white",font=("Malgun Gothic",22,"bold")).pack(anchor="w",padx=28,pady=(18,0))
        tk.Label(top,text="AI 모델 내장 · 인터넷/API 불필요 · 완성형 한글 11,172자",bg="#171612",fg="#bbb5aa",font=("Malgun Gothic",10)).pack(anchor="w",padx=30,pady=4)
        body=tk.Frame(self,bg="#f4f0e7",padx=34,pady=28);body.pack(fill="both",expand=True)
        self.row(body,"통합 작성 PDF",self.pdf,self.pick_pdf,0,"PDF 선택")
        self.row(body,"저장할 TTF",self.out,self.pick_out,1,"저장 위치")
        tk.Label(body,text="폰트 이름",bg="#f4f0e7",font=("Malgun Gothic",10,"bold")).grid(row=2,column=0,sticky="w",pady=13)
        ttk.Entry(body,textvariable=self.family,width=60).grid(row=2,column=1,sticky="ew",padx=12)
        note="처음부터 끝까지 오프라인으로 처리합니다. CPU 성능에 따라 약 10~30분 걸릴 수 있습니다.\n생성 중에는 프로그램을 종료하지 마세요."
        tk.Label(body,text=note,bg="#fff8df",fg="#5c4b16",justify="left",anchor="w",padx=14,pady=10,font=("Malgun Gothic",9)).grid(row=3,column=0,columnspan=3,sticky="ew",pady=(18,12))
        self.bar=ttk.Progressbar(body,maximum=100,length=650);self.bar.grid(row=4,column=0,columnspan=3,sticky="ew",pady=8)
        tk.Label(body,textvariable=self.status,bg="#f4f0e7",fg="#514c45",font=("Malgun Gothic",10)).grid(row=5,column=0,columnspan=3,sticky="w")
        self.btn=ttk.Button(body,text="AI 폰트 만들기",command=self.start);self.btn.grid(row=6,column=2,sticky="e",pady=20)
        body.columnconfigure(1,weight=1)
    def row(self,p,label,var,cmd,r,button):
        tk.Label(p,text=label,bg="#f4f0e7",font=("Malgun Gothic",10,"bold")).grid(row=r,column=0,sticky="w",pady=10)
        ttk.Entry(p,textvariable=var,width=60).grid(row=r,column=1,sticky="ew",padx=12);ttk.Button(p,text=button,command=cmd).grid(row=r,column=2)
    def pick_pdf(self):
        p=filedialog.askopenfilename(filetypes=[("PDF 문서","*.pdf")]);
        if p:self.pdf.set(p);self.out.set(str(Path(p).with_name("나의손글씨_AI.ttf")))
    def pick_out(self):
        p=filedialog.asksaveasfilename(defaultextension=".ttf",filetypes=[("TrueType Font","*.ttf")]);
        if p:self.out.set(p)
    def progress(self,n,s):self.after(0,lambda:(self.bar.configure(value=n),self.status.set(s)))
    def start(self):
        if not Path(self.pdf.get()).is_file():messagebox.showwarning("확인","작성 완료 PDF를 선택해 주세요.");return
        if not self.out.get():messagebox.showwarning("확인","TTF 저장 위치를 선택해 주세요.");return
        self.btn.configure(state="disabled");threading.Thread(target=self.worker,daemon=True).start()
    def worker(self):
        try:
            with tempfile.TemporaryDirectory(prefix="ai-handfont-") as td:run_all(self.pdf.get(),self.out.get(),self.family.get().strip() or "나의손글씨 AI",Path(td),self.progress)
            self.after(0,lambda:messagebox.showinfo("완료",f"폰트가 생성되었습니다.\n\n{self.out.get()}\n\nTTF 파일을 우클릭해 설치하세요."))
        except Exception as e:self.after(0,lambda:messagebox.showerror("오류",f"생성하지 못했습니다.\n\n{e}"))
        finally:self.after(0,lambda:self.btn.configure(state="normal"))

if __name__=="__main__":App().mainloop()
