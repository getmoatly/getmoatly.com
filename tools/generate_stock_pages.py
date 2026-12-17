#!/usr/bin/env python3
"""
Create a stock/<slug>/index.html for every company in scores.json.

    python3 tools/generate_stock_pages.py            # create missing pages
    python3 tools/generate_stock_pages.py --dry-run  # report only
    python3 tools/generate_stock_pages.py --overwrite # rebuild existing too

WHY THIS EXISTS, ALONGSIDE refresh.py
  refresh.py updates the numbers on pages that already exist. It cannot create
  one. Twenty-two pages were made by hand; doing another seven hundred that way
  is not a plan. This builds them, and refresh.py keeps them current afterwards.

THE PROSE IS DERIVED, NOT WRITTEN
  The hand-made pages carry MoatlyAI paragraphs that quote figures. refresh.py
  deliberately does not touch them, and its docstring explains the consequence:
  "read those paragraphs before publishing or the tables and the prose will
  contradict each other." That has already happened — AAPL's prose says a
  margin of safety score of 14 while its own panel says 13, because the prose
  was written against an earlier scoring run.

  At twenty-two pages that is a proofreading job. At seven hundred it is a
  guarantee of public, indexed contradictions. So every sentence here is
  computed from the same row that fills the tables. It cannot drift, because
  there is nothing to drift from: regenerate and the prose moves with the
  numbers.

  The cost is that it reads as assembled rather than argued. Variety comes from
  banding the figures and selecting phrasing by a hash of the ticker, so a page
  is stable across runs — the same company always gets the same construction —
  while neighbouring companies do not read identically.

  Existing pages are skipped unless --overwrite, so the hand-written twenty-two
  keep their real prose.

ONLY valuation_state == 'full'
  A page with three of four price cards reading N/A is thin, ranks poorly, and
  sells nothing. Partial rows are listed in the report and left alone.
"""

import json
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DRY = "--dry-run" in sys.argv
OVERWRITE = "--overwrite" in sys.argv

# Shared by every JSON-LD block the site emits — SEO finding
# g_structured_data. publisher.logo is what a rich result needs and the bare
# {name} we had before does not supply.
#
# author is the Organization rather than a Person. The finding's example patch
# wants a Person with a /author/<slug> profile URL; inventing a name and a URL
# that would 404 is worse than a correct Organization credit, so that one is
# flagged for Tirthal rather than guessed at.
PUBLISHER = {
    "@type": "Organization",
    "name": "Moatly",
    "url": "https://getmoatly.com",
    "logo": "https://getmoatly.com/android-chrome-512x512.png",
}

# SEO finding a_byline wants a named person, and says "the team" counts as no
# author at all — so an Organization credit fails it. The name is not invented:
# index.html's Organization already declares founder "Tirthal Patel". The url
# points at /about.html because no /author/<slug> page exists and linking a
# byline to a 404 is worse than linking it to the page that explains who built
# the site. A dedicated author page is flagged for Tirthal.
AUTHOR_NAME = "Tirthal Patel"
AUTHOR_URL = "https://getmoatly.com/about.html"

AUTHOR = {
    "@type": "Person",
    "name": AUTHOR_NAME,
    "url": AUTHOR_URL,
}

BYLINE = (f'<p class="asof byline">By <a href="/about.html" rel="author">'
          f'{AUTHOR_NAME}</a></p>')


FMP_URL = "https://site.financialmodelingprep.com/developer/docs"
EDGAR = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
         "&ticker={t}&type=10-K&dateb=&owner=include&count=40")


def load_source_skips():
    """
    Tickers whose EDGAR lookup returns no match, so the link is suppressed.

    SEO finding a_external_sources is explicit that a dead source is worse
    than none, and scores.json carries no CIK or exchange, so the only lookup
    available is by ticker. That fails for unsponsored ADRs and some foreign
    issuers — Roche, LVMH and Constellation Software do not file with the SEC
    at all. tools/check_sources.py probes every URL and writes the list; until
    it has been run the file is absent and every page gets the link.
    """
    path = os.path.join(HERE, "source_skips.json")
    if not os.path.exists(path):
        return set()
    with open(path) as f:
        return set(json.load(f).get("no_edgar", []))


SKIPS = None


def sources_block(r):
    """
    Two independent primary sources: the filings the figures are derived from,
    and the vendor that supplies them. Both are named for what they are rather
    than decorating the page — the pipeline really is SEC filings aggregated
    by Financial Modeling Prep, and saying so is the honest version of a
    citation.
    """
    global SKIPS
    if SKIPS is None:
        SKIPS = load_source_skips()
    t = r["ticker"]
    nm = short_name(r["company_name"])
    links = []
    if t not in SKIPS:
        links.append(
            f'<li><a href="{EDGAR.format(t=esc(t))}" rel="nofollow noopener" '
            f'target="_blank">Annual reports filed by {esc(nm)} with the '
            f'US Securities and Exchange Commission</a> &mdash; the 10-K '
            f'filings every figure on this page is derived from.</li>')
    links.append(
        f'<li><a href="{FMP_URL}" rel="nofollow noopener" target="_blank">'
        f'Financial Modeling Prep</a> &mdash; the data provider that parses '
        f'those filings into the statement figures Moatly scores.</li>')
    return (
        "\n<h2>Where do these numbers come from?</h2>\n"
        f"<p>Every figure on this page traces to {esc(nm)}&#x27;s own reported "
        f"financial statements rather than to an estimate or a price target. "
        f"The two sources below are where to check them.</p>\n"
        "<ul class=\"sources\">\n" + "\n".join(links) + "\n</ul>\n")


def load_published():
    """
    First-published date per page, recovered from git history — SEO finding
    g_freshness, which wants "updated" shown separately from "published" and
    warns against bumping a date without a real edit.

    scores.json knows when a company was last scored but not when its page
    first went live, and the two are genuinely different: 690 pages were
    generated on 2026-10-02, 20 date to 2026-08-11, 27 to 2026-11-11. Taking
    both dates from scored_at would have published and modified always equal,
    which tells a reader nothing. Regenerated by tools/stamp_dates.py.
    """
    path = os.path.join(HERE, "published.json")
    if not os.path.exists(path):
        print("  published.json: not found, dates will fall back to scored_at")
        return {"stock": {}, "root": {}}
    with open(path) as f:
        return json.load(f)


