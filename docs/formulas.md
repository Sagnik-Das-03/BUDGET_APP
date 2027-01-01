# How the numbers are worked out

Written from the code by `backend/scripts/formulas_doc.py`: don't edit it here.
To change a description, change the docstring (or `/** */` comment) next to
the formula. The backend tests write this file again and fail when it changed.

## The month at a glance

### Income, spending, net savings and savings rate

net = income - expenses + moved in - moved out; savings rate = net over
income plus money moved in (0 when nothing came in), see kept().

'expenses' is everything in a group that counts as spending. Every other
group is money that's still yours, so it is left out of 'expenses' and
therefore still counted in Net Savings and the savings rate. 'groups' has
one total per category group (zero included, so each group always has a
tile), each with the categories inside it that had any spending this
period, largest first - e.g. Investments: SIP, FD. 'sip' and
'cash_savings' repeat the Investments and Savings groups under their older
names.

<sub>backend/app/dashboard/calculations.py, `totals` · code 66d117d340</sub>

### Left and likely left

"Left" on the Overview card: income minus spending minus what was set
aside (savings, investments), plus what came in from the account's other
profiles minus what went out to them. "Likely left" is the same sum with
the month's forecast in it: income still expected, bills still due and the
everyday spending of the days left.

<sub>frontend/src/lib/safeToSpend.ts, `leftOver` · code 01412cf5e7</sub>

### Refunds

Categories where money in is a refund: spending categories (not the
income one, not the transfer one) where money comes back no more often,
and no more of it, than goes out: each purchase can be refunded once, and
never for more than it cost. A category made for income, like a "Salary"
of your own, has its money in counted as income, as before.

<sub>backend/app/dashboard/calculations.py, `refund_categories` · code f6326d4a8a</sub>

### Money moved between profiles

Money moved in from and out to the account's other profiles: shown on
its own line, never as income or spending. Money out that counts as saved
(_saved_by_transfer) is in its savings line instead, not in both: what's
left adds up each amount once.

<sub>backend/app/dashboard/calculations.py, `moved` · code 978400abba</sub>

### Highlights: top category, count, average a day

Extra header metrics beyond the core KPIs: top spending category,
transaction count, and average daily spend over the days of the range that
have been (a month half over isn't divided by all of its days).

<sub>backend/app/dashboard/calculations.py, `highlights` · code e1a9723d27</sub>

### Compared with before

Compares the current range's totals to the immediately preceding range of
the same kind (previous week/month/year). None for all_time/custom, which have
no natural 'previous period'.

<sub>backend/app/dashboard/calculations.py, `period_comparison` · code a031ad367f</sub>

### The same days before

The previous week, month or year up to the same day, so one that has only
begun isn't compared with a complete one.

<sub>backend/app/dashboard/ranges.py, `same_days_before` · code 071adca33e</sub>

### Each category compared with before

Per-category version of period_comparison() - how much more/less each
category moved vs. the immediately preceding range of the same kind.
Empty for all_time/custom, which have no natural 'previous period'.
Sorted by absolute rupee swing (not percentage) so a category that went
from Rs 50 to Rs 150 (a huge 200% jump, but trivial in real money) doesn't
outrank one that went from Rs 20,000 to Rs 24,000 (a modest 20% jump that
actually moved the budget).

For Expense trends, categories with counts_as_expense=False (SIP, Savings)
are excluded entirely - the same distinction the Expenses KPI, essential/
discretionary split, and anomaly detection already draw. A bigger SIP
contribution isn't "spending moving in the wrong direction" - it doesn't
belong in a spending-trends comparison at all.

<sub>backend/app/dashboard/calculations.py, `category_trends` · code 76dffa3c2e</sub>

## Where the month is heading

### Expected spending

The forecast as it would have been on that day; later entries are only
used if they are in this month already (a bill entered ahead).

expected spending = spent so far + bills still due + everyday spending to come.
Everyday spending to come, per category: the median, over the last
HISTORY_MONTHS full months, of what came after this day of the month
(scaled to the days left), times a pace factor: 1 + (share of month gone) x
(this month so far / usual so far - 1), that ratio held between 0.5 and 2.
Bills (monthly, or every 3 or 12 months) are left out of it, and counted
as due instead. Needs MIN_HISTORY full months; a month the data starts in
after its 7th day doesn't count.

Settings: `HISTORY_MONTHS` = 3, `MIN_HISTORY` = 2.

<sub>backend/app/dashboard/forecast.py, `project` · code 0d91a643e6</sub>

### How far off the forecast usually is

How far off it was as of this day of the month, in past months: the
forecast made on the same day of each of the last CHECKED_MONTHS months
against what was really spent. "Within" is the miss that 3 in 4 of
them stayed inside (the 75th percentile). Needs MIN_CHECKED months.

Settings: `CHECKED_MONTHS` = 6, `MIN_CHECKED` = 3.

<sub>backend/app/dashboard/forecast.py, `_accuracy` · code 6b2f2ffbfe</sub>

### Budgets heading over

Spending budgets that still hold today but won't at this rate:
heading = spent so far + the category's expected everyday spending + its
bills still due, warned about when heading > OVER_BY x the budget.

Settings: `OVER_BY` = 1.05.

<sub>backend/app/dashboard/forecast.py, `_budgets` · code 84abf18c65</sub>

### Safe to spend today

"Safe to spend today": what is left for everyday spending once the bills
and savings still expected this month are paid, shared over the days left,
today included. `likely` is the card's "likely left" (it already takes out
the everyday spending the forecast expects), so adding that back gives the
money free for everyday spending. Nothing is safe once it is used up:
per day = (likely left + everyday spending expected) / (days left + 1).

