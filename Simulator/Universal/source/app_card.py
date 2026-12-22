"""Bounded, read-only transfer into Eco's in-guest /tmp/eco_sd directory."""
import io,json,stat,tarfile

MAX=8<<20  # launcher card_read() stops here, including tar end markers
FILES=512
TYPES={'.txt','.log','.md','.jpg','.jpeg','.gif','.bmp','.png'}

def regular(p,kind):
    try:
        s=p.lstat()
        return (not getattr(s,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT
                and kind(s.st_mode) and (stat.S_ISDIR(s.st_mode) or s.st_nlink==1))
    except OSError:return False

def children(base):
    if not regular(base,stat.S_ISDIR):return []
    try:return sorted((p for p in base.iterdir() if not p.name.startswith('.') and
                       ':' not in p.name and '\\' not in p.name),key=lambda p:p.name.lower())
    except OSError:return []

def files(base,prefix,depth):
    for p in children(base):
        if not prefix and p.name.lower()=='app':continue  # handled as whole packages
        rel=prefix+p.name
        if depth and regular(p,stat.S_ISDIR):
            yield from files(p,rel+'/',depth-1)
        elif regular(p,stat.S_ISREG):
            yield p,rel

def manifest(folder):
    cfg=folder/'appconfig.json'
    if not regular(cfg,stat.S_ISREG) or cfg.stat().st_size>=16384:raise ValueError()
    c=json.loads(cfg.read_bytes())
    if (not isinstance(c,dict) or c.get('version')!=2 or c.get('type') not in ('fg','fg_ext')
        or not isinstance(c.get('screens'),list) or '360x640' not in c['screens']
        or not isinstance(c.get('name'),str) or not 0<len(c['name'].encode())<96 or '\0' in c['name']
        or not isinstance(c.get('executable'),dict)):raise ValueError()
    exts=c.get('extensions',[])
    if not isinstance(exts,list) or any(not isinstance(x,str) for x in exts):raise ValueError()
    if c['type']=='fg_ext' and not any(0<len(x.lstrip('.').encode())<16 for x in exts):raise ValueError()
    exe=c['executable'].get('file')
    if (not isinstance(exe,str) or not 0<len(exe.encode())<128 or exe.startswith(('.','-'))
        or any(char in exe for char in '/\\:\0') or not regular(folder/exe,stat.S_ISREG)):
        raise ValueError()
    return exe

def member(path,name,app):
    info=tarfile.TarInfo(name)
    info.size=path.stat().st_size
    info.mode=0o755 if app else 0o644
    info.tobuf(format=tarfile.USTAR_FORMAT)
    return path,info

def plan(root,changed=()):
    # Both volumes use the existing read-only card ABI. Never combine directories
    # or take half a program when the firmware's 8 MiB buffer fills.
    if not regular(root,stat.S_ISDIR):return [],'媒体目录不可用'
    sd=root/'sd'
    sources=[root/'app']
    if regular(sd,stat.S_ISDIR):sources.append(sd/'app')
    used=0
    entries=[]
    names=set()
    error=''
    for source in sources:
        for folder in children(source):
            if folder.name.lower()=='dispimg' or not regular(folder,stat.S_ISDIR):continue
            try:
                exe=manifest(folder)
                name=folder.name
                if name=='system_maintenance':raise ValueError()
                if name in names:
                    if folder in changed:error='两个盘的应用目录重名，优先使用系统盘'
                    continue
                group=[]
                size=0
                for p,rel in files(folder,'app/'+name+'/',5):
                    entry=member(p,rel,True)
                    size+=512+((entry[1].size+511)//512)*512
                    group.append(entry)
                    if used+size+16384>MAX or len(entries)+len(group)>FILES:
                        raise OverflowError()
                paths={p for p,_ in group}
                if folder/'appconfig.json' not in paths or folder/exe not in paths:raise ValueError()
                entries.extend(group)
                used+=size
                names.add(name)
            except OverflowError:
                if folder in changed:error='模拟器的应用传输区已满（8 MiB 或 512 个文件）'
            except (ValueError,OSError,RecursionError):
                if folder in changed:error='请检查应用是否为完整的 360×640 版 V2 前台应用'
    return entries,error

def validate_changes(root,changed):
    return plan(root,changed)[1]

def archive(root):
    if not regular(root,stat.S_ISDIR):return b''
    entries,_=plan(root)
    result=io.BytesIO()
    with tarfile.open(fileobj=result,mode='w',format=tarfile.USTAR_FORMAT) as tar:
        def add(p,info):
            if result.tell()+info.size+16384>MAX or not regular(p,stat.S_ISREG):return False
            with p.open('rb') as f:data=f.read(info.size+1)
            if len(data)!=info.size:return False
            tar.addfile(info,io.BytesIO(data))
            return True
        for p,info in entries:
            try:
                if not add(p,info):return b''
            except OSError:return b''
        # Preserve regular SD documents and the gallery without exporting
        # asset.log, loose executables or the app directory a second time.
        extra=[(root/'sd','',5)]
        if regular(root/'app',stat.S_ISDIR):extra.append((root/'app'/'dispimg','dispimg/',1))
        for base,prefix,depth in extra:
            for p,rel in files(base,prefix,depth):
                if len(tar.members)>=FILES:break
                if p.suffix.lower() not in TYPES:continue
                try:add(*member(p,rel,False))
                except (OSError,ValueError):continue
        if not tar.members:return b''
    return result.getvalue()