PUBLISHED = None


def published_for(slug, fallback):
    """First-published date for a stock page, or its scoring date if unknown
    (a company added since the map was last regenerated)."""
    global PUBLISHED
    if PUBLISHED is None:
        PUBLISHED = load_published()
    return PUBLISHED.get("stock", {}).get(slug) or fallback


def human_date(iso):
    """2026-12-16 -> 16 December 2026."""
    try:
        y, m, d = (int(x) for x in str(iso)[:10].split("-"))
        months = ("January", "February", "March", "April", "May", "June",
                  "July", "August", "September", "October", "November",
                  "December")
        return f"{d} {months[m - 1]} {y}"
    except Exception:
        return str(iso)


def load_sectors():
    """
    scores.json carries `industry` (FMP's ~125 fine-grained labels) but no
    `sector`. write_index groups by sector, so without this map every company
    lands under "Other" and the hub page loses its 11 sections — which is what
    happened on 2026-12-14. The map was recovered from the last correctly
    grouped stocks.html and lives in sectors.json so it can be edited when a
    new industry label appears. An unmapped industry still falls back to
    "Other", so a gap degrades one company rather than the whole page.
    """
    path = os.path.join(HERE, "sectors.json")
    if not os.path.exists(path):
        print("  sectors.json: not found — every company will group as Other")
        return {}
    with open(path) as f:
        return json.load(f)


SECTORS = load_sectors()

APP_STORE = "https://apps.apple.com/us/app/moatly/id6768135444"
PLAY_STORE = "https://play.google.com/store/apps/details?id=com.getmoatly.app"
SUBSTACK = "https://tirthal.substack.com/subscribe"

# Flip to True the day the production release is approved, then re-run.
#
# Publishing the store listing is not the same as publishing the app. The
# listing went live on 1 Oct with the closed-testing track, which made the Play
# URL load for testers and 404 for everyone else. Linking to it then put a dead
# link on 714 pages.
ANDROID_LIVE = True

# Official store badges, served from the site root so every /stock/<slug>/
# page can reach them with one absolute path. Apple's is the SVG lifted from
# the home page; Google's is their colour PNG at 2x the 52px display height.
# Both vendors require their own artwork rather than a styled text link.
_IOS_BADGE = (
    f'<a href="{APP_STORE}" target="_blank" rel="noopener" '
    f'aria-label="Download Moatly on the App Store">'
    f'<img src="/app-store-badge.svg" alt="Download on the App Store" '
    f'width="156" height="52"></a>'
)
_PLAY_BADGE = (
    f'<a href="{PLAY_STORE}" target="_blank" rel="noopener" '
    f'aria-label="Get Moatly on Google Play">'
    f'<img src="/google-play-badge.png" alt="Get it on Google Play" '
    f'width="175" height="52"></a>'
)

STORE_CTA = (
    f'<span class="store-badges">{_IOS_BADGE}{_PLAY_BADGE}</span>'
    if ANDROID_LIVE else
    f'<span class="store-badges">{_IOS_BADGE}</span>'
)


# ── formatting ────────────────────────────────────────────────────────────────

def money(v):
    if v is None:
        return "N/A"
    v = float(v)
    return f"${v:,.2f}"


def cap(v):
    """Market cap, short form. Matches the hand-made pages: $4.9T, $110.9B."""
    if not v:
        return "N/A"
    v = float(v)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if v >= div:
            return f"${v/div:.1f}{suf}"
    return f"${v:,.0f}"


NA = "N/A"


def pct(v, places=1):
    return NA if v is None else f"{float(v)*100:.{places}f}%"


def gross_margin_display(v):
    """
    Mirror of gross_margin_display() in refresh.py — keep the two in step.
    FMP returns grossProfitMargin = 1 for companies that report no cost of
    revenue line; Mastercard, Booking, Royalty Pharma and Magnum Ice Cream all
    come through that way. Printing "100.0%" states something the filing does
    not, so it reads as N/A instead.
    """
    if v is None or float(v) >= 0.999:
        return NA
    return pct(v)


def ratio_display(v):
    """
    Mirror of ratio_display() in refresh.py — keep the two in step. ROIC and
    FCF yield divide by a denominator that can go negative or near zero, so
    anything beyond +/-200% is a denominator artifact (VeriSign came through
    at -61876.4%) and reads as N/A instead of being published.
    """
    if v is None or abs(float(v)) > 2.0:
        return NA
    return pct(v)


def mult(v, places=1):
    return NA if v is None else f"{float(v):.{places}f}x"


def pe_display(v, places=1):
    """
    A ten-year median P/E is meant to say what the market usually pays for this
    business. When a company spent several of those years near break-even the
    median stops meaning that: HubSpot comes through at 4099.0 and Warby Parker
    at 1626.1, which are statements about a denominator near zero, not about a
    typical multiple. Anything past 100x reads as N/A. 667 of the 707 published
    companies have a usable figure.
    """
    if v is None or float(v) > 100 or float(v) <= 0:
        return NA
    return mult(v, places)


def margin_display(v, places=1):
    """
    Net margin is profit over revenue, so it cannot exceed 100%. Eight rows say
    otherwise (British American Tobacco at 191.8%, Equity Residential at 176.9%)
    because the year's profit included something that was not revenue. Those
    read as N/A rather than being published as a margin.
    """
    if v is None or abs(float(v)) > 1.0:
        return NA
    return pct(v, places)


PAYBACK_CAP = 10.1


def payback_display(v):
    """
    payback_years is capped, not open-ended: 378 of the 707 published companies
    sit at exactly 10.1, which is the ceiling rather than a measurement. Printing
    "10.1 years" on more than half the pages would be false precision, so the
    capped rows say what is actually known — that it is more than ten years.
    """
    if v is None:
        return NA
    v = float(v)
    if v >= PAYBACK_CAP:
        return "More than 10 years"
    return f"{v:.1f} years"


TITLE_SUFFIXES = [
    r",? Class [A-C] Common Stock$", r",? Common Stock$", r",? Inc\.?$",
    r",? Incorporated$", r",? Corporation$", r",? Corp\.?$", r",? Company$",
    r",? Co\.?$", r",? Ltd\.?$", r",? Limited$", r",? plc$", r",? PLC$",
    r",? N\.V\.?$", r",? S\.A\.?$", r",? Holdings?$", r",? Holding Company$",
    r",? Group$", r" & Co\.?$",
]


