"""Entry point. Use python -B scripts/quote.py --help for usage."""
import sys
sys.dont_write_bytecode=True
from argparse import ArgumentParser
import csv
import json
import shutil
import tempfile
from pathlib import Path

from pricing import Problem, VERSION, evaluate, compare, need, integer, F
from inputs import load_json,read_table
from documents import html, project, NAMES, money
from trade import plans,history
from workbook import customer,internal


def qprice(row,which):
    return row["quotes"].get(which,{}).get("price","—")


def report(results):
    out=["# 订单测算 · 仅供内部使用","",
         "报价与采购成本分开核算。各方案独立，不可相加。金额为本次快照，修改条件后请重算。",""]
    for tag,r in results:
        c,b=r['currency'],r['base']
        out.extend(["## "+tag,"",f"已知成本 **{b} {money(r['known_cost'])}**，单价与报价总额用 {c}，已知成本、扣费及利润用 {b}。"])
        if b!=c:
            out.append(f"汇率按 1 {c} = {r['fx']} {b}，{r['fx_note'] or '来源时间待核实'}。")
        if r["shared"]:
            out.append("共享费用 "+"、".join(k+" "+v for k,v in r['shared'].items())+"。分摊采用"+{"quantity":"销售数量","weight":"整行权重","cost":"行直接成本",None:"单行计入或待确认"}[r['allocate']]+"。")
        out+=["",f"销售费率 {r['fee']}，按{'含税' if r['fee_basis']=='gross' else '未税'}销售额计。加计税率 {r['tax'] or '未指定'}。预留让价 {r['reserve']}"+("（试算）" if r['reserve_assumed'] else "")+"。",""]
        if r['totals']:
            out+=["| 方案 | 报价总额 | 计入收入 | 销售扣费 | 预计利润 | 利润率 | 成本加成 | 判断 |",
                  "|---|---:|---:|---:|---:|---:|---:|---|"]
            for key,v in r['totals'].items():
                warn="，注意 "+'、'.join(v['below']) if v.get('below') and key!='break_even' else ""
                status="保本线" if key=="break_even" else v['status']
                out+=[f"| {NAMES[key]} | {money(v['gross'])} | {money(v['revenue'])} | {money(v['fee'])} | {money(v['profit'])} | {v['margin'] or '无收入'} | {v['markup'] or '—'} | {status+warn} |"]
            out.append("")
        for x in r['items']:
            out+=[f"### {x['sku']}　{x['name']} {x['spec']}　{x['qty']}{x['unit']}","",
                  f"采购 {x['buy_packs']} × {x['buy_price']} = {x['purchase']}，每包 {x['pack_size']}{x['unit']}，预计损耗 {x['loss']}。"]
            for label,k in [('每销售单位','unit_costs'),('本行固定','fixed')]:
                if x[k]:
                    out.append(label+"费用　"+"、".join(a+" "+b for a,b in x[k].items())+"。")
            if 'cost' in x:
                out+=[f"本行成本 {x['cost']}，含共享分摊 {x['allocated']}。单位成本约 {x['unit_cost'].rstrip('0').rstrip('.')}。目标为{x['target']}。","",
                      f"保本参考 **{qprice(x,'break_even')}**　目标成交 **{qprice(x,'target')}**　建议开价 **{qprice(x,'ask')}**。"]
                if 'discounted' in x:
                    out.append(f"按预留幅度让价后单价 {x['after_discount']}，预计利润 {x['discounted']['profit']}，利润率 {x['discounted']['margin'] or '无收入'}。")
            if x["surplus"] or F(x["funding"]):
                out.append(f"本行采购及履约支出 {x['cash_out']}，余量 {x['surplus']}，留库 {x['stock']}，抵减 {x['stock_value']}，账期资金成本 {x['funding']}。")
            if x.get("strategies") and len(r['items'])<=5:
                out+=["","| 报价方式 | 单价 | 预计利润 | 单价打折 | 整单打折 |","|---|---:|---:|---|---|"]
                for a in x["strategies"]:
                    out.append(f"| {a['label']} | {a['price']} | {a['profit']} | {'达标' if a['discount_ok'] else '不足'} | {'达标' if a['order_discount_ok'] else '不足'} |")
                out.append("")
            for k in ["bid","offer"]:
                v=x['quotes'].get(k)
                if v and 'status' in v:
                    out.append(f"{NAMES[k]} {v['price']}，利润 {v['profit']}，利润率 {v['margin'] or '无收入'}，{v['status']}。")
                    if k=='bid' and F(v["cut_needed"])>0:
                        out.append("在此价格下，成本降到零也无法达标。" if F(v["max_cost"])<0 else f"若价格不变，成本至少需降低 {v['cut_needed']}，每{ x['unit'] }按报价精度折算需降约 {v['cut_per_unit']} {b}。")
                    if k=='bid' and v.get("minimum_qty"):
                        n=v["minimum_qty"]
                        out.append(f"按现有单价、单位费用和固定费用不变，{'最低数量 '+str(n) if type(n)==int else n}。")
            out.append("")
        for s in r['notes']:
            out.extend(["- "+s])
        out.append("")
    if len(results)>1:
        out+=["## 方案对照","", "| 方案 | 已知成本 | 开价总额 | 按还价成交利润 |","|---|---:|---:|---:|"]
        for label,r in results:
            out.append(f"| {label} | {r['known_cost']} | {r['totals'].get('ask',{}).get('gross','—')} | {r['totals'].get('bid',{}).get('profit','—')} |")
    return "\n".join(out).replace("<","&lt;").replace(">","&gt;").replace("[","&#91;").replace("]","&#93;")


