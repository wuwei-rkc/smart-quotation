"""Only static values are accepted. No macros, external relations, expressions or hidden rows."""
import csv
import io
import json
import re
import posixpath
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile

from pricing import Problem, need, MAX_ROWS

HEADS={"货号":"sku","品名":"name","规格":"spec","单位":"unit","销售数量":"qty","采购单价":"cost",
       "每包件数":"pack","每件包装费":"packaging","每件其他费":"extra","本行固定费":"fixed",
       "整行权重":"weight","客户还价":"bid","指定报价":"offer","销售起订量":"min_sale","销售倍数":"sell_step",
       "采购起订量":"min_buy","采购倍数":"buy_step"}
ALIASES={"SKU":"货号","商品名称":"品名","商品名":"品名","数量":"销售数量","进货单价":"采购单价","采购价":"采购单价",
         "箱规":"每包件数","每箱件数":"每包件数","行运费":"运费","目标利润率":"利润率","单件包装费":"每件包装费"}
HEADS.update({"运费":"freight","利润率":"margin","损耗率":"loss"})


def object_pairs(pairs):
    result={}
    for k,v in pairs:
        need(k not in result,"JSON 字段重复，请核对 "+k)
        result[k]=v
    return result


def load_json(path):
    path=Path(path)
    need(path.stat().st_size<=4_000_000,"JSON 文件过大，请分批处理")
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'),parse_float=str,object_pairs_hook=object_pairs,
                          parse_constant=lambda s: (_ for _ in ()).throw(Problem("数值无效 "+s)))
    except json.JSONDecodeError as e:
        raise Problem(f"JSON 第{e.lineno}行第{e.colno}列格式错误，请检查引号、括号与逗号") from e


def xml(z,name):
    need(name in z.namelist(),"表格缺少 "+name)
    b=z.read(name)
    need(b'\0' not in b and b'<!DOCTYPE' not in b.upper() and b'<!ENTITY' not in b.upper(),
         "请另存为普通 UTF-8 XLSX 或 CSV")
    return ET.fromstring(b)


def text_parts(el):
    return ''.join(t.text or '' for t in el.iter() if t.tag.rsplit('}',1)[-1]=='t')


