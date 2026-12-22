"""Renderers receive a fresh public record. Never pass raw input or internal reports to a client renderer."""
from datetime import date
from decimal import Decimal
from html import escape
import re
import unicodedata
from pricing import Problem, need, check, clean, F

NAMES={"break_even":"保本参考","target":"目标成交","ask":"建议开价","bid":"客户还价","offer":"指定报价"}
PUBLIC="seller buyer number date expires payment shipping delivery contact tax_note"
PRIVATE=re.compile(r"进价|采购价|采购成本|拿货价|底价|保本|供货成本|内部|成本|利润|毛利|纯利|净利|返点|返利|佣金|最低价|让价|还价|供应商底|议价|"
                   r"\b(?:costs?|margin|profit|markup|commission|lowest price|internal|floor price|break[- ]?even|wholesale cost|reserve)\b",re.I)
LIMITS={"seller":60,"buyer":60,"number":32,"date":10,"expires":10,"contact":64}


def public_text(value,key,limit=96):
    t=clean(value,key,limit,True)
    normalized=unicodedata.normalize("NFKC",t)
    need(not PRIVATE.search(normalized) and not PRIVATE.search(re.sub(r'\s+','',normalized)),
         f"{key} 疑似含内部经营信息，请改用纯对客文字")
    need(not normalized.startswith(("=","@","+","-")) or (key=="contact" and re.fullmatch(r"\+[0-9 ()-]+",normalized)),
         key+" 不可带公式前缀")
    need(not re.search(r"[<>]|(?:https?|file|data):|_x[0-9A-Fa-f]{4}_",normalized,re.I),
         key+" 含链接、标签或特殊转义，需改成普通文字")
    return t


def project(data,reports,which,lang="zh",tiers=False,release=False,allow_below=False):
    need(which in ("ask","target","bid","offer"),"对客价格需明确选择 ask、target、bid 或 offer")
    need(lang in ('zh','en'),"报价单语言仅支持 zh 或 en")
    pub=data.get('public',{})
    check(pub,PUBLIC,"public")
    meta={k:public_text(v,k,LIMITS.get(k,104)) for k,v in pub.items() if v!=""}
    for k in ('date','expires'):
        if k in meta:
            try:
                need(date.fromisoformat(meta[k]).isoformat()==meta[k],"日期请用 YYYY-MM-DD")
            except ValueError as e:
                raise Problem("请核对日期，格式 YYYY-MM-DD") from e
    need("expires" not in meta or ("date" in meta and meta["date"]<=meta["expires"]),"有效期需配合报价日期且不得早于报价日期")
    if release:
        missing=[k for k in ("date","seller","shipping","tax_note") if not meta.get(k)]
        need(not missing,"正式单请补齐 "+",".join(missing))
        need(not data.get("pending"),"仍有待核实事项，只可生成草稿")
        need(not (which=='ask' and 'reserve' not in data),"请确认让价空间后再用建议开价出正式单")
        need(not any(re.search(r'待确认|待核实|未定|待补|TBD|sample|示例|DEMO[- ]',s,re.I) for s in meta.values()),
             "请替换示例信息或未确认的商务条件")
        need(reports[0]["base"]==reports[0]["currency"] or (reports[0]["fx_note"] and not re.search(r"模拟|示例|sample|demo|假设",reports[0]["fx_note"],re.I)),
             "正式跨币种报价请记录汇率来源与时间")
    report=reports[0]
    if report['tax'] and F(report['tax'].strip('%'))>0:
        need(not re.search(r'未税|不含税|另计税|excludes? tax|tax excl|tax.free',meta.get("tax_note",""),re.I),
             "已计算含税价，但公开条款写了未税，请核对")
        for s in re.findall(r'(\d+(?:\.\d+)?)\s*[%％]',meta.get('tax_note','')):
            need(F(s)==F(report['tax'][:-1]),"公开税率与测算不一致")
    rows=[]
    need(tiers or len(reports)==1,"多个独立方案不能拼成一笔订单")
    for r in reports:
        need(not r["unassigned"],"请确认混批费用分摊方式后再生成客户文件")
        need(which in r['totals'],"所选报价缺少商品行，请补齐目标或价格")
        if release and r["totals"][which].get("below"):
            need(allow_below,"存在亏损或低于目标的行，先核实是否接受，再允许出正式单")
        for x in r['items']:
            q=x["quotes"][which]
            need(F(q['price'])>0 and F(q['gross'])>0,"客户报价单含零价行，请核实")
            rows.append({"name":public_text(x["name"],"商品名",72),"spec":public_text(x["spec"],"规格",96),
                         "unit":public_text(x["unit"],"单位",12),"qty":x['qty'],"price":q['price'],"total":q['gross']})
    if not tiers:
        need(sum(F(x['total']) for x in rows)==F(report['totals'][which]['gross']),"客户报价总额校验不一致")
    return dict(meta=meta,currency=report['currency'],rows=rows,lang=lang,tiers=tiers,draft=not release,
                total=None if tiers else report['totals'][which]['gross'])


