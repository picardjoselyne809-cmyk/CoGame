"""Deployment-owned cryptographic boundary; no application payload in public audit entries."""
import argparse
import base64
from contextlib import contextmanager, closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import ssl
import tempfile
from threading import RLock, local
from uuid import UUID
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.fernet import Fernet
from co.evidence import require

MAGIC=b'CoGame-vault-v1\0'
ZERO='0'*64


def encode(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()


def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def secret(name):
    key=base64.b64decode(os.environ[name],validate=True)
    require(len(key)==32,'部署密钥必须是 32 字节')
    return key


@contextmanager
def exclusive(path):
    # OS advisory locks are released on process exit. Never unlink a live lock file.
    with path.open('a+b') as f:
        if not f.tell():
            f.write(b'0')
            f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX)
        try:
            yield
        finally:
            f.seek(0)
            if os.name=='nt':
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(f,fcntl.LOCK_UN)


class Vault:
    def __init__(self,path,key,namespace):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.cipher=AESGCM(key)
        self.aad=MAGIC+namespace.encode()
        self.lock=RLock()
        self.local=local()

    @contextmanager
    def connection(self):
        with self.lock:
            active=getattr(self.local,'db',None)
            if active is not None:
                # All nested store operations participate in the same outer transaction.
                with self.savepoint(active):
                    yield active
                return
            with exclusive(self.path.with_suffix(self.path.suffix+'.lock')), closing(sqlite3.connect(':memory:')) as db:
                if self.path.exists():
                    buf=self.path.read_bytes()
                    require(buf.startswith(MAGIC),'部署库必须是加密容器；请显式导入原 SQLite 库')
                    n=len(MAGIC)
                    db.deserialize(self.cipher.decrypt(buf[n:n+12],buf[n+12:],self.aad))
                db.execute('PRAGMA temp_store=MEMORY')
                schema=db.execute('PRAGMA schema_version').fetchone()
                self.local.db=db
                try:
                    with self.savepoint(db):
                        yield db
                    if db.total_changes or db.execute('PRAGMA schema_version').fetchone()!=schema:
                        self.write(db.serialize())
                finally:
                    self.local.db=None

    @contextmanager
    def savepoint(self,db):
        name='s'+os.urandom(8).hex()
        db.execute('SAVEPOINT '+name)
        try:
            yield
        except BaseException:
            db.execute('ROLLBACK TO '+name)
            raise
        finally:
            db.execute('RELEASE '+name)

    def write(self,raw):
        nonce=os.urandom(12)
        blob=MAGIC+nonce+self.cipher.encrypt(nonce,raw,self.aad)
        with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False) as f:
            tmp=Path(f.name)
            try:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                f.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp,self.path)
        finally:
            tmp.unlink(missing_ok=True)

    def import_legacy(self,path):
        with exclusive(self.path.with_suffix(self.path.suffix+'.lock')):
            require(not self.path.exists(),'导入目标必须是新的加密容器')
            with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as source, closing(sqlite3.connect(':memory:')) as mem:
                source.backup(mem)
                self.write(mem.serialize())


def verify(records,public_key,namespace,checkpoint=None):
    key=Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
    prev=ZERO
    if checkpoint:
        require(checkpoint['namespace']==namespace and 0<=checkpoint['count']<=len(records),'检查点不属于此日志或记录已截断')
        require(checkpoint['count']!=0 or checkpoint['head']==ZERO,'初始检查点无效')
    for seq,row in enumerate(records,1):
        require(set(row)=={'namespace','seq','prev','kind','commitment','signature'},'审计字段已变更')
        content={k:row[k] for k in ('namespace','seq','prev','kind','commitment')}
        require(content['namespace']==namespace and content['seq']==seq and content['prev']==prev,'审计链顺序或前序摘要无效')
        key.verify(bytes.fromhex(row['signature']),encode(content))
        prev=digest(row)
        if checkpoint and seq==checkpoint['count']:
            require(checkpoint['head']==prev,'与独立留存检查点不一致')
    return dict(namespace=namespace,count=len(records),head=prev)


