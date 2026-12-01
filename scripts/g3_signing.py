"""G3-only key 2, PHOTA001 candidate envelope. No private key in this repo."""
import hashlib, re, struct
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

PUBLIC_HEX="f645d4265b55ff673b29092d3dde5e6763406b8119e5d47a0c04a2008a70fda1a54e32773f4993cec81b3857d75dc4e7d9096a03363300df8ca1dc1acd907222"
DOMAIN=b"PHICOMM-OTA-V1"
FMT="<8sHHIHHIQ32s32s20sB11s"
ORDER=0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
def require(ok,msg):
    if not ok: raise ValueError(msg)
def public_key(raw=PUBLIC_HEX):
    point=bytes.fromhex(raw)
    require(len(point)==64,"invalid G3 public key")
    return ec.EllipticCurvePublicNumbers(int.from_bytes(point[:32],"big"),int.from_bytes(point[32:],"big"),ec.SECP256R1()).public_key()
def raw_public(key):
    n=key.public_numbers()
    return (n.x.to_bytes(32,"big")+n.y.to_bytes(32,"big")).hex()
def image_identity(image):
    require(352<=len(image)<=0x1e0000 and image[0]==0xe9 and struct.unpack_from("<I",image,32)[0]==0xabcd5432 and image[288:320]==b"BRY88BBA15G".ljust(32,b"\0") and image[320:352]==b"PHICOMM-DAIKIN-1:full".ljust(32,b"\0"),"not a full G3 ESP32 image")
def version_core(version):
    m=re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-rc\.(0|[1-9][0-9]*)",version)
    require(m is not None,"invalid dev envelope version")
    core=tuple(int(x) for x in m.groups()[:3])
    require(all(x<1<<20 for x in core) and int(m[4])<=0xffffffff,"version overflow")
    return sum(x<<shift for x,shift in zip(core,(40,20,0)))
def candidate_version(version,sha,run_number):
    m=re.fullmatch(r"((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))-[a-f0-9]{6}",version)
    require(m is not None and version.endswith("-"+sha[:6]) and type(run_number) is int and run_number>0,"build identity mismatch")
    out=m[1]+"-rc."+str(run_number)
    version_core(out);require(len(out)<32,"envelope version too long")
    return out
def sign(image,version,sha,key,expected=PUBLIC_HEX):
    image_identity(image)
    require(isinstance(key,ec.EllipticCurvePrivateKey) and isinstance(key.curve,ec.SECP256R1) and raw_public(key.public_key())==expected,"private key does not match enrolled G3 key 2")
    require(re.fullmatch("[a-f0-9]{40}",sha) and len(version)<32,"invalid commit/version")
    header=struct.pack(FMT,b"PHOTA001",1,128,2,6,1,len(image),version_core(version),hashlib.sha256(image).digest(),version.encode().ljust(32,b"\0"),bytes.fromhex(sha),2,bytes(11))
    r,s=utils.decode_dss_signature(key.sign(DOMAIN+header,ec.ECDSA(hashes.SHA256())))
    return header+r.to_bytes(32,"big")+min(s,ORDER-s).to_bytes(32,"big")+image
def verify(blob,expected=PUBLIC_HEX,commit=None,image=None):
    require(192+352<=len(blob)<=0x1e0000+192,"invalid envelope length")
    magic,fmt,hlen,key,model,hw,length,counter,digest,version,sha,channel,res=struct.unpack(FMT,blob[:128])
    require((magic,fmt,hlen,key,model,hw,channel,res)==(b"PHOTA001",1,128,2,6,1,2,bytes(11)) and length==len(blob)-192,"invalid G3 dev envelope")
    text=version.rstrip(b"\0").decode("ascii")
    require(len(text)<32 and counter==version_core(text),"invalid version/counter")
    payload=blob[192:];image_identity(payload)
    require(hashlib.sha256(payload).digest()==digest and (image is None or payload==image) and (commit is None or sha.hex()==commit),"payload or commit mismatch")
    sig=utils.encode_dss_signature(int.from_bytes(blob[128:160],"big"),int.from_bytes(blob[160:192],"big"))
    try: public_key(expected).verify(sig,DOMAIN+blob[:128],ec.ECDSA(hashes.SHA256()))
    except Exception as error: raise ValueError("G3 dev signature not trusted") from error
    return {"key_id":2,"channel":2,"commit":sha.hex(),"version":text,"payload_sha256":digest.hex()}
