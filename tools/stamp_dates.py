#!/usr/bin/env python3
"""
Freshness dates for the hand-written pages — SEO finding g_freshness.

The 707 stock pages get their dates from generate_stock_pages.py, which has
scored_at for dateModified and published.json for datePublished. The root
pages are hand-written, so nothing was stamping them: stocks.html carried no
date at all, and none of them had dateModified in markup.

Both dates come from git, which is the only honest source available here.
The finding's third step is "do not bump the date without a real edit", and
git cannot be fooled about whether an edit happened:

  datePublished  the commit that first added the file
  dateModified   the commit that last touched it — or today, if the working
                 tree differs from HEAD, because an uncommitted edit is still
                 a real edit and will be committed moments later

Run before committing a content change:

    python3 tools/stamp_dates.py           # stamp the root pages
    python3 tools/stamp_dates.py --check   # report drift, write nothing

It also regenerates tools/published.json, which generate_stock_pages.py reads.
"""

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHECK = "--check" in sys.argv

# Pages that are hand-written rather than generated. reset.html and the
# redirect stubs are deliberately absent: they are noindex or utility pages
# and a freshness date on them means nothing.
ROOT_PAGES = [
    "index.html", "stocks.html", "about.html", "faq.html",
    "privacy.html", "terms.html", "delete-account.html",
]

# Where a visible dateline belongs. SEO finding g_dates wants the publication
# date on the page, not only in markup, so about.html and faq.html joined the
# legal pages and the stock hub. index.html is deliberately out: it is a
# product home page rather than a dated article, and "Published 7 May 2026"
# under the hero reads as staleness rather than provenance. Add it here if
# the audit disagrees — one line, no other change needed.
VISIBLE = {"stocks.html", "about.html", "faq.html",
           "privacy.html", "terms.html", "delete-account.html"}

MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")

# The most specific accurate type for each page. stocks.html is a directory of
# 707 companies, not a blog post — the finding's example patch suggests
# BlogPosting for it, but CollectionPage is what the page actually is and
# schema.org has the better word for it. faq.html keeps its own FAQPage block
# alongside this one.
PAGE_TYPES = {
    "index.html": "WebPage",
    "stocks.html": "CollectionPage",
    "about.html": "AboutPage",
    "faq.html": "WebPage",
    "privacy.html": "WebPage",
    "terms.html": "WebPage",
    "delete-account.html": "WebPage",
}

PUBLISHER = {
    "@type": "Organization",
    "name": "Moatly",
    "url": "https://getmoatly.com",
    "logo": "https://getmoatly.com/android-chrome-512x512.png",
}

# SEO finding a_byline: a named person, because "the team" — and by the same
# logic an Organization — counts as no author. The name comes from the site's
# own Organization.founder node, not from anywhere else. /author/<slug> does
# not exist, so the link points at about.html, which is the page explaining
# who built this and why.
AUTHOR_NAME = "Tirthal Patel"
AUTHOR_URL = "https://getmoatly.com/about.html"

AUTHOR_PERSON = {
    "@type": "Person",
    "name": AUTHOR_NAME,
    "url": AUTHOR_URL,
}

# The privacy policy, terms and deletion instructions are published by the
# company, not written by a person in the way an article is. Attributing them
# to an individual would misstate who is legally responsible for them, so they
# keep the Organization credit and get no visible byline.
AUTHOR_ORG = {
    "@type": "Organization",
    "name": "Moatly",
    "url": "https://getmoatly.com",
}

LEGAL = {"privacy.html", "terms.html", "delete-account.html"}

# Where a visible "By <name>" line belongs: the pages that are pieces of
# writing. index.html is a product home page and the legal pages are covered
# above.
BYLINE_PAGES = {"stocks.html", "about.html", "faq.html"}


def html_unescape(s):
    import html as _h
    return _h.unescape(s)


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args],
                          capture_output=True, text=True, check=True).stdout


def human(iso):
    y, m, d = (int(x) for x in str(iso)[:10].split("-"))
    return f"{d} {MONTHS[m - 1]} {y}"


def today():
    return git("log", "-1", "--format=%cs").strip() or ""


def build_published():
    """slug/path -> date first added, from one pass over git history."""
    out = git("log", "--reverse", "--diff-filter=A", "--name-only",
              "--format=@%cs")
    added, date = {}, None
    for line in out.splitlines():
        if line.startswith("@"):
            date = line[1:].strip()
        elif line.strip() and date:
            added.setdefault(line.strip(), date)
    pages = {k: v for k, v in added.items() if k.endswith(".html")}
    return {
        "stock": {k.split("/")[1]: v for k, v in pages.items()
                  if k.startswith("stock/")},
        "root": {k: v for k, v in pages.items() if "/" not in k},
    }


