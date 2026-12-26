"""LITTORAL OS 7 GMA 1.1 build, package and validation utility."""
import argparse, json, re, struct, subprocess, tempfile, uuid, zipfile, zlib
from pathlib import Path

def check(test, reason):
    if not test:
        raise ValueError(reason)

def validate(data):
    check(len(data) >= 32, "truncated header")
    magic, major, minor, size, ram, entry, n, crc = struct.unpack_from("<8I", data)
    check(magic == 0x31414d47 and major == 1 and minor <= 1, "unsupported ABI")
    check(4 <= size <= ram <= 524288 and entry < size and entry % 4 == 0, "image or entry")
    check(n <= 16384 and len(data) == 32 + size + n * 4, "length")
    check(zlib.crc32(data[32:]) == crc, "CRC32")
    seen = set()
    for (at,) in struct.iter_unpack("<I", data[32 + size:]):
        check(at not in seen and at % 4 == 0 and at <= size - 4, "relocation offset")
        check(struct.unpack_from("<I", data, 32 + at)[0] <= ram, "relocation address")
        seen.add(at)
    print(f"GMA {major}.{minor}   image={size} RAM={ram} relocations={n}")

def pack(elf):
    check(elf[:7] == b"\x7fELF\x01\x01\x01" and struct.unpack_from("<HH", elf, 16) == (3,40), "expected ARM ELF32 ET_DYN")
    entry, ph, sh = struct.unpack_from("<III", elf, 24)
    ps, pn, ss, sn = struct.unpack_from("<4H", elf, 42)
    code = bytearray()
    ram = 0
    for i in range(pn):
        typ, off, va, _, length, mem = struct.unpack_from("<6I", elf, ph + ps*i)
        if typ != 1:
            continue
        check(off+length <= len(elf) and length <= mem and va+mem <= 524288, "segment bounds")
        ram = max(ram, va+mem)
        if length:
            code.extend(bytes(max(0, va+length-len(code))))
            code[va:va+length] = elf[off:off+length]
    rel = []
    for i in range(sn):
        _, typ, flags, _, off, size = struct.unpack_from("<6I", elf, sh + ss*i)
        if not flags & 2:
            continue
        check(typ != 4, "RELA unsupported")
        if typ == 9:
            check(off+size <= len(elf), "relocation bounds")
            for at, info in struct.iter_unpack("<II", elf[off:off+size]):
                check(info == 23, "only R_ARM_RELATIVE supported")
                rel.append(at)
    payload = code + struct.pack(f"<{len(rel)}I", *rel)
    return struct.pack("<8I",0x31414d47,1,1,len(code),ram,entry,len(rel),zlib.crc32(payload)) + payload

def build(project, out):
    config = json.loads((project/"app.json").read_text(encoding="utf-8-sig"))
    slug = config.pop("slug")
    check(re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,30}", slug), "invalid slug")
    uuid.UUID(config["uuid"])
    check(0 < len(config["name"].encode()) <= 47 and len(config.get("description","").encode()) <= 159, "title or description")
    check(re.fullmatch(r"\d+\.\d+\.\d+", config["version"]), "version")
    config.update(runtime="gma", abi="1.1", screens=["360x640"], executable="main.gma")
    with tempfile.TemporaryDirectory() as tmp:
        elf = Path(tmp)/"app.elf"
        subprocess.run(["arm-none-eabi-gcc","-mcpu=arm926ej-s","-marm","-mfloat-abi=soft",
            "-Os","-fPIC","-fvisibility=hidden","-ffreestanding","-nostdlib","-Wall",
            "-I",str(Path(__file__).resolve().parent),*map(str,sorted(project.glob("*.c"))),
            "-Wl,-Bsymbolic,-shared,-e,entry,--no-undefined,--fatal-warnings","-lgcc","-o",str(elf)],check=True)
        data = pack(elf.read_bytes())
    validate(data)
    folder = out/"apps"/slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder/"main.gma").write_bytes(data)
    (folder/"appconfig.json").write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding="utf8")
    with zipfile.ZipFile(out/(slug+".zip"),"w",8) as z:
        for name in ("main.gma","appconfig.json"):
            z.write(folder/name, f"apps/{slug}/{name}")
    print(folder)

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action",choices=["build","check"])
    cli.add_argument("path",type=Path)
    cli.add_argument("--out",type=Path,default=Path("dist"))
    args = cli.parse_args()
    if args.action == "build":
        build(args.path, args.out)
    else:
        validate(args.path.read_bytes())
