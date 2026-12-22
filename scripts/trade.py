"""Compare private terms. History stays in a user-selected file."""
from datetime import date
from inputs import load_json
from pricing import F,clean,need,check,num,fmt,compare


def plans(data,filename):
    spec=load_json(filename)
    check(spec,"suppliers customers alternatives","方案文件")
    variants=[]
    for supplier in spec.get("suppliers",[]):
        check(supplier,"label item","供应商")
        need('cost' in supplier.get('item',{}),"比价须提供实际采购价")
        variants.append(supplier)
    for c in spec.get("customers",[]):
        check(c,"label target reserve credit","客户等级")
        need(len(data["items"])==1 and "target" not in data["items"][0],"客户分级比较需单品且目标由订单统一设置")
        variants.append(dict(label=c["label"],order={k:v for k,v in c.items() if k!="label"}))
    variants+=spec.get("alternatives",[])
    results=compare(data,variants)
    need("原订单" not in results,"请更换方案名称")
    return list(results.items())


def history(data,result,path,asof,record):
    today=date.fromisoformat(asof) if asof else date.today()
    name=clean(data.get("account"),"客户内部代号")
    rows=load_json(path) if path else []
    need(isinstance(rows,list),"历史文件应为数组")
    if record:
        need(record in result["totals"],"没有完整报价可留存")
        need(all(it.get("sku") for it in data["items"]),"留存需要明确货号")
    public=data.get("public",{})
    issued=date.fromisoformat(public.get("date",today.isoformat()))
    expires=public.get('expires')
    if expires:
        need(date.fromisoformat(expires)>=issued,"报价有效期早于报价日期")
        if today>date.fromisoformat(expires):
            result["notes"].append("当前报价已过有效期，请重新确认。")
    new=[]
    for item in result['items']:
        key=dict(account=name,sku=item["sku"],name=item["name"],spec=item["spec"],unit=item["unit"],
                 currency=result["currency"],tax=result["tax"],qty=item["qty"])
        matches=[r for r in rows if isinstance(r,dict) and all(r.get(k)==v for k,v in key.items()) and date.fromisoformat(r["date"])<=today]
        if matches:
            last=sorted(matches,key=lambda r:r["date"])[-1]
            until=last.get("expires")
            flag="已过期" if until and date.fromisoformat(until)<today else "未过期" if until else "未指定有效期"
            old=num(last["price"],"历史价")
            now=item["quotes"].get(record or "ask")
            delta=fmt(F(now["price"])-old,result["places"]) if now else "无可比价"
            result["notes"].append(f"{item['sku']} 上次 {last['date']} 报 {last['price']} {result['currency']}，{flag}。本次价差 {delta}，需核对运费与付款条件。")
        if record:
            entry=dict(key,date=issued.isoformat(),expires=expires,price=item['quotes'][record]['price'])
            if entry not in rows:
                new.append(entry)
    return rows+new
