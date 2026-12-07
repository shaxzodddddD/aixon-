import os
import sqlite3
import hashlib
import secrets
import time
from pathlib import Path
from fastapi import FastAPI, Request, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

BASE = Path(__file__).parent
DB_PATH = BASE / "axiom.db"
PUBLIC_DIR = BASE / "public"

app = FastAPI(title="AXIOM API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- DATABASE ----------
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        phone TEXT,
        password TEXT NOT NULL,
        referral_code TEXT UNIQUE,
        referred_by TEXT,
        coins INTEGER DEFAULT 100,
        balance REAL DEFAULT 0.1,
        subscription TEXT DEFAULT 'FREE',
        token TEXT,
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        author TEXT,
        username TEXT,
        text TEXT,
        mediaUrl TEXT,
        type TEXT DEFAULT 'Image',
        likes INTEGER DEFAULT 0,
        comments INTEGER DEFAULT 0,
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER,
        author TEXT,
        text TEXT,
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        type TEXT,
        amount REAL,
        coins INTEGER,
        card TEXT,
        status TEXT DEFAULT 'pending',
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        plan TEXT,
        sender_name TEXT,
        sender_last4 TEXT,
        check_id TEXT,
        status TEXT DEFAULT 'pending',
        created_at INTEGER
    );
    """)
    # Boshlang'ich 2 ta real post - bo'sh ko'rinmasin
    cur = conn.execute("SELECT COUNT(*) as c FROM posts")
    if cur.fetchone()["c"] == 0:
        now = int(time.time())
        conn.execute(
            "INSERT INTO posts (author, username, text, mediaUrl, type, likes, comments, created_at) VALUES (?,?,?,?,?,?,?,?)",
            ("Amina Karimova", "@amina", "Yangi kolleksiyam chiqdi! 3 oylik mehnat. Qaysi dizayn yoqdi? 👇", "https://images.unsplash.com/photo-1445205170230-053b83016050?w=900&q=80", "Image", 1243, 186, now)
        )
        conn.execute(
            "INSERT INTO posts (author, username, text, mediaUrl, type, likes, comments, created_at) VALUES (?,?,?,?,?,?,?,?)",
            ("Jasur Aliyev", "@jasur", "48 soatda AI assistent yasadim. AI creatorlarni almashtirmaydi - AI ishlatgan creatorlar almashtiradi. 🚀", "https://images.unsplash.com/photo-1677442136019-21780ecad995?w=900&q=80", "Image", 2891, 342, now)
        )
    conn.commit()
    conn.close()

init_db()

def hash_pw(pw: str):
    return hashlib.sha256(pw.encode()).hexdigest()

def get_user_by_token(token: str):
    if not token:
        return None
    conn = db()
    u = conn.execute("SELECT * FROM users WHERE token=?", (token,)).fetchone()
    conn.close()
    return u

def user_dict(u):
    return {
        "id": u["id"],
        "name": u["name"],
        "username": u["username"],
        "email": u["email"],
        "phone": u["phone"],
        "coins": u["coins"],
        "balance": round(u["balance"], 2),
        "referral_code": u["referral_code"],
        "subscription": u["subscription"],
    }

# ---------- MODELS ----------
class Register(BaseModel):
    name: str
    username: str
    email: str
    phone: Optional[str] = ""
    password: str
    referralCode: Optional[str] = ""

class Login(BaseModel):
    email: str
    password: str

class PostCreate(BaseModel):
    text: Optional[str] = ""
    mediaUrl: Optional[str] = ""

class CommentCreate(BaseModel):
    text: str

class VideoCreate(BaseModel):
    videoUrl: str
    title: Optional[str] = ""

class StoryCreate(BaseModel):
    mediaUrl: str

class Exchange(BaseModel):
    coins: int = 1000

class Subscribe(BaseModel):
    plan: str
    senderName: str
    senderLast4: str
    checkId: str

class Withdraw(BaseModel):
    amount: float
    cardNumber: str

# ---------- AUTH ----------
@app.post("/api/auth/register")
def register(data: Register):
    if len(data.password) < 6:
        raise HTTPException(400, "Parol kamida 6 ta bo'lishi kerak")
    conn = db()
    exists = conn.execute("SELECT id FROM users WHERE email=? OR username=?", (data.email, data.username)).fetchone()
    if exists:
        conn.close()
        raise HTTPException(400, "Bu email yoki username band")
    token = secrets.token_hex(24)
    referral_code = "AXIOM-" + data.username.upper().replace(" ", "") + secrets.token_hex(2).upper()
    conn.execute(
        "INSERT INTO users (name, username, email, phone, password, referral_code, referred_by, coins, balance, token, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (data.name, data.username, data.email, data.phone, hash_pw(data.password), referral_code, data.referralCode, 100, 0.1, token, int(time.time()))
    )
    # Referal bergan odamga bonus
    if data.referralCode:
        conn.execute("UPDATE users SET coins = coins + 100, balance = balance + 0.1 WHERE referral_code=?", (data.referralCode,))
    conn.commit()
    u = conn.execute("SELECT * FROM users WHERE token=?", (token,)).fetchone()
    conn.close()
    return {"token": token, "user": user_dict(u)}

@app.post("/api/auth/login")
def login(data: Login):
    conn = db()
    u = conn.execute("SELECT * FROM users WHERE email=? OR username=?", (data.email, data.email)).fetchone()
    if not u or u["password"] != hash_pw(data.password):
        conn.close()
        raise HTTPException(401, "Email yoki parol xato")
    token = secrets.token_hex(24)
    conn.execute("UPDATE users SET token=? WHERE id=?", (token, u["id"]))
    conn.commit()
    u = conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
    conn.close()
    return {"token": token, "user": user_dict(u)}

@app.get("/api/users/me")
def me(authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    if not u:
        raise HTTPException(401, "Token kerak")
    return user_dict(u)

# ---------- POSTS ----------
@app.get("/api/posts")
def get_posts():
    conn = db()
    rows = conn.execute("SELECT * FROM posts ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return [{"id": r["id"], "author": r["author"], "username": r["username"], "text": r["text"], "likes": r["likes"], "comments": r["comments"], "mediaUrl": r["mediaUrl"], "type": r["type"]} for r in rows]

@app.post("/api/posts")
def create_post(data: PostCreate, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    author = u["name"] if u else "AXIOM User"
    username = "@" + u["username"] if u else "@user"
    conn = db()
    cur = conn.execute(
        "INSERT INTO posts (user_id, author, username, text, mediaUrl, type, created_at) VALUES (?,?,?,?,?,?,?)",
        (u["id"] if u else 0, author, username, data.text, data.mediaUrl, "Image" if data.mediaUrl else "Text", int(time.time()))
    )
    if u:
        conn.execute("UPDATE users SET coins = coins + 10, balance = balance + 0.01 WHERE id=?", (u["id"],))
    conn.commit()
    pid = cur.lastrowid
    conn.close()
    return {"ok": True, "id": pid}

@app.post("/api/posts/{post_id}/like")
def like_post(post_id: int):
    conn = db()
    conn.execute("UPDATE posts SET likes = likes + 1 WHERE id=?", (post_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/posts/{post_id}/comment")
def comment_post(post_id: int, data: CommentCreate, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    conn = db()
    conn.execute("INSERT INTO comments (post_id, author, text, created_at) VALUES (?,?,?,?)", (post_id, u["name"] if u else "User", data.text, int(time.time())))
    conn.execute("UPDATE posts SET comments = comments + 1 WHERE id=?", (post_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/posts/video")
def post_video(data: VideoCreate, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    conn = db()
    conn.execute("INSERT INTO posts (user_id, author, username, text, mediaUrl, type, created_at) VALUES (?,?,?,?,?,?,?)",
                 (u["id"] if u else 0, u["name"] if u else "User", "@"+u["username"] if u else "@user", data.title, data.videoUrl, "Video", int(time.time())))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/posts/story")
def post_story(data: StoryCreate):
    return {"ok": True, "expires_in": "24h"}

# ---------- COIN ----------
@app.post("/api/coin/spin")
def spin(authorization: str = Header(None)):
    import random
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    prize = random.choice([10, 25, 50, 100, 200, 500])
    if u:
        conn = db()
        conn.execute("UPDATE users SET coins = coins + ?, balance = balance + ? WHERE id=?", (prize, prize/1000, u["id"]))
        conn.commit()
        conn.close()
    return {"prize": prize}

@app.post("/api/coin/exchange")
def exchange(data: Exchange, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    if not u:
        raise HTTPException(401, "Login kerak")
    if u["coins"] < data.coins:
        raise HTTPException(400, "Coin yetarli emas")
    dollars = data.coins / 1000
    conn = db()
    conn.execute("UPDATE users SET coins = coins - ?, balance = balance + ? WHERE id=?", (data.coins, dollars, u["id"]))
    conn.execute("INSERT INTO transactions (user_id, type, amount, coins, status, created_at) VALUES (?,?,?,?,?,?)", (u["id"], "exchange", dollars, data.coins, "done", int(time.time())))
    conn.commit()
    conn.close()
    return {"ok": True, "dollars": dollars}

# ---------- PAYMENTS ----------
@app.post("/api/payments/subscribe")
def subscribe(data: Subscribe, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    conn = db()
    conn.execute("INSERT INTO subscriptions (user_id, plan, sender_name, sender_last4, check_id, created_at) VALUES (?,?,?,?,?,?)",
                 (u["id"] if u else 0, data.plan, data.senderName, data.senderLast4, data.checkId, int(time.time())))
    if u:
        plan_name = data.plan.split("—")[0].strip().upper()
        conn.execute("UPDATE users SET subscription=? WHERE id=?", (plan_name, u["id"]))
    conn.commit()
    conn.close()
    return {"ok": True, "status": "pending_verification"}

@app.post("/api/payments/withdraw")
def withdraw(data: Withdraw, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else ""
    u = get_user_by_token(token)
    if not u:
        raise HTTPException(401, "Login kerak")
    if data.amount > u["balance"]:
        raise HTTPException(400, "Balans yetarli emas")
    if len(data.cardNumber.replace(" ", "")) < 16:
        raise HTTPException(400, "Karta 16 ta raqam bo'lishi kerak")
    conn = db()
    conn.execute("UPDATE users SET balance = balance - ?, coins = coins - ? WHERE id=?", (data.amount, int(data.amount*1000), u["id"]))
    conn.execute("INSERT INTO transactions (user_id, type, amount, card, status, created_at) VALUES (?,?,?,?,?,?)", (u["id"], "withdraw", data.amount, data.cardNumber[-4:], "pending", int(time.time())))
    conn.commit()
    conn.close()
    return {"ok": True, "message": "Withdraw so'rovi qabul qilindi, 24 soatda tushadi"}

@app.get("/api/search")
def search(q: str = ""):
    conn = db()
    rows = conn.execute("SELECT * FROM posts WHERE text LIKE ? OR author LIKE ? ORDER BY id DESC LIMIT 20", (f"%{q}%", f"%{q}%")).fetchall()
    conn.close()
    return [{"id": r["id"], "author": r["author"], "text": r["text"], "mediaUrl": r["mediaUrl"]} for r in rows]

# ---------- FRONTEND ----------
if PUBLIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=PUBLIC_DIR), name="static")

@app.get("/")
def root():
    f = PUBLIC_DIR / "index.html"
    if f.exists():
        return FileResponse(f)
    return JSONResponse({"status": "AXIOM API ishlayapti", "frontend": "public/index.html topilmadi"})

@app.get("/{path:path}")
def spa(path: str):
    # API ga tegma
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    f = PUBLIC_DIR / "index.html"
    if f.exists():
        return FileResponse(f)
    return JSONResponse({"status": "ok"})
