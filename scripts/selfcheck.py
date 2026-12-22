"""Run python -B scripts/selfcheck.py. All files are written to temporary folders."""
import sys
sys.dont_write_bytecode=True
import json
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from fractions import Fraction as F
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP

from inputs import load_json,read_table
from pricing import evaluate,compare,Problem
from quote import make_results,save
from documents import project
from workbook import writer

ROOT=Path(__file__).resolve().parent.parent
A=ROOT/'assets'


def sample(**order):
    return dict({'target':{'margin':'20%'},'reserve':'0%','items':[dict(name='商品',cost=100,qty=1)]},**order)


def quote(d):
    return evaluate(d)['items'][0]['quotes']


def price(d):
    return quote(d)['target']['price']


class Business(unittest.TestCase):
    def test_cup(self):
        r=quote(load_json(A/'cup.json'))
        self.assertEqual([r[k]['price'] for k in ['break_even','target','ask']],['9.50','11.88','12.51'])
        self.assertEqual([r["bid"][k] for k in ['profit','margin','cut_needed','cut_per_unit','profit_delta']],
                         ['3900.00','12.04%','2580.00','0.86','-5130.00'])

    def test_margin_vs_markup(self):
        self.assertEqual(price(sample()),'125.00')
        self.assertEqual(price(sample(target={'markup':'20%'})),'120.00')

    def test_profit(self):
        self.assertEqual(price(sample(target={'profit':'30'},fee='10%')),'144.45')

    def test_tiers(self):
        a=make_results(load_json(A/'cup.json'),'500,1000,3000',None)
        self.assertEqual([r['items'][0]['quotes']['ask']['price'] for _,r in a],['15.14','13.56','12.51'])

    def test_exclusive_variants(self):
        r=compare(load_json(A/'cup.json'),load_json(A/'options.json'))
        self.assertEqual(r['客户自提']['totals']['bid']['profit'],'5100.00')
        self.assertEqual(r['平台收 3%']['known_cost'],'28500.00')

    def test_pack_loss(self):
        x=dict(name='徽章',qty=2300,pack=100,cost=120,loss='3%',unit_costs={'袋':'0.18'},
               fixed={'版':280,'运':135},bid=2)
        r=evaluate(sample(items=[x],target={'margin':'25%'},fee='3%',reserve='4%'))['items'][0]
        self.assertEqual((r['buy_packs'],r['cost'],r['quotes']['bid']['profit'],r['quotes']['ask']['price']),(24,'3709.00','753.00','2.34'))

    def test_freight_and_supplier(self):
        d=load_json(A/'export.json')
        d["items"][0]["qty"]=2400
        x=evaluate(d)['items'][0]
        self.assertEqual((x['buy_packs'],x['buy_price'],x['fixed']['运费']),(25,"126","260"))

    def test_buy_steps(self):
        d=sample()
        d['items'][0].update(qty=7,pack=5,buy_step=3,min_buy=5)
        self.assertEqual(evaluate(d)['items'][0]['buy_packs'],6)

    def test_min_qty(self):
        d=sample()
        d['items'][0].update(qty=30,sell_step=10,min_sale=10,bid=150,fixed={'制版':440})
        self.assertEqual(quote(d)['bid']['minimum_qty'],30)
        d['items'][0]['bid']=120
        self.assertIsInstance(quote(d)['bid']['minimum_qty'],str)

    def test_zero_price(self):
        d=sample()
        d['items'][0]['bid']=0
        x=quote(d)['bid']
        self.assertEqual((x['margin'],x['status']),(None,"亏损"))

    def test_tiny_price(self):
        d=sample(places=6)
        d["items"][0].update(qty=100000,cost="0.00223")
        self.assertEqual(price(d),"0.002788")

    def test_estimate_only(self):
        self.assertEqual(list(quote({"items":[{"name":"A","cost":7,"qty":1}]})),["break_even"])

    def test_fees(self):
        self.assertEqual(price(sample(fee="5%")),'133.34')

    def test_tax(self):
        d=sample(tax="13%",fee="2%",fee_basis="gross")
        d["items"][0]["bid"]="113.00"
        v=quote(d)["bid"]
        self.assertEqual((v["revenue"],v["fee"],v["tax"],v["profit"]),("100.00","2.26","13.00","-2.26"))
        d["fee_basis"]="net"
        self.assertEqual(quote(d)['bid']['fee'],"2.00")

    def test_fx(self):
        d=sample(currency='USD',fx='7.20')
        self.assertEqual(price(d),'17.37')
        self.assertEqual(quote(d)['target']['profit'],'25.06')

    def test_unallocated(self):
        x=dict(name="A",cost=6,bid=10,qty=1)
        r=evaluate(sample(items=[x,dict(x,name="B")],shared={"运":3}))
        self.assertEqual(r["totals"]["bid"]["profit"],"5.00")
        self.assertNotIn("profit",r["items"][0]["quotes"]["bid"])
        self.assertNotIn("target",r["totals"])

    def test_largest_remainder(self):
        d=sample(items=[dict(name=k,cost=1,qty=1) for k in 'ABC'],shared={'费':"0.02"},allocate='quantity')
        self.assertEqual([x["allocated"] for x in evaluate(d)['items']],['0.01','0.01','0.00'])

    def test_weight_and_outlier(self):
        d=load_json(A/'mixed.json')
        d['items']=read_table(A/'mixed.csv')
        r=evaluate(d)
        self.assertEqual(sum(F(x['allocated']) for x in r['items']),200)
        self.assertEqual((r['known_cost'],r['totals']['bid']['below']),('8920.00',['A01']))

    def test_partial_bid(self):
        d=sample(items=[dict(name="a",cost=1,qty=2,bid=1),dict(name="b",cost=2,qty=2)])
        self.assertNotIn("bid",evaluate(d)["totals"])

    def test_bad_inputs(self):
        d=sample()
        for patch in [dict(fee='80%'),dict(fee='100%'),dict(tax='6%',fee='2%'),dict(currency='USD'),
                      dict(fx='0'),dict(target={'margin':'0.2'}),dict(target={'profit':2,'margin':'2%'}),
                      dict(places=8),dict(reserve="100%"),dict(unknown="1"),dict(items=[])]:
            with self.subTest(patch=patch),self.assertRaises(Problem):
                evaluate(sample(**patch))
        for patch in [dict(qty=0),dict(qty='1.4'),dict(cost=-1),dict(cost="NA"),dict(cost=True),
                      dict(buy_tiers=[[1,12]]),dict(loss="100%"),dict(sell_step=2),dict(pack=0),
                      dict(freight_tiers=[[1,3]],fixed={'运费':1}),dict(fixed={'a':3},unit_costs={'a':1})]:
            with self.subTest(patch=patch),self.assertRaises(Problem):
                evaluate(sample(items=[dict(d['items'][0],**patch)]))
        self.assertRaises(Problem,evaluate,sample(items=[dict(d["items"][0],sku="X")]*2))

    def test_decimal_independent(self):
        rng=random.Random(130)
        for _ in range(400):
            count=rng.randrange(1,5000)
            cost=D(rng.randrange(1,20001))/100
            fixed=rng.randrange(0,2001)
            m=rng.randrange(0,75)
            rate=rng.randrange(0,16)
            c=cost*count+fixed
            actual=price(sample(target={"margin":str(m)+"%"},fee=str(rate)+"%",
                                items=[dict(name="a",cost=str(cost),qty=count,fixed={"费":fixed})]))
            expected=(c*100/(count*(100-m-rate))).quantize(D(".01"),ROUND_CEILING)
            while True:
                rev=expected*count
                fee=(rev*rate/100).quantize(D(".01"),ROUND_HALF_UP)
                if (rev-c-fee)*100>=rev*m:
                    break
                expected+=D('.01')
            self.assertEqual(D(actual),expected)

    def test_settlement_grid(self):
        rng=random.Random(230)
        for _ in range(600):
            d=sample(currency="USD",fx=str(rng.choice([0.14,1.27,7.18,144])),places=rng.choice([2,3,4,6]),
                     fee=str(rng.randrange(9))+"%",tax=str(rng.randrange(18))+"%",
                     fee_basis=rng.choice(["gross","net"]),reserve=str(rng.randrange(20))+"%")
            d['items'][0].update(cost=str(rng.randint(1,5000)/1000),qty=rng.randint(1,150))
            r=evaluate(d)['items'][0]
            for k in [r["quotes"]["target"],r["quotes"]["ask"],r["discounted"]]:
                self.assertGreaterEqual(F(k['profit'])*5,F(k['revenue']))
            self.assertGreaterEqual(F(r['quotes']['break_even']['profit']),0)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.d=load_json(A/'cup.json')

    def tearDown(self):
        self.tmp.cleanup()

    def test_xlsx_roundtrip(self):
        p=self.root/"input.xlsx"
        writer(p,"商品",[25]*5,[(2,["品名","数量","采购单价","每件包装费","货号"],False),
                           (0,["杯子",(200,),("7.82",),("0.55",),"0012"],False)])
        x=read_table(p)
        self.assertEqual(x[0]["sku"],"0012")
        self.assertEqual(evaluate(dict(items=x))["known_cost"],"1674.00")

    def test_hidden_and_formula(self):
        p=self.root/"input.xlsx"
        writer(p,"产品",[20]*3,[(2,["品名","数量","采购单价"],False),(0,["a",(1,),(2,)],False)])
        with ZipFile(p) as z:
            files={n:z.read(n) for n in z.namelist()}
        for a,b in [(b'<row r="2"',b'<row hidden="1" r="2"'),(b'<v>2</v>',b'<f>1+1</f><v>2</v>')]:
            with ZipFile(p,'w') as z:
                for k,v in files.items():
                    z.writestr(k,v.replace(a,b))
            self.assertRaises(Problem,read_table,p)

    def test_duplicates_and_formula(self):
        p=self.root/"i.json"
        p.write_text('{"fee":1,"fee":2}',encoding="utf-8")
        self.assertRaises(Problem,load_json,p)
        for text in ["品名,数量,采购价\n=1+1,3,4","品名,名称,数量,采购价\n甲,乙,3,4","品名,数量,采购价\n甲,3,"]:
            p=self.root/"i.csv"
            p.write_text(text,encoding='utf-8-sig')
            self.assertRaises(Problem,read_table,p)

    def test_protect(self):
        d=self.d
        d["items"][0]["sku"]="PRIVATE-SUPPLIER-ID"
        d["items"][0]["fixed"]={"PRIVATEFEE":1200}
        results=make_results(d,None,None)
        doc=project(d,[results[0][1]],"ask")
        save(self.root/"out",results,doc,False)
        pub=self.root/"out/draft"
        with ZipFile(pub/"quotation.xlsx") as z:
            self.assertEqual(len(z.namelist()),6)
            sheet=z.read('xl/worksheets/sheet1.xml').decode()
            self.assertNotIn('<f>',sheet)
            for n in z.namelist():
                ET.fromstring(z.read(n))
        for text in (sheet,(pub/"quotation.html").read_text(encoding="utf-8")):
            for s in ["PRIVATE","成本","11.88","10.80","利润","内部","9.50"]:
                self.assertNotIn(s,text)
            self.assertIn("12.51",text)
        self.assertRaises(Problem,save,self.root/"out",results,doc,False)

    def test_no_aggregate_tier(self):
        rows=make_results(self.d,'100,200,300',None)
        doc=project(self.d,[r for _,r in rows],"ask",tiers=True)
        self.assertIsNone(doc['total'])
        self.assertEqual(len(doc['rows']),3)

    def test_release(self):
        d=self.d
        r=[evaluate(d)]
        self.assertRaises(Problem,project,d,r,"ask",release=True)
        d["public"]={"seller":"晨光小店","date":"2026-08-10","shipping":"包邮","tax_note":"未税"}
        self.assertFalse(project(d,r,"ask",release=True)['draft'])
        self.assertRaises(Problem,project,d,r,'bid',release=True)
        self.assertFalse(project(d,r,'bid',release=True,allow_below=True)['draft'])
        self.assertRaises(Problem,project,dict(d,pending=["运费"]),r,'ask',release=True)
        for val in ["内部底价", "margin 12%", "＝1+2", "<a>", "0.5\n", "采购成本"]:
            self.assertRaises(Problem,project,dict(d,public={"buyer":val}),r,'ask')

    def test_rounding_choices(self):
        d=dict(self.d,tick="0.10")
        a=evaluate(d)['items'][0]['strategies']
        self.assertEqual([x["price"] for x in a],["11.90","12.50","12.60","13.00"])
        self.assertTrue(a[1]["discount_ok"])
        self.assertTrue(a[1]["order_discount_ok"])
        d["items"][0]["cost"]="8.501"
        alt=evaluate(d)["items"][0]["strategies"][1]
        self.assertTrue(alt["discount_ok"])
        self.assertFalse(alt["order_discount_ok"])
        self.assertTrue(a[2]["order_discount_ok"])

    def test_remaining_stock(self):
        x=dict(name="玻璃杯",qty=500,pack=24,cost=96,loss="3%",stock=12,unit_costs={"包装":"0.50"},fixed={"运":260},bid="6.50")
        r=evaluate(sample(items=[x]))["items"][0]
        self.assertEqual((r["cash_out"],r["cost"],r["quotes"]["bid"]["profit"]),("2622.00","2574.00","676.00"))
        x["stock"]=13
        self.assertRaises(Problem,evaluate,sample(items=[x]))

    def test_plans_and_credit(self):
        from trade import plans
        a=plans(self.d,A/"plans.json")
        self.assertEqual([r["totals"]["bid"]["profit"] for _,r in a],["4100.00","3900.00","3675.12","5100.00","4800.00"])

    def test_history_lifecycle(self):
        from trade import history
        d=dict(self.d,account="A",public={"date":"2026-01-01","expires":"2026-01-10"})
        path=self.root/'hist.json'
        a=history(d,evaluate(d),None,"2026-01-02","ask")
        path.write_text(json.dumps(a))
        d["public"]={}
        for who,day,word in [("A","10","未过期"),("A","11","已过期"),("B","11",None)]:
            d["account"]=who
            r=evaluate(d)
            history(d,r,path,"2026-01-"+day,None)
            notes="".join(r["notes"])
            if word:
                self.assertIn(word,notes)
            else:
                self.assertNotIn("上次",notes)

    def test_offline(self):
        path=self.root/'中文 文件'
        cmd=[sys.executable,"-S","-B",str(ROOT/'scripts/quote.py'),str(A/'cup.json'),"--client","ask","--out",str(path),"--pdf","--json"]
        j=json.loads(subprocess.check_output(cmd,cwd=self.root,encoding="utf-8"))
        self.assertTrue(j["ok"] and j['notes'])
        self.assertTrue((path/'draft/quotation.html').is_file())
        self.assertEqual(subprocess.run(cmd,cwd=self.root,capture_output=True).returncode,2)


if __name__=="__main__":
    unittest.main(verbosity=2)