def short_name(n):
    """Trim corporate suffixes for the title.

    "CoreWeave, Inc. Class A Common Stock" is 36 characters of which 9 identify
    the company; the rest spends title budget on words nobody searches.
    """
    n = (n or "").strip()
    changed = True
    while changed:
        changed = False
        for suf in TITLE_SUFFIXES:
            m = re.search(suf, n)
            if m and len(n) - len(m.group(0)) >= 3:
                n = n[:m.start()].rstrip(" ,")
                changed = True
    return n


def page_title(name, ticker):
    """A unique rendered title of 30-60 characters. SEO audit finding c_title.

    The old pattern - "<name> (<T>) intrinsic value, moat score and buy price |
    Moatly" - ran to a median of 74 characters and a maximum of 95, so search
    results truncated it and the distinguishing part fell off the end. This
    steps down through shorter forms rather than truncating silently, which is
    what the finding's step 3 asks for.
    """
    n = short_name(name) or ticker
    for body in (f"{n} ({ticker}) intrinsic value",
                 f"{n} ({ticker}) value",
                 f"{ticker} intrinsic value and moat score"):
        t = f"{body} | Moatly"
        if 30 <= len(t) <= 60:
            return t
    return f"{ticker} intrinsic value and moat score | Moatly"


def answer_sentence(r):
    """The direct answer the page's own H1 asks for, in 40-60 words.

    The H1 asks "what is it worth?" and the first ninety words below it used to
    be card labels - "Moat 43 Durability of advantage Management 93 ..." - which
    read as a layout to a person and as nothing quotable to a model. SEO audit
    finding g_answer_first. The answer leads; context and caveats follow it.
    """
    name = (r.get("company_name") or r["ticker"]).strip()
    px, iv, buy = r.get("price_at_scoring"), r.get("sticker_price"), r.get("buy_price")
    if not px or not buy:
        return ""
    px, buy = float(px), float(buy)
    iv = float(iv) if iv else None
    lead = (f"{esc(name)} is worth {money(iv)} a share on Moatly's estimate."
            if iv else f"{esc(name)} is scored from its reported financials.")
    if px <= buy:
        gap, where = (buy - px) / buy * 100, "sits {:.0f}% below it, inside the zone"
    else:
        gap, where = (px - buy) / buy * 100, "trades {:.0f}% above it"
    return (lead + " The value zone \u2014 the highest of three independent buy-price "
            f"anchors \u2014 starts at {money(buy)}, and at {money(px)} the stock "
            + where.format(gap) + ".")


DESC_TAILS = (
    " Buy price and intrinsic value from reported financial statements.",
    " Buy price and intrinsic value from the filings.",
    " Buy price and intrinsic value.",
)


def meta_description(r):
    """
    110-160 characters, guaranteed — SEO finding c_meta_description. The old
    one-size string ran to 170 on International Flavors & Fragrances and over
    160 on 98 of the 707 pages, because it interpolated the full company name
    with no length budget.

    Two levers, longest first: the full company name then the trimmed one, and
    three tails from longest to shortest. The first combination that fits 160
    wins, which keeps the informative tail on most pages and only shortens it
    where the name is long. "Reported financial statements" rather than "ten
    years of" — Reddit, CoreWeave, Arm and the other recent listings have no
    decade to draw on.

    The budget is measured on the ESCAPED string, because that is what is
    served. "Floor & Decor Holdings Inc-A" is 160 characters as a Python
    string and 164 in the attribute, since & becomes &amp;. Six pages sat
    between 161 and 164 on the wire while measuring 157-160 decoded, Arthur
    J. Gallagher among them. Whether a checker decodes before counting is its
    business; budgeting on the longer form passes either way.
    """
    t = r["ticker"]
    mo, mg, mos = r.get("moat_score"), r.get("mgmt_score"), r.get("mos_score")
    for nm in (r["company_name"], short_name(r["company_name"])):
        core = (f"What is {nm} ({t}) worth? Moat {mo}, management {mg}, "
                f"margin of safety {mos}.")
        for tail in DESC_TAILS:
            if len(esc(core + tail)) <= 160:
                return core + tail
    core = (f"What is {short_name(r['company_name'])} ({t}) worth? Moat {mo}, "
            f"management {mg}, margin of safety {mos}.")
    out = core + DESC_TAILS[-1]
    while len(esc(out)) > 160:
        out = out[:-1]
    return out.rstrip(" ,.") + "."


def possessive(n):
    """"Ross Stores" -> "Ross Stores'", "Reddit" -> "Reddit's"."""
    return n + ("'" if n.endswith(("s", "S")) else "'s")


def key_figures_lead(r):
    """
    Direct answer under the key-figures question — SEO finding
    c_question_headings asks for the answer in the first sentence under the
    heading, not the table alone. Every figure here runs through the same
    display helpers as the table, so a company whose ROIC is a denominator
    artifact gets a shorter sentence rather than a contradiction.
    """
    s = short_name(r["company_name"])
    out = (f"{s} trades at {money(r.get('price_at_scoring'))} on a market "
           f"capitalisation of {cap(r.get('market_cap'))}.")
    pe = mult(r.get("pe_ratio")) if r.get("pe_ratio") is not None else NA
    roic = ratio_display(r.get("roic"))
    if pe != NA and roic != NA:
        out += (f" It earns a return on invested capital of {roic} and changes "
                f"hands at {pe} earnings.")
    elif roic != NA:
        out += f" It earns a return on invested capital of {roic}."
    elif pe != NA:
        out += f" It changes hands at {pe} earnings."
    return out


def peers_lead(r, rows):
    """Direct answer under the peer-comparison question."""
    peers = peers_for(r, rows)
    if not peers:
        return ""
    s = short_name(r["company_name"])
    ind = r.get("industry") or "the same industry"
    one = len(peers) == 1
    return (f"{s} is set here against the "
            f"{'one company' if one else '%d companies' % len(peers)} "
            f"nearest its market capitalisation in {ind}, "
            f"with the moat score and buy price Moatly gives "
            f"{'that company' if one else 'each'}.")


MOAT_WINDOWS = (("moat_10y", "Ten years"), ("moat_7y", "Seven years"),
                ("moat_5y", "Five years"), ("moat_3y", "Three years"))


