"""Sync only the public metrics of Nuo Lei's Scholar profile."""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

from bs4 import BeautifulSoup

AUTHOR = "Rgm40p8AAAAJ"
PROFILE = f"https://scholar.google.com/citations?user={AUTHOR}"
FEATURED = {"zYLM7Y9cAGgC", "Se3iqnhoufwC", "Tyk-4Ss8FVUC"}


def number(value):
    value = value.strip().replace(",", "").replace("\u202f", "")
    if not re.fullmatch(r"[0-9]{1,9}", value):
        raise ValueError("Missing or invalid count")
    return int(value)


def summary(citedby, hindex, i10index, publications=None):
    if not (citedby > 0 and hindex > 0 and hindex**2 <= citedby and 10*i10index <= citedby):
        raise ValueError("Inconsistent all-time metrics")
    if publications is not None and not max(i10index, hindex) <= publications <= 100000:
        raise ValueError("Incomplete publication count")
    return dict(citedby=citedby, hindex=hindex, i10index=i10index, publications=publications)


def parse_profile(html):
    soup = BeautifulSoup(html, "html.parser")
    name = soup.select_one("#gsc_prf_in")
    if not name or "nuo lei" not in name.get_text(" ", strip=True).lower():
        raise ValueError("Profile missing or not Nuo Lei. Keeping the last valid snapshot.")
    values = []
    for row in soup.select("#gsc_rsb_st tr"):
        cells = row.select("td.gsc_rsb_std")
        if cells:
            values.append(number(cells[0].get_text()))
    if len(values) != 3:
        raise ValueError("Scholar summary unavailable. Keeping the last valid snapshot.")
    data = summary(*values)
    articles = soup.select("tr.gsc_a_tr")
    more = soup.select_one("#gsc_bpf_more")
    if articles and more and more.has_attr("disabled") and len(articles) >= max(values[1:]):
        data["publications"] = len(articles)
    papers = {}
    for row in articles:
        link, count = row.select_one("a.gsc_a_at[href]"), row.select_one(".gsc_a_ac")
        if not link or count is None:
            continue
        ident = parse_qs(urlsplit(link["href"]).query).get("citation_for_view", [""])[0]
        author, _, key = ident.partition(":")
        if author == AUTHOR and key in FEATURED:
            try:
                papers[key] = number(count.get_text())
            except ValueError:
                continue
    data["papers"] = papers
    data["years"] = {}
    for graph in soup.select("#gsc_rsb_cit, .gsc_md_hist_b"):
        years, bars = graph.select(".gsc_g_t"), graph.select(".gsc_g_a .gsc_g_al")
        if not years or len(years) != len(bars):
            continue
        try:
            pairs = {number(y.get_text()): number(b.get_text()) for y, b in zip(years, bars)}
        except ValueError:
            continue
        if len(pairs) == len(years) and min(pairs) > 1900 and max(pairs) <= datetime.now(timezone.utc).year + 1:
            data["years"] = pairs
            break
    return data


def collect(manual=""):
    if manual.strip():
        fields = manual.strip().split(",")
        if len(fields) != 4:
            raise ValueError("Use four integers: citations,h-index,i10-index,publications")
        item = summary(*(number(x) for x in fields))
        item.update(mode="manual", years={}, papers={})
    else:
        try:
            with urlopen(PROFILE + "&hl=en&pagesize=100", timeout=35) as response:
                uri = urlsplit(response.url)
                if uri.hostname != "scholar.google.com" or parse_qs(uri.query).get("user") != [AUTHOR]:
                    raise ValueError("Scholar did not return the expected public profile.")
                item = parse_profile(response.read())
        except HTTPError as error:
            raise RuntimeError(f"Scholar returned HTTP {error.code}. No data overwritten. Try later.") from error
        item["mode"] = "auto"
    item.update(author=AUTHOR, updated=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return item


if __name__ == "__main__":
    stats = collect(os.environ.get("VERIFIED_TOTALS", ""))
    dest = Path(os.environ.get("STATS_OUTPUT", "results/gs_data.json"))
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("Verified public totals:", stats["citedby"], stats["hindex"], stats["i10index"])