<sub>frontend/src/lib/safeToSpend.ts, `safeToSpend` · code f2a17f7385</sub>

## Budget and envelopes

### The monthly budget

The monthly budget for a month: the median income of the BASE_MONTHS
full months before it, so a bonus or a month without salary doesn't move
it; the average is given beside it. Only months with anything in them
count (a month before the profile began isn't a month without income),
and with fewer than BASE_MIN_MONTHS of them there is no budget yet (None).
`buckets`: monthly totals already loaded (_period_buckets).

Settings: `BASE_MONTHS` = 6, `BASE_MIN_MONTHS` = 3.

<sub>backend/app/dashboard/goal_math.py, `income_base` · code e33f906671</sub>

### What a goal comes to

What a goal comes to: its percent of the month's budget, or the amount
saved with it while there's no budget (or no percent). A fixed goal has no
percent, so it is always its amount.

<sub>backend/app/dashboard/goal_math.py, `goal_amount` · code 3e5267a6c8</sub>

### Envelopes and safe to spend

Each envelope this month: its goal, what went out of it (refunds taken
off), what's left, and for spending what's left shared over the days left,
today included. Safe to spend is what the spending envelopes have left
together; `net_left` the same with the overspent ones taken off (below 0:
over in all). Spending in a category without a goal is counted apart. Last
month's figures and the last 12 months' unspent use each month's own goals
and budget.

Settings: `HISTORY_MONTHS` = 12.

<sub>backend/app/dashboard/envelopes.py, `view` · code bb5d2e2964</sub>

### Unspent each month

What the spending envelopes had left at the end of a month, and how far
the overspent ones went over.

<sub>backend/app/dashboard/envelopes.py, `_unspent` · code cc0554cd45</sub>

### An envelope set from what you spend

Each category's usual month (the median of the last MONTHS full months,
a month without any counting as zero) as a percent of this month's budget.
Spending and set-aside categories both; only those with money in at least
MIN_MONTHS of them. SetError while there is no budget yet.

Settings: `MONTHS` = 6, `MIN_MONTHS` = 4.

<sub>backend/app/dashboard/envelope_sets.py, `from_spending` · code fad41ce952</sub>

## Needs attention

### Unusual spending

Rows from start to end where amount >= MERCHANT_MULTIPLE x usual for its
merchant (CATEGORY_MULTIPLE x for its category, with under MIN_SEEN earlier
rows of the merchant), and amount - usual >= MIN_GAP_SHARE x the median
month's spending. Usual: the median of the LOOK_BACK_DAYS before start.
The LIMIT most unusual (largest multiple) first.

