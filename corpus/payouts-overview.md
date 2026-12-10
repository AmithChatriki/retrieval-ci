---
doc_id: payouts-overview
title: Kesar Payouts
category: merchant
audience: merchant
doc_version: 1
updated: 2025-12-01
---

# Kesar Payouts

Kesar Payouts lets businesses send money to many people at once, for example vendor payments, refunds, salaries for gig workers or contest prizes.

## Ways to send

- **Dashboard.** Upload a CSV file with one payout per row: name, bank account and IFSC or Kesar Pay mobile number, amount and a reference.
- **API.** Create payouts from your own systems. Each payout returns a status you can poll or receive by webhook.

## Funding payouts

Payouts are paid from a payout balance that you fund by bank transfer to your virtual account number shown on the dashboard. Money sent to it is usually available within 15 minutes.

## Statuses

A payout is Queued, Processing, Paid, or Failed. A failed payout is returned to your payout balance with a reason, such as an invalid account number.

For charges and limits, see [Payout limits and fees](payouts-limits-fees.md).
