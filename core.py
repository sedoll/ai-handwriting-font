from __future__ import annotations

import csv
import os
import re
import sys
import types
from collections import defaultdict, deque
from pathlib import Path

import fitz
import numpy as np
from PIL import Image
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


def resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


DMFONT = resource_path("dmfont")

MM = 72 / 25.4
LEADS = list("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ")
VOWELS = list("ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ")
TAILS = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
SYMBOLS = list(",.?!:;'\"()[]{}<>/\\-_+=*&%#@~^|") + list("₩$€℃·…“”‘’")


def choose_300():
    chosen, seen, i = [], set(), 0
    while len(chosen) < 300:
        l, v, t = (i*7+i//29)%19, (i*11+i//17)%21, (i*13+i//23)%28
        if (l,v,t) not in seen:
            seen.add((l,v,t)); chosen.append(chr(0xAC00+l*588+v*28+t))
        i += 1
    return chosen


def _clean_normalize(arr: np.ndarray) -> Image.Image:
    ink = arr < 145
    h,w = ink.shape
    seen=np.zeros_like(ink,bool)
    for y,x in zip(*np.nonzero(ink)):
        if seen[y,x]: continue
        q=deque([(y,x)]); seen[y,x]=1; pts=[]
        while q:
            cy,cx=q.popleft(); pts.append((cy,cx))
            for ny,nx in ((cy-1,cx),(cy+1,cx),(cy,cx-1),(cy,cx+1)):
                if 0<=ny<h and 0<=nx<w and ink[ny,nx] and not seen[ny,nx]:
                    seen[ny,nx]=1; q.append((ny,nx))
        if len(pts)<18:
            for py,px in pts: ink[py,px]=0
    ys,xs=np.nonzero(ink)
    if len(xs)<80: raise ValueError("비어 있거나 너무 흐린 칸이 있습니다.")
    crop=ink[ys.min():ys.max()+1,xs.min():xs.max()+1]
    scale=min(106/crop.shape[1],106/crop.shape[0])
    nw,nh=max(1,round(crop.shape[1]*scale)),max(1,round(crop.shape[0]*scale))
    glyph=Image.fromarray(np.where(crop,0,255).astype("uint8")).resize((nw,nh),Image.Resampling.LANCZOS)
    out=Image.new("L",(128,128),255); out.paste(glyph,((128-nw)//2,(128-nh)//2))
    return out


def _clean_symbol_cell(arr: np.ndarray) -> Image.Image:
    """Keep a symbol's handwritten size and vertical position inside its cell."""
    ink=arr<145; h,w=ink.shape; seen=np.zeros_like(ink,bool)
    for y,x in zip(*np.nonzero(ink)):
        if seen[y,x]:continue
        q=deque([(y,x)]);seen[y,x]=1;pts=[]
        while q:
            cy,cx=q.popleft();pts.append((cy,cx))
            for ny,nx in ((cy-1,cx),(cy+1,cx),(cy,cx-1),(cy,cx+1)):
                if 0<=ny<h and 0<=nx<w and ink[ny,nx] and not seen[ny,nx]:seen[ny,nx]=1;q.append((ny,nx))
        if len(pts)<3:
            for py,px in pts:ink[py,px]=0
    if ink.sum()<8:raise ValueError("비어 있거나 너무 흐린 기호 칸이 있습니다.")
    raw=Image.fromarray(np.where(ink,0,255).astype("uint8"))
    scale=min(116/w,116/h);nw,nh=max(1,round(w*scale)),max(1,round(h*scale))
    raw=raw.resize((nw,nh),Image.Resampling.LANCZOS)
    out=Image.new("L",(128,128),255);out.paste(raw,((128-nw)//2,(128-nh)//2))
    return out


def extract_pdf(pdf_path: str, preview_dir: Path | None = None):
    doc=fitz.open(pdf_path)
    if len(doc) not in (15,16,17,18): raise ValueError("작성 양식 PDF는 표지 포함 18쪽이어야 합니다.")
    offset=1 if len(doc) in (16,18) else 0
    chars=choose_300(); result=[]
    for p in range(15):
        page=doc[p+offset]; W,H=page.rect.width,page.rect.height
        pix=page.get_pixmap(matrix=fitz.Matrix(2.5,2.5),colorspace=fitz.csGRAY,alpha=False)
        img=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width)
        left,right,top,bottom=16*MM,W-16*MM,H-27*MM,18*MM
        gapx,gapy=5*MM,5*MM; cw=(right-left-gapx*3)/4; ch=(top-bottom-gapy*4)/5
        for j in range(20):
            row,col=divmod(j,4); x=left+col*(cw+gapx); y=top-(row+1)*ch-row*gapy
            x0=(x+3*MM)*2.5; x1=(x+cw-3*MM)*2.5
            yt=(H-(y+ch-11*MM)+2*MM)*2.5; yb=(H-y-2*MM)*2.5
            glyph=_clean_normalize(img[int(yt):int(yb),int(x0):int(x1)])
            result.append((chars[p*20+j],glyph))
    if preview_dir:
        preview_dir.mkdir(parents=True,exist_ok=True)
        sheet=Image.new("L",(10*150,30*150),255)
        for i,(ch,im) in enumerate(result): sheet.paste(im.resize((128,128)),((i%10)*150+11,(i//10)*150+11))
        sheet.save(preview_dir/"300자_추출검수표.png")
    return result


def _extract_symbol_pages(doc, start_page: int, preview_dir: Path | None = None):
    result=[]
    for p in range(2):
        page=doc[start_page+p];W,H=page.rect.width,page.rect.height
        pix=page.get_pixmap(matrix=fitz.Matrix(2.5,2.5),colorspace=fitz.csGRAY,alpha=False)
        img=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width)
        left,right,top,bottom=16*MM,W-16*MM,H-27*MM,18*MM
        gapx,gapy=5*MM,5*MM;cw=(right-left-gapx*3)/4;ch=(top-bottom-gapy*4)/5
        for j in range(20):
            row,col=divmod(j,4);x=left+col*(cw+gapx);y=top-(row+1)*ch-row*gapy
            x0=(x+3*MM)*2.5;x1=(x+cw-3*MM)*2.5
            yt=(H-(y+ch-11*MM)+2*MM)*2.5;yb=(H-y-2*MM)*2.5
            result.append((SYMBOLS[p*20+j],_clean_symbol_cell(img[int(yt):int(yb),int(x0):int(x1)])))
    if preview_dir:
        preview_dir.mkdir(parents=True,exist_ok=True)
        sheet=Image.new("L",(10*150,4*150),255)
        for i,(_,im) in enumerate(result):sheet.paste(im.resize((128,128)),((i%10)*150+11,(i//10)*150+11))
        sheet.save(preview_dir/"40개_기호_추출검수표.png")
    return result


def extract_symbol_pdf(pdf_path: str, preview_dir: Path | None = None):
    doc=fitz.open(pdf_path)
    if len(doc)!=2:raise ValueError("기호 추가 양식 PDF는 2쪽이어야 합니다.")
    return _extract_symbol_pages(doc,0,preview_dir)


def extract_combined_pdf(pdf_path: str, preview_dir: Path | None = None):
    doc=fitz.open(pdf_path)
    if len(doc) not in (17,18):raise ValueError("통합 작성 양식은 표지 포함 18쪽이어야 합니다.")
    offset=1 if len(doc)==18 else 0
    hangul=extract_pdf(pdf_path,preview_dir)
    symbols=_extract_symbol_pages(doc,offset+15,preview_dir)
    return hangul,symbols


def make_model():
    import torch
    sys.path.insert(0, str(DMFONT))
    sys.modules.setdefault("h5py", types.ModuleType("h5py"))
    from datasets import kor_decompose as kor
    from models.ma_core import MACore
    m=MACore(1,32,1,
        comp_enc={"norm":"none","activ":"relu","pad_type":"zero","sa":{"C_qk_ratio":.5,"n_heads":2,"area":False,"ffn_mult":2}},
        dec={"norm":"IN","activ":"relu","pad_type":"zero"},
        n_comps=kor.N_COMPONENTS,n_comp_types=3,language="kor")
    ck=torch.load(resource_path("korean-handwriting.pth"),map_location="cpu",weights_only=False)
    m.load_state_dict(ck["generator_ema"]); return m.eval()


def generate_bitmaps(samples, dst: Path, progress=lambda n,s:None):
    import torch
    sys.path.insert(0, str(DMFONT))
    sys.modules.setdefault("h5py", types.ModuleType("h5py"))
    from datasets import kor_decompose as kor
    dst.mkdir(parents=True,exist_ok=True); torch.set_num_threads(min(8,max(1,os.cpu_count() or 1)))
    model=make_model()
    with torch.inference_mode():
        for start in range(0,300,32):
            batch=samples[start:start+32]
            x=torch.stack([torch.from_numpy(np.asarray(im).copy()).float().unsqueeze(0).div(127.5).sub(1) for _,im in batch])
            comps=torch.tensor([kor.decompose(c) for c,_ in batch],dtype=torch.long)
            model.encode_write(torch.zeros(len(batch),dtype=torch.long),comps,x,reset_dynamic_memory=(start==0))
            progress(5+int(min(start+32,300)/300*10),"필체 특징 분석")
        chars=[chr(c) for c in range(0xAC00,0xD7A4)]
        for start in range(0,len(chars),128):
            batch=chars[start:start+128]; comps=torch.tensor([kor.decompose(c) for c in batch],dtype=torch.long)
            out=model.read_decode(torch.zeros(len(batch),dtype=torch.long),comps).clamp(-1,1).add(1).mul(127.5).byte().numpy()
            for c,a in zip(batch,out): Image.fromarray(a[0],"L").save(dst/f"{ord(c):04X}.png")
            progress(15+int(min(start+128,len(chars))/len(chars)*65),f"한글 생성 {min(start+128,len(chars)):,}/11,172")
    del model


def _remove_specks(mask, minimum=7):
    h,w=mask.shape; seen=np.zeros_like(mask,bool)
    for y,x in zip(*np.nonzero(mask)):
        if seen[y,x]: continue
        q=deque([(y,x)]); seen[y,x]=1; pts=[]
        while q:
            cy,cx=q.popleft(); pts.append((cy,cx))
            for ny,nx in ((cy-1,cx),(cy+1,cx),(cy,cx-1),(cy,cx+1)):
                if 0<=ny<h and 0<=nx<w and mask[ny,nx] and not seen[ny,nx]: seen[ny,nx]=1;q.append((ny,nx))
        if len(pts)<minimum:
            for py,px in pts: mask[py,px]=0
    return mask


def _contours(mask):
    edges=set()
    def add(a,b):
        if (b,a) in edges: edges.remove((b,a))
        else: edges.add((a,b))
    for y,x in zip(*np.nonzero(mask)):
        tl,tr,br,bl=(x,128-y),(x+1,128-y),(x+1,127-y),(x,127-y)
        add(tl,tr);add(tr,br);add(br,bl);add(bl,tl)
    nxt=defaultdict(list)
    for a,b in edges:nxt[a].append(b)
    loops=[]
    while edges:
        a,b=next(iter(edges));start=a;loop=[a];edges.remove((a,b));cur=b
        while cur!=start:
            loop.append(cur); choices=[p for p in nxt[cur] if (cur,p) in edges]
            if not choices:break
            p=choices[0];edges.remove((cur,p));cur=p
        if cur==start and len(loop)>=4:
            simple=[]
            for p in loop:
                while len(simple)>=2 and ((simple[-1][0]-simple[-2][0])*(p[1]-simple[-1][1])==(simple[-1][1]-simple[-2][1])*(p[0]-simple[-1][0])):simple.pop()
                simple.append(p)
            loops.append(simple)
    return loops


def _glyph(path):
    mask=_remove_specks(np.asarray(Image.open(path).convert("L"))<205);pen=TTGlyphPen(None)
    for loop in _contours(mask):
        pts=[(x*8,(y-13)*8) for x,y in loop];pen.moveTo(pts[0])
        for p in pts[1:]:pen.lineTo(p)
        pen.closePath()
    return pen.glyph()


def build_ttf(bitmap_dir: Path, out_path: str, family: str, symbols=None, progress=lambda n,s:None):
    symbols=symbols or []
    symbol_names=[f"uni{ord(c):04X}" for c,_ in symbols]
    blank=TTGlyphPen(None).glyph(); order=[".notdef","space"]+symbol_names+[f"uni{c:04X}" for c in range(0xAC00,0xD7A4)]
    glyphs={".notdef":blank,"space":blank};metrics={".notdef":(1024,0),"space":(512,0)}
    symbol_cmap={}
    for c,im in symbols:
        name=f"uni{ord(c):04X}"; path=bitmap_dir/f"symbol_{ord(c):04X}.png";im.save(path)
        glyphs[name]=_glyph(path);metrics[name]=(1024,0);symbol_cmap[ord(c)]=name
    for i,cp in enumerate(range(0xAC00,0xD7A4),1):
        name=f"uni{cp:04X}";glyphs[name]=_glyph(bitmap_dir/f"{cp:04X}.png");metrics[name]=(1024,0)
        if i%250==0:progress(80+int(i/11172*19),f"폰트 외곽선 {i:,}/11,172")
    safe=re.sub(r"[^A-Za-z0-9]","",family) or "MyHandwritingAI"
    fb=FontBuilder(1024,isTTF=True);fb.setupGlyphOrder(order);fb.setupCharacterMap({32:"space",**symbol_cmap,**{c:f"uni{c:04X}" for c in range(0xAC00,0xD7A4)}})
    fb.setupGlyf(glyphs);fb.setupHorizontalMetrics(metrics);fb.setupHorizontalHeader(ascent=920,descent=-104)
    fb.setupNameTable({"familyName":family,"styleName":"Regular","fullName":family,"psName":safe+"-Regular","uniqueFontIdentifier":safe+"-1.0","version":"Version 1.0"})
    fb.setupOS2(sTypoAscender=920,sTypoDescender=-104,usWinAscent=920,usWinDescent=104);fb.setupPost();fb.setupMaxp();fb.save(out_path)
    progress(100,"완료")


def run_all(pdf_path, out_path, family, work: Path, progress=lambda n,s:None):
    progress(1,"통합 PDF에서 한글 300자 추출");samples,symbols=extract_combined_pdf(pdf_path,work)
    progress(4,"통합 PDF에서 기호 40개 추출")
    progress(5,"AI 모델 불러오기"); glyph_dir=work/"glyphs";generate_bitmaps(samples,glyph_dir,progress)
    build_ttf(glyph_dir,out_path,family,symbols,progress)
