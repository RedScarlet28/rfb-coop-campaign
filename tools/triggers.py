"""Rush for Berlin TRI3 (trigger) chunk parser/writer.
Layouts reverse-engineered from Editor_gold.exe serializers:
  event  0x546ca0, condition 0x547090, action 0x5477d0, trigger 0x549aa0, chunk 0x54a110.
Each record: u64 presence-mask, header fields, then optional fields in fixed order,
each group present if (mask & bits) != 0. Field kinds: 4=int32, 1=byte, 's'=u16-len string.
"""
import struct

EVENT = [(0x10,['s']),(0x400,[4]),(0x2000000,[4]),(0x4000,[4]),(0x8000000000000,[4])]
COND = [(0x2,[4]),(0x10,['s']),(0x4,[4,'s']),(0x1000,[4,4,4]),(0x2000,[4,4,4,4,4]),(0x20000,['s']),
        (0x40,[4]),(0x400000,[4]),(0x80000000000,[4]),(0x400000000000,[4]),(0x800000000000,[4]),(0x4000000000000,[4])]
ACTION = [(0x40000000002,[4]),(0x10,['s']),(0x4,[4]),(0x8,['s']),(0x400,[4]),(0x200000,[4]),(0x800,[4]),
          (0x4000,[4]),(0x8000,['s']),(0x40,[4]),(0x20000010000,['s']),(0x80,[4]),(0x100,[4]),(0x40000,[4]),
          (0x80000,[1]),(0x100000,[4]),(0x800000,['s']),(0x1000000,[4]),(0x2000000,[1]),(0x8000000,[1]),
          (0x4000000,[4]),(0x20,[4]),(0x10000000,[4]),(0x20000000,['s']),(0x3c0000000,[4]),(0x400000000,[4]),(0x800000000,['s']),
          (0x1000000000,['s']),(0x2000000000,['s']),(0x20000,['s']),(0x4000000000,[4]),(0x8000000000,[4]),
          (0x10000000000,[4]),(0x200000000000,[4]),(0x400000000000,[4]),(0x100000000000,[4]),(0x1000000000000,[4])]

class R:
    def __init__(s,d): s.d=d; s.i=0
    def u(s,n):
        v=s.d[s.i:s.i+n]; assert len(v)==n,'EOF'; s.i+=n; return v
    def i4(s): return struct.unpack('<i',s.u(4))[0]
    def u8(s): return s.u(1)[0]
    def q(s): return struct.unpack('<Q',s.u(8))[0]
    def st(s): n=struct.unpack('<H',s.u(2))[0]; return s.u(n).decode('latin1')

def _rf(r,kind):
    return r.i4() if kind==4 else r.u8() if kind==1 else r.st()
def _wf(kind,v):
    if kind==4: return struct.pack('<i',v)
    if kind==1: return bytes([v])
    b=v.encode('latin1'); return struct.pack('<H',len(b))+b

def _rbody(r,mask,lay):
    out=[]
    for bits,kinds in lay:
        if mask & bits: out.append([_rf(r,k) for k in kinds])
        else: out.append(None)
    return out
def _wbody(mask,lay,body):
    b=b''
    for (bits,kinds),vals in zip(lay,body):
        if mask & bits:
            for k,v in zip(kinds,vals): b+=_wf(k,v)
    return b

def read_event(r):
    m=r.q(); t=r.i4(); return {'mask':m,'type':t,'f':_rbody(r,m,EVENT)}
def read_cond(r):
    m=r.q(); t=r.i4(); h=r.i4(); return {'mask':m,'type':t,'hdr':h,'f':_rbody(r,m,COND)}
def read_action(r):
    m=r.q(); t=r.i4(); h=r.u8(); return {'mask':m,'type':t,'hdr':h,'f':_rbody(r,m,ACTION)}

def parse(data):
    r=R(data); ver=r.i4(); n=r.i4(); trig=[]
    assert ver>=1, 'old trigger version %d unsupported'%ver
    for _ in range(n):
        a=r.i4(); b=r.i4(); name=r.st(); ev=read_event(r)
        conds=[read_cond(r) for _ in range(r.i4())]
        acts=[read_action(r) for _ in range(r.i4())]
        trig.append({'a':a,'b':b,'name':name,'event':ev,'conds':conds,'actions':acts})
    extra=None
    if ver==1: extra=[r.i4() for _ in range(r.i4())]
    rest=data[r.i:]
    return {'ver':ver,'triggers':trig,'extra':extra,'rest':rest}

def build(t):
    b=struct.pack('<ii',t['ver'],len(t['triggers']))
    for tr in t['triggers']:
        b+=struct.pack('<ii',tr['a'],tr['b'])+_wf('s',tr['name'])
        e=tr['event']; b+=struct.pack('<Qi',e['mask'],e['type'])+_wbody(e['mask'],EVENT,e['f'])
        b+=struct.pack('<i',len(tr['conds']))
        for c in tr['conds']: b+=struct.pack('<Qii',c['mask'],c['type'],c['hdr'])+_wbody(c['mask'],COND,c['f'])
        b+=struct.pack('<i',len(tr['actions']))
        for a in tr['actions']: b+=struct.pack('<QiB',a['mask'],a['type'],a['hdr'])+_wbody(a['mask'],ACTION,a['f'])
    if t['ver']==1: b+=struct.pack('<i',len(t['extra']))+b''.join(struct.pack('<i',x) for x in t['extra'])
    return b+t['rest']
