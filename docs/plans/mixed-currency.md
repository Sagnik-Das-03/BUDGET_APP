# Plan: profiles with different currencies

**Status: tabled (2026-12-29).** Designed and decided with the owner, then put
aside. Nothing is built. This page keeps the decisions, the drawbacks, the
likely problems and the questions still open, for when it is picked up again.

## Today

Each profile keeps one currency (`app/money/currency.py`), and nothing ever
converts between them:

- A **transfer** between two profiles works only when both keep the same
  currency (`app/money/transfers.py`, `mark`: "keeps another currency: pick its
  side instead"). The same goes for a transfer from phone quick add.
- The **All profiles** page shows each profile's card in its own currency. Its
  trend chart shows amounts only when every profile uses the same currency,
  and otherwise falls back to the savings rate
  (`frontend/src/components/ProfileTrendChart.tsx`).
- **Net worth** is per profile, in that profile's currency.

## Decided

- **Rates come from [Frankfurter](https://frankfurter.app):** the European
  Central Bank's daily reference rates, free, no key or sign-up, history back
  to 1999. A request carries only currency codes and a date.
- **Each rate is fetched once and stored**, so it keeps working offline. A rate
  can also be typed in by hand.
- **Fetching is off until switched on** (a switch on the Admin page). Until
  then every rate is typed in.
- **Where rates are used:**
  - transfers between profiles with different currencies, with the rate used
    stored with the transfer;
  - the All profiles totals, in one currency the account picks;
  - net worth on the All profiles page, in that currency.
- **Which day's rate:** each transaction converts at the rate of its own date,
  so past months don't change. Balances and net worth today use today's rate.
- **The receiving side of a transfer** is filled in from the rate and can be
  corrected to what actually arrived (banks add fees and their own rate).

## Drawbacks

- **The first outside call apart from Google.** The app sends nothing anywhere
  except to Google Sheets today. Frankfurter learns which currencies and dates
  are asked for, from this computer's address, but nothing about amounts or
  people. That is why fetching is off by default.
- **The European Central Bank's rates are not your bank's rates.** Converted
  totals are close, not exact. A card or a transfer service charges its own
  rate plus fees, so the two sides of a transfer won't match by the ECB rate.
- **Only about 30 currencies.** The ECB doesn't publish most others. A profile
  in one of those needs every rate typed in.
- **Weekends and holidays have no rate.** The last working day's rate has to
  stand in, and the page should say so.
- **Totals in one currency hide what's really there:** a profile's spending in
  dollars, shown in rupees, moves with the rate even when the spending doesn't.

## Likely problems

- **Every total on the All profiles page changes meaning.** Sums, the savings
  rate, Moved in/out and the trend chart all have to convert first, at each
  transaction's own date. One missed spot adds rupees to dollars without a
  warning. A test should add up profiles in two currencies and check every
  number on the page.
- **A missing rate** (fetching off, offline, or a currency the ECB doesn't
  have) has to show as "rate needed", never as a total that silently leaves
  that profile out or counts it as zero.
- **A transfer's two sides no longer have the same amount.** Transfer
  suggestions match on "same amount, at most 2 days apart"; across currencies
  they would need "about the same once converted", which can suggest wrong
  pairs.
- **The Google Sheets:** the stored rate of each cross-currency transfer would
  need a column of its own in the Sheet, so a profile rebuilt from its Sheet
  (and the phone) keeps it.
- **Changing a profile's currency** after rates were stored would make every
  stored rate for it wrong. It may have to be refused once it has
  cross-currency transfers.
- **Phone quick add** would need the converted amount too. The phone has no
  rates of its own, so a transfer between currencies may have to wait for the
  desktop to fill in the other side.

## Open questions

1. **Which currency for the All profiles totals:** chosen per account, or the
   currency most of its profiles use?
2. **Rates the ECB doesn't publish:** type them in each time, or keep one
   typed rate until it's changed?
3. **Budgets and envelopes** stay per profile, in its own currency? (Assumed
   yes; they were never part of the decision.)
4. **Exports and backups:** do stored rates go in the export file? (They should,
   or a restored copy loses them.)
5. **Old transfers:** can two existing transactions in different currencies be
   marked as a transfer afterwards, with a rate typed in then?
6. **How to say a rate is old:** after a weekend or while offline, how stale
   may a rate be before the page warns?