def moat_window_block(r):
    """
    The same moat test run over four lookbacks. A company can score well on ten
    years of history and badly on the last three, or the reverse, and the four
    figures side by side say which. 931 of 934 scored companies carry all four;
    the three that do not get no section rather than a row of N/A.
    """
    vals = [(label, r.get(key)) for key, label in MOAT_WINDOWS]
    if any(v is None for _, v in vals):
        return ""
    rows = "".join(
        f'<tr><td>{label}</td><td class="n">{v}</td></tr>' for label, v in vals)
    ten = r.get("moat_10y")
    three = r.get("moat_3y")
    gap = three - ten
    if gap >= 15:
        trend = (f"{short_name(r['company_name'])} scores higher for moat on the "
                 f"last three years ({three}) than "
                 f"on the ten-year window ({ten}), so whatever advantage it has is a "
                 f"recent development rather than a long record.")
    elif gap <= -15:
        trend = (f"{short_name(r['company_name'])} scores lower for moat on the "
                 f"last three years ({three}) than "
                 f"on the ten-year window ({ten}), so the longer window is better than "
                 f"the recent one — the advantage is eroding, not building.")
    else:
        trend = (f"{possessive(short_name(r['company_name']))} moat score holds "
                 f"steady across all four lookbacks "
                 f"({ten} on the ten-year window, {three} on the three), which is what a "
                 f"durable advantage looks like.")
    who = esc(possessive(short_name(r["company_name"])))
    return f"""
<h2>Is {who} moat getting stronger or weaker?</h2>
<p>{trend}</p>
<table><tbody>
<tr><td><strong>Lookback</strong></td><td class="n"><strong>Moat score</strong></td></tr>
{rows}
</tbody></table>
"""


def history_block(r):
    """
    Each of these compares the company against its own past rather than against
    a peer, which is the comparison the rest of the page does not make. Rows
    whose figure is an artifact drop out individually, so a company with an
    unusable median P/E still gets the margin and book-value rows.
    """
    pe_now, pe_med = r.get("pe_ratio"), r.get("pe_median_10y")
    nm_now, nm_max = r.get("net_margin"), r.get("net_margin_max_10y")
    # Every line below renders as its own <p>, so each has to name the company
    # rather than lean on the heading above it — SEO finding g_self_contained.
    s_nm = short_name(r["company_name"])
    rows = []
    if pe_display(pe_med) != NA and pe_display(pe_now) != NA:
        rows.append(f'<tr><td>P/E today</td><td class="n">{pe_display(pe_now)}</td></tr>')
        rows.append(f'<tr><td>P/E, median on record</td><td class="n">{pe_display(pe_med)}</td></tr>')
    if margin_display(nm_now) != NA and margin_display(nm_max) != NA:
        rows.append(f'<tr><td>Net margin today</td><td class="n">{margin_display(nm_now)}</td></tr>')
        rows.append(f'<tr><td>Net margin, best on record</td><td class="n">{margin_display(nm_max)}</td></tr>')
    if r.get("pb_ratio") is not None and 0 < float(r["pb_ratio"]) <= 100:
        rows.append(f'<tr><td>Price to book</td><td class="n">{mult(r.get("pb_ratio"), 2)}</td></tr>')
    if r.get("payback_years") is not None:
        rows.append(f'<tr><td>Payback time at current free cash flow</td>'
                    f'<td class="n">{payback_display(r.get("payback_years"))}</td></tr>')
    if not rows:
        return ""

    lines = []
    if pe_display(pe_med) != NA and pe_display(pe_now) != NA:
        if pe_now < pe_med * 0.85:
            lines.append(f"{s_nm} changes hands at {mult(pe_now)} earnings against "
                         f"a median of {mult(pe_med)} across its record, so the market is "
                         f"paying less for the business than it usually has.")
        elif pe_now > pe_med * 1.15:
            lines.append(f"{s_nm} changes hands at {mult(pe_now)} earnings against "
                         f"a median of {mult(pe_med)} across its record, so the market is "
                         f"paying more for the business than it usually has.")
        else:
            lines.append(f"At {mult(pe_now)} earnings {s_nm} sits close to its "
                         f"median on record of {mult(pe_med)} — the market is paying "
                         f"about what it normally pays for the business.")
    if margin_display(nm_now) != NA and margin_display(nm_max) != NA and nm_max > 0:
        share = nm_now / nm_max
        if share >= 0.95:
            lines.append(f"{possessive(s_nm)} net margin of {pct(nm_now)} is at or "
                         f"near the best the company has on record.")
        elif share >= 0.6:
            lines.append(f"{possessive(s_nm)} net margin of {pct(nm_now)} runs below "
                         f"the {pct(nm_max)} the company reached at its best, so there is "
                         f"room to recover without doing anything it has not done before.")
        else:
            lines.append(f"{possessive(s_nm)} net margin of {pct(nm_now)} is well short "
                         f"of the {pct(nm_max)} the company once earned, which is either a "
                         f"business that has changed or a cycle it has not yet come out of.")
    pb = payback_display(r.get("payback_years"))
    if pb not in (NA, "More than 10 years"):
        lines.append(f"At {possessive(s_nm)} current rate of free cash flow the "
                     f"purchase price comes back in {pb.lower()}.")

    if not lines:
        # Bloom Energy, Chime, Equity Residential and MongoDB clamp out of every
        # comparison at once — P/E past 100x, best margin past 100%, payback at
        # the ceiling — which left the question asked and unanswered. Answer it
        # from whatever survived rather than dropping the reader into a table.
        s = short_name(r["company_name"])
        kept = []
        if r.get("pb_ratio") is not None and 0 < float(r["pb_ratio"]) <= 100:
            kept.append(f"{mult(r.get('pb_ratio'), 2)} book value")
        if payback_display(r.get("payback_years")) == "More than 10 years":
            kept.append("more than ten years of free cash flow to pay back the "
                        "purchase price")
        elif payback_display(r.get("payback_years")) != NA:
            kept.append(f"{payback_display(r.get('payback_years')).lower()} of free "
                        f"cash flow to pay back the purchase price")
        if kept:
            lines.append(f"Earnings and margin both come through distorted for "
                         f"{s}, so neither says much about the price. What is "
                         f"left is {' and '.join(kept)}.")
        else:
            lines.append(f"The comparisons against {possessive(s)} own past all "
                         f"come through distorted here, so the figures below are "
                         f"shown without them.")

    prose = "".join(f"<p>{esc(x)}</p>" for x in lines)
    who = esc(short_name(r["company_name"]))
    return f"""
<h2>Is {who} cheap against its own history?</h2>
{prose}
<table><tbody>
{"".join(rows)}
</tbody></table>
"""


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#x27;"))


