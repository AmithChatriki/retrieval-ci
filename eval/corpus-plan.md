# Corpus plan

The corpus is the help centre of Kesar Pay, a fictional Indian payments company. Nothing in it describes a real company, product or regulation. Email addresses use the reserved `kesarpay.example` domain.

This file fixes the facts each version states and the documents each version changes, so later versions and the labeled questions can be checked against it. It lives outside `corpus/` so it is never indexed.

## Documents in v1 (42)

| Group | `doc_id` | Table |
|---|---|---|
| Account | `account-types`, `kyc-minimum`, `kyc-full`, `kyc-documents`, `change-mobile-number`, `account-closure` | |
| Wallet | `wallet-overview`, `wallet-limits`, `add-money`, `wallet-to-bank-transfer`, `wallet-dormancy`, `wallet-refunds` | `wallet-limits`, `add-money`, `wallet-to-bank-transfer` |
| Lite | `lite-overview`, `lite-limits`, `lite-top-up`, `lite-lost-device` | `lite-limits` |
| Card | `card-overview`, `card-fees`, `card-international-usage`, `card-block-replace`, `card-chargebacks` | `card-fees` |
| Merchant | `merchant-onboarding`, `merchant-mdr-pricing`, `merchant-settlement`, `merchant-refunds`, `merchant-disputes`, `payouts-overview`, `payouts-limits-fees`, `collect-payment-links` | `merchant-onboarding`, `merchant-mdr-pricing`, `merchant-settlement`, `payouts-limits-fees` |
| Policy | `refund-policy`, `grievance-redressal`, `privacy-notice`, `fraud-liability`, `cashback-terms`, `referral-terms`, `welcome-offer-terms` | `fraud-liability` |
| Support | `error-codes-payments`, `error-codes-kyc`, `failed-transaction-reversals`, `contact-support`, `security-tips` | `error-codes-payments`, `error-codes-kyc`, `failed-transaction-reversals` |
| Charges | `schedule-of-charges` | `schedule-of-charges` |

## Changes by version

| Version | Change | Documents |
|---|---|---|
| v2 | Kesar Credit Line launched | Adds `credit-line-overview`, `credit-line-eligibility`, `credit-line-fees`, `credit-line-repayment`, `credit-line-late-payment`, `credit-line-autopay` |
| v3 | Lite limits raised; bank transfer and card charges changed | Edits `lite-limits`, `wallet-to-bank-transfer`, `card-fees`, `schedule-of-charges` |
| v4 | Three offers withdrawn | Deletes `cashback-terms`, `referral-terms`, `welcome-offer-terms` |
| v5 | Kesar Lite renamed Kesar Pocket, everywhere it is named | Edits 14: `account-types`, `kyc-minimum`, `change-mobile-number`, `account-closure`, `wallet-overview`, `wallet-limits`, `add-money`, `lite-overview`, `lite-limits`, `lite-top-up`, `lite-lost-device`, `privacy-notice`, `error-codes-payments`, `schedule-of-charges` |
| v6 | Charge tables reformatted, no fact changes | Edits `wallet-limits`, `card-fees`, `merchant-mdr-pricing`, `payouts-limits-fees`, `schedule-of-charges` |

`doc_id` never changes, including through the rename in v5. In v5, `lite-overview` gains one sentence that still names Kesar Lite, saying the product was renamed, as a real help centre would.

Edited documents get `doc_version` one higher and `updated` set to the version's date: v2 2026-02-16, v3 2026-03-09, v5 2026-05-11, v6 2026-06-08. v6 changes table layout only, adding columns or turning rows into columns, and keeps every section heading. Two other documents name Kesar Lite, `cashback-terms` and `welcome-offer-terms`, but both are deleted in v4.

## Front matter

`doc_id`, `title`, `category` (account, wallet, lite, card, credit, merchant, policy, support, charges), `audience` (customer, merchant, all), `doc_version` and `updated`. `doc_version` increases by one on every edit; `updated` is set to the date of the version that edits it. `corpus/README.md` has no front matter and is never indexed.

## Facts that change

| Fact | Documents | v1, v2 | From v3 |
|---|---|---|---|
| Lite daily spend limit | `lite-limits` | ₹2,000 | ₹5,000 |
| Lite balance cap | `lite-limits` | ₹2,000 | ₹5,000 |
| Free wallet to bank transfers each month | `wallet-to-bank-transfer`, `schedule-of-charges` | ₹25,000 | ₹10,000 |
| Fee above the free amount | `wallet-to-bank-transfer`, `schedule-of-charges` | 1%, minimum ₹5 | 1.2%, minimum ₹5 |
| Card foreign currency markup | `card-fees`, `schedule-of-charges` | 3.5% | 2.5% |
| Card replacement fee | `card-fees`, `schedule-of-charges` | ₹149 | ₹199 |

