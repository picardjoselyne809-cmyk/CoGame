"""Minimal single-owner accounts. Passwords are hashed; sessions are revocable."""
import hashlib
import hmac
import secrets
import time
from co.evidence import require


class Accounts:
    def __init__(self,store,actor):
        self.store,self.actor=store,actor
        with store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS account_owner (username TEXT PRIMARY KEY,salt TEXT,password_hash TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS account_sessions (digest TEXT PRIMARY KEY,expires REAL)')
        self.failures={}

    def exists(self):
        with self.store.connection() as c:return bool(c.execute('SELECT 1 FROM account_owner').fetchone())

    def authenticate(self,username,password,setup=False,peer='local'):
        now=time.time();attempts=[t for t in self.failures.get(peer,[]) if now-t<600]
        require(len(attempts)<8,'尝试次数过多，请10分钟后重试')
        require(isinstance(username,str) and 1<=len(username.strip())<=80 and isinstance(password,str) and 10<=len(password)<=256,'用户名不能为空，密码须为10至256字符')
        with self.store.connection() as c:
            row=c.execute('SELECT username,salt,password_hash FROM account_owner').fetchone()
            if setup:
                require(not row,'账号已初始化，请登录')
                salt=secrets.token_hex(16)
                digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex()
                c.execute('INSERT INTO account_owner VALUES (?,?,?)',(username.strip(),salt,digest))
            else:
                salt=row[1] if row else '00'*16
                digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex()
                if not row or not hmac.compare_digest(row[0],username.strip()) or not hmac.compare_digest(row[2],digest):
                    self.failures[peer]=attempts+[now]
                    raise ValueError('用户名或密码不正确')
            token=secrets.token_urlsafe(32)
            c.execute('DELETE FROM account_sessions WHERE expires<?',(now,))
            c.execute('INSERT INTO account_sessions VALUES (?,?)',(hashlib.sha256(token.encode()).hexdigest(),now+28800))
        self.failures.pop(peer,None)
        return token

    def viewer(self,token):
        if not token:return None
        with self.store.connection() as c:
            row=c.execute('SELECT expires FROM account_sessions WHERE digest=?',(hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return self.actor if row and row[0]>time.time() else None

    def logout(self,token):
        with self.store.connection() as c:c.execute('DELETE FROM account_sessions WHERE digest=?',(hashlib.sha256(token.encode()).hexdigest(),))