def slug_for(ticker):
    """AAPL -> aapl, BRK-B -> brk-b, BF.B -> bf-b."""
    return ticker.lower().replace(".", "-")


def band(score, hi=80, mid=60, lo=40):
    if score is None:
        return "unknown"
    if score >= hi:
        return "high"
    if score >= mid:
        return "good"
    if score >= lo:
        return "moderate"
    return "low"


def pick(ticker, salt, options):
    """Deterministic choice: the same company always reads the same way."""
    h = 0
    for ch in f"{ticker}:{salt}":
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return options[h % len(options)]


# ── derived prose ─────────────────────────────────────────────────────────────

MOAT_WORD = {"high": "wide", "good": "solid", "moderate": "moderate",
             "low": "narrow", "unknown": "unscored"}
MGMT_WORD = {"high": "exceptional", "good": "strong", "moderate": "mixed",
             "low": "weak", "unknown": "unscored"}


def para_business(r):
    t, name = r["ticker"], r["company_name"]
    mg, mo = r.get("mgmt_score"), r.get("moat_score")
    roic, gm, de = r.get("roic"), r.get("gross_margin"), r.get("debt_to_equity")

    lead = pick(t, "biz", [
        f"{name} scores {mg} for management and {mo} for moat.",
        f"On the four Ms, {name} earns {mg} for management and {mo} for moat.",
        f"{name} is scored {mo} for moat and {mg} for management.",
    ])

    bits = []
    if roic is not None and abs(float(roic)) <= 2.0:
        bits.append(f"a return on invested capital of {pct(roic)}")
    if gm is not None:
        bits.append(f"a gross margin of {pct(gm)}")
    if bits:
        verdict = {
            "high": "figures that describe a business turning capital into profit efficiently",
            "good": "figures that describe a business earning a respectable return on what it employs",
            "moderate": "figures that describe returns closer to the cost of the capital behind them",
            "low": "figures that describe capital earning less than it costs to employ",
            "unknown": "figures reported from the statements",
        }[band(mg)]
        lead += f" The management score rests on {' and '.join(bits)} — {verdict}."

    if de is not None:
        d = float(de)
        if d > 2:
            lead += (f" The balance sheet carries debt at {mult(d, 2)} equity, "
                     "which magnifies both the returns above and the risk beneath them.")
        elif d < 0:
            lead += (" Shareholder equity is negative, so the debt-to-equity "
                     "figure is not meaningful here — usually the mark of heavy "
                     "buybacks rather than distress, but worth checking.")
        else:
            lead += f" Debt sits at {mult(d, 2)} equity."

    mo_w, mg_w = MOAT_WORD[band(mo)], MGMT_WORD[band(mg)]
    if band(mo) != band(mg):
        lead += pick(t, "tension", [
            f" The {mo_w} moat and {mg_w} management are not the same judgement, "
            "and the gap between them is where the argument about this business sits.",
            f" A {mo_w} moat alongside {mg_w} management is a combination worth "
            "understanding before the price matters at all.",
        ])
    return lead


def para_price(r):
    t = r["ticker"]
    price = r.get("price_at_scoring")
    gu, gc = r.get("growth_used"), r.get("growth_computed")
    pe = r.get("future_pe_used")

    nm = short_name(r["company_name"])
    s = pick(t, "price", [
        f"{possessive(nm)} price anchors are built on deliberately conservative "
        f"assumptions.",
        f"Three independent anchors set the price worth paying for {nm}.",
        f"Moatly's valuation of {nm} runs on assumptions chosen to understate "
        f"rather than flatter.",
    ])

    if gu is not None and gc is not None and float(gc) > float(gu) + 0.001:
        s += (f" Growth is modelled at {pct(gu)} a year, below the {pct(gc)} "
              "actually measured — the model caps growth "
              "rather than extrapolating a good run forwards.")
    elif gu is not None:
        s += f" Growth is modelled at {pct(gu)} a year, the rate measured from the filings."

    if pe is not None:
        s += f" The exit multiple assumed is {mult(pe)}."

    anchors = []
    for key, label in (("sticker_price", "an intrinsic value of"),
                       ("ten_cap_price", "a 10-CAP price of"),
                       ("pbt_price", "a payback time price of")):
        if r.get(key) is not None:
            anchors.append(f"{label} {money(r[key])}")
    if anchors:
        s += (" That produces " + ", ".join(anchors[:-1]) +
              (" and " if len(anchors) > 1 else "") + anchors[-1] +
              f", with the value zone set at the highest of the three, {money(r.get('buy_price'))}.")

    if price is not None and r.get("buy_price"):
        p, b = float(price), float(r["buy_price"])
        gap = (p - b) / b
        if p <= b:
            s += f" Today's price of {money(p)} sits inside that zone."
        elif gap < 0.25:
            s += f" Today's price of {money(p)} sits {gap*100:.0f}% above it."
        else:
            s += f" Today's price of {money(p)} is {gap*100:.0f}% above it."
    return s


def para_verdict(r):
    t, name = r["ticker"], r["company_name"]
    price, buy = r.get("price_at_scoring"), r.get("buy_price")
    mos, mo, mg = r.get("mos_score"), r.get("moat_score"), r.get("mgmt_score")
    if price is None or not buy:
        return ("What the business is worth and what it costs are separate "
                "questions. The figures above answer the first; the price "
                "answers the second.")

    p, b = float(price), float(buy)
    quality = (mo or 0) + (mg or 0)

    if p <= b and quality >= 140:
        return pick(t, "v", [
            f"A business scoring this well, trading inside its value zone, is the "
            f"combination the framework exists to find — which is also the reason "
            f"to check why the market disagrees. A margin of safety score of {mos} "
            f"describes the cushion, not the certainty.",
            f"{name} currently reads as a strong business at a price the model "
            f"supports. That is rare enough to warrant asking what the market "
            f"sees that these figures do not.",
        ])
    if p <= b:
        return (f"The price sits inside the value zone, but the business scores "
                f"{mo} for moat and {mg} for management. Cheap and good are "
                f"different tests, and only one of them is passed here.")
    if quality >= 140:
        return pick(t, "v", [
            f"The operating figures describe a business performing at a high level; "
            f"the price asks for that performance to continue and then some. A "
            f"margin of safety score of {mos} is the measure of how little room "
            f"that leaves for being wrong.",
            f"A wonderful business at the wrong price is still the wrong price. "
            f"{name} scores well on the business and poorly on the entry point, "
            f"which is the most common shape in a long bull market.",
        ])
    return (f"The price is above the value zone and the business scores {mo} for "
            f"moat and {mg} for management. Neither test argues for paying up here.")


