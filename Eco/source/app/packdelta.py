from build_prts import pack,verify,Path,hashlib
import sys
src=Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(src).hexdigest() in ('339858d2783fcadd921c1a679070dc45c439a10cd948759a39b3216cb6dc88d4','9bfcbfe0d4b6d2116ed674e19150e8e1bd5e45fd447f7eca62c22afc4ef618c4')
root=src[:101*131072]
old,offsets=verify(root)
assert hashlib.sha256(old).hexdigest()=='afd7c1a4178b15e8f90296049f2539699b6a84be2b64c30fded02a13a9a21762'
app=Path('eco6.elf').read_bytes()
assert len(app)==len(old)
Path('delta.img').write_bytes(pack(root,app,offsets))