Settings: `MERCHANT_MULTIPLE` = 2.5, `CATEGORY_MULTIPLE` = 3.0, `MIN_SEEN` = 3, `MIN_GAP_SHARE` = 0.01, `LOOK_BACK_DAYS` = 365, `LIMIT` = 5.

<sub>backend/app/dashboard/unusual.py, `unusual` · code eec187b144</sub>

### Budget alerts

Categories with a goal set (goal > 0) worth a banner this period. For a
spending cap: 'warning' from warning_threshold (default 90%), 'critical' at
100% or more. For a savings/investment target (see budget_vs_actual's
`kind`), going over is good news, so it only ever gets 'met' at 100% or
more - falling short mid-month isn't flagged, since the month isn't over.

Settings: `warning_threshold` = 0.9.

<sub>backend/app/dashboard/goal_math.py, `budget_alerts` · code b27a96e29f</sub>

### Savings goal

Progress toward a Net Savings goal for the period - unlike budget_alerts()
(where more spend is bad), here more is good: 'met' at >=100% of goal, 'behind'
below warning_threshold (default 70%), 'warning' in between. Returns None if no
goal is set for this period.

Settings: `warning_threshold` = 0.7.

<sub>backend/app/dashboard/goal_math.py, `savings_goal_progress` · code 9d5a44b539</sub>

### Unusually large, for the AI's summary

Flags individual expense transactions in [date_from, date_to] that are
unusually large relative to that category's OWN historical average
(computed only from transactions strictly before date_from, so a category
can't inflate its own baseline by including the very spike being
flagged). Deliberately a plain statistical heuristic, not a model call -
this is meant to render passively on every Dashboard load, and a local
LLM call is far too slow (seconds to a minute) for that. A category needs
at least min_history prior transactions before it gets a baseline at
all, so a category with one or two data points can't flag everything in
it as "unusual" relative to itself.

Categories with counts_as_expense=False (SIP, Savings) are excluded
entirely - those are money that's still yours (invested or saved), the
same distinction _categorize_expense() draws for the KPIs, so a bigger
SIP contribution is good news, not something to red-flag as unusual
overspending.

Settings: `min_multiple` = 2.0, `min_absolute_gap` = 100.0, `min_history` = 3, `limit` = 5.

<sub>backend/app/dashboard/insights.py, `detect_anomalies` · code e18345d68c</sub>

## Patterns

### Steady or swinging categories

