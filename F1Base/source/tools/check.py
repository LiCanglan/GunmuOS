"""Read-only package integrity check. Does not need the SDK."""
from pathlib import Path
import hashlib,sys
r=Path(__file__).resolve().parents[1]
entries=(r/'SHA256SUMS.txt').read_text('utf8').splitlines()
for entry in entries:
    sig,rel=entry.split('  ',1)
    path=(r/rel).resolve()
    if r not in path.parents or hashlib.sha256(path.read_bytes()).hexdigest()!=sig:
        raise SystemExit("mismatch: "+rel)
print('PASS verified',len(entries),'files')