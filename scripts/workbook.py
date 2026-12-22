"""Write a static OOXML snapshot on the merchant's machine. No templates or linked data."""
import re
import unicodedata
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
from documents import labels, NAMES
from pricing import need

NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG='http://schemas.openxmlformats.org/package/2006/relationships'
XML='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
STYLE=('<styleSheet xmlns="'+NS+'"><fonts count="5">'+
       ''.join('<font>'+('<b/>' if weight else '')+f'<sz val="{size}"/><color rgb="FF{color}"/><name val="Microsoft YaHei"/></font>'
               for size,color,weight in [(10,'193847',False),(16,'183846',True),(10,'FFFFFF',True),(11,'066657',True),(10,'535F70',False)])+
       '</fonts><fills count="7"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'+
       ''.join(f'<fill><patternFill patternType="solid"><fgColor rgb="FF{s}"/><bgColor indexed="64"/></patternFill></fill>'
               for s in ['183846','E1F1EC','EFF4F6','FFFFFF','FFF2D8'])+
       '</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
       '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>')
# 0 plain, 1 title, 2 header, 3 highlight, 4 muted, 5 striped, 6 warning
FORMATS=[(0,5),(1,5),(2,2),(3,3),(4,4),(0,4),(0,6)]


def wrap_width(s):
    return sum(2 if unicodedata.east_asian_width(c) in ('W','F') else 1 for c in s)


def writer(path,sheet,widths,rows,freeze=0):
    """Rows are (format index, list of typed values, merged to last column)."""
    letters="ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    end=letters[len(widths)-1]
    frozen=(f'<pane ySplit="{freeze}" topLeftCell="A{freeze+1}" activePane="bottomLeft" state="frozen"/>' if freeze else '')
    cols=''.join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i,w in enumerate(widths,1))
    lines=[]
    merges=[]
    fmts=[(s,0) for s in range(len(FORMATS))]
    numfmts=['#,##0'+('.'+'0'*d if d else '') for d in range(7)]
    for i,(style,vals,merge) in enumerate(rows,1):
        h=36 if style==1 else 27
        cells=[]
        for j,v in enumerate(vals):
            pos=letters[j]+str(i)
            if isinstance(v,tuple):
                s=str(v[0])
                d=len(s.partition('.')[2])
                need(re.fullmatch(r"-?\d+(\.\d+)?",s) and d<=6,"数值超出 Excel 快照精度")
                if len(s.replace(".","").lstrip("-0"))<=15:
                    if (style,d+164) not in fmts:
                        fmts.append((style,d+164))
                    cells.append(f'<c r="{pos}" s="{fmts.index((style,d+164))}"><v>{s}</v></c>')
                    continue
                v=s  # Preserve exact long values as literal strings.
            v=str(v)
            w=sum(widths) if merge else widths[j]
            h=max(h,18*(1+int(wrap_width(v)*1.23/max(2,w-2)))+6)
            text=escape(re.sub('_(?=x[0-9A-Fa-f]{4}_)','_x005F_',v))
            cells.append(f'<c r="{pos}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>')
        if merge:
            merges.append(f'<mergeCell ref="A{i}:{end}{i}"/>')
        lines.append(f'<row r="{i}" ht="{min(400,h)}" customHeight="1">{"".join(cells)}</row>')
    style_defs=[]
    for style,num in fmts:
        font,fill=FORMATS[style]
        align='right' if num else 'left'
        style_defs.append(f'<xf numFmtId="{num}" fontId="{font}" fillId="{fill}" borderId="0" xfId="0" applyAlignment="1" applyFill="1" applyFont="1" applyNumberFormat="1"><alignment horizontal="{align}" vertical="center" indent="1" wrapText="1"/></xf>')
    nums=''.join(f'<numFmt numFmtId="{i+164}" formatCode="{s}"/>' for i,s in enumerate(numfmts))
    styles=STYLE.replace('<fonts ',f'<numFmts count="{len(numfmts)}">{nums}</numFmts><fonts ')+f'<cellXfs count="{len(fmts)}">{"".join(style_defs)}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
    merged=f'<mergeCells count="{len(merges)}">{"".join(merges)}</mergeCells>' if merges else ''
    orient="landscape" if len(widths)>6 else "portrait"
    page=(f'<worksheet xmlns="{NS}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><dimension ref="A1:{end}{len(rows)}"/>'
          f'<sheetViews><sheetView showGridLines="0" workbookViewId="0">{frozen}</sheetView></sheetViews>'
          f'<sheetFormatPr defaultRowHeight="23"/><cols>{cols}</cols><sheetData>{"".join(lines)}</sheetData>{merged}'
          '<pageMargins left="0.35" right="0.35" top="0.5" bottom="0.5" header="0.15" footer="0.15"/>'
          f'<pageSetup paperSize="9" orientation="{orient}" fitToWidth="1" fitToHeight="0"/></worksheet>')
    ct='application/vnd.openxmlformats-officedocument.spreadsheetml.'
    payload={
        '[Content_Types].xml':f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{ct}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{ct}styles+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{ct}worksheet+xml"/></Types>',
        '_rels/.rels':f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml':f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets><sheet name="{sheet}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels':f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{REL}/styles" Target="styles.xml"/></Relationships>',
        'xl/styles.xml':styles,'xl/worksheets/sheet1.xml':page}
    with ZipFile(path,'w',compression=ZIP_DEFLATED) as z:
        for name,xml in payload.items():
            z.writestr(name,(XML+xml).encode("utf-8"))


