"""Equal user accounts, legacy migration and server-side usage journal."""
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone
from uuid import uuid4
from co.evidence import require


def stamp(): return datetime.now(timezone.utc).isoformat()


class Accounts:
    def __init__(self,store,actor):
        self.store,self.actor=store,actor
        with store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS account_owner (username TEXT PRIMARY KEY,salt TEXT,password_hash TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS account_sessions (digest TEXT PRIMARY KEY,expires REAL)')
            c.execute('CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY,username TEXT,name_key TEXT UNIQUE,salt TEXT,password_hash TEXT,created_at TEXT,legacy_db INTEGER)')
            if 'user_id' not in [r[1] for r in c.execute('PRAGMA table_info(account_sessions)')]:
                c.execute('ALTER TABLE account_sessions ADD COLUMN user_id TEXT')
            for name,salt,digest in c.execute('SELECT username,salt,password_hash FROM account_owner').fetchall():
                row=c.execute('SELECT id FROM users WHERE name_key=?',(name.casefold(),)).fetchone()
                uid=row[0] if row else uuid4().hex
                if not row:c.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)',(uid,name,name.casefold(),salt,digest,stamp(),1))
                c.execute('UPDATE account_sessions SET user_id=? WHERE user_id IS NULL',(uid,))
            c.execute('CREATE TABLE IF NOT EXISTS usage_events (id INTEGER PRIMARY KEY AUTOINCREMENT,user_id TEXT,username TEXT,at TEXT,body TEXT)')
        self.failures={}

    def exists(self):
        with self.store.connection() as c:return bool(c.execute('SELECT 1 FROM users').fetchone())

    def authenticate(self,username,password,setup=False,peer='local',register=False):
        moment=time.time();attempts=[t for t in self.failures.get(peer,[]) if moment-t<600]
        require(len(attempts)<8,'尝试次数过多，请10分钟后重试')
        require(isinstance(username,str) and 1<=len(username.strip())<=80 and isinstance(password,str) and 10<=len(password)<=256,'用户名不能为空，密码须为10至256字符')
        name=username.strip();key=name.casefold()
        with self.store.connection() as c:
            row=c.execute('SELECT id,username,salt,password_hash,legacy_db FROM users WHERE name_key=?',(key,)).fetchone()
            if setup or register:
                require(not setup or not c.execute('SELECT 1 FROM users').fetchone(),'账号已初始化，请登录')
                require(not row,'用户名已被使用')
                uid=uuid4().hex;salt=secrets.token_hex(16)
                digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex()
                c.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)',(uid,name,key,salt,digest,stamp(),int(setup)))
            else:
                salt=row[2] if row else '00'*16
                digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex()
                if not row or not hmac.compare_digest(row[3],digest):
                    self.failures[peer]=attempts+[moment];raise ValueError('用户名或密码不正确')
                uid=row[0]
            token=secrets.token_urlsafe(32)
            c.execute('DELETE FROM account_sessions WHERE expires<?',(moment,))
            c.execute('INSERT INTO account_sessions VALUES (?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),moment+28800,uid))
        self.failures.pop(peer,None)
        self.record(self.user(token),dict(action='register' if setup or register else 'login'))
        return token

    def user(self,token):
        if not token:return None
        with self.store.connection() as c:
            row=c.execute('SELECT u.id,u.username,u.legacy_db FROM users u JOIN account_sessions s ON s.user_id=u.id WHERE s.digest=? AND s.expires>?',(hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
        return dict(id=row[0],username=row[1],legacy=bool(row[2])) if row else None

    def viewer(self,token):return self.actor if self.user(token) else None

    def logout(self,token):
        user=self.user(token)
        if user:self.record(user,dict(action='logout'))
        with self.store.connection() as c:c.execute('DELETE FROM account_sessions WHERE digest=?',(hashlib.sha256(token.encode()).hexdigest(),))

    def record(self,user,data):
        if user:
            with self.store.connection() as c:c.execute('INSERT INTO usage_events(user_id,username,at,body) VALUES (?,?,?,?)',(user['id'],user['username'],stamp(),json.dumps(data,ensure_ascii=False)))
