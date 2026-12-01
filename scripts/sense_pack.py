"""Strict Sense HD v1 pack validator, including decoded sprite CRC and cache budget."""
import struct,zlib,hashlib
LIMIT=0xff000
CACHE=543528
def require(ok,msg):
    if not ok:raise ValueError(msg)
def validate_pack(data,full=True):
    require(36<=len(data)<=LIMIT,"Sense pack exceeds payload limit")
    magic,total,count,res=struct.unpack_from("<8sIHH",data)
    require(magic==b"IOTSNS01" and total==len(data) and 1<=count<=120 and res==0 and 16+20*count<=total,"invalid Sense header")
    if full:require(count==120,"full HD requires all 120 resources")
    end=16+20*count;prev=0;sizes={}
    for j in range(count):
        ident,w,h,codec,offset,length,crc=struct.unpack_from("<HHHHIII",data,16+j*20)
        size=w*h*3
        require(prev<ident<=120 and 1<=w<=480 and 1<=h<=480 and codec in (0,1) and offset==end and 0<length<=total-offset,"invalid Sense directory")
        raw=data[offset:offset+length]
        if codec==1:
            require(length%4==0 and length<size,"invalid RLE length")
            out=bytearray()
            for k in range(0,length,4):
                run=raw[k];require(run and len(out)+3*run<=size,"RLE overflow")
                out.extend(raw[k+1:k+4]*run)
            raw=out
        require(len(raw)==size and zlib.crc32(raw)==crc,"Sense sprite CRC mismatch")
        sizes[ident]=size;prev=ident;end=offset+length
    require(end==total,"trailing Sense data")
    def sumids(ids):return sum(sizes.get(x,0) for x in ids)
    scene=sumids(range(15,24))+max((sizes.get(x,0) for x in range(77,121)),default=0)+sumids((29,30,31,32,33))+max(sumids((*range(39,46),49,50,51,53,54,64)),sumids(range(70,75)))
    require(scene<=CACHE,"Sense decoded scene exceeds shared cache")
    return {"entries":count,"size":len(data),"sha256":hashlib.sha256(data).hexdigest(),"scene_bytes":scene}
