"""Download the real datasets used as benchmark seeds (not committed to git).

pasilla (Brooks et al. 2011, Genome Research 21:193): Drosophila S2 cells, pasilla knock-down
("treated") vs control, 7 samples, gene-level read counts as shipped in the Bioconductor
package ``pasilla`` (the DESeq2 vignette data). Files are fetched from the read-only GitHub
mirror of the package (github.com/bioc/pasilla) at a pinned commit, and checked by sha256.

    python scripts/fetch_real_data.py [--out data/real]
"""

from __future__ import annotations

import argparse
import hashlib
import urllib.request
from pathlib import Path

PASILLA_COMMIT = "87f44574a7dfebb18c02655bb60571bf7334edba"
FILES = {
    "pasilla/pasilla_gene_counts.tsv": (
        f"https://raw.githubusercontent.com/bioc/pasilla/{PASILLA_COMMIT}/inst/extdata/pasilla_gene_counts.tsv",
        "ea0dafbfcc600559644cfe7dd5cc8de809d631eb64ba3089aaa25c2fa0954dad",
    ),
    "pasilla/pasilla_sample_annotation.csv": (
        f"https://raw.githubusercontent.com/bioc/pasilla/{PASILLA_COMMIT}/inst/extdata/pasilla_sample_annotation.csv",
        "1844f871ca5d750f41685c73b87bd7dda291ec0d52304c1afb46a17ae88db745",
    ),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("data/real"))
    args = ap.parse_args()
    for rel, (url, sha) in FILES.items():
        dest = args.out / rel
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == sha:
            print(f"ok (cached) {dest}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as r:
            data = r.read()
        got = hashlib.sha256(data).hexdigest()
        if got != sha:
            raise SystemExit(f"sha256 mismatch for {rel}: {got} (expected {sha})")
        dest.write_bytes(data)
        print(f"ok {dest}")


if __name__ == "__main__":
    main()
