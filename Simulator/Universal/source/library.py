"""Map the original MTP storage names onto ordinary local directories."""
from dataclasses import dataclass
from threading import Thread
from queue import Queue
import logging,json
from device import APP,RES,asset,images
from media import Clip
from scanner import Scanner

MTP='Electric Pass'
DEMO=RES/'demo' if (RES/'demo').is_dir() else RES
@dataclass
class ListResult:
    items:list
    photos:list
    issues:list
    sd:bool
    warning:int

def read_operator(path,name,description,mount,raw,opinfo=None):
    # The ARM loader already verified the required fields. Resolve only
    # files inside this operator's directory for the PC video compositor.
    e=json.loads(raw.decode('utf-8-sig'))
    e={k.lower():v for k,v in e.items()}
    e.update(folder=path,name=name,description=description,mount=mount,opinfo=opinfo)
    e['video']=asset(path,e['loop']['file'])
    if not e['video']:raise ValueError('loop.file')
    intro=e.get('intro') or {}
    e['start']=asset(path,intro.get('file')) if intro.get('enabled') else None
    clip=Clip(e['video'])
    clip.close()
    return e

def discover(home,sd):
    root=home/MTP
    issues=[]
    items=[]
    for p in [root/'app'/'dispimg',root/'assets']:
        try:p.mkdir(exist_ok=True,parents=True)
        except OSError:issues.append(f'{p.name} 目录不可用')
    scanner=Scanner()
    volumes=[('/assets/',root/'assets')]
    if sd:volumes.append(('/sd/assets/',root/'sd'/'assets'))
    for mount,folder in volumes:
        if not folder.is_dir():
            issues.append(f'在处理{mount}时发生错误: unable to open assets directory')
            continue
        try:scanner.scan(folder,mount)
        except Exception:
            logging.exception('Cannot scan %s',mount)
            issues.append(f'在处理{mount}时发生错误: 扫描中断')
    issues.extend(scanner.errors)
    for args in scanner.items:
        try:items.append(read_operator(*args))
        except Exception as exc:
            issues.append(f'在处理{args[3]}{args[0].name}时发生错误: 视频读取失败 ({type(exc).__name__})')
    warning=2 if issues else 0
    if not items:
        fallback=RES/'rom'/'fallback'
        raw=(fallback/'epconfig.json').read_bytes()
        config=json.loads(raw)
        items=[read_operator(fallback,config['name'],config['description'],'/root/res/',raw)]
        warning=5
    issues.extend(scanner.warnings)
    try:(root/'app'/'asset.log').write_text(''.join(s+'\n' for s in issues),encoding='utf-8')
    except OSError:pass
    return ListResult(items,images(root/'app'),issues,sd,warning)

class Loader(Thread):
    """Scan once per application launch. Files copied via MTP wait for restart."""
    def __init__(self,home,sd):
        super().__init__(daemon=True,name='PRTS')
        self.home=home
        self.sd=sd
        self.results=Queue()
    def run(self):
        try:self.results.put(discover(self.home,self.sd))
        except Exception:
            logging.exception('PRTS initialization')
            self.results.put(ListResult([],[],['PRTS initialization failed'],self.sd,0))
