import struct, sys, os
def load(path):
    f=open(path,'rb')
    hdr=f.read(12)
    assert hdr[:8]==b'Sr\x1a\x1c\r\n\x87\n', hdr
    hl=16
    if hdr[8:12]==b'RFTB': f.read(4); hl=20
    dsz=struct.unpack('<I',f.read(4))[0]
    raw=f.read(dsz)
    d=bytes((b-0x42)&255 for b in raw)
    base=16+dsz  # data offsets are relative to 16+dirSize for both PACK and RFTB
    i=0; out=[]; nb={0:''}
    while i+2<=len(d):
        x=d[i]; n=d[i+1]; b0=nb.get(i,''); name=b0[:x]+d[i+2:i+2+n].decode('latin1'); j=i+2+n
        off,size=struct.unpack('<II',d[j:j+8]); fl=d[j+8]; link=struct.unpack('<I',d[j+9:j+13])[0]
        nb.setdefault(j+13,name)
        if link: nb[link]=b0
        out.append(dict(name=name,off=base+off,size=size,x=x,fl=fl,link=link))
        i=j+13
    return out
def read(path,e):
    with open(path,'rb') as f:
        f.seek(e['off']); return bytes((b-0x42)&255 for b in f.read(e['size']))
if __name__=='__main__':
    for p in sys.argv[1:]:
        try:
            es=load(p); files=[e for e in es if e['size']>0]
            print(p, len(es), 'entries', len(files),'files')
        except Exception as ex: print(p,'ERR',ex)