# ── page ──────────────────────────────────────────────────────────────────────

CITABLE_LO, CITABLE_HI = 134, 167


def citable_passage(r):
    """
    One self-contained paragraph of 134-167 words — SEO finding
    g_citable_passage, which is the window a quote in an AI answer fits.
    Nothing on the site had one: the longest paragraph anywhere was 126 words
    on the home page, and 0 of 707 stock pages qualified.

    This joins para_price() and para_verdict() rather than adding a fourth
    paragraph, because a new one would have restated both almost verbatim and
    near-duplicate prose on one page is a worse problem than the one being
    fixed. Their own wording and per-page variation are untouched; only the
    paragraph boundary moves, plus a bridge carrying what the pair never said:
    the margin of safety price, where the figures come from, and who they are
    for.

    The pair runs 91-127 words depending on which variants pick() returns, too
    wide a spread for a fixed bridge, so four bridges are tried longest first
    and the longest that still fits 167 wins. All 707 land at 141-167.
    """
    price, verdict = para_price(r), para_verdict(r)
    base = len(price.split()) + len(verdict.split())
    mos = money(r.get("mos_price"))
    nm = short_name(r["company_name"])
    b1 = f"The margin of safety price, intrinsic value less half, is {mos}."
    b2 = (b1 + " Every figure here is drawn from reported financial statements "
               "rather than analyst forecasts or price targets.")
    b3 = (b2 + " They are estimates built on stated assumptions, not "
               "predictions, and they move when those assumptions move.")
    b4 = (b3 + f" For an investor working the 4M framework, {nm} has to clear "
               f"meaning, moat, management and margin of safety before price "
               f"becomes the deciding question.")
    for bridge in (b4, b3, b2, b1):
        if base + len(bridge.split()) <= CITABLE_HI:
            return f"{price} {bridge} {verdict}"
    return f"{price} {b1} {verdict}"


def score_class(v):
    if v is None:
        return ""
    return " hi" if v >= 70 else (" mid" if v >= 40 else " lo")


def peers_for(row, rows, n=4):
    """Same industry, nearest market cap. Internal links are the point: seven
    hundred orphan pages crawl badly, a connected graph does not."""
    same = [r for r in rows
            if r.get("industry") == row.get("industry")
            and r["ticker"] != row["ticker"]
            and r.get("valuation_state") == "full"]
    if len(same) < n:
        same += [r for r in rows
                 if r.get("sector") and r.get("sector") == row.get("sector")
                 and r["ticker"] != row["ticker"]
                 and r not in same and r.get("valuation_state") == "full"]
    mc = float(row.get("market_cap") or 0)
    same.sort(key=lambda r: abs(float(r.get("market_cap") or 0) - mc))
    return same[:n]


def build_page(r, rows):
    t, name = r["ticker"], r["company_name"]
    slug = slug_for(t)
    mo, mg, mos = r.get("moat_score"), r.get("mgmt_score"), r.get("mos_score")
    asof = str(r.get("scored_at") or "")[:10]

    pub = published_for(slug, asof)
    title = page_title(name, t)
    desc = meta_description(r)

    # dateModified is the scoring date, which is a real data refresh rather
    # than a touched timestamp: prices, scores and prose all move with it.
    ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "Article",
        # headline has to equal the page title, per SEO finding
        # g_structured_data — page_title() is the single source for both.
        "headline": title,
        "description": desc,
        "url": f"https://getmoatly.com/stock/{slug}/",
        "mainEntityOfPage": f"https://getmoatly.com/stock/{slug}/",
        "image": "https://getmoatly.com/og-image.png",
        "datePublished": pub,
        "dateModified": asof,
        "inLanguage": "en",
        "isAccessibleForFree": True,
        "author": AUTHOR,
        "publisher": PUBLISHER,
        "about": {"@type": "Corporation", "name": name, "tickerSymbol": t},
    }, ensure_ascii=False, separators=(",", ":"))

    peer_rows = "".join(
        f'<tr><td><a href="/stock/{slug_for(p["ticker"])}/">{esc(p["company_name"])} '
        f'({esc(p["ticker"])})</a></td><td class="n">{p.get("moat_score")}</td>'
        f'<td class="n">{money(p.get("buy_price"))}</td></tr>'
        for p in peers_for(r, rows))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="https://getmoatly.com/stock/{slug}/">
<meta property="og:type" content="article">
<meta property="og:url" content="https://getmoatly.com/stock/{slug}/">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="https://getmoatly.com/og-image.png">
<meta property="og:site_name" content="Moatly">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="https://getmoatly.com/og-image.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,300;0,400;0,500;1,400&family=Poppins:wght@600&family=Syne:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/stock/stock.css">
<!-- HeyCatch analytics. No build step on this site, so the SDK loads as an
     ES module from esm.sh with the version pinned: an unpinned URL re-resolves
     on every page load. requestBatching is off because every navigation here is
     a full page load, and a held batch leaves with the visitor. The project key
     is publishable by design and belongs in the page source. -->
<script type="module">
import {{ analytics }} from 'https://esm.sh/@heycatch/sdk@0.8.6';
analytics.init({{
  projectKey: 'hck_pk_N7UH61iorg9c6FDk3tz284Z23oR1L286',
  site: 'landing',
  requestBatching: false,
  install: {{ framework: 'web', agent: 'claude-code' }},
}});
</script>
<script type="application/ld+json">{ld}</script>
</head>
<body>
<nav>
  <a class="nav-logo" href="/index.html"><span class="logo-text">moatly&trade;</span></a>
  <div class="nav-links">
    <a class="nav-link" href="/index.html#framework">The Framework</a>
    <a class="nav-link" href="/index.html#moatlyai">MoatlyAI</a>
    <a class="nav-link" href="/stocks.html">Stocks</a>
    <a class="nav-link" href="/index.html#pricing">Pricing</a>
    <a class="nav-link" href="/about.html">About</a>
    <a class="nav-link" href="/faq.html">FAQ</a>
    <a class="nav-cta" href="/index.html#waitlist">Download</a>
  </div>
