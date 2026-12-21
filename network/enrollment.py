"""Offline pairing. Each side generates its own TLS key. Transfer only the public JSON."""
import argparse, datetime as dt, hashlib, hmac, ipaddress, json, os, re, secrets, sys, stat
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'app'))
from protocol import b64,canonical,loads,new_key,pub,key_from,sign,verify,unb,fields
from cryptography import x509
from cryptography.x509.oid import NameOID,ExtendedKeyUsageOID
from cryptography.hazmat.primitives import serialization as ser,hashes
from cryptography.hazmat.primitives.asymmetric import ec
def require(ok,msg):
    if not ok: raise ValueError(msg)
def ip(value):
    addr=ipaddress.IPv4Address(value)
    require(str(addr)=='127.0.0.1' or any(addr in ipaddress.ip_network(n) for n in ('10.0.0.0/8','192.168.0.0/16','172.16.0.0/12')),'Private VPN IPv4 required')
    return addr
def write(p,data):
    if not isinstance(data,bytes):data=canonical(data)
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())
def read(p,digest):
    p=Path(p)
    require(not p.is_symlink(),'Symbolic link refused')
    fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_BINARY',0))
    with os.fdopen(fd,'rb') as f:
        require(stat.S_ISREG(os.fstat(f.fileno()).st_mode),'Regular file required')
        raw=f.read(8192)
    require(len(raw)<8192 and hmac.compare_digest(hashlib.sha256(raw).hexdigest(),digest.lower()),'Fingerprint mismatch')
    return loads(raw)
def tls(d,name,host=None):
    k=ec.generate_private_key(ec.SECP256R1())
    n=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,name)])
    now=dt.datetime.now(dt.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(minutes=5))
        .not_valid_after(now+dt.timedelta(days=90)).add_extension(x509.BasicConstraints(False,None),True)
        .add_extension(x509.KeyUsage(True,False,False,False,False,False,False,None,None),True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH if host else ExtendedKeyUsageOID.CLIENT_AUTH]),False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()),False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(k.public_key()),False))
    if host:cert=cert.add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip(host))]),False)
    crt=cert.sign(k,hashes.SHA256()).public_bytes(ser.Encoding.PEM)
    write(d/'tls.key',k.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()))
    write(d/'tls.pem',crt)
    return crt.decode()
def certcheck(pem,name):
    cert=x509.load_pem_x509_certificate(pem.encode())
    require(cert.public_bytes(ser.Encoding.PEM).decode()==pem and cert.subject==x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,name)]) and not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca,'Invalid device certificate')
    pk=cert.public_key()
    now=dt.datetime.now(dt.timezone.utc)
    require(isinstance(pk,ec.EllipticCurvePublicKey) and isinstance(pk.curve,ec.SECP256R1) and ExtendedKeyUsageOID.CLIENT_AUTH in cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value,'P-256 client purpose required')
    require(cert.issuer==cert.subject and cert.not_valid_before_utc<=now<=cert.not_valid_after_utc,'Self-issued, currently valid certificate required')
    pk.verify(cert.signature,cert.tbs_certificate_bytes,ec.ECDSA(cert.signature_hash_algorithm))
    return cert.fingerprint(hashes.SHA256()).hex()
def init(d,host,pin):
    ip(host);require(len(unb(pin))==32,'Coordinator public key')
    d.mkdir(mode=0o700);(d/'peers').mkdir(mode=0o700)
    write(d/'gateway.public.json',dict(host=host,pin=pin,cert=tls(d,'FZOR Gateway',host)))
def join(d,public,sha):
    g=read(public,sha);fields(g,'host pin cert');ip(g['host'])
    require(len(unb(g['pin']))==32,'Coordinator key')
    d.mkdir(mode=0o700)
    node='pc-'+secrets.token_hex(6);private=new_key();k=key_from(private)
    write(d/'gateway.pem',g['cert'].encode())
    cert=tls(d,node)
    write(d/'node.json',dict(id=node,role='worker',url='https://'+g['host']+':18793',private=private,consent=True,coordinator_public=g['pin'],ca=str(d/'gateway.pem'),device_cert=str(d/'tls.pem'),device_key=str(d/'tls.key')))
    write(d/'device.public.json',sign(k,dict(id=node,public=pub(k),cert=cert,gateway=sha.lower())))
def validate(d,p,sha):
    env=read(p,sha);j=verify(env['data']['public'],env);fields(j,'id public cert gateway')
    require(re.fullmatch('pc-[0-9a-f]{12}',j['id']),'Device ID')
    require(j['gateway']==hashlib.sha256((d/'gateway.public.json').read_bytes()).hexdigest(),'Different gateway')
    certcheck(j['cert'],j['id'])
    return j
def fingerprint(p):
    print(p.name,hashlib.sha256(p.read_bytes()).hexdigest())
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('state',type=Path);s=a.add_subparsers(dest='op',required=True)
    q=s.add_parser('init');q.add_argument('host');q.add_argument('pin')
    q=s.add_parser('join');q.add_argument('file');q.add_argument('sha');q.add_argument('--consent',required=True,action='store_true')
    x=a.parse_args();d=x.state.resolve()
    if x.op=='init':init(d,x.host,x.pin);fingerprint(d/'gateway.public.json')
    else:join(d,x.file,x.sha);fingerprint(d/'device.public.json')