Worked examples change with the facts they use. Each one is rewritten in the version that changes its inputs:

| Example | Document | v1, v2 | From v3 |
|---|---|---|---|
| Two transfers in March, ₹20,000 and ₹10,000 | `wallet-to-bank-transfer` | Charge ₹50, on the second transfer only | Charge ₹240: ₹120 on each transfer |
| USD 100 card payment converting to ₹8,400 | `card-fees` | Markup ₹294 | Markup ₹210 |
| Lite payment that would exceed the daily limit | `lite-limits` | ₹1,700 spent, then a ₹400 payment | ₹4,700 spent, then a ₹400 payment |

## Facts that stay fixed

| Fact | Value | Documents |
|---|---|---|
| Lite per payment limit | ₹500 | `lite-overview`, `lite-limits` |
| Lite top-ups per day | 5 | `lite-limits`, `lite-top-up` |
| Minimum KYC balance cap and monthly load | ₹10,000 each | `account-types`, `kyc-minimum`, `wallet-limits` |
| Minimum KYC validity | 12 months from activation | `kyc-minimum`, `error-codes-kyc` |
| Full KYC balance cap and monthly load | ₹2,00,000 each | `account-types`, `kyc-full`, `wallet-limits` |
| Full KYC daily send to other wallets | ₹50,000 | `wallet-limits` |
| Full KYC daily transfer to bank | ₹1,00,000 | `wallet-limits`, `wallet-to-bank-transfer` |
| Minimum KYC daily send to other wallets | ₹5,000 | `wallet-limits` |
| Add money by credit card | 2% fee | `add-money`, `schedule-of-charges` |
| Card issuance, physical | ₹199 | `card-fees`, `schedule-of-charges` |
| Card annual fee | ₹99 from the second year | `card-fees`, `schedule-of-charges` |
| Domestic ATM withdrawal | 3 free a month, then ₹20 | `card-fees`, `schedule-of-charges` |
| International card spend per transaction | ₹50,000 | `card-international-usage` |
| Card replacement delivery | 7 business days | `card-block-replace` |
| Merchant rates | UPI 0%, Kesar Wallet 1.5%, debit card 0.9%, credit card 1.8%, international card 3% | `merchant-mdr-pricing`, `schedule-of-charges` |
| Standard settlement | Next business day by 11 am, free | `merchant-settlement` |
| Instant settlement | 0.25% of the amount, within 30 minutes | `merchant-settlement`, `schedule-of-charges` |
| Payout fee to bank | ₹3 up to ₹1,000, ₹5 above | `payouts-limits-fees`, `schedule-of-charges` |
| Payout fee to Kesar Wallet | ₹2 | `payouts-limits-fees`, `schedule-of-charges` |
| Payout daily limit | ₹10,00,000 per business | `payouts-limits-fees` |
| Merchant fee example | ₹1,000 by credit card: fee ₹18, GST ₹3.24, settled ₹978.76 | `merchant-mdr-pricing` |
| Payout fee example | 200 payouts of ₹750 to banks: ₹600 | `payouts-limits-fees` |
| Credit Line limit | ₹5,000 to ₹60,000, set on approval | `credit-line-overview` (from v2) |
| Credit Line eligibility | 21 or older, Full KYC, account open 6 months, PAN linked | `credit-line-eligibility` (from v2) |
| Credit Line statement and due date | Generated on the 1st, due on the 15th | `credit-line-repayment` (from v2) |
| Credit Line interest | 3% a month on the amount unpaid after the due date; example ₹3,000 unpaid, about ₹90 | `credit-line-fees` (from v2) |
| Credit Line late fee | ₹100 up to ₹1,000 unpaid, ₹400 from ₹1,001 to ₹10,000, ₹750 above | `credit-line-late-payment` (from v2) |
| Credit Line failed autopay | ₹50; one retry at 6 pm | `credit-line-fees`, `credit-line-autopay` (from v2) |
| Policy effective date | 1 November 2025 | `refund-policy`, `privacy-notice`, `fraud-liability`, `cashback-terms`, `referral-terms`, `welcome-offer-terms` |
| Payment link expiry | 30 days by default, up to 180 | `collect-payment-links` |
| Merchant refund window | 180 days from payment | `merchant-refunds` |
| Merchant dispute response window | 7 days | `merchant-disputes` |
| Card dispute window | 30 days from the transaction | `card-chargebacks` |
| Dormancy | 12 months with no customer-initiated transaction | `wallet-dormancy` |
| Grievance Officer resolution | 30 days | `grievance-redressal` |
| Referral reward | ₹100 each, up to 10 referrals a year | `referral-terms` |
| Welcome offer | 10% cashback up to ₹150 on the first merchant payment within 30 days | `welcome-offer-terms` |
