# Designs not built yet

Open the pages in a browser. The data is made up.

## Dashboard (`dashboard.html`)

Needs `npm install` in `frontend` for the charts.

- The 14 tiles become one main card and one compact block of figures.
- Main card: what is left after savings as the big number, the forecast line,
  and income split into spent, still expected, saved and likely left.
- Below it what needs attention: budgets that are or will be over, and bills not
  seen this month. It isn't there when there is nothing to say.
- Every chart stays on the page, with all its kinds (Bar, H-Bar, Pie, Donut,
  Sunburst). Nothing behind "More details".
- Not in the mock-up, but to keep: dragging the chart cards, and AI Explain as a
  small button at the top.
- Week, Year and All Time: the same card without "still expected" and "likely
  left", since the forecast is for this month only.
- Open: the big number could be "likely left at month end" instead.

## Calendar (`calendar.html`)

Each day coloured from green to red by what was spent.

- Compared with a usual day, not with the highest one: one laptop would turn
  every other day green.
- Bills aren't counted unless asked for, or every rent day would be red.
- The amount is always written too: red and green look alike to some people.
- Lives on the Transactions page, as a List | Calendar switch, not as a page of
  its own. The page's filters apply to both.
- The Dashboard's Spending pattern card links to it.

## Heatmap card on the Dashboard (`heatmap-card.html`)

The same calendar as a card that zooms: year, month, week.

- Press a month or a day to go in; + and -, pinch, or Ctrl and scroll. Plain
  scrolling moves the page, never the zoom.
- The card keeps its size at every zoom, so nothing below it jumps.
- One component for both places: on Transactions the filters apply to it.
- Opens on the month; follows "Hide numbers".