def customer(path,d):
    l=labels(d)
    rows=[(1,[l["title"]+'    /    '+l['ccy']],True),(6 if d['draft'] else 3,[l['mark']],True)]
    if l['top']:
        rows.append((4,["      ".join(k+"   "+v for k,v in l["top"])],True))
    for a,b in [l['left'],l['right']]:
        rows.append((0,[a+'     '+b],True))
    rows.append((2,l['columns'],False))
    header=len(rows)
    for i,x in enumerate(d['rows']):
        rows.append((0 if i%2==0 else 5,[x['name']+('  /  '+x['spec'] if x['spec'] else ''),(x['qty'],),x['unit'],(x['price'],),(x['total'],)],False))
    if d['tiers']:
        rows.append((3,[l['summary']],True))
    else:
        rows.append((3,[l['total_label']+'  '+d['currency'],"","","",(d["total"],)],False))
    for k,v in l['terms']:
        rows.append((4,[k+"    "+v],True))
    writer(path,'Quotation' if d["lang"]=="en" else "商品报价",[39,16,14,22,23],rows,header)


def internal(path,results):
    rows=[(1,['订单测算   /   内部留存'],True),
          (6,["请勿转发给客户。各方案互相独立。金额为测算快照，变更条件后请重新运行。"],True)]
    for tag,r in results:
        base=r["base"]
        ccy=r["currency"]
        rows.append((3,[tag+f"   ·   已知成本 {base} {r['known_cost']}    /    1 {ccy} = {r['fx']} {base}"],True))
        method={"quantity":"销售数量","weight":"整行权重","cost":"直接成本",None:"无或待定"}[r["allocate"]]
        rows.append((4,[f"让价 {r['reserve']}    销售费率 {r['fee']}    加计税率 {r['tax'] or '未提供'}    分摊依据 {method}"],True))
        targets=list(dict.fromkeys(x["target"] for x in r["items"]))
        rows.append((4,["核算目标    "+("  /  ".join(targets) if len(targets)<5 else "多档目标，请逐行核对明细")],True))
        rows.append((2,["货号","商品","数量","方案","单价 "+ccy,"总额 "+ccy,"成本 "+base,"费用 "+base,"利润 "+base,"利润率","成本加成","判断"],False))
        for i,x in enumerate(r['items']):
            for key,v in x['quotes'].items():
                a=[x['sku'],x['name']+('  /  '+x['spec'] if x['spec'] else ''),(x['qty'],),NAMES[key],(v['price'],),(v['gross'],)]
                b=[(x['cost'],),(v['fee'],),(v['profit'],),v['margin'] or "—",v['markup'] or "—",v['status']] if 'cost' in x else ["待分摊"]+[""]*5
                rows.append((6 if v.get("status") in ("亏损","未达标") else 5 if i%2 else 0,a+b,False))
        for key,v in r["totals"].items():
            rows.append((3,["合计","","",NAMES[key],"",(v["gross"],),(r["known_cost"],),(v["fee"],),(v["profit"],),v["margin"] or "—",v["markup"] or "—",v["status"]],False))
        for n in r['notes']:
            rows.append((4,[n],True))
    writer(path,"内部测算",[16,22,14,14,18,19,18,17,18,14,14,19],rows,2)
