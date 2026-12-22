"""Optional local PDF. Absence of ReportLab or an embeddable font leaves the printable HTML intact."""
import os
from io import BytesIO
from pathlib import Path
import re
from documents import labels, money


def pdf_bytes(d):
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics as pm
    from reportlab.pdfbase.ttfonts import TTFont

    l=labels(d)
    body=(str(l)+str(d['rows']))
    extra={ord(c) for c in body if ord(c)>126 and c not in "—·"}
    if extra and "SQText" not in pm.getRegisteredFontNames():
        root=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
        paths=[Path(os.environ.get("SMART_QUOTE_FONT","")),root/"simhei.ttf",root/"simsun.ttc",
               Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
               Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf")]
        for path in paths:
            if path.is_file():
                try:
                    font=TTFont("SQText",str(path))
                    if extra.issubset(font.face.charWidths):
                        pm.registerFont(font)
                        break
                except Exception:
                    continue
        if "SQText" not in pm.getRegisteredFontNames():
            # Optional local fallback glyphs. No font or library is fetched.
            try:
                import pymupdf
                font=TTFont("SQText",BytesIO(pymupdf.Font("china-s").buffer))
                if extra.issubset(font.face.charWidths):
                    pm.registerFont(font)
            except (ImportError,AttributeError):
                pass
        if "SQText" not in pm.getRegisteredFontNames():
            raise ValueError("缺少可覆盖商品文字的字体")
    if extra and not extra.issubset(pm.getFont("SQText").face.charWidths):
        raise ValueError("字体不支持本次商品文字")
    buff=BytesIO()
    w,h=595.276,841.89
    c=canvas.Canvas(buff,pagesize=(w,h),pageCompression=1,invariant=1)
    c.setAuthor("")
    c.setTitle(l["title"])
    ink="#163546"
    gray="#516979"
    accent="#006E60"
    light="#EFF5F5"
    pale="#E5F4EF"
    edge=41
    right=w-edge
    width=right-edge
    page=0

    def runs(s,bold):
        for g in re.findall(r"[\x20-\x7E—·]+|[^\x20-\x7E—·]+",str(s)):
            font=("Helvetica-Bold" if bold else "Helvetica") if ord(g[0])<=126 or g[0] in "—·" else "SQText"
            yield g,font

    def sw(s,size,bold=False):
        return sum(pm.stringWidth(a,f,size) for a,f in runs(s,bold))

    def text(x,y,s,size=10,color=ink,bold=False,align=False,maxw=None):
        if maxw and sw(s,size,bold)>maxw:
            size*=maxw/sw(s,size,bold)
            if size<6.6:
                raise ValueError("字段过长，需换行")
        if align:
            x-=sw(s,size,bold)
        c.setFillColor(HexColor(color))
        for a,f in runs(s,bold):
            c.setFont(f,size)
            c.drawString(x,h-y,a)
            x+=pm.stringWidth(a,f,size)

    def wrap(s,maxw,sz):
        a=[]
        part=""
        for word in re.findall(r"[A-Za-z0-9._-]+|\s+|.",s):
            if sw(part+word,sz)>maxw and part:
                a.append(part.strip())
                part=""
            for ch in word:
                if sw(part+ch,sz)>maxw:
                    a.append(part.strip())
                    part=""
                part+=ch
        if part.strip():
            a.append(part.strip())
        return a

    def rect(x,y,ww,hh,color):
        c.setFillColor(HexColor(color))
        c.rect(x,h-y-hh,ww,hh,fill=1,stroke=0)

    def start():
        nonlocal page
        if page:
            c.showPage()
        page+=1
        rect(edge,32,width,3,accent)
        text(edge,55,l['mark'],10,accent,True)
        text(right,55,l['ccy'],10,gray,True,True)
        text(edge,91,l['title'],23 if page==1 else 17,ink,True,maxw=340)
        if page>1 and d["meta"].get("number"):
            text(right,90,d["meta"]["number"],10,gray,True,True,155)
        rect(edge,789,width,.7,"#CFDEDF")
        text(edge,808,l['title']+"   /   "+l['mark'],8.5,gray)
        text(right,808,l['page']+"   "+str(page),8.5,gray,True,True)
        y=109
        if page==1:
            for i,(a,b) in enumerate(l["top"]):
                x=edge+i*width/3
                text(x,y+8,a,9,gray)
                text(x,y+25,b,10,ink,True,maxw=width/3-7)
            if l['top']:
                y+=44
            left,right_party=l["left"],l["right"]
            tw=width/2-30
            block=max(62,40+15*max(len(wrap(s,tw,11)) for _,s in [left,right_party]))
            rect(edge,y,width,block,light)
            for i,(a,b) in enumerate((left,right_party)):
                x=edge+12+i*width/2
                text(x,y+18,a,9,gray)
                for n,line in enumerate(wrap(b,tw,11)):
                    text(x,y+37+n*15,line,11,ink,True,maxw=tw)
            y+=block+21
        return y

    ends=[edge+11,edge+255,edge+309,edge+397,right-10]

    def heading(y):
        rect(edge,y,width,29,ink)
        for i,k in enumerate(l["columns"]):
            text(ends[i],y+18,k,9,"#FFFFFF",True,i>0)
        return y+29

    y=heading(start())
    for i,r in enumerate(d["rows"]):
        name=wrap(r['name'],177,10.5)
        spec=wrap(r["spec"],177,9)
        units=wrap(r['unit'],43,9.5)
        height=max(41,len(units)*14+18,len(name)*15+len(spec)*13+19)
        end=57 if i==len(d["rows"])-1 else 0
        if y+height+end>775:
            y=heading(start())
        if i%2:
            rect(edge,y,width,height,"#F5F9F9")
        for k,a in enumerate(name):
            text(ends[0],y+19+15*k,a,10.5,ink,True,maxw=177)
        for k,a in enumerate(spec):
            text(ends[0],y+18+15*len(name)+13*k,a,9,gray)
        text(ends[1],y+20,f"{r['qty']:,}",10,ink,False,True,58)
        for k,a in enumerate(units):
            text(ends[2],y+20+k*14,a,9.5,gray,False,True)
        text(ends[3],y+20,money(r["price"]),10,ink,False,True,80)
        text(ends[4],y+20,money(r["total"]),10.5,ink,True,True,96)
        y+=height
        rect(edge,y-0.6,width,.6,"#D5E4E4")
    rect(edge,y,width,44,pale)
    text(right-12,y+27,l["summary"],11 if d["tiers"] else 14,accent,True,True,width-24)
    y+=78
    if l['terms']:
        if y+82>778:
            y=start()
        text(edge,y,l['info'],12,ink,True)
        y+=14
        for key,v in l['terms']:
            lines=wrap(v,width-112,10)
            height=len(lines)*15+15
            if y+height>773:
                y=start()
            rect(edge,y,width,.6,"#D5E4E4")
            text(edge,y+19,key,9.5,gray)
            for k,a in enumerate(lines):
                text(edge+107,y+19+15*k,a,10,ink)
            y+=height
    c.save()
    return buff.getvalue()