Classifies each expense category as stable/moderate/volatile by the
coefficient of variation (stdev / mean) of its monthly totals over the
last `months` FULLY-ELAPSED calendar months (the current, in-progress
month is excluded so its necessarily-partial total doesn't read as a
sudden drop). A category needs at least `min_months` of those months with
any spending at all before it's judged - one or two data points can't
say anything about consistency. Once judged, a month with nothing spent
counts as 0 (a category bought every other month isn't stable), from
the first month the profile has any spending in. A low CoV (stable) is a good candidate
for a tight fixed budget goal; a high CoV (volatile) swings too much
month to month for a single number to mean much - it needs a bigger
cushion or shouldn't be budgeted as a fixed amount at all.

Settings: `months` = 6, `min_months` = 3.

<sub>backend/app/dashboard/insights.py, `category_volatility` · code be4aa09726</sub>

### Suggested budgets

A monthly budget per spending category from its own history: the median
month of the last `months` full months, a month without any counting as
zero, rounded up to a tidy figure. Only for categories with spending in at
least `min_months` of them, so the median is a month that really happened
and a one-off doesn't become a budget.

Settings: `months` = 6, `min_months` = 4.

<sub>backend/app/dashboard/goal_math.py, `budget_suggestions` · code 916c9c6c51</sub>

### Needs and wants

Splits real expense spending (counts_as_expense=True categories only -
SIP/Savings are excluded the same way the Expenses KPI already excludes
them) into essential (Category.is_essential=True - Rent/Utilities/etc by
default) vs discretionary. is_essential is a user-editable judgment call
(see Settings, and DEFAULT_CATEGORIES' seeded starting guess), not
something this function determines on its own. Also breaks each side down
by category (sorted by amount) so the UI can show which categories
actually make up "essential" vs "discretionary", not just the two totals.

<sub>backend/app/dashboard/insights.py, `essential_vs_discretionary` · code 6e7ec50975</sub>

### A few big purchases or many small ones

What share of real expense spending came from just the top_n largest
single transactions in the period - flags whether a big period total is
concentrated in a few big-ticket purchases (a one-off, less actionable)
or spread across many small ones (an everyday-habits problem), which
changes what you'd actually do about it. Complements the Largest Expense
KPI, which only ever shows the single biggest transaction.

Settings: `top_n` = 3.

<sub>backend/app/dashboard/insights.py, `spend_concentration` · code fe3bc71ced</sub>

### Saving streak

How many consecutive FULLY-ELAPSED months (most recent first, the
current in-progress month excluded so a half-finished month doesn't
falsely end a streak) have had a positive net - built on the same
monthly_breakdown() data as the Dashboard's monthly savings-rate trend.
Also reports the longest streak on record, for context on whether the
current run is actually notable.

<sub>backend/app/dashboard/insights.py, `savings_streak` · code 50aead54df</sub>

### Which days the spending falls on

Where DISCRETIONARY expense spending concentrates within a week (which
day of the week) and within a month (which third of it) - a purely
descriptive breakdown, no threshold beyond the essential/discretionary
split itself (Category.is_essential, same flag and same "real expense"
counts_as_expense gate as essential_vs_discretionary() above). Essential
spending (rent, utility bills) is excluded on purpose: it's usually paid
on a fixed date every month regardless of behavior, so including it would
just make "early in the month" win by default and bury the actual
behavioral pattern (a 'weekend spender' habit, say) this is meant to
surface in the first place.

<sub>backend/app/dashboard/insights.py, `spending_pattern` · code 632dfa160f</sub>

### The spending calendar's usual day

A usual day: the median of the days that had spending (bills left out),
over the USUAL_DAYS up to the last day shown (today in this year). Each
day on the calendar is coloured by how it compares with it.

Settings: `USUAL_DAYS` = 365.

<sub>backend/app/dashboard/days.py, `_usual` · code b8072cf3e6</sub>

## Bills and other repeats

### Monthly

Every monthly series as it looked on that day, largest first. A series
is rows with the same words and category, seen in at least MIN_MONTHS of
the last WINDOW_MONTHS months (about once a month, and last seen within two
months), at a fixed price (60% within 2%) or about the same amount on about
the same day (75% within 30%, 60% within 7 days). It is "paid" this month,
or "missing" GRACE_DAYS after its usual day.

Settings: `MIN_MONTHS` = 3, `WINDOW_MONTHS` = 6, `GRACE_DAYS` = 7.

<sub>backend/app/dashboard/recurring.py, `find` · code 02011c6e13</sub>

### Every three months or once a year

Bills and set-asides paid every three months or once a year (insurance,
a yearly subscription, property tax): the same words and category, about
the same amount, that far apart. Load OCCASIONAL_MONTHS for it.

Settings: `OCCASIONAL_MONTHS` = 26, `GRACE_DAYS` = 7.

<sub>backend/app/dashboard/recurring.py, `find_occasional` · code be3a0905e4</sub>

## Your own KPIs

### What a formula can use

What a custom KPI formula can use: the period totals plus every group
total by its key (see app/dashboard/kpi_formula.py).

<sub>backend/app/dashboard/calculations.py, `kpi_variables` · code 8ac7685ad4</sub>

### Shown as a percentage

Whether it already divides money by money, like savings / income.

<sub>backend/app/dashboard/kpi_formula.py, `is_share` · code 269f5747d7</sub>

### How a formula is worked out

A formula uses numbers, + - * /, brackets and the names kpi_variables()
gives (income, expenses, net, and each group by its key), like
"income - savings - investment", for the period shown. Returns (value,
None) or (None, reason), such as dividing by zero this period - never
raises, so one broken KPI can't take down the rest of the dashboard.

<sub>backend/app/dashboard/kpi_formula.py, `evaluate` · code 8379892b10</sub>
