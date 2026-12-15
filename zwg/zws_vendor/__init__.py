"""Vendored copy of the Zwift Workout Selector (ZWS) parser and metrics.

ZWG checks every candidate with ZWS's own classification (primary_type, IF, TSS, zones), so the
two must agree exactly. These files are copied verbatim, unmodified, so a plain diff against ZWS
shows any drift.

  zwo_parser.py, metrics.py  <- workout-selector/workout_selector/ (same names)
  zwg/webui/zws/             <- workout-selector/web/static/ style.css, favicon.svg, fonts/
                                (the web UI's look; fonts: Barlow, SIL OFL 1.1, fonts/OFL.txt)
  source commit              b778f296c4c8bf47c453ee8fae56643d58c45644 (2026-12-07)
  vendored on                2026-12-13
  license                    MIT, see LICENSE in this folder (the ZWS license)

To update: copy the files again from the ZWS checkout, then update the commit line above.
"""
SOURCE_COMMIT = "b778f296c4c8bf47c453ee8fae56643d58c45644"
