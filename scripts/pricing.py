"""Exact unit arithmetic. Round explicitly at the line settlement boundary."""
import re
import unicodedata
from fractions import Fraction as F
from math import ceil, floor
from copy import deepcopy

VERSION = "2.1.0"
MAX_ROWS = 500
MAX_QTY = 10**9


class Problem(ValueError):
    """Input validation error shown to the operator."""


def need(ok, message):
    if not ok:
        raise Problem(message)


def check(obj, keys, path):
    need(type(obj) is dict, path+" 应为一组字段")
    bad = set(obj)-set(keys.split())
    need(not bad, f"{path} 有未识别的字段 {', '.join(sorted(map(str,bad)))}，请核对后再算")


def clean(s, name, limit=64, optional=False):
    need(isinstance(s,str) and len(s.strip())<=limit and (optional or s.strip()),
         f"{name} 请填{limit}字以内的文本")
    need(not any(unicodedata.category(c) in ("Cc","Cf","Cs") for c in s),
         f"{name} 有不可见控制字符，请重新填入")
    return s.strip()


def num(x, name="金额", positive=False):
    s=str(x).strip()
    need(re.fullmatch(r"[0-9]{1,13}(?:\.[0-9]{1,10})?",s),
         f"{name} 需填非负十进制数（不含币种、千分位或公式，最多10位小数）")
    n=F(s)
    need(not positive or n>0,name+" 必须大于0")
    return n


def integer(x,name,lo=1,hi=MAX_QTY):
    n=num(x,name)
    need(n.denominator==1 and lo<=n<=hi,f"{name} 应为 {lo} 至 {hi} 之间的整数")
    return int(n)


def rate(x,name,upper=1):
    need(isinstance(x,str) and x.strip().endswith(("%","％")),name+" 请写明百分号，如 20% 或 0.5%")
    r=num(x.strip()[:-1],name)/100
    need(r<upper,f"{name} 需小于 {upper*100}%")
    return r


def rnd(x,d=2):
    v=F(x)*10**d
    return F((1 if v>=0 else -1)*floor(abs(v)+F(1,2)),10**d)


def up(x,d=2):
    return F(ceil(x*10**d),10**d)


def fmt(x,d=2):
    n=int(rnd(x,d)*10**d)
    a,b=divmod(abs(n),10**d)
    return ("-" if n<0 else "")+str(a)+(f".{b:0{d}d}" if d else "")


def pct(x,d=2):
    return fmt(x*100,d)+"%" if x is not None else None


def short(x):
    return fmt(x,10).rstrip("0").rstrip(".")


def amounts(raw,field):
    need(isinstance(raw,dict) and len(raw)<=50,field+" 请填费用名与金额")
    out={}
    for k,v in raw.items():
        label=clean(k,field,32)
        need(label not in out,field+" 中费用名称重复")
        out[label]=num(v,field+"."+label)
    return out


def band(bands,qty,title):
    need(type(bands) is list and 0<len(bands)<=100,title+" 清单为空或过长")
    prev=0
    result=None
    for row in bands:
        need(type(row) is list and len(row)==2,title+" 需按 [[起始数量,金额],...] 填写")
        start=integer(row[0],title+"起始量")
        value=num(row[1],title+"金额")
        need(start>prev,title+" 起始数量必须严格递增")
        if qty>=start:
            result=value
        prev=start
    need(result is not None,title+" 未覆盖当前数量")
    return result


def goal(raw):
    check(raw,"margin markup profit","target")
    need(len(raw)==1,"目标只能指定一种，请分别比较销售利润率、成本加成和指定利润")
    k,v=next(iter(raw.items()))
    return (k,num(v,"目标利润") if k=="profit" else rate(v,"目标比例",1 if k=="margin" else 100))


def money_digits(ccy):
    if ccy in "JPY KRW VND CLP ISK XAF XOF XPF UGX RWF PYG BIF DJF GNF KMF VUV".split():
        return 0
    if ccy in "BHD IQD JOD KWD LYD OMR TND".split():
        return 3
    return 2


