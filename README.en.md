# Smart Quotation

[简体中文](README.md) · **English**

[Download v2.1.0 ZIP](https://github.com/wuwei-rkc/smart-quotation/releases/download/v2.1.0/smart-quotation-2.1.0.zip) · [Skill instructions in Chinese](SKILL.md)

How much room do you have to negotiate? Compare a buyer’s offer with the price you need to reach your target margin. Use the result to prepare a customer quote while keeping internal costs private.

## Try a wholesale order

> A buyer wants 500 cups at ¥10 each, shipping included. Each cup costs ¥8, packaging adds ¥0.50 per cup, and shipping costs ¥250 for the order. What price would give me a 20% margin? Draft a short counteroffer.

Shipping adds ¥0.50 per cup, bringing the unit cost to ¥9. With only these costs included, the target price is ¥9 ÷ (1 − 0.20) = ¥11.25.

| Scenario | Unit price | Revenue | Order profit | Margin |
| --- | ---: | ---: | ---: | ---: |
| Buyer’s offer | ¥10.00 | ¥5,000 | ¥500 | 10% |
| Target margin | ¥11.25 | ¥5,625 | ¥1,125 | 20% |

**Example reply** “We can offer ¥11.25 per cup for 500 units, including shipping. Would that work for your order?”

## What you can do

- Extract quantities, specifications and costs from messages, photos or spreadsheets with a compatible assistant.
- Compare volume tiers and mixed orders. Account for shipping, commissions, waste and exchange rates.
- Calculate the break-even price and the impact of a discount on total order profit.
- Prepare Chinese or English quotations, Excel worksheets and printable documents. Keep internal calculations separate from customer copies.

## Run a sample

Start with the [cup order](assets/cup.json) or [mixed order](assets/mixed.csv). The bundled offline calculator requires Python. See the [input guide](references/input.md) and [pricing rules](references/pricing.md) in Chinese. Include any other fees and taxes that apply before quoting a customer.

## Installation

1. Download the ZIP above and import it into an app that supports Agent Skills.
2. For manual installation, extract the files into a folder named `smart-quotation` with `SKILL.md` directly inside it.
3. Start a new conversation, select the skill and try the example above. The bundled instructions are in Chinese.
