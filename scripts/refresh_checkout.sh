#!/bin/bash
# Fast-forward the server's sparse checkout to origin/main WITHOUT losing what the pipeline wrote into it.
# Called by the server wrappers run_watch.sh and run_capture.sh (both hold /tmp/aftermath-watch.lock) and by run_traders.sh.
# run_live.sh must NOT call this or reset by itself: it fires every 5 minutes, in the middle of the 25-minute daily run.
#
# Why: the pipeline's working files are also tracked in git. `git reset --hard` puts the committed copy back (accounts.json
# fell from 318 rows to the committed 159, so funnel.json was refused), and it DELETES a tracked file that is outside the
# sparse list (outcomes.jsonl, funnel_tickers.json), so the next export had 0 scored callouts.
# funnel_watch.md is kept too: only the daily run writes it, so a reset by the capture run left the committed October report.
#   1. origin/main has not moved: touch nothing.
#   2. it moved: reset, then put the server's copy of every STATE file back.
# A committed change to a STATE file therefore does not reach the server; accounts.json is refreshed by sync_upstream.py.
set -u
cd "${CHECKOUT_DIR:-$(dirname "$0")/..}" || exit 1
STATE="accounts.json data/telegram_funnel/recon.json data/telegram_funnel/outcomes.jsonl reports/analysis/funnel_tickers.json reports/analysis/funnel_watch.md"
git fetch -q --depth 1 origin main || { echo "refresh_checkout: fetch failed, keeping the current checkout" >&2; exit 1; }
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] && exit 0
KEEP="$(mktemp -d)" || exit 1
for f in $STATE; do
  [ -f "$f" ] || continue
  mkdir -p "$KEEP/$(dirname "$f")" && cp -p "$f" "$KEEP/$f" || { echo "refresh_checkout: could not save $f, not resetting" >&2; rm -rf "$KEEP"; exit 1; }
done
git reset -q --hard origin/main; rc=$?
for f in $STATE; do
  [ -f "$KEEP/$f" ] || continue
  mkdir -p "$(dirname "$f")" && cp -p "$KEEP/$f" "$f" || { echo "refresh_checkout: could not restore $f, saved copy is in $KEEP" >&2; exit 1; }
done
rm -rf "$KEEP"
[ "$rc" = 0 ] && echo "refresh_checkout: now at $(git rev-parse --short HEAD)"
exit "$rc"