ROOT=("base currency fx fx_note places base_places money_places target reserve fee fee_basis tax "
      "shared allocate items public pending tick credit account")
ITEM=("sku name spec unit qty cost pack min_buy buy_step loss unit_costs fixed "
      "buy_tiers freight_tiers sell_step min_sale target bid weight offer stock")


class Order:
    def __init__(self,data):
        check(data,ROOT,"订单")
        self.data=data
        self.notes=[]
        self.base=clean(data.get("base","CNY"),"成本币种",3).upper()
        self.ccy=clean(data.get("currency",self.base),"报价币种",3).upper()
        for code in [self.base,self.ccy]:
            need(re.fullmatch("[A-Z]{3}",code),"币种请用三位代码，如 CNY、USD")
        if self.base!=self.ccy:
            need("fx" in data,f"缺少换算率，请提供1 {self.ccy}等于多少 {self.base}")
        self.fx=num(data.get("fx",1),"汇率",True)
        need(self.base!=self.ccy or self.fx==1,"同币种汇率应为1")
        self.fx_note=clean(data.get("fx_note",""),"汇率依据",120,True)
        if self.ccy!=self.base and not self.fx_note:
            self.notes.append("汇率未标明来源和时间，仅按输入值试算。")
        self.bd=integer(data.get("base_places",money_digits(self.base)),"成本结算小数位",0,6)
        self.md=integer(data.get("money_places",money_digits(self.ccy)),"报价结算小数位",0,6)
        need(self.ccy!=self.base or self.bd==self.md,"同币种的金额精度应一致")
        self.places=integer(data.get("places",self.md),"单价小数位",0,6)
        self.tick=num(data.get("tick",fmt(F(1,10**self.places),self.places)),"开价步长",True)
        need(rnd(self.tick,self.places)==self.tick,"开价步长超过单价精度")
        self.fee=rate(data.get("fee","0%"),"销售费率")
        need("fee" in data or "fee_basis" not in data,"指定收费基数时还需填写费率 fee")
        self.basis=data.get("fee_basis","net")
        need(self.basis in ("gross","net"),"fee_basis 仅可填 net 或 gross")
        self.tax=rate(data.get("tax","0%"),"加计税率")
        if self.tax and self.fee:
            need("fee_basis" in data,"有税且有佣金，请确认计费基数 net（未税）或 gross（含税）")
        self.k=(1+self.tax)/self.fx
        self.r=self.fee*(1+self.tax if self.basis=="gross" else 1)
        need(self.r<1,"费用已耗尽销售收入，请检查收费基数及费率")
        self.reserve=rate(data.get("reserve","5%"),"让价幅度")
        self.general=goal(data['target']) if 'target' in data else None
        self.shared=amounts(data.get("shared",{}),"共享费用")
        self.alloc=data.get("allocate")
        need(self.alloc in (None,"quantity","cost","weight"),"分摊依据应为 quantity、cost 或 weight")
        pending=data.get("pending",[])
        need(isinstance(pending,list) and len(pending)<=50,"pending 请填待核实事项列表")
        self.pending=[clean(x,"待核实事项",120) for x in pending]
        self.notes+=["待核实 · "+x for x in self.pending]
        items=data.get("items")
        need(isinstance(items,list) and 1<=len(items)<=MAX_ROWS,f"需要 1 至 {MAX_ROWS} 行商品")
        need(len(items)==1 or not self.general or self.general[0]!='profit',
             "整单指定利润不能重复到多行。请为各行指定利润，或先确认整单报价的分配方式。")
        self.lines=[]
        self.codes=set()
        self.identities=set()
        for i,it in enumerate(items,1):
            try:
                self.lines.append(self.prepare(it,i))
            except Problem as e:
                raise Problem(f"商品第{i}行 · {e}") from e
        self.has_target=any(z['goal'] for z in self.lines)
        if 'reserve' not in data and self.has_target:
            self.notes.append("开价暂按可让价5%举例，仅供内部比较，实际可调。")
        if "fee" not in data:
            self.notes.append("未另计平台佣金和收款手续费。")
        if "tax" not in data:
            self.notes.append("未另行计算税额，请核实进销价口径是否一致。")
        self.divide()
        if self.alloc != "weight" and any("weight" in z["source"] for z in self.lines):
            self.notes.append("填写了行权重，但当前分摊未使用它，请核对。")

    def cash(self,x):
        return fmt(x,self.bd)

    def unit(self,x):
        return fmt(x,self.places)

    def prepare(self,it,i):
        check(it,ITEM,"商品")
        sku=clean(it.get('sku','L%03d'%i),"货号",48)
        name=clean(it.get('name'),"商品名",72)
        spec=clean(it.get("spec",""),"规格",96,True)
        unit=clean(it.get("unit","件"),"单位",12)
        need(sku.casefold() not in self.codes,f"货号 {sku} 重复，请合并或区分规格")
        self.codes.add(sku.casefold())
        ident=(name.casefold(),spec.casefold(),unit.casefold())
        if ident in self.identities:
            self.notes.append(f"{sku} 与前行同名同规格，核对是否为重复录入。")
        self.identities.add(ident)
        qty=integer(it.get('qty'),"销售数量")
        sale_step=integer(it.get('sell_step',1),"销售倍数")
        min_sale=integer(it.get('min_sale',1),"销售起订量")
        need(qty>=min_sale and qty%sale_step==0,f"需满足起订量 {min_sale} 和销售倍数 {sale_step}，最近可行量 {ceil(F(max(qty,min_sale),sale_step))*sale_step}")
        pack=integer(it.get('pack',1),"每采购单位对应的销售件数")
        loss=rate(it.get("loss","0%"),"采购损耗")
        step=integer(it.get("buy_step",1),"采购倍数")
        moq=integer(it.get("min_buy",1),"最低采购量")
        required=ceil(qty/(1-loss)/pack)
        count=ceil(F(max(required,moq),step))*step
        need(count<=MAX_QTY,"所需采购量过大，核对损耗与箱规")
        need(("cost" in it)!=("buy_tiers" in it),"采购价 cost 与供应商阶梯 buy_tiers 需要且只能填一项")
        buy=band(it['buy_tiers'],count,"供应商阶梯") if "buy_tiers" in it else num(it["cost"],"采购价")
        per=amounts(it.get("unit_costs",{}),"每销售单位费用")
        fixed=amounts(it.get("fixed",{}),"本行整单费用")
        if "freight_tiers" in it:
            need(not any(re.search("运费|物流|freight|shipping",s,re.I) for s in [*fixed,*per,*self.shared]),"运费已按档计入，请去掉重复运费或明确区分运输环节")
            fixed["运费"]=band(it["freight_tiers"],qty,"运费档位")
        need(not (set(fixed)&set(per) or (set(fixed)|set(per))&set(self.shared)),
             "同名费用出现在多处。若确为不同费用，请标明不同环节")
        direct=buy*count+sum(per.values(),F())*qty+sum(fixed.values(),F())
        surplus=count*pack-ceil(qty/(1-loss))
        stock=integer(it.get('stock',0),"确认可留库存数量",0,surplus)
        credit=rnd(buy*stock/pack,self.bd)
        direct-=credit
        if stock:
            self.notes.append(f"{sku} 确认可留 {stock}{unit}，按采购价抵减 {self.cash(credit)}，不代表已收款。")
        elif surplus:
            self.notes.append(f"{sku} 超出部分全部计入本单，未抵扣可留存余货。")
        if loss:
            self.notes.append(f"{sku} 采购按预计损耗补足，单位附加费用按实际销售数量计。")
        if buy==0:
            self.notes.append(f"{sku} 采购价为零，请核实是否为赠品或自有材料。")
        target=goal(it["target"]) if "target" in it else self.general
        if target and target[0]=='margin':
            need(self.r+target[1]<1,"目标利润率与按销售收入换算的费率合计需低于100%")
        result=dict(sku=sku,name=name,spec=spec,unit=unit,qty=qty,pack=pack,count=count,
                    surplus=surplus,stock=stock,credit=credit,buy=buy,loss=loss,per=per,fixed=fixed,direct=direct,goal=target,
                    min_sale=min_sale,sale_step=sale_step,source=it,share=F(0))
        for k in ('bid','offer'):
            if k in it:
                v=num(it[k],k)
                need(rnd(v,self.places)==v,f"{k} 精度超过单价小数位，请调整 places 或核实单价")
                result[k]=v
        return result

    def divide(self):
        total=sum(self.shared.values(),F())
        need(total==rnd(total,self.bd),"整单共享费用合计请精确到成本币种结算位")
        self.unassigned=False
        if len(self.lines)==1:
            self.lines[0]["share"]=total
        elif total:
            if not self.alloc:
                self.unassigned=True
                self.notes.append("共享费用未指定分摊依据，只计算已有出价的整单利润。")
            else:
                if self.alloc=="quantity":
                    need(len({ln["unit"] for ln in self.lines})==1,"不同销售单位无法直接按件数分摊，请改用成本或总重量")
                weights=[F(x["qty"]) if self.alloc=="quantity" else x["direct"] if self.alloc=="cost"
                         else num(x["source"].get("weight"),"每行总权重",True) for x in self.lines]
                need(all(v>0 for v in weights),"存在零权重，请检查分摊依据")
                denom=sum(weights)
                raw=[total*10**self.bd*w/denom for w in weights]
                pennies=[floor(x) for x in raw]
                leftover=int(total*10**self.bd)-sum(pennies)
                for i in sorted(range(len(raw)),key=lambda j:pennies[j]-raw[j])[:leftover]:
                    pennies[i]+=1
                for x,n in zip(self.lines,pennies):
                    x["share"]=F(n,10**self.bd)
                need(sum(x["share"] for x in self.lines)==total,"分摊未平衡，请复核")
        for z in self.lines:
            z['principal']=rnd(z['direct'],self.bd)+z['share']+z['credit']
            z['interest']=F()
            if 'credit' in self.data:
                terms=self.data['credit']
                check(terms,'days apr prepaid','账期')
                days=integer(terms.get('days'),'账期天数',0,3650)
                apr=rate(terms.get('apr'),'年资金成本率')
                prepaid=rate(terms.get('prepaid','0%'),'已覆盖成本比例',2)
                need(prepaid<=1 and not self.unassigned,'账期需明确费用分摊，预付覆盖比例不能超过100%')
                z['interest']=rnd(z['principal']*(1-prepaid)*apr*days/365,self.bd)
            z['cost']=z['principal']-z['credit']+z['interest']
            need(z['direct']==0 or z['cost']>0,"本行成本小于结算精度，请调高金额精度后重算")


    def settlement(self, price, quantity):
        gross=rnd(price*quantity,self.md)
        excl=rnd(gross/(1+self.tax),self.md)
        revenue=rnd(excl*self.fx,self.bd)
        fee=rnd((gross if self.basis=="gross" else excl)*self.fx*self.fee,self.bd)
        return dict(gross=gross,tax=gross-excl,revenue=revenue,fee=fee)

    @staticmethod
    def target_cost(target, net, fee):
        after=net-fee
        mode,t=target or ('profit',F())
        if mode=='margin':
            return after-net*t
        if mode=='markup':
            return after/(1+t)
        return after-t

    def minimum(self, z, target):
        mode,t=target or ('profit',F())
        c=z['cost']
        numerator=c*(1+t) if mode=='markup' else c+t if mode=='profit' else c
        denom=1-self.r-(t if mode=='margin' else 0)
        p=up(numerator*self.k/(z["qty"]*denom),self.places)
        # Check the realized result after customer settlement, VAT extraction, FX and commission.
        step=F(1,10**self.places)
        for _ in range(10000):
            x=self.settlement(p,z['qty'])
            if self.target_cost(target,x['revenue'],x['fee'])>=c and (not target or mode!='margin' or x["revenue"]):
                return p
            p=max(p+step,up((x["gross"]+F(1,2*10**self.md))/z["qty"],self.places))
        raise Problem("汇率、费率或结算精度导致价格无法稳定达标，请提高结算精度或复核条件")

    def status(self,x,c,t):
        if x['revenue']-x['fee']<c:
            return "亏损"
        if not t:
            return "保本" if x['revenue']-x['fee']==c else "有结余，未设目标"
        if t[0]=="margin" and not x['revenue']:
            return "无销售收入"
        return "达标" if self.target_cost(t,x['revenue'],x['fee'])>=c else "未达标"

    def view(self,x,c,t=None):
        g=x["revenue"]-x["fee"]-c
        return dict(gross=fmt(x["gross"],self.md),tax=fmt(x["tax"],self.md),
                    revenue=self.cash(x["revenue"]),fee=self.cash(x["fee"]),
                    profit=self.cash(g),margin=pct(g/x["revenue"]) if x["revenue"] else None,
                    markup=pct(g/c) if c else None,status=self.status(x,c,t))

    def min_order(self,z,p):
        # Only advertise a verified minimum for a linear order on an exact settlement grid.
        it=z['source']
        if ("credit" in self.data or len(self.lines)>1 or self.tax or self.fee or self.fx!=1 or self.ccy!=self.base or
            z['pack']!=1 or z['loss'] or self.places>self.md or
            any(k in it for k in ("min_buy","buy_step","buy_tiers","freight_tiers"))):
            return None
        v=z['buy']+sum(z['per'].values(),F())
        fixed=sum(z["fixed"].values(),F())+z['share']
        if v!=rnd(v,self.bd) or fixed!=rnd(fixed,self.bd):
            return None
        mode,t=z['goal'] or ('profit',F())
        a=self.target_cost(z['goal'],p,F())+(t if mode=='profit' else 0)-v
        b=fixed+(t if mode=='profit' else 0)
        if a<0 or (a==0 and b>0) or (p==0 and mode=='margin'):
            return "数量增加也无法达到该目标"
        n=max(z['min_sale'],ceil(b/a) if a else 1)
        n=ceil(F(n,z['sale_step']))*z['sale_step']
        return n if n<=MAX_QTY else "超过支持范围"

    def run(self):
        rows=[]
        amounts_by_kind={}
        cost=sum((z["cost"] for z in self.lines),F())+(sum(self.shared.values(),F()) if self.unassigned else 0)
        for z in self.lines:
            t=z['goal']
            q=z["qty"]
            goal_label=({"margin":"销售利润率 ","markup":"成本加成 ","profit":"指定利润 "}[t[0]]+
                        (self.cash(t[1])+" "+self.base if t[0]=='profit' else short(t[1]*100)+"%")) if t else "未指定"
            detail=dict(sku=z['sku'],name=z['name'],spec=z['spec'],unit=z['unit'],qty=q,
                        target=goal_label,buy_packs=z['count'],pack_size=z['pack'],buy_price=short(z['buy']),
                        loss=short(z['loss']*100)+"%",purchase=short(z['buy']*z['count']),
                        unit_costs={s:short(v) for s,v in z['per'].items()},
                        fixed={s:short(v) for s,v in z['fixed'].items()},
                        direct=self.cash(z['direct']),quotes={},surplus=z['surplus'],stock=z['stock'],
                        stock_value=self.cash(z['credit']),cash_out=self.cash(z['principal']),funding=self.cash(z['interest']))
            rows.append(detail)
            prices={}
            if not self.unassigned:
                detail.update(allocated=self.cash(z['share']),cost=self.cash(z['cost']),
                              unit_cost=fmt(z['cost']/q,max(6,self.bd)))
                be=self.minimum(z,None)
                prices["break_even"]=be
                if t and (z["cost"] or t[0]=="profit"):
                    floor_price=max(be,self.minimum(z,t))
                    prices["target"]=floor_price
                    offered=up(floor_price/(1-self.reserve),self.places)
                    # Both the quote and a discounted, price-grid-rounded close must pass.
                    for _ in range(10000):
                        offered=ceil(offered/self.tick)*self.tick
                        close=rnd(offered*(1-self.reserve),self.places)
                        checks=[self.settlement(a,q) for a in (close,offered)]
                        full=self.settlement(checks[1]['gross']*(1-self.reserve),1)
                        if self.status(full,z["cost"],t)=="达标" and close>=floor_price and all(self.status(x,z["cost"],t)=="达标" for x in checks):
                            break
                        offered=up(max(offered+F(1,10**self.places),(close+F(1,10**self.places))/(1-self.reserve)),self.places)
                    else:
                        raise Problem("折扣后无法稳定达标，请调整精度")
                    prices["ask"]=offered
                    detail["after_discount"]=self.unit(close)
                    detail["discounted"]=self.view(checks[0],z['cost'],t)
                elif t:
                    self.notes.append(f"{z['sku']} 成本为零，比例目标无法推导有意义的开价，请提供指定利润或成交价。")
            for k in ('bid','offer'):
                if k in z:
                    prices[k]=z[k]
            for kind,p in prices.items():
                x=self.settlement(p,q)
                amounts_by_kind.setdefault(kind,[]).append(x)
                v=dict(price=self.unit(p),gross=fmt(x["gross"],self.md))
                if not self.unassigned:
                    v.update(self.view(x,z['cost'],t))
                    if kind=="break_even":
                        v["status"]="保本线"
                detail['quotes'][kind]=v
                if kind=='bid' and not self.unassigned:
                    ceiling=self.target_cost(t,x['revenue'],x['fee'])
                    # Round the cost ceiling down, never promise a saving that is a cent too small.
                    cap=-up(-ceiling,self.bd)
                    v["max_cost"]=self.cash(cap)
                    v["cut_needed"]=self.cash(max(F(),z['cost']-cap))
                    d=max(self.places,self.bd)
                    v["cut_per_unit"]=fmt(up(max(F(),z['cost']-cap)/q,d),d)
                    v["minimum_qty"]=self.min_order(z,p)
                    ref=prices.get("ask",prices["break_even"])
                    refx=self.settlement(ref,q)
                    v["profit_delta"]=self.cash(x["revenue"]-x["fee"]-refx['revenue']+refx['fee'])
                    v["delta_from"]="ask" if "ask" in prices else "break_even"
                    v["price_gap"]=self.unit(max(F(),prices.get("target",be)-p))
        for z,row in zip(self.lines,rows):
            if 'ask' in row['quotes']:
                row['strategies']=[]
                floor_price=F(row['quotes']['target']['price'])
                ask=F(row['quotes']['ask']['price'])
                for label,p in [('快速成交',ceil(floor_price/self.tick)*self.tick),
                                ('常规报价',floor(ask/self.tick-1)*self.tick),
                                ('预留让价',ask),('提高报价',ceil(ask*F(103,100)/self.tick)*self.tick)]:
                    if p<floor_price or any(F(a['price'])==p for a in row['strategies']):
                        continue
                    v=self.view(self.settlement(p,z['qty']),z['cost'],z['goal'])
                    if v['status']!='达标':
                        continue
                    close=rnd(p*(1-self.reserve),self.places)
                    good=close>=floor_price and self.status(self.settlement(close,z['qty']),z['cost'],z['goal'])=='达标'
                    gross=rnd(p*z['qty'],self.md)
                    after=self.settlement(gross*(1-self.reserve),1)
                    row['strategies'].append(dict(v,label=label if p!=ask else '预留让价',price=self.unit(p),
                        discount_ok=good,order_discount_ok=self.status(after,z['cost'],z['goal'])=='达标',
                        order_discount_profit=self.cash(after["revenue"]-after["fee"]-z["cost"])))
        if not any(x['fixed'] or x['per'] for x in self.lines) and not self.shared:
            self.notes.append("未列包装、运输或定制费用，确认是否已含在进价。")
        if 'credit' in self.data:
            self.notes.append("资金成本按实际采购及履约支出未覆盖部分、年率和天数单利估算，按365天折算。")
        summary={}
        common=self.lines[0]['goal'] if all(z['goal']==self.lines[0]['goal'] for z in self.lines) else None
        if common and common[0]=='profit':
            common=('profit',sum(z['goal'][1] for z in self.lines))
        for kind,values in amounts_by_kind.items():
            if len(values)!=len(rows):
                self.notes.append({"bid":"还价","offer":"指定报价","ask":"建议开价","target":"目标价"}.get(kind,kind)+" 未覆盖所有商品，未计算这一档的合计。")
                continue
            total={k:sum(x[k] for x in values) for k in values[0]}
            summary[kind]=self.view(total,cost,common)
            if not common and self.has_target:
                summary[kind]["status"]="目标不同，请逐行核对" if not self.unassigned else "仅核对总利润"
            if kind=="break_even":
                summary[kind]["status"]="保本线"
            if not self.unassigned:
                summary[kind]["below"]=[r["sku"] for r in rows if r["quotes"][kind]["status"] in ("未达标","亏损","无销售收入")]
                if summary[kind]["below"] and summary[kind]["status"]=="达标":
                    self.notes.append({"bid":"还价","offer":"指定报价"}.get(kind,"当前价格")+"整单达标，但以下商品未达标："+"、".join(summary[kind]["below"][:12]))
        return dict(version=VERSION,base=self.base,currency=self.ccy,fx=short(self.fx),fx_note=self.fx_note,
                    places=self.places,money_places=self.md,base_places=self.bd,fee=short(self.fee*100)+"%",
                    fee_basis=self.basis,tax=short(self.tax*100)+"%" if "tax" in self.data else None,
                    reserve=short(self.reserve*100)+"%",reserve_assumed="reserve" not in self.data,
                    shared={s:short(v) for s,v in self.shared.items()},allocate=self.alloc,
                    unassigned=self.unassigned,known_cost=self.cash(cost),items=rows,totals=summary,
                    notes=list(dict.fromkeys(self.notes)))


def evaluate(data):
    return Order(data).run()


def compare(data, variants):
    """Alternatives never accumulate quantities or adjustments from a prior scenario."""
    need(isinstance(variants,list) and 1<=len(variants)<=50,"情景数量须为1至50")
    need(isinstance(data.get("items"),list),"请提供商品行")
    need(len(data["items"])*len(variants)<=2500,"请分批比较")
    out={}
    for v in variants:
        check(v,"label order item","方案")
        name=clean(v.get("label"),"方案名称",60)
        need(name not in out,"方案名称重复")
        candidate=deepcopy(data)
        fields=v.get("order",{})
        check(fields,"fx fee fee_basis reserve tax shared allocate target tick credit","情景订单修改")
        candidate.update(fields)
        if "item" in v:
            need(len(candidate["items"])==1,"单品修改只适用于单行订单，混批请另建完整订单")
            check(v["item"],"qty cost unit_costs fixed min_buy buy_step loss bid target offer stock pack","情景商品修改")
            candidate["items"][0].update(v["item"])
        try:
            out[name]=evaluate(candidate)
        except Problem as e:
            raise Problem(f"方案 {name} · {e}") from e
    return out
