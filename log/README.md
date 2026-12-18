# Hermes engineering log

How Hermes got from an idea to a built airframe, in my own words.

GitHub's commit dates are **not** when the work happened: the project started in August 2026 and was moved here in December 2026 (see the [main README](../README.md#how-this-repo-started)). The dates in this log are the real ones.

## Monthly log

| Month | Theme |
|---|---|
| [August 2026](2026-08.md) | Project starts |
| [September 2026](2026-09.md) | Tools, Hermes B and the concept study |
| [October 2026](2026-10.md) | Design review, Spearhead 3.0, first prints |
| [November 2026](2026-11.md) | Launcher, XFLR5 model, search-and-rescue software |
| [December 2026](2026-12.md) | 5.3, 5.4 + TW1, B2 launcher, assembly |

## Other logs

| Folder | What goes in it |
|---|---|
| [`build/`](build/) | Build sessions: printing, assembly, wiring, what broke |
| [`tests/`](tests/) | Every bench, ground and flight test, run through the gated test plan |
| [`decisions/`](decisions/) | Design decisions: what I chose, the options, and why |

## How it's organised

- **Monthly files** tell the story: one file per month, a heading per dated event, links to the files from that time.
- **Build, test and decision logs** hold the detail: one file per entry, named `YYYY-MM-DD_short-name.md`, started from that folder's `_template.md`.
- Monthly entries link down to the detailed logs; detailed logs link back to the CAD, data and photos.
