import pathlib,subprocess,json
files=list(pathlib.Path().glob('edge-*.h264'))
assert len(files)==6
for p in sorted(files):
 w,h=sorted(map(int,p.stem[5:].split('x')))
 info=json.loads(subprocess.check_output(['ffprobe','-loglevel','error','-show_entries','stream=width,height,profile','-of','json',str(p)]))['streams'][0]
 assert [info['width'],info['height']]==[w,h]
 f=subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-f','rawvideo','-pix_fmt','gray','-'])
 assert len(f)>=w*h and len(f)%(w*h)==0
 for off in range(0,len(f),w*h):
  pic=f[off:off+w*h]
  for i in range(4):
   assert all(min(row)>190 for row in (pic[i*w:i*w+w],pic[(h-i-1)*w:(h-i)*w],pic[i::w],pic[w-1-i::w]))
  assert max(pic[4*w+4:5*w-4])<40 and max(pic[(h-5)*w+4:(h-4)*w-4])<40
  assert max(pic[4*w+4:(h-4)*w:w])<40 and max(pic[5*w-5:(h-3)*w-5:w])<40
 print(p,info['profile'],w,h,len(f)//(w*h),'all four edges intact')