def xlsx_rows(path):
    with ZipFile(path) as z:
        infos=z.infolist()
        need(len(infos)<500 and len(infos)==len(set(z.namelist())) and
             sum(x.file_size for x in infos)<16_000_000 and not any(x.flag_bits&1 for x in infos),
             "文件含有加密、重复或过大的内容，请另存为单表纯值文件")
        need(not any("vba" in n.lower() or "externallinks/" in n.lower() for n in z.namelist()),
             "请移除宏或外部链接，再导入纯值表")
        wb=xml(z,"xl/workbook.xml")
        sheets=wb.findall('{*}sheets/{*}sheet')
        need(len(sheets)==1 and sheets[0].get("state","visible")=="visible","仅支持一张可见数据表，请单独另存要报价的工作表")
        rid=next((v for k,v in sheets[0].attrib.items() if k.endswith('}id')),None)
        rels=xml(z,"xl/_rels/workbook.xml.rels")
        target=next((x.get("Target","") for x in rels if x.get("Id")==rid and x.get("TargetMode")!="External"),"")
        name=posixpath.normpath(posixpath.join("xl",target)).lstrip("/")
        need(name.startswith("xl/worksheets/"),"无法识别工作表路径")
        ws=xml(z,name)
        need(ws.find('.//{*}mergeCell') is None,"请取消商品区域的合并单元格")
        need(not any(c.get("hidden") in ("1","true") for c in ws.findall(".//{*}col")),"有隐藏列，请核对后显示或删除")
        ss=[text_parts(s) for s in xml(z,"xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        styles=[]
        if 'xl/styles.xml' in z.namelist():
            st=xml(z,"xl/styles.xml")
            fmts={int(x.get("numFmtId")):x.get("formatCode","") for x in st.findall("{*}numFmts/{*}numFmt")}
            for s in st.findall("{*}cellXfs/{*}xf"):
                code=int(s.get("numFmtId","0"))
                pat=fmts.get(code,"")
                styles.append(("rate" if code in (9,10) or '%' in pat else
                               "date" if 14<=code<=22 or 27<=code<=36 or 45<=code<=47 or 50<=code<=58 or re.search("[dyhs]",pat,re.I) else "num"))
        rows=[]
        last=0
        for row in ws.findall("{*}sheetData/{*}row"):
            n=int(row.get("r",last+1))
            need(n>last and n<1000000,"表格行号异常，请重新保存")
            last=n
            need(row.get('hidden') not in ('1','true'),f"第{n}行已隐藏或被筛选，请核对")
            cells={}
            for c in row.findall('{*}c'):
                ref=c.get('r','')
                m=re.fullmatch('([A-Z]{1,2})([0-9]+)',ref)
                need(m and int(m[2])==n,"单元格坐标异常")
                idx=0
                for a in m[1]:
                    idx=idx*26+ord(a)-64
                need(idx<=64 and idx not in cells,ref+" 超过64列或坐标重复")
                need(c.find("{*}f") is None,ref+" 含公式，请核对后粘贴为值")
                v=c.findtext("{*}v") or ""
                t=c.get("t","n")
                if t=="inlineStr":
                    v=text_parts(c)
                elif t=="s":
                    need(v.isdigit() and int(v)<len(ss),ref+" 文本索引无效")
                    v=ss[int(v)]
                elif t=="n" and v:
                    sty=int(c.get("s",0))
                    need(0<=sty<max(len(styles),1),ref+" 样式编号无效")
                    f=styles[sty] if styles else "num"
                    need(f!='date',ref+" 是日期格式，请改为普通数值")
                    need(re.fullmatch(r"\d{1,16}(\.\d{1,16})?([Ee][+-]?\d{1,2})?",v),ref+" 数值异常")
                    dec=Decimal(v)
                    v=format((dec*100 if f=='rate' else dec).normalize(),'f')+('%' if f=='rate' else '')
                elif t not in ('n','str'):
                    raise Problem(ref+" 含错误、布尔或日期值，需改为文本或数值")
                cells[idx]=v
            if any(cells.values()):
                rows.append((n,[cells.get(j,"") for j in range(1,max(cells)+1)]))
        return rows


def read_table(path):
    path=Path(path)
    need(path.stat().st_size<5_000_000,"文件超过5 MB，请分批处理")
    ext=path.suffix.lower()
    if ext==".xlsx":
        try:
            rows=xlsx_rows(path)
        except (BadZipFile,ET.ParseError,KeyError,TypeError,IndexError,NotImplementedError,RuntimeError) as e:
            raise Problem("无法读取工作簿，请另存为单表纯值 XLSX 或 UTF-8 CSV") from e
    else:
        need(ext in ('.csv','.tsv'),"商品表仅支持 CSV、TSV 或 XLSX")
        try:
            txt=path.read_text(encoding='utf-8-sig')
        except UnicodeError:
            txt=path.read_text(encoding='gb18030')
        rows=[(n,r) for n,r in enumerate(csv.reader(io.StringIO(txt),delimiter='\t' if ext=='.tsv' else ',',strict=True),1) if any(r)]
    need(2<=len(rows)<=MAX_ROWS+1,f"表格应有一行表头及1至{MAX_ROWS}行商品")
    head=rows.pop(0)[1]
    while head and not head[-1].strip():
        head.pop()
    labels=[ALIASES.get(h.strip(),h.strip()) for h in head]
    keys=[HEADS.get(h,h) for h in labels]
    need(len(keys)==len(set(keys)),"存在重复或等义的表头，请保留一列")
    need({'name','cost','qty'}<=set(keys),"缺少品名、销售数量或采购单价，请使用模板")
    need(set(keys)<=set(HEADS.values()),"请核对无法识别的列 "+",".join(set(keys)-set(HEADS.values())))
    items=[]
    for n,values in rows:
        need(not any(values[len(keys):]),f"第{n}行超出表头，请检查逗号及分隔符")
        d={k:v.strip() for k,v in zip(keys,values) if v.strip()}
        if not d:
            continue
        need({'name','cost','qty'}<=set(d),f"第{n}行缺少品名、数量或采购价")
        for k in d:
            need(not d[k].startswith(('=','+','-','@')),f"第{n}行 {k} 带公式前缀或负值，请核对")
        if 'margin' in d:
            d["target"]={"margin":d.pop('margin')}
        for k,key,title in [('packaging','unit_costs','包装'),('extra','unit_costs','其他'),
                            ('fixed','fixed','本行固定费'),('freight','fixed','运费')]:
            if k in d:
                d.setdefault(key,{})[title]=d.pop(k)
        items.append(d)
    return items
