# Free Journal Finder

**Live at [journals-finda.vercel.app](https://journals-finda.vercel.app)**

[![tests](https://github.com/ayoadeiyiade/journal-finder/actions/workflows/tests.yml/badge.svg)](https://github.com/ayoadeiyiade/journal-finder/actions/workflows/tests.yml)
[![update journal data](https://github.com/ayoadeiyiade/journal-finder/actions/workflows/update-data.yml/badge.svg)](https://github.com/ayoadeiyiade/journal-finder/actions/workflows/update-data.yml)

Find open access journals that charge authors nothing to publish, see whether
they are indexed in Scopus and in which quartile, how long they take to
publish, and where their author guidelines are.

Built for African researchers, who are often priced out by publication fees
and targeted by predatory journals. Free for everyone, no account, no ads.

## What you can do

- Search by topic, journal name, publisher or ISSN
- Keep only journals with **no author fees** (on by default)
- Filter to **Scopus-indexed** journals, or **Q1 and Q2** only
- Filter by **time to publication**, field, language, or journals **published in Africa**
- Sort by SJR, h-index or speed
- Share a search: every filter is kept in the address, so a link like
  `?q=malaria&index=scopus&africa=1` opens exactly that list
- Read a short checklist for spotting predatory journals

## Where the data comes from

| Source | Used for | Licence |
|---|---|---|
| [DOAJ](https://doaj.org) | The journal list, fees, waivers, review process, weeks to publication, subjects, author guidelines | CC BY-SA |
| [SCImago Journal Rank](https://www.scimagojr.com) | SJR score, best quartile, h-index (computed from Scopus) | Free with attribution |
| [OpenAlex](https://openalex.org) | Citation figures where SCImago has none | CC0 |

A GitHub Action (`.github/workflows/update-data.yml`) downloads all three every
Monday, runs the tests, rebuilds `public/data/journals.json` and commits it if
anything changed. Vercel redeploys on that commit. If SCImago or OpenAlex is
unreachable, the build still succeeds without that enrichment, and the
About page says which sources were used.

Only journals in DOAJ appear. Many subscription journals also publish for
free, but their fees aren't recorded in one public place, so they are left out
rather than guessed.

## How it's built

No framework and no server. `public/index.html` loads one compact JSON file
and does all searching and filtering in the browser, so the site stays fast
and costs nothing to host.

```
scripts/build_data.py     downloads and merges the sources
public/index.html         the whole site
public/data/journals.json generated, do not edit by hand
tests/                    parser tests against real-format fixtures
```

Run it locally:

```bash
pip install pytest
pytest
python scripts/build_data.py            # needs internet; writes public/data/journals.json
python -m http.server -d public 8000    # open http://localhost:8000
```

The parser looks up DOAJ columns by keywords, not exact names, because DOAJ
renames columns from time to time. The tests include a renamed-columns case.

## Disclaimer

Indexing and fees change. Always confirm on the journal's own website and on
your institution's approved list before submitting. This project is not
affiliated with DOAJ, SCImago, Elsevier or OpenAlex.

## Author

Built by [Ayoade Victor Iyiade](https://ayoadeiyiade.vercel.app). MIT licence
for the code; the data keeps its sources' licences.