def dates_for(path, pub_map):
    published = pub_map["root"].get(path)
    modified = git("log", "-1", "--format=%cs", "--", path).strip()
    dirty = bool(git("status", "--porcelain", "--", path).strip())
    if dirty:
        modified = today() if not modified else max(modified, today())
    return published or modified, modified or published


def stamp(path, published, modified):
    full = os.path.join(ROOT, path)
    with open(full, encoding="utf-8") as f:
        s = f.read()
    before = s

    # SEO finding g_structured_data: a bare WebPage with two dates tells a
    # crawler almost nothing. Each page now declares what it actually is, and
    # headline/description are read out of the page so the markup cannot
    # drift from the <title> and <meta> the other findings maintain.
    url = f"https://getmoatly.com/{'' if path == 'index.html' else path}"
    tm = re.search(r"<title>(.*?)</title>", s, re.S)
    dm = re.search(r'<meta name="description" content="(.*?)">', s, re.S)
    title = html_unescape(tm.group(1).strip()) if tm else ""
    desc = html_unescape(dm.group(1).strip()) if dm else ""
    node = {
        "@context": "https://schema.org",
        "@type": PAGE_TYPES.get(path, "WebPage"),
        "name": title,
        "headline": title,
        "description": desc,
        "url": url,
        "mainEntityOfPage": url,
        "image": "https://getmoatly.com/og-image.png",
        "datePublished": published,
        "dateModified": modified,
        "inLanguage": "en",
        "isAccessibleForFree": True,
        "author": AUTHOR_ORG if path in LEGAL else AUTHOR_PERSON,
        "publisher": PUBLISHER,
    }
    ld = json.dumps(node, ensure_ascii=False, separators=(",", ":"))
    block = f'<script type="application/ld+json" id="freshness">{ld}</script>'

    if 'id="freshness"' in s:
        s = re.sub(r'<script type="application/ld\+json" id="freshness">.*?</script>',
                   block, s, count=1, flags=re.S)
    else:
        s = s.replace("</head>", block + "\n</head>", 1)

    if path in VISIBLE:
        # .asof already exists in stock.css at 13px muted and every one of
        # these pages loads it, so the date matches the stock pages without
        # adding a rule. .updated is just the hook for replacing it in place.
        # Both dates in <time>, publication first — g_dates scores the
        # publication date specifically, and on these pages it is the older
        # and more informative of the two.
        line = (f'<p class="asof dateline">'
                f'Published <time datetime="{published}">{human(published)}</time>. '
                f'<time datetime="{modified}">Updated {human(modified)}</time>.</p>')
        # Drop any previous dateline first, then place it under the headline
        # as the finding's patch describes, so position is the same on every
        # page rather than depending on what was there before.
        s = re.sub(r'\s*<p class="asof byline">.*?</p>', "", s, flags=re.S)
        s = re.sub(r'\s*<p class="(?:asof )?(?:updated|dateline)">.*?</p>', "",
                   s, flags=re.S)
        h1 = s.find("</h1>")
        if h1 >= 0:
            anchor = h1 + len("</h1>")
        else:
            # faq.html is the only page without an <h2>; everything else can
            # fall back to one, and it stays ahead of write_index's splice.
            anchor = s.find("<h2>")
            if anchor < 0:
                anchor = s.find("</div>\n<footer")
        if path in BYLINE_PAGES:
            line += (f'\n<p class="asof byline">By <a href="/about.html" '
                     f'rel="author">{AUTHOR_NAME}</a></p>')
        if anchor > 0:
            s = s[:anchor] + "\n" + line + s[anchor:]
    return s, (s != before)


def main():
    pub_map = build_published()
    if not CHECK:
        with open(os.path.join(HERE, "published.json"), "w") as f:
            json.dump(pub_map, f, indent=1, sort_keys=True)
    print(f"published.json: {len(pub_map['stock'])} stock pages, "
          f"{len(pub_map['root'])} root pages")

    changed = 0
    for path in ROOT_PAGES:
        if not os.path.exists(os.path.join(ROOT, path)):
            print(f"  {path:<22} missing, skipped")
            continue
        published, modified = dates_for(path, pub_map)
        out, did = stamp(path, published, modified)
        if did and not CHECK:
            with open(os.path.join(ROOT, path), "w", encoding="utf-8") as f:
                f.write(out)
        changed += bool(did)
        flag = "visible+markup" if path in VISIBLE else "markup only"
        verb = "would stamp" if CHECK else ("stamped" if did else "unchanged")
        print(f"  {path:<22} published {published}  modified {modified}  "
              f"{flag:<15} {verb}")
    print(f"\n{'would change' if CHECK else 'changed'} {changed} file(s)")
    if CHECK and changed:
        sys.exit(1)


if __name__ == "__main__":
    main()