def labels(d):
    en=d["lang"]=="en"
    def tr(zh,us):
        return us if en else zh
    m=d["meta"]
    cur=d['currency']
    title=tr("数量阶梯报价","Volume quotation") if d['tiers'] else tr("商品报价单","Quotation")
    mark=tr("草稿 · 供核对","DRAFT / FOR REVIEW") if d['draft'] else tr("正式报价","QUOTATION")
    head=[tr("报价编号","Quote no."),tr("报价日期","Issued"),tr("有效期至","Valid until")]
    top=[(s,m[k]) for s,k in zip(head,('number','date','expires')) if m.get(k)]
    left=(tr("报价方","Seller"),m.get("seller","—"))
    right=(tr("客户","Prepared for"),m.get("buyer","—"))
    columns=[tr("品名与规格","Product / Specification"),tr("数量","Qty"),tr("单位","Unit"),tr("单价","Unit price"),tr("金额","Amount")]
    terms=[]
    for k,zh,us in [('shipping','包装与运输','Shipping'),('tax_note','税费','Tax'),('delivery','交付','Delivery'),
                    ('payment','付款方式','Payment'),('contact','业务联系','Contact')]:
        if m.get(k):
            terms.append((tr(zh,us),m[k]))
    total_label=tr('报价合计','Total')
    separate=tr("各档数量独立报价，请选定一档，金额不累加。","Each quantity is a separate option. Select one tier only.")
    if d['tiers']:
        summary=separate
    else:
        summary=total_label+"   "+cur+"  "+money(d["total"])
    return dict(title=title,mark=mark,top=top,left=left,right=right,columns=columns,terms=terms,
                total_label=total_label,summary=summary,ccy=tr("币种","Currency")+"  "+cur,
                info=tr("交易条件","Terms"),page=tr("页","Page"))


def money(s):
    return f"{Decimal(s):,f}"


def html(d):
    lab=labels(d)
    e=escape
    blocks=lambda parts:"".join("<div><small>"+e(a)+"</small><b>"+e(b)+"</b></div>" for a,b in parts)
    body=""
    for row in d['rows']:
        body+="<tr><td><strong>"+e(row['name'])+"</strong><small>"+e(row["spec"])+"</small></td>"
        for v in [f"{row['qty']:,}",row['unit'],money(row['price']),money(row['total'])]:
            body+="<td>"+e(v)+"</td>"
        body+="</tr>"
    terms="<h3>"+lab['info']+"</h3><section>"+blocks(lab['terms'])+"</section>" if lab['terms'] else ""
    return """<!doctype html><html lang="%s"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>%s</title><style>
@page{size:A4;margin:18mm 15mm}*{box-sizing:border-box}
body{font:15px/1.55 Arial,'Microsoft YaHei','Noto Sans CJK SC',sans-serif;margin:0;background:#edf3f3;color:#132f3b}
main{max-width:920px;margin:30px auto;padding:6%%;background:white;border-top:6px solid #09766a}
header,aside,article{display:flex;gap:18px;justify-content:space-between;flex-wrap:wrap;align-items:center}
h1{font-size:32px;margin:6px 0 20px}header{color:#087266;letter-spacing:1px;font-weight:700}
small{display:block;color:#506774;font-size:13px;font-weight:400}
aside{background:#f1f6f6;padding:20px;margin:22px 0}aside div{flex:1;min-width:120px}
div,small,strong,b,td{overflow-wrap:anywhere}
table{border-collapse:collapse;width:100%%;table-layout:fixed;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:12px 6px;border-bottom:1px solid #d6e3e3}
th{color:white;background:#193847}th:first-child,td:first-child{text-align:left;width:34%%}
th:nth-child(2){width:14%%}th:nth-child(3){width:12%%}tr,section div,footer{break-inside:avoid}
footer{text-align:right;background:#e1f1ec;padding:18px;color:#09594f;font-weight:700;font-size:19px}
h3{margin:32px 0 10px;font-size:16px;break-after:avoid}section div{display:flex;gap:16px;padding:8px 0;border-bottom:1px solid #edf3f4}
section small{min-width:110px}section b{font-weight:400}
@media screen and (max-width:620px){main{margin:0;padding:4%%}table{font-size:12px}th,td{padding:8px 3px}small{font-size:11px}footer{font-size:16px}}
@media print{body{background:white;font-size:10pt;print-color-adjust:exact;-webkit-print-color-adjust:exact}main{padding:16px 0;margin:0}thead{display:table-header-group}}
</style><main><header>%s<span>%s</span></header><h1>%s</h1><article>%s</article><aside>%s</aside>
<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table><footer>%s</footer>%s</main></html>"""%(
    d["lang"],lab["title"],lab["mark"],lab["ccy"],lab["title"],blocks(lab["top"]),blocks([lab["left"],lab["right"]]),
    "".join("<th>"+e(k)+"</th>" for k in lab["columns"]),body,lab["summary"],terms)
