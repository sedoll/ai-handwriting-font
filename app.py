from __future__ import annotations
import queue
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from core import Cancelled, preview_folder, run_all

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title("AI 손글씨 제작"); self.geometry("760x610"); self.resizable(False,False)
        self.pdf=tk.StringVar(); self.latin=tk.StringVar(); self.out=tk.StringVar(); self.family=tk.StringVar(value="나의손글씨 AI"); self.status=tk.StringVar(value="한글 300자와 기호 40자가 들어 있는 통합 PDF를 선택해 주세요.")
        self.events=queue.Queue(); self.cancel=threading.Event(); self.running=False; self.closing=False
        self.configure(bg="#f4f0e7"); self.ui(); self.protocol("WM_DELETE_WINDOW",self.on_close); self.poll()
    def ui(self):
        top=tk.Frame(self,bg="#171612",height=92);top.pack(fill="x");top.pack_propagate(False)
        tk.Label(top,text="AI 손글씨 제작",bg="#171612",fg="white",font=("Malgun Gothic",22,"bold")).pack(anchor="w",padx=28,pady=(18,0))
        tk.Label(top,text="AI 모델 내장 · 인터넷/API 불필요 · 완성형 한글 11,172자",bg="#171612",fg="#bbb5aa",font=("Malgun Gothic",10)).pack(anchor="w",padx=30,pady=4)
        body=tk.Frame(self,bg="#f4f0e7",padx=34,pady=28);body.pack(fill="both",expand=True)
        self.row(body,"통합 작성 PDF",self.pdf,self.pick_pdf,0,"PDF 선택")
        self.row(body,"영문·숫자 PDF (선택)",self.latin,self.pick_latin,1,"PDF 선택")
        self.row(body,"저장할 TTF",self.out,self.pick_out,2,"저장 위치")
        tk.Label(body,text="폰트 이름",bg="#f4f0e7",font=("Malgun Gothic",10,"bold")).grid(row=3,column=0,sticky="w",pady=13)
        ttk.Entry(body,textvariable=self.family,width=60).grid(row=3,column=1,sticky="ew",padx=12)
        note="처음부터 끝까지 오프라인으로 처리합니다. NVIDIA GPU가 있으면 자동으로 사용하며, 없으면 CPU로 약 10~30분 걸립니다.\n추출 결과 검수 이미지는 TTF와 같은 폴더의 '_검수' 폴더에 저장됩니다."
        tk.Label(body,text=note,bg="#fff8df",fg="#5c4b16",justify="left",anchor="w",padx=14,pady=10,font=("Malgun Gothic",9)).grid(row=4,column=0,columnspan=3,sticky="ew",pady=(18,12))
        self.bar=ttk.Progressbar(body,maximum=100,length=650);self.bar.grid(row=5,column=0,columnspan=3,sticky="ew",pady=8)
        tk.Label(body,textvariable=self.status,bg="#f4f0e7",fg="#514c45",font=("Malgun Gothic",10)).grid(row=6,column=0,columnspan=3,sticky="w")
        self.stop_btn=ttk.Button(body,text="취소",command=self.request_cancel,state="disabled");self.stop_btn.grid(row=7,column=1,sticky="e",pady=20,padx=12)
        self.btn=ttk.Button(body,text="AI 폰트 만들기",command=self.start);self.btn.grid(row=7,column=2,sticky="e",pady=20)
        body.columnconfigure(1,weight=1)
    def row(self,p,label,var,cmd,r,button):
        tk.Label(p,text=label,bg="#f4f0e7",font=("Malgun Gothic",10,"bold")).grid(row=r,column=0,sticky="w",pady=10)
        ttk.Entry(p,textvariable=var,width=60).grid(row=r,column=1,sticky="ew",padx=12);ttk.Button(p,text=button,command=cmd).grid(row=r,column=2)
    def pick_pdf(self):
        p=filedialog.askopenfilename(filetypes=[("PDF 문서","*.pdf")]);
        if p:self.pdf.set(p);self.out.set(str(Path(p).with_name("나의손글씨_AI.ttf")))
    def pick_latin(self):
        p=filedialog.askopenfilename(filetypes=[("PDF 문서","*.pdf")]);
        if p:self.latin.set(p)
    def pick_out(self):
        p=filedialog.asksaveasfilename(defaultextension=".ttf",filetypes=[("TrueType Font","*.ttf")]);
        if p:self.out.set(p)
    def progress(self,n,s):
        if self.cancel.is_set():raise Cancelled
        self.events.put(("progress",n,s))
    def poll(self):
        try:
            while True:self.handle(*self.events.get_nowait())
        except queue.Empty:pass
        self.after(100,self.poll)
    def handle(self,kind,*args):
        if kind=="progress":self.bar.configure(value=args[0]);self.status.set(args[1]);return
        self.running=False;self.btn.configure(state="normal");self.stop_btn.configure(state="disabled")
        if self.closing:self.destroy();return
        if kind=="done":messagebox.showinfo("완료",f"폰트가 생성되었습니다.\n\n{args[0]}\n\n추출 검수 이미지: {preview_folder(args[0])}\n\nTTF 파일을 우클릭해 설치하세요.")
        elif kind=="cancelled":self.bar.configure(value=0);self.status.set("취소되었습니다.")
        else:messagebox.showerror("오류",f"생성하지 못했습니다.\n\n{args[0]}")
    def start(self):
        if not Path(self.pdf.get()).is_file():messagebox.showwarning("확인","작성 완료 PDF를 선택해 주세요.");return
        if self.latin.get() and not Path(self.latin.get()).is_file():messagebox.showwarning("확인","영문·숫자 PDF를 찾을 수 없습니다.");return
        if not self.out.get():messagebox.showwarning("확인","TTF 저장 위치를 선택해 주세요.");return
        self.cancel.clear();self.running=True;self.btn.configure(state="disabled");self.stop_btn.configure(state="normal")
        job=(self.pdf.get(),self.out.get(),self.family.get().strip() or "나의손글씨 AI",self.latin.get() or None)
        threading.Thread(target=self.worker,args=job,daemon=True).start()
    def request_cancel(self):
        self.cancel.set();self.stop_btn.configure(state="disabled");self.status.set("취소하는 중입니다…")
    def on_close(self):
        if not self.running:self.destroy();return
        if messagebox.askyesno("종료","폰트 생성을 취소하고 종료할까요?"):self.closing=True;self.request_cancel()
    def worker(self,pdf,out,family,latin):
        try:
            with tempfile.TemporaryDirectory(prefix="ai-handfont-") as td:run_all(pdf,out,family,Path(td),self.progress,latin)
            self.events.put(("done",out))
        except Cancelled:self.events.put(("cancelled",))
        except Exception as e:self.events.put(("error",str(e)))

if __name__=="__main__":App().mainloop()
