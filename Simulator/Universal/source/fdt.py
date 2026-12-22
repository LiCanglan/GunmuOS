"""Read flattened ARM boot trees and serialize the in-memory boot tree."""
import struct
def be(*n):return struct.pack('>'+len(n)*'I',*n)
def u(b,p=0):return int.from_bytes(b[p:p+4],'big')
def s(st):return st.encode()+b'\0'
def unpack(d):
    p,st=u(d,8),u(d,12)
    res={}
    stack=[]
    while 1:
        t=u(d,p);p+=4
        if t==1:
            e=d.index(b'\0',p)
            stack.append(d[p:e].decode())
            res['/'.join(stack)]={}
            p=(e+4)&~3
        elif t==2:stack.pop()
        elif t==3:
            n,o=u(d,p),u(d,p+4)+st;p+=8
            res['/'.join(stack)][d[o:d.index(b'\0',o)].decode()]=d[p:p+n]
            p=(p+n+3)&~3
        elif t==9:break
        elif t!=4:raise ValueError(t)
    return res
def pack(tree):
    names={};b=bytearray();a=bytearray()
    def item(idx):
        b.extend(be(1)+s(idx.split('/')[-1]))
        b.extend(b'\0'*(-len(b)%4))
        for k,v in tree[idx].items():
            if k not in names:
                names[k]=len(a);a.extend(s(k))
            b.extend(be(3,len(v),names[k])+v)
            b.extend(b'\0'*(-len(b)%4))
        for key in tree:
            if key and key.rsplit('/',1)[0]==idx:item(key)
        b.extend(be(2))
    item('')
    b.extend(be(9))
    return be(0xd00dfeed,56+len(b)+len(a),56,56+len(b),40,17,16,0,len(a),len(b))+bytes(16)+b+a
