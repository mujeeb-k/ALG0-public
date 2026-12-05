"""Rebuild the frozen AAPL tapes from FirstRate Data's free intraday sample and verify them against the recorded hashes.

    python tools/fetch_tapes.py                    # download the sample (no sign-up) and rebuild
    python tools/fetch_tapes.py --zip PATH         # use a copy of the sample zip you already have
    python tools/fetch_tapes.py --raw-dir DIR      # use the three extracted CSVs

The data are FirstRate Data's and are not redistributed here (https://firstratedata.com/about/license). The vendor's
sample is rolling: the URL serves whichever two weeks are current, so a later download will usually not match. If the
CSVs differ from the ones this project used (2026-11-16 .. 2026-11-30), nothing is written and the script says so.
"""
import argparse
import hashlib
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lab import run, tape  # noqa: E402

URL = "https://x01.frd-data.com/frd_sample_stock_AAPL.zip"
RECORDED_RAW = {  # sha256 of the files this project used (downloaded 2026-12-05)
    "AAPL_5min_sample.csv": "800be3ee47e85ecaa1194a469036de30393ecb3310f2008e26f7fc864d576b97",
    "AAPL_1min_sample.csv": "983fe4680af6a3786c92714e2c1b61acf04c0bc622d2af96131d0f424dca9b51",
    "AAPL_1day_sample.csv": "58bb4ce98c7350f9edf01fb4bb58b496d07062c6c378468e7374b574dca2ad33",
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def extract(zip_path: Path, dest: Path) -> None:
    """Extract only the three expected CSVs, by base name (no paths from the archive are used)."""
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = Path(info.filename).name
            if name in RECORDED_RAW:
                (dest / name).write_bytes(z.read(info))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--zip", type=Path)
    ap.add_argument("--raw-dir", type=Path)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if a.raw_dir:
            src = a.raw_dir
        else:
            zp = a.zip
            if zp is None:
                zp = work / "sample.zip"
                print(f"downloading {URL}")
                with urllib.request.urlopen(URL, timeout=120) as r, open(zp, "wb") as out:
                    shutil.copyfileobj(r, out)
            extract(zp, work)
            src = work
        bad = [n for n, h in RECORDED_RAW.items() if not (src / n).exists() or sha(src / n) != h]
        if bad:
            print("The sample files do not match the ones this project used: " + ", ".join(bad) + ".\n"
                  "FirstRate's free sample is rolling and has most likely moved past 2026-11-16 .. 2026-11-30.\n"
                  "No tapes were written. The dashboard still shows the committed runs; tests that re-execute them skip.")
            return 1
        raw = tape.TAPES_DIR / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        for n in RECORDED_RAW:
            shutil.copyfile(src / n, raw / n)

    hashes = tape.TAPES_DIR / "HASHES"
    recorded = hashes.read_text()
    run.cmd_tapes(None)                                   # validates, freezes and rewrites HASHES
    if hashes.read_text() != recorded:
        rebuilt = hashes.read_text()
        hashes.write_text(recorded)
        for line in rebuilt.splitlines():
            (tape.TAPES_DIR / line.split()[1]).unlink(missing_ok=True)
        print("Rebuilt tapes differ from the recorded hashes; they were removed and tapes/HASHES restored.")
        return 1
    print(f"\n{len(recorded.splitlines())} tapes rebuilt and identical to tapes/HASHES.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
