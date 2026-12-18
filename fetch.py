"""Download the CMS Post-Acute Care PUF home health files into data/raw.

Usage: python fetch.py
All four files are public CMS data (public domain, no login).
"""
import hashlib
import json
import os
import urllib.request

FILES = {
    "hh_main_2023.csv": "https://data.cms.gov/sites/default/files/2025-08/1d04af0f-9173-47b0-b5f8-26df7722247c/RY_2025_RY_25_PAC_PUF_HH_2023_main_final_unformatted.csv",
    "hh_main_2024.csv": "https://data.cms.gov/sites/default/files/2026-07/839da318-d963-435c-8709-35c5820c50a4/RY26_PACPUF_HH_2024_main_S.csv",
    "hh_supp_2023.csv": "https://data.cms.gov/sites/default/files/2025-08/dbc948b4-2ec8-4766-866c-ea979c1efb0b/RY_2025_RY_25_PAC_PUF_HH_2023_SUPP.csv",
    "hh_supp_2024.csv": "https://data.cms.gov/sites/default/files/2026-07/d017d4b1-8473-4cd5-b992-4e6b4c544ff9/RY26_PACPUF_HH_2024_supp_S.csv",
}
RAW = "data/raw"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    os.makedirs(RAW, exist_ok=True)
    manifest = {}
    for name, url in FILES.items():
        path = os.path.join(RAW, name)
        if not os.path.exists(path):
            req = urllib.request.Request(url, headers={"User-Agent": "hh-lupa-check/1.0"})
            with urllib.request.urlopen(req) as r, open(path, "wb") as fh:
                fh.write(r.read())
        manifest[name] = {"url": url, "bytes": os.path.getsize(path), "sha256": sha256(path)}
        print(name, manifest[name]["bytes"])
    with open("data/sources.json", "w") as fh:
        json.dump(manifest, fh, indent=2)


if __name__ == "__main__":
    main()
