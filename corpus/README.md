# Test corpus: Kesar Pay help centre

This folder is the document set the retrieval tests run against: 42 help-centre articles for Kesar Pay, a payments company that does not exist. The company, its products, fees, people and addresses are invented. Email addresses use the reserved `kesarpay.example` domain, and no real phone numbers appear.

It is written to behave like a real help centre, because that is where index updates go wrong:

- **Facts repeated across pages.** Transfer and card charges appear on their own pages and in the schedule of charges, so a fee change has to land in both.
- **Tables.** 14 articles carry limits, fees, error codes or timelines in tables, where a row means nothing without its heading.
- **Near-duplicate numbers.** ₹25,000 is both the free transfer allowance and the card annual-fee waiver.
- **Worked examples** whose figures change when a fee changes.

## Versions

The corpus changes in five steps, each tagged in git. Every step is a change a real docs team makes:

| Tag | Change |
|---|---|
| `v1` | The 42 articles in this folder |
| `v2` | Kesar Credit Line launched: 6 new articles |
| `v3` | Lite limits raised; bank transfer and card charges changed in 4 articles |
| `v4` | Three offers withdrawn: 3 articles deleted |
| `v5` | Kesar Lite renamed Kesar Pocket in all 14 articles that name it |
| `v6` | Charge tables reformatted in 5 articles, no facts changed |

The facts each version states are fixed in [`eval/corpus-plan.md`](../eval/corpus-plan.md), which the labeled questions are checked against.

## Format

Each article is Markdown with front matter, as a help-centre export would produce:

```yaml
doc_id: wallet-to-bank-transfer   # stable across every version, including renames
title: Transferring money to your bank
category: wallet
audience: customer                # customer, merchant or all
doc_version: 1                    # increases on each edit
updated: 2026-01-12
```

Only files with a `doc_id` are indexed, so this README is not.
