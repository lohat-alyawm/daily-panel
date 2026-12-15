# daily panel

Standalone dashboard: clock, prayer times, matches, consumer-protection and Menoufia news, gold and prices.

- Static page (index.html, manifest, service worker, icons) served by GitHub Pages.
- data.json is regenerated from dated public sources by .github/workflows/daily.yml
  (FilGoal matches JSON-LD, eg-pricey/IDSC food and gold prices, Google News RSS).
- Each section keeps the date its own numbers belong to; stale data is labelled, never relabelled as today.
