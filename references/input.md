# 从经营户的话生成订单

## 快速测算

命令从本技能目录运行。Windows 可用 py -3 替换 python。相对路径仅作示例，真实订单和输出用本次私有工作区的绝对路径。默认不写文件，不发消息。支持 Python 3.9 及以上。

```json
{
  "target":{"margin":"20%"},
  "reserve":"5%",
  "items":[{"name":"保温杯","qty":3000,"unit":"个","cost":"8.50",
    "unit_costs":{"包装":"0.60"},"fixed":{"运费":"1200"},"bid":"10.80"}]
}
```

```sh
python -B scripts/quote.py assets/cup.json --json
python -B scripts/quote.py assets/cup.json --compare assets/options.json --out output/a
python -B scripts/quote.py assets/cup.json --tiers 500,1000,3000 --client ask --out output/b --pdf
python -B scripts/quote.py assets/mixed.json --table assets/mixed.csv --out output/c --client ask
python -B scripts/quote.py assets/export.json --tiers 1200,2400,4800 --lang en --client ask --out output/d --pdf
```

所有金额为无千分号、无货币符号的非负十进制数，推荐用字符串保留原值。百分比写 20% 或 0.5% 并加引号。没有的属性省略，不使用空字符串代替数字。字段拼错或 JSON 重名即拒绝。输出目录必须是新目录。

## 订单字段

| 字段 | 口径 |
|---|---|
| items | 1 至 500 行。与 --table 二选一 |
| base、currency | 成本与报价币种，默认 CNY 和同币种，填三字母代码 |
| fx、fx_note | 1 报价币换多少成本币，跨币种必填正值。内部记录来源和时间或写明模拟。无行情接口 |
| places | 单价小数位 0 至 6，默认随报价结算精度 |
| money_places、base_places | 报价币、成本币结算位。通常 2，JPY 等为 0，KWD 等为 3，特殊币种显式指定。同币种两者需相同 |
| target | 只选一种。{"margin":"20%"}、{"markup":"20%"} 或 {"profit":"600"}。profit 用成本币，混批时逐行指定 |
| reserve | 预留从开价向下打的折扣，0% 表示不让价，未填仅内部按 5% 举例 |
| fee、fee_basis | 同一计费基数的合计比例费用。按未税金额填 net，含税填 gross。有税且有费用时必须指定 |
| tax | 对未税价格额外加计的单一税率，如 "6%"，已含税成本须先统一口径。参数存在时所有报价和还价均按含税单价理解。没填时不另计税，不代表免税 |
| shared、allocate | 例如 {"运费":200}。混批按 quantity 同单位数量、cost 行直接成本、weight 行总权重。不得重复放入 fixed。未分摊时只能测算所有行已有客户价或指定价的合计 |
| pending | 待核实事项的字符串数组，阻止生成正式单 |
| public | 对客信息，见下文。不得复制原始记录整行 |

## 商品行

| 字段 | 口径 |
|---|---|
| name、qty、cost | 品名、销售数量、每采购包价格。正常按件进货时一包即一件。cost 与 buy_tiers 必填且互斥 |
| unit、sku、spec | 销售单位默认件，内部唯一货号可省略，规格只填公开内容 |
| pack、min_buy、buy_step | 每采购包包含的销售单位数、最低采购包数、采购包倍数。默认均为 1。整箱价 120 元，每箱 24 个的输入为 cost=120、pack=24 |
| min_sale、sell_step | 最低销售数量与销售倍数。冲突时返回最近可行数量，不擅自改客户订单 |
| loss | 预计采购损耗，0% 至不足 100%。损耗已含在单位成本时勿重复填 |
| unit_costs、fixed | 名称与金额的对象。前者按每销售单位收，后者本行仅一次。整单共享开模费放 shared |
| buy_tiers | 示例 [[1,105],[10,98]]。按实际采购包数到档后全部包同价，不是累进计费 |
| freight_tiers | 示例 [[1,30],[500,85]]。按销售数量到档的本行运费总额，不再另填运费。阶梯从小到大并覆盖当前数量 |
| weight | 整行总权重，非单件重量。重量、体积和其他约定比例均可，整单一致 |
| bid、offer | 客户还价、自定对客单价。用报价币，允许仅核算现价，不给目标 |
| target | 覆盖本行目标。混批各行目标不同时需逐行复核 |

## 批量与情景

