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
- The spending map is already on the Dashboard (`SpendingMap.tsx`); it stays, at
  the top of the charts.
- Open: the big number could be "likely left at month end" instead.
