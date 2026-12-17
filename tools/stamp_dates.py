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

# Where a visible "Updated" line belongs. On a legal page and on the stock
# hub a reader has a real reason to want the date; on the home page it reads
# as clutter, so those get the markup only.
VISIBLE = {"stocks.html", "privacy.html", "terms.html", "delete-account.html"}

MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")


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

    ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "WebPage",
        "url": f"https://getmoatly.com/{'' if path == 'index.html' else path}",
        "datePublished": published,
        "dateModified": modified,
        "inLanguage": "en",
        "publisher": {"@type": "Organization", "name": "Moatly"},
    }, ensure_ascii=False, separators=(",", ":"))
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
        line = (f'<p class="asof updated"><time datetime="{modified}">Updated '
                f'{human(modified)}</time></p>')
        if 'class="asof updated"' in s or 'class="updated"' in s:
            s = re.sub(r'<p class="(?:asof )?updated">.*?</p>', line, s,
                       count=1, flags=re.S)
        else:
            # before the first <h2> so write_index's splice cannot eat it
            anchor = s.find("<h2>")
            if anchor < 0:
                anchor = s.find("</div>\n<footer")
            if anchor > 0:
                s = s[:anchor] + line + "\n" + s[anchor:]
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
