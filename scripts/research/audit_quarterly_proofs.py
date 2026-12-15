"""以去重原件方式核驗季報證據索引。"""
import csv
import hashlib
from pathlib import Path
import sys

from scripts.research.read_quarterly_evidence import PIN


def main() -> None:
    index, root, limit = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), int(sys.argv[3])
    if limit <= 0 or hashlib.sha256(index.read_bytes()).hexdigest() != PIN:
        raise ValueError("invalid limit or index hash")
    refs: dict[Path, str] = {}
    symbols: set[str] = set()
    rows = 0
    with index.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            symbol = row["stock_code"]
            if symbol not in symbols and len(symbols) >= limit:
                continue
            symbols.add(symbol)
            rows += 1
            paths = [(row["primary_pdf_rel"], row["primary_pdf_sha256"]),
                     (row["listing_rel"], row["listing_sha256"])]
            for part in row["pdf_evidence"].split(";"):
                filename, digest, _ = part.split(":", 2)
                paths.append((f"round6/raw/pdf/{row['period']}/{filename}", digest))
            for name, digest in paths:
                path = (root / name).resolve()
                if not path.is_relative_to(root) or (path in refs and refs[path] != digest):
                    raise ValueError("unsafe or conflicting evidence")
                refs[path] = digest
    missing, mismatch = 0, 0
    for path, expected in refs.items():
        if not path.is_file():
            missing += 1
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            mismatch += 1
    print({"symbols": len(symbols), "rows": rows, "distinct_files": len(refs),
           "missing": missing, "mismatch": mismatch})
    if missing or mismatch:
        raise ValueError("source evidence incomplete")


if __name__ == "__main__":
    main()