def make_results(data,tier,options):
    if tier:
        sizes=[integer(a.strip(),"档位数量") for a in tier.split(",")]
        need(1<=len(sizes)<=40 and sizes==sorted(set(sizes)),"档位请按升序填写，不能重复，最多40档")
        need(len(data.get('items',[]))==1,"数量阶梯仅用于单款，请分别测算")
        item=data['items'][0]
        need(isinstance(item,dict),"商品行格式不正确")
        variations=[{"label":f"订购 {q}","item":{"qty":q}} for q in sizes]
        results=list(compare(data,variations).items())
        for _,r in results:
            if "freight_tiers" not in item:
                r["notes"].append("未提供分档物流费用，各档沿用原成本条件，需核实运费。")
            if "buy_tiers" not in item:
                r["notes"].append("未提供供应商阶梯价，各档沿用原采购价。")
        return results
    results=[("原订单",evaluate(data))]
    if options:
        other=compare(data,load_json(options))
        need("原订单" not in other,"情景名称请与原订单区分")
        results.extend(other.items())
    return results


def save(parent,results,doc,want_pdf):
    target=Path(parent).absolute()
    need(not target.exists(),"输出目录已存在，请另取一个新目录，避免覆盖旧版")
    target.parent.mkdir(exist_ok=True,parents=True)
    temp=Path(tempfile.mkdtemp(prefix=".sq-",dir=target.parent))
    notes=[]
    try:
        p=temp/'internal'
        p.mkdir()
        (p/'calculation.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
        (p/'review.md').write_text(report(results),encoding="utf-8")
        internal(p/'review.xlsx',results)
        if doc:
            pub=temp/('draft' if doc['draft'] else 'customer')
            pub.mkdir()
            (pub/'quotation.html').write_text(html(doc),encoding="utf-8")
            customer(pub/'quotation.xlsx',doc)
            if want_pdf:
                try:
                    from pdf_output import pdf_bytes
                    binary=pdf_bytes(doc)
                    need(binary.startswith(b'%PDF-'),"PDF 生成失败")
                except Exception as e:
                    notes.append(f"未生成 PDF（{type(e).__name__}），请打开 quotation.html，打印为 PDF，关闭浏览器页眉页脚。")
                else:
                    (pub/'quotation.pdf').write_bytes(binary)
        need(not target.exists(),"输出路径已占用")
        temp.rename(target)
    finally:
        if temp.exists():
            shutil.rmtree(temp,ignore_errors=True)
    return {"output":str(target),"files":[str(f.relative_to(target)) for f in sorted(target.rglob("*")) if f.is_file()],"notes":notes}


def cli():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):
            stream.reconfigure(encoding="utf-8")
    parser=ArgumentParser(description="商掌柜 · 智能报价。默认只测算，不产生对客文件。")
    parser.add_argument("--version",action="version",version=VERSION)
    parser.add_argument("input",help="UTF-8 订单 JSON，配合 --table 时只填订单级参数")
    parser.add_argument("--table",help="导入一个单表纯值 XLSX 或 CSV/TSV")
    parser.add_argument("--out",help="新建输出目录，不覆盖已有目录")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--tiers",help="单款数量档位，逗号分隔。如 500,1000,3000")
    group.add_argument("--compare",help="情景清单 JSON，仅内部比较")
    group.add_argument("--plans",help="比较供应商、客户分级和备选交易条件")
    parser.add_argument("--history",help="只读历史 JSON")
    parser.add_argument("--as-of",help="核对有效期的当地日期")
    parser.add_argument("--record",action="store_true",help="将正式报价留存在新输出目录的内部文件")
    parser.add_argument("--client",choices=["ask","target","bid","offer"],help="选择一种对客价格，默认草稿")
    parser.add_argument("--lang",choices=["zh","en"],default="zh",help="对客文档语言，商品信息沿用原文")
    parser.add_argument("--pdf",action="store_true",help="使用本机已有排版能力生成 PDF，缺失则改用 HTML 打印")
    parser.add_argument("--release",action="store_true",help="已核实公开条款，去掉草稿标识，不执行发送")
    parser.add_argument("--accept-below",action="store_true",help="经营户明确接受低于目标的价格")
    parser.add_argument("--json",action="store_true",help="以 JSON 返回测算结果与文件列表")
    args=parser.parse_args()
    try:
        need(not args.client or (args.out and not args.compare and not args.plans),"对客输出需 --out，情景比较仅限内部")
        need(not (args.release or args.pdf) or args.client,"请指定 --client 价格类型")
        need(not args.accept_below or args.release,"仅正式报价可标明确认低于目标")
        obj=load_json(args.input)
        need(isinstance(obj,dict),"订单 JSON 应为对象")
        if args.table:
            need("items" not in obj,"--table 和 items 不能同时使用，避免覆盖或重复计费")
            obj['items']=read_table(args.table)
        results=make_results(obj,args.tiers,args.compare)
        if args.plans:
            results.extend(plans(obj,args.plans))
        ledger=None
        if args.record or args.history:
            need(len(results)==1,"请选定唯一方案后再核对历史")
            need(not args.record or args.release,"仅已确认正式报价可留存")
            ledger=history(obj,results[0][1],args.history,args.as_of,args.client if args.record else None)
        if args.release and obj.get("public",{}).get("expires"):
            from datetime import date
            today=date.fromisoformat(args.as_of) if args.as_of else date.today()
            need(date.fromisoformat(obj["public"]["expires"])>=today,"报价已过期，请重新确认日期")
        doc=None
        if args.client:
            doc=project(obj,[r for _,r in results],args.client,args.lang,bool(args.tiers),args.release,args.accept_below)
        files=save(args.out,results,doc,args.pdf) if args.out else {}
        if args.record:
            dest=Path(args.out)/"internal"/"history.json"
            dest.write_text(json.dumps(ledger,ensure_ascii=False,indent=2),encoding="utf-8")
            files["files"].append("internal/history.json")
        if args.json:
            print(json.dumps({"ok":True,"results":results,**files},ensure_ascii=False))
        else:
            print(report(results))
            if files:
                print("已保存至 "+files["output"])
                print("\n".join(files["files"]+files["notes"]))
    except (OSError,ValueError,KeyError,AttributeError,TypeError,RecursionError,csv.Error,ArithmeticError) as e:
        msg=str(e) if isinstance(e,Problem) else ("请检查目录、文件权限和剩余空间" if isinstance(e,OSError)
            else "无法解析输入，请核对文件编码、表格结构、数字及字段类型")
        print(json.dumps({"ok":False,"error":msg},ensure_ascii=False) if args.json else "未完成 · "+msg,file=sys.stderr)
        return 2
    return 0


if __name__=='__main__':
    raise SystemExit(cli())
