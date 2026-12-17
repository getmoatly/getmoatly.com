#!/usr/bin/env python3
"""
Probe every external source link and record the ones that do not resolve.

SEO finding a_external_sources ends with "check the link resolves: a dead
source is worse than none". scores.json has no CIK and no exchange, so the
only EDGAR lookup available is by ticker, and that genuinely fails for some
of the universe: unsponsored ADRs and foreign issuers such as Roche, LVMH,
Constellation Software and Eurofins do not file with the SEC at all, and a
few dual-class tickers (BF-A, HEI-A, UHAL-B) are listed under a base symbol.

EDGAR answers an unknown ticker with HTTP 200 and the words "No matching
Ticker Symbol", so a status check alone proves nothing — the body has to be
read. Tickers that fail are written to tools/source_skips.json, which
generate_stock_pages.py reads; those pages then cite the data provider only
rather than a link that goes nowhere useful.

    python3 tools/check_sources.py            # probe and write the skip list
    python3 tools/check_sources.py --dry-run  # report, write nothing

SEC asks for a descriptive User-Agent with contact details on automated
requests, and throttles to 10 requests a second. Set the contact first, with
your own address — it is not hardcoded here:

    export SEC_CONTACT="Tirthal Patel tirthal@example.com"
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DRY = "--dry-run" in sys.argv
EDGAR = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
         "&ticker={t}&type=10-K&dateb=&owner=include&count=40")
MISS = ("no matching ticker symbol", "no matching companies")

contact = os.environ.get("SEC_CONTACT", "").strip()
if not contact:
    sys.exit("Set SEC_CONTACT first, e.g.\n"
             '  export SEC_CONTACT="Your Name you@example.com"\n'
             "SEC blocks automated requests without a contact in the "
             "User-Agent, and the address should be yours rather than one "
             "baked into this file.")


def probe(url):
    req = urllib.request.Request(url, headers={"User-Agent": contact})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read(200000).decode("utf-8", "replace").lower()
            if r.status != 200:
                return False, f"HTTP {r.status}"
            if any(m in body for m in MISS):
                return False, "no EDGAR match"
            return True, "ok"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:
        return False, type(e).__name__


def main():
    with open(os.path.join(HERE, "scores.json")) as f:
        rows = json.load(f)
    tickers = sorted({r["ticker"] for r in rows
                      if r.get("valuation_state") == "full"})
    print(f"probing {len(tickers)} EDGAR lookups at ~8/sec "
          f"(about {len(tickers) // 8 // 60 + 1} min)\n")

    bad, checked = [], 0
    for t in tickers:
        ok, why = probe(EDGAR.format(t=t))
        checked += 1
        if not ok:
            bad.append(t)
            print(f"  {t:<7} {why}")
        if checked % 100 == 0:
            print(f"  … {checked}/{len(tickers)}")
        time.sleep(0.125)

    print(f"\n{len(bad)} of {len(tickers)} tickers have no usable EDGAR link")
    # The non-ticker links are the same on every page, so one probe each.
    for name, url in (("EDGAR company search",
                       "https://www.sec.gov/edgar/searchedgar/companysearch"),
                      ("Financial Modeling Prep",
                       "https://site.financialmodelingprep.com/developer/docs")):
        ok, why = probe(url)
        print(f"  {name:<24} {'ok' if ok else why}")

    if DRY:
        print("\n--dry-run, wrote nothing")
        return
    out = os.path.join(HERE, "source_skips.json")
    with open(out, "w") as f:
        json.dump({"no_edgar": bad}, f, indent=1, sort_keys=True)
    print(f"\nwrote {out}")
    print("now re-run: python3 tools/generate_stock_pages.py --overwrite")


if __name__ == "__main__":
    main()