class Boundary:
    def __init__(self,cfg,config_root):
        self.cfg=cfg
        self.root=Path(config_root)
        self.ns=cfg['namespace']
        require(cfg['mode'] in ('hosted','dedicated') and self.ns,'未知部署模式或命名空间')
        for k in ('externalModels','externalSearch'):
            require(type(cfg[k]) is bool,'必须显式配置外部服务权限')
        aes=secret(cfg['vaultKeyEnv'])
        signing=secret(cfg['signingKeyEnv'])
        require(aes!=signing,'存储和签名密钥必须独立')
        self.vault=Vault(self.root/cfg['vault'],aes,self.ns)
        self.key=Ed25519PrivateKey.from_private_bytes(signing)
        self.public=self.key.public_key().public_bytes_raw().hex()
        report_keys=json.loads(os.environ[cfg['reportKeysEnv']])
        raw_keys=[base64.urlsafe_b64decode(v) for v in report_keys.values()]
        require(len(set(raw_keys+[aes,signing]))==len(raw_keys)+2,'导出密钥必须逐角色独立')
        self.report_keys={actor:Fernet(v.encode()) for actor,v in report_keys.items()}

    def export(self,viewer,report):
        require(viewer in self.report_keys,'缺少接收者的导出密钥')
        token=self.report_keys[viewer].encrypt(encode(dict(namespace=self.ns,viewer=viewer,report=report)))
        return dict(format='cogame.report.fernet.v1',viewer=viewer,ciphertext=token.decode())

    def validate_cost_flows(self,task,setup):
        actors=task['actors']
        roster={a['actor'] for a in actors}
        private=set(task['visibility'].get('privateCosts',[]))
        for a in actors:
            owner=a['actor']
            keys={item['value']['parameter'] for item in a['proposal']['costs']
                  if (owner in private or item.get('access','*')!='*')
                  and isinstance(item['value'],dict) and 'parameter' in item['value']}
            for peer in actors:
                if peer['actor']!=owner:
                    require(not keys.intersection(peer.get('visibleState',[])) and not any(
                        isinstance(i['value'],dict) and i['value'].get('parameter') in keys
                        for i in peer['proposal']['costs']),'私有成本参数被其他角色共享')
                for action in peer['proposal']['actions']:
                    act=action['value']
                    if any(e.get('state') in keys for e in act.get('effects',[])):
                        require(set(act.get('observers',[]))<={owner},'动作披露范围与私有参数冲突')
            for entries in setup.get('transfers',{}).values():
                for entry in entries:
                    if entry.get('parameter') in keys:
                        require(not ({entry['from'],entry['to']} & (roster-{owner})),
                                '使用私有参数的转账会向其他角色披露金额')

    def tls(self):
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(self.root/self.cfg['tlsCert'],self.root/self.cfg['tlsKey'])
        return ctx

    def audit(self,kind,detail):
        with self.vault.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS attestations(seq INTEGER PRIMARY KEY, row TEXT, opening TEXT)')
            last=c.execute('SELECT seq,row FROM attestations ORDER BY seq DESC LIMIT 1').fetchone()
            opening=dict(salt=os.urandom(32).hex(),detail=detail)
            row=dict(namespace=self.ns,seq=last[0]+1 if last else 1,prev=digest(json.loads(last[1])) if last else ZERO,
                     kind=kind,commitment=digest(opening))
            row['signature']=self.key.sign(encode(row)).hex()
            c.execute('INSERT INTO attestations VALUES (?,?,?)',(row['seq'],encode(row).decode(),encode(opening).decode()))
            return row

    def check_history(self):
        with self.vault.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS attestations(seq INTEGER PRIMARY KEY, row TEXT, opening TEXT)')
            rows=[]
            for entry,opening in c.execute('SELECT row,opening FROM attestations ORDER BY seq'):
                entry=json.loads(entry)
                require(digest(json.loads(opening))==entry['commitment'],'存证开封内容损坏')
                rows.append(entry)
            pin=self.cfg.get('trustedCheckpoint')
            verify(rows,self.public,self.ns,json.loads((self.root/pin).read_text('utf8')) if pin else None)

    def bundle(self,viewer):
        require(viewer in self.cfg.get('auditors',[]),'未授权核验此部署审计记录')
        with self.vault.connection() as c:
            rows=[json.loads(s) for s, in c.execute('SELECT row FROM attestations ORDER BY seq')]
        return dict(records=rows,checkpoint=verify(rows,self.public,self.ns))

    def opening(self,viewer,seq):
        with self.vault.connection() as c:
            row=c.execute('SELECT row,opening FROM attestations WHERE seq=?',(seq,)).fetchone()
        require(row,'审计记录不存在')
        entry,opening=map(json.loads,row)
        detail=opening['detail']
        allowed=viewer==detail.get('viewer')
        if entry['kind']=='message-authorized':
            allowed=viewer in (detail['sender'],detail['to'])
        if entry['kind']=='source-grant':
            scope=detail['grant']['readers']
            allowed=viewer==detail['provider'] or scope=='*' or viewer in scope
        require(allowed and digest(opening)==entry['commitment'],'开封授权或承诺无效')
        return dict(entry=entry,opening=opening)

    def record_message(self,msg):
        with self.vault.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS message_ids(id TEXT PRIMARY KEY, digest TEXT)')
            old=c.execute('SELECT digest FROM message_ids WHERE id=?',(msg['id'],)).fetchone()
            value=digest(msg)
            if old:
                require(old[0]==value,'消息 ID 曾用于其他内容或实验')
                return
            c.execute('INSERT INTO message_ids VALUES (?,?)',(msg['id'],value))
            self.audit('message-authorized',msg)

    def sign_message(self,actor,msg):
        require(actor==msg['sender'],'消息发送身份不一致')
        require(UUID(msg['id']).hex==msg['id'],'消息 ID 应为规范的 UUID hex')
        rules=self.cfg.get('messages',[])
        require(any(r['from']==actor and r['to']==msg['to'] and r['field']==msg['field'] and
                    any(encode(msg['claim'])==encode(v) for v in r['values']) for r in rules),'消息内容或通信方向未获授权')
        return {**msg,'signature':self.key.sign(b'cogame-message-v1'+encode(msg)).hex()}

    def verify_message(self,msg,actor,run,version,turn):
        body={k:v for k,v in msg.items() if k!='signature'}
        self.key.public_key().verify(bytes.fromhex(msg['signature']),b'cogame-message-v1'+encode(body))
        require((msg['namespace'],msg['experiment'],msg['version'],msg['sentRound'],msg['to'])==
                (self.ns,run,version,turn,actor),'消息不属于当前实验、轮次或接收方')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='CoGame 部署核验')
    commands=parser.add_subparsers(dest='command',required=True)
    p=commands.add_parser('verify')
    p.add_argument('bundle',type=Path)
    p.add_argument('--public-key',required=True)
    p.add_argument('--namespace',required=True)
    p.add_argument('--checkpoint',type=Path)
    p.add_argument('--receipt',type=Path)
    k=commands.add_parser('public-key')
    k.add_argument('--key-env',required=True)
    r=commands.add_parser('open-report')
    r.add_argument('report',type=Path)
    r.add_argument('--key-env',required=True,help='仅含接收者自己 Fernet 密钥的环境变量')
    r.add_argument('--viewer',required=True)
    r.add_argument('--namespace',required=True)
    a=parser.parse_args()
    if a.command=='verify':
        bundle=json.loads(a.bundle.read_text('utf8'))
        pin=json.loads(a.checkpoint.read_text('utf8')) if a.checkpoint else None
        actual=verify(bundle['records'],a.public_key,a.namespace,pin)
        require(actual==bundle['checkpoint'],'交付的检查点与记录不匹配')
        if a.receipt:
            receipt=json.loads(a.receipt.read_text('utf8'))
            require(receipt['entry'] in bundle['records'] and digest(receipt['opening'])==receipt['entry']['commitment'],
                    '开封内容与已核验的记录不一致')
        print(json.dumps(actual))
    elif a.command=='public-key':
        print(Ed25519PrivateKey.from_private_bytes(secret(a.key_env)).public_key().public_bytes_raw().hex())
    else:
        envelope=json.loads(a.report.read_text('utf8'))
        body=json.loads(Fernet(os.environ[a.key_env].encode()).decrypt(envelope['ciphertext'].encode()))
        require(body['viewer']==a.viewer and body['namespace']==a.namespace,'报告接收者或部署不符')
        print(json.dumps(body['report'],ensure_ascii=False))