</nav>

<div class="wrap">
<div class="crumb"><a href="/index.html">Moatly</a> / <a href="/stocks.html">Stocks</a> / {esc(t)}</div>
<h1>{esc(name)} <em>({esc(t)})</em> — what is it worth?</h1>
<div class="meta">{money(r.get('price_at_scoring'))} &middot; {cap(r.get('market_cap'))} market cap &middot; {esc(r.get('industry') or '')}</div>
<div class="asof dateline">Scored from reported financial statements. Published <time datetime="{pub}">{human_date(pub)}</time>. <time datetime="{asof}">Updated {human_date(asof)}</time>.</div>
{BYLINE}
<p class="answer">{answer_sentence(r)}</p>
<div class="scores">
<div class="sc"><div class="sc-l">Moat</div><div class="sc-v{score_class(mo)}">{mo}</div><div class="sc-n">Durability of advantage</div></div>
<div class="sc"><div class="sc-l">Management</div><div class="sc-v{score_class(mg)}">{mg}</div><div class="sc-n">Returns and capital use</div></div>
<div class="sc"><div class="sc-l">Margin of safety</div><div class="sc-v{score_class(mos)}">{mos}</div><div class="sc-n">Price against value</div></div>
<div class="sc"><div class="sc-l">Buy price</div><div class="sc-v">{money(r.get('buy_price'))}</div><div class="sc-n">Consensus of three methods</div></div>
</div>
<div class="prices">
<div class="pr"><div class="pr-l">Intrinsic value</div><div class="pr-v">{money(r.get('sticker_price'))}</div><div class="pr-n">What the business is worth</div></div>
<div class="pr"><div class="pr-l">Margin of safety price</div><div class="pr-v">{money(r.get('mos_price'))}</div><div class="pr-n">Intrinsic value less 50%</div></div>
<div class="pr"><div class="pr-l">10-CAP price</div><div class="pr-v">{money(r.get('ten_cap_price'))}</div><div class="pr-n">Ten times owner earnings</div></div>
<div class="pr"><div class="pr-l">Payback time price</div><div class="pr-v">{money(r.get('pbt_price'))}</div><div class="pr-n">Eight years of free cash flow</div></div>
</div>
<div class="ai">
<div class="ai-label">Moatly AI Insight</div>
<p>{esc(para_business(r))}</p>
<p>{esc(citable_passage(r))}</p>
</div>
<h2>What are {esc(possessive(short_name(name)))} key figures?</h2>
<p>{esc(key_figures_lead(r))}</p>
<table><tbody>
<tr><td>Price</td><td class="n">{money(r.get('price_at_scoring'))}</td></tr>
<tr><td>Market cap</td><td class="n">{cap(r.get('market_cap'))}</td></tr>
<tr><td>P/E ratio</td><td class="n">{mult(r.get('pe_ratio'))}</td></tr>
<tr><td>Return on invested capital</td><td class="n">{ratio_display(r.get("roic"))}</td></tr>
<tr><td>Gross margin</td><td class="n">{gross_margin_display(r.get('gross_margin'))}</td></tr>
<tr><td>Debt to equity</td><td class="n">{mult(r.get('debt_to_equity'), 2)}</td></tr>
<tr><td>Free cash flow yield</td><td class="n">{ratio_display(r.get("fcf_yield"))}</td></tr>
<tr><td>Growth rate used</td><td class="n">{pct(r.get('growth_used'))}</td></tr>
<tr><td>Growth rate measured</td><td class="n">{pct(r.get('growth_computed'))}</td></tr>
<tr><td>Exit multiple assumed</td><td class="n">{mult(r.get('future_pe_used'))}</td></tr>
</tbody></table>
{moat_window_block(r)}{history_block(r)}
<h2>How does {esc(short_name(name))} compare with its peers?</h2>
<p>{esc(peers_lead(r, rows))}</p>
<table><tbody>
<tr><td><strong>Company</strong></td><td class="n"><strong>Moat</strong></td><td class="n"><strong>Buy price</strong></td></tr>
{peer_rows}
</tbody></table>

<div class="capture">
<h3>Be in the know</h3>
<p>Subscribe to our Substack for deeper insights on value plays.</p>
<a class="btn" href="{SUBSTACK}">Subscribe free</a>
</div>
{sources_block(r)}<h2>Can I change these assumptions?</h2>
<p>Every number above is built on assumptions that can be changed. In Moatly you can move the growth rate, the exit multiple and the margin of safety and watch every figure recalculate, so you are testing your own view of {esc(name)} rather than accepting ours.</p>
<p>{STORE_CTA}</p>
<div class="disc">Not investment advice. Estimates only, built on stated assumptions that could be wrong. Figures are drawn from reported financial statements and were current as of the date shown. Do your own research.</div>
</div>
<footer>
  <div class="footer-logo">moatly&trade;</div>
  <div class="footer-links">
    <a href="/index.html#framework">The Framework</a>
    <a href="/stocks.html">Stocks</a>
    <a href="/index.html#pricing">Pricing</a>
    <a href="/about.html">About</a>
  </div>
  <div class="footer-copy">&copy; 2026 Moatly LLC</div>