- 用 assets/items.csv 为列头模板，assets/mixed.csv 为示例。第一行列名，至少品名、销售数量、采购单价。可加损耗率、利润率、采购起订量、采购倍数、销售起订量、销售倍数、行运费。单表纯值 XLSX、UTF-8 或 GB18030 CSV、TSV 均可，文件小于 5 MB。百分数含百分号，货号前导零请存文本。复杂表格先提取数据，核对筛选、重复、公式和计价单位，另存新副本。不得改原表。
- --tiers 按数量由小到大，单 SKU 最多 40 档。只选一档成交。未给分档费用时保持原输入并提示假设。
- --compare 用独立场景数组，参见 assets/options.json。每项 label 必填，order 替换订单字段，item 只适用单款。fixed、unit_costs、shared 作为整体替换，要保留的键一并传入。每个情景从原始订单开始，不能串用。多款改单品时另建完整订单。
- --json 将结构化结果写入标准输出。results 为 [方案名,结果] 的列表。items[].quotes 与 totals 以 break_even、target、ask、bid、offer 索引。gross、tax 用报价币，revenue、fee、profit、cut_needed 用成本币。below 列出低于目标的行。失败退出码 2，详情在标准错误。不要把部分行当作整单。

## 对客文件

--out 产生 internal/review.md、review.xlsx 和 calculation.json。--client ask 为开价，target 为用户点名选择的目标成交价，bid 为明确同意的客户价，offer 为指定价格。制单只带选定一档，输出 draft/quotation.html 和 quotation.xlsx。--lang en 切换英文栏头，商品和条款必须事先写成目标语言。Excel 是静态快照，不能在上面改数再当成已重算。

public 允许 seller、buyer、number、date、expires、payment、shipping、delivery、contact、tax_note，日期用 YYYY-MM-DD。正式单 --release 至少需要已核实的 seller、date、shipping、tax_note，且没有 pending，输出 customer。按建议开价制正式单要明确 reserve。不要沿用示例商户、日期、客户或模拟汇率。客户无须知道最低接受价。

--pdf 尝试本机已有 ReportLab。中文可用系统 TrueType 字体或已存在的 PyMuPDF 字形。可由使用者自行设置 SMART_QUOTE_FONT 指向本机可嵌入的中文 TrueType 字体。缺少条件时不会联网安装，改为用浏览器打开 HTML，打印 A4，关闭页眉页脚，另存 PDF。文件生成后按实际列表核对。

## 交易方案（2.1）

- 订单 tick 为开价的价格步长，如 "0.10" 表示一角一档。保本和目标门槛保持原精度。strategies 依次试算目标向上取档、建议开价下一个较低价位、建议开价及开价上浮 3% 向上进档，去重并剔除原价未达标档。3% 仅作试算。discount_ok 按折后单价四舍五入，order_discount_ok 按结算行总额打折。多行各自打折后加总，跨行总账统一折扣须按平台另核。
- 商品 stock 是经营户确认留库的完整销售单位数，不超过实际采购件数减去含损耗所需件数。默认 0。按每包进价除以包规折价，单列支出 cash_out、留存 stock_value 和资金成本 funding。整箱费用已含的成本不能再计入其他项目。
- 订单 credit 可填 {"days":60,"apr":"6%","prepaid":"20%"}。按成本支出中未被预付款覆盖部分 × 年资金成本率 × 天数 ÷ 365 估计，逐行计入成本。prepaid 为覆盖支出的比例，不能直接抄销售订金率。只用商家确认的参数。
- 用 --plans assets/plans.json 比较方案。suppliers 放同商品不同供应商实际条件，customers 放确认过的各客户目标及让价政策，alternatives 放其他调整。三个数组均可省略其中之一，全部合计 1 至 50 项。参照示例自建文件，禁止照抄示例数据作为真实政策。替换整组费用时保留仍需支付的费用。所有方案从同一原单独立计算。只比较同口径、满足质量和交付条件的选项。
- 订单 account 填匿名客户代号，明确商品 sku。用 --history 旧文件路径 --as-of YYYY-MM-DD 按当地日期检查同客户、同货号、品名、单位、规格、税率、币种和数量的上次价格。到期日当天有效。旧单过期不自动沿用。用户授权留存时在正式单命令加 --record，将本次与旧记录合并到新输出目录 internal/history.json。首次可不指定旧文件，以后需带上最新文件。除非明确要求，不自动留存或跨会话查找。
- 单品速算网页只做基础测算。使用本节功能时以完整版为准。
