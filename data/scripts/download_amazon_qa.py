"""Download the Amazon question/answer data (McAuley & Yang 2016) for one category and keep shopper questions.

The files are gzip, one Python-dict-like record per line (parsed with ast.literal_eval). Questions are about
older products, so we keep the QUESTION TEXT only and label recommendation-type questions (needs, use cases,
"which/what ... for ...", "good for", "recommend", "fit") as kind=recommendation. Review the labels by hand:
the AI shopper uses only recommendation questions, rewritten as needs where necessary.
URL pattern (check the dataset page if it changes): https://cseweb.ucsd.edu/~jmcauley/datasets/amazon/qa/
    python data/scripts/download_amazon_qa.py --category Home_and_Kitchen --url <file url>
"""
import argparse
import ast
import gzip
import io
import json
import re
from pathlib import Path

import httpx

DEFAULT_URLS = [
    "https://mcauleylab.ucsd.edu/public_datasets/data/amazon/qa/qa_{category}.json.gz",
    "http://jmcauley.ucsd.edu/data/amazon/qa/qa_{category}.json.gz",
    "https://cseweb.ucsd.edu/~jmcauley/datasets/amazon/qa/qa_{category}.json.gz",
]
RECO = re.compile(r"\b(recommend|which (one|is|would)|what (size|kind|type|is the best)|good for|best for|work for|"
                  r"suitable|fit(s)? (in|a|my|under)|would (this|it) (work|fit|be good)|looking for|need (a|something)|"
                  r"enough for|ok for|okay for|safe for)\b", re.I)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--category", default="Appliances")
    ap.add_argument("--url", default=None)
    ap.add_argument("--leaf-category", default=None, help="label stored with the questions (default: category)")
    ap.add_argument("--dir", default="data/processed")
    args = ap.parse_args()
    data = None
    for url in ([args.url] if args.url else [u.format(category=args.category) for u in DEFAULT_URLS]):
        print(f"Downloading {url}", flush=True)
        try:
            r = httpx.get(url, follow_redirects=True, timeout=600)
            r.raise_for_status()
            if r.content[:2] != b"\x1f\x8b":
                raise ValueError("not a gzip file (probably an HTML page)")
            data = r.content
            break
        except (httpx.HTTPError, ValueError) as e:
            print(f"  failed: {e}", flush=True)
    if data is None:
        raise SystemExit("Could not download the question file from any known address. Pass --url.")
    rows = []
    with gzip.open(io.BytesIO(data), "rt", encoding="utf-8") as f:
        for line in f:
            try:
                r = ast.literal_eval(line)
            except (ValueError, SyntaxError):
                continue
            q = (r.get("question") or "").strip()
            if 15 <= len(q) <= 200:
                rows.append({"question": q, "asin": r.get("asin"), "leaf_category": args.leaf_category or args.category,
                             "kind": "recommendation" if RECO.search(q) else "other"})
    out = Path(args.dir) / f"questions_{args.category}.jsonl"
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n")
    print(f"Done: {len(rows)} questions, {sum(r['kind'] == 'recommendation' for r in rows)} recommendation-type -> {out}")


if __name__ == "__main__":
    main()