</footer>
</body>
</html>
"""


# ── sitemap ───────────────────────────────────────────────────────────────────

def write_index(rows):
    """Rewrite stocks.html, the hub page.

    Without this the 690 generated pages are reachable only from the sitemap
    and from each other's peer tables — there is no path to them from the site
    itself, which is how a corpus this size ends up crawled slowly and ranked
    badly. The hub had been hand-maintained and still listed the original 20.

    Sorted by market cap within each sector rather than alphabetically, so the
    names a reader recognises are the ones they see first.
    """
    path = os.path.join(ROOT, "stocks.html")
    if not os.path.exists(path):
        print("  stocks.html: not found, skipping")
        return 0
    with open(path) as f:
        s = f.read()

    by_sector = {}
    for r in rows:
        sector = (r.get("sector")
                  or SECTORS.get(r.get("industry"))
                  or "Other")
        by_sector.setdefault(sector, []).append(r)

    out = []
    for sector in sorted(by_sector):
        items = sorted(by_sector[sector],
                       key=lambda r: -float(r.get("market_cap") or 0))
        # SEO finding c_question_headings: a sector name is not what anyone
        # types. The question is, and the sentence under it answers it directly
        # with the count and the ordering rather than leaving the grid to speak.
        out.append(f"<h2>Which {esc(sector)} stocks does Moatly score?</h2>")
        out.append(f"<p>Moatly scores {len(items)} {esc(sector)} "
                   f"{'company' if len(items) == 1 else 'companies'}, "
                   f"largest by market capitalisation first.</p>")
        out.append('<div class="idx">')
        for r in items:
            out.append(f'<a href="/stock/{slug_for(r["ticker"])}/">'
                       f'<b>{esc(r["ticker"])}</b>'
                       f'<span>Moat {r.get("moat_score")}</span></a>')
        out.append("</div>")

    # SEO finding a_external_sources. This has to be emitted inside the block
    # write_index rewrites: an <h2> placed above the sector headings would
    # become the splice anchor on the next run and take the whole page with it.
    out.append("<h2>Where do these scores come from?</h2>")
    out.append(
        f"<p>Every score on this page is derived from companies&#x27; own "
        f"reported financial statements, not from analyst estimates or price "
        f"targets. The two sources below are where to check the underlying "
        f"figures for any of the {len(rows)} companies listed.</p>")
    out.append('<ul class="sources">')
    out.append(
        '<li><a href="https://www.sec.gov/edgar/searchedgar/companysearch" '
        'rel="nofollow noopener" target="_blank">EDGAR, the US Securities and '
        'Exchange Commission filings database</a> &mdash; the 10-K and 10-Q '
        'filings behind every figure Moatly scores.</li>')
    out.append(
        f'<li><a href="{FMP_URL}" rel="nofollow noopener" target="_blank">'
        f'Financial Modeling Prep</a> &mdash; the data provider that parses '
        f'those filings into the statement figures Moatly reads.</li>')
    out.append("</ul>")

    block = "\n".join(out)

    # Replace everything between the intro paragraph and the footer.
    start = s.find("<h2>")
    end = s.find("</div>\n<footer")
    if end < 0:
        end = s.rfind("</div>", 0, s.find("<footer"))
    if start < 0 or end < 0:
        print("  stocks.html: anchors not found, left untouched")
        return 0
    # The anchor we matched on is the </div> that closes .wrap, so the splice
    # swallows it. Re-emit it, or stocks.html ships with 16 opening divs and 15
    # closing ones and the footer renders inside the content wrapper. This was
    # the long-standing unclosed div on the hub page.
    s = s[:start] + block + "\n</div>" + s[end + len("</div>"):]

    # The count in the intro and the meta description.
    n = len(rows)
    # Wording changed for SEO finding g_answer_first; the count still has to
    # track the universe, so this matches the new intro sentence.
    s = re.sub(r"scores \d+ US-listed companies",
               f"scores {n} US-listed companies", s)
    s = re.sub(r"margin of safety scores for \d+ companies",
               f"margin of safety scores for {n} companies", s)

    if not DRY:
        with open(path, "w") as f:
            f.write(s)
    return n


def write_sitemap(slugs):
    today = date.today().isoformat()
    statics = ["", "about.html", "faq.html", "stocks.html",
               "privacy.html", "terms.html", "delete-account.html"]
    urls = [f"  <url><loc>https://getmoatly.com/{p}</loc><lastmod>{today}</lastmod></url>"
            for p in statics]
    urls += [f"  <url><loc>https://getmoatly.com/stock/{s}/</loc><lastmod>{today}</lastmod></url>"
             for s in sorted(slugs)]
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "\n".join(urls) + "\n</urlset>\n")
    if not DRY:
        with open(os.path.join(ROOT, "sitemap.xml"), "w") as f:
            f.write(xml)
    return len(urls)


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    with open(os.path.join(HERE, "scores.json")) as f:
        rows = json.load(f)

    # scores.json arrived with CBRE twice on 2026-12-14 — identical rows, same
    # scored_at. A duplicate writes the same page twice harmlessly but lists the
    # company twice on the hub and inflates the count, so keep the newest row
    # per ticker and say so rather than publishing the duplicate.
    seen = {}
    for r in rows:
        t = r.get("ticker")
        if t not in seen or (r.get("scored_at") or "") >= (seen[t].get("scored_at") or ""):
            seen[t] = r
    if len(seen) != len(rows):
        dupes = len(rows) - len(seen)
        print(f"  {dupes} duplicate ticker row(s) in scores.json, keeping newest each")
    rows = list(seen.values())

    full = [r for r in rows if r.get("valuation_state") == "full"]
    partial = [r for r in rows if r.get("valuation_state") != "full"]

    print(f"scores.json: {len(rows)} rows, {len(full)} full, {len(partial)} partial")
    if partial:
        print(f"  skipping {len(partial)} partial rows "
              f"(a page with three N/A price cards is a thin page)")

    created = skipped = rebuilt = 0
    all_slugs = []
    for r in full:
        slug = slug_for(r["ticker"])
        all_slugs.append(slug)
        d = os.path.join(ROOT, "stock", slug)
        page = os.path.join(d, "index.html")
        exists = os.path.exists(page)
        if exists and not OVERWRITE:
            skipped += 1
            continue
        if not DRY:
            os.makedirs(d, exist_ok=True)
            with open(page, "w") as f:
                f.write(build_page(r, full))
        if exists:
            rebuilt += 1
        else:
            created += 1

    n = write_sitemap(all_slugs)
    listed = write_index(full)
    verb = "would write" if DRY else "wrote"
    print(f"\ncreated {created}, rebuilt {rebuilt}, skipped {skipped} existing")
    print(f"{verb} sitemap.xml with {n} urls")
    print(f"{verb} stocks.html listing {listed} companies")
    if skipped and not OVERWRITE:
        print("  (existing pages keep their hand-written prose; "
              "--overwrite replaces it with derived prose)")


if __name__ == "__main__":
    main()
