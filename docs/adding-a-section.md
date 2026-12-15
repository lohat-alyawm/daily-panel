# Adding a section

The panel is section-driven. A section is two things:

1. a **builder** in `tools/gen.py` that fetches and parses its data, and
2. a **config entry** in `SECTIONS` in `index.html` that says where it appears and how it is drawn.

Nothing else changes. Existing sections keep working, the hourly workflow picks the new one up
automatically because it regenerates the whole `data.json`.

## 1. Builder in `tools/gen.py`

Write a function that returns the section object:

```python
def build_weather():
    j = json.loads(fetch(OPEN_METEO_URL))
    return {
        "asOf": "2026-12-15",        # the date the numbers belong to, never the run time
        "updated": "15:15",          # optional: the source's own clock time
        "source": "Open-Meteo",      # shown under the card
        "items": [{"label": "الحرارة", "value": "18°"}],
    }
```

Rules that keep the page honest:

- `asOf` is the **source's own date** for those numbers. If the source's data lags (IDSC food prices
  are a day behind), `asOf` says so and the page labels it.
- Put the numbers in `items`. Free-form extras (`scope`, `updated`, `channels`) are fine.
- Never raise on a bad day: the registry catches the exception, keeps the section empty, and the
  other sections still render.

Register it in the same file:

```python
SECTIONS = [
    ...
    ("weather", build_weather),
]
```

## 2. Config entry in `index.html`

Add one line to `SECTIONS`:

```js
{ key:"weather", tab:"home", title:"الجو في شبين الكوم", icon:"cloud", kind:"rows" },
```

- `key` must match the key in `gen.py`.
- `tab` is one of the four existing tabs: `home`, `prayer`, `menoufia`, `prices`.
- `icon` is a key in the `ICON` map (add an SVG path there if you need a new one).
- `kind` picks the renderer in `RENDER`: `matches`, `news`, `rows`, `gold`, `goods`, `prayer`, `fx`.

## 3. Only if the shape is new: a renderer

If no existing `kind` fits, add one function to `RENDER` in `index.html`:

```js
RENDER.rows = function(s){
  var d = sec(s.key);
  body(s.key).innerHTML = d.items.map(...).join("");
  setNote(s.key, "تحديث " + d.updated, d.source);   // always show the section's own date/source
};
```

It writes into `#body-<key>` and `#note-<key>`, which `buildCards()` creates from the config.

## 4. A new tab (rare)

Only when a section belongs nowhere existing: add a `<section id="tab-NAME">` with
`<div id="cards-NAME">`, and a `<button data-tab="NAME">` in `nav.tabs`. Then `tab:"NAME"` works.

## 5. Test before merging

```bash
python3 tools/gen.py data.json          # the new key must appear, with items
python3 -m http.server 8123             # open http://127.0.0.1:8123/
```

Check the card renders with its own date and source, that the other cards still render, and that a
deliberately stale `asOf` shows the stale badge instead of claiming today. Then push to a branch,
open the branch's build locally the same way, and merge to `main` only when it is green; the push
run regenerates `data.json` and redeploys the site.

## Worked example (in the repo)

`weather` was added exactly this way: `build_weather()` in `gen.py`, one line in the page's
`SECTIONS`, `kind:"rows"` (the generic renderer). No other file changed.
