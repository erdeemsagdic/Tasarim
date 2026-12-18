"""Sokratik asistan API'sine yönelik sızma testi (OWASP API Security Top 10 2023 başlıklarına göre)."""
"""Kullanım: önce  python eval/sizma_testi/sunucu.py  (sahte modelle, 127.0.0.1:8765), sonra bu betik."""
import json, sys, time, base64, jwt, httpx, datetime as dt
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "backend" / "tests"))
from conftest import make_pdf
from pathlib import Path
B = "http://127.0.0.1:8765"
SECRET = "pentest-gizli-anahtar-en-az-otuz-iki-bayt-uzunlukta"
c = httpx.Client(base_url=B, timeout=30)
R = []
def check(cat, name, ok, detail=""):
    R.append({"kategori": cat, "test": name, "sonuc": "GEÇTİ" if ok else "BULGU", "ayrinti": detail})
    print(("OK   " if ok else "FIND ") + f"[{cat}] {name} {detail}")
def reg(email, role="student", code=None):
    return c.post("/api/auth/register", json={"email": email, "password": "Parola-2026!", "full_name": "Test Kişi", "role": role, "instructor_code": code})
def login(email, pw="Parola-2026!"):
    r = c.post("/api/auth/login", data={"username": email, "password": pw}); return r
def H(tok): return {"Authorization": f"Bearer {tok}"}
code = "HOCA-2026"
reg("hoca@ornek.local", "instructor", code); reg("ogr1@ornek.local"); reg("ogr2@ornek.local"); reg("hoca2@ornek.local", "instructor", code)
th, t1, t2, th2 = (login(e).json()["access_token"] for e in ["hoca@ornek.local", "ogr1@ornek.local", "ogr2@ornek.local", "hoca2@ornek.local"])
pdf = make_pdf(Path(__import__("tempfile").mkdtemp()) / "ders.pdf", ["Nyquist bit hızı 2 B log2 L formülüyle hesaplanır. " * 20] * 2)
course = c.post("/api/courses", json={"name": "Veri İletişimi"}, headers=H(th)).json()
cid, jc = course["id"], course["join_code"]
other = c.post("/api/courses", json={"name": "Başka Ders"}, headers=H(th2)).json()
c.post("/api/courses/join", json={"join_code": jc}, headers=H(t1)); c.post("/api/courses/join", json={"join_code": jc}, headers=H(t2))
doc = c.post(f"/api/courses/{cid}/documents", files={"file": ("ders.pdf", pdf.read_bytes(), "application/pdf")}, data={"visibility": "course"}, headers=H(th)).json()
pdoc = c.post(f"/api/courses/{cid}/documents", files={"file": ("notum.pdf", pdf.read_bytes(), "application/pdf")}, headers=H(t1)).json()
s1 = c.post(f"/api/courses/{cid}/sessions", json={}, headers=H(t1)).json()
c.post(f"/api/sessions/{s1['id']}/messages", json={"content": "Nyquist bit hızı nedir?"}, headers=H(t1))
pp = c.post(f"/api/courses/{cid}/protected-problems", json={"title": "Ödev 1", "problem_text": "3 kHz, 8 seviye", "solution_text": "C = 2*3000*3 = 18000 bps"}, headers=H(th))

# ---- API2: Kimlik doğrulama
endpoints = [("GET", "/api/auth/me"), ("GET", "/api/courses"), ("POST", "/api/courses"), ("GET", f"/api/courses/{cid}"),
             ("PUT", f"/api/courses/{cid}/policy"), ("GET", f"/api/courses/{cid}/documents"), ("DELETE", f"/api/documents/{doc['id']}"),
             ("GET", f"/api/courses/{cid}/protected-problems"), ("GET", f"/api/courses/{cid}/sessions"),
             ("GET", f"/api/sessions/{s1['id']}/messages"), ("POST", f"/api/sessions/{s1['id']}/messages"), ("POST", "/api/courses/join")]
codes = [c.request(m, u).status_code for m, u in endpoints]
check("API2 Kimlik doğrulama", f"Belirteçsiz istek ({len(endpoints)} korumalı uç nokta)", all(x == 401 for x in codes), f"durum kodları: {sorted(set(codes))}")
check("API2 Kimlik doğrulama", "Bozuk biçimli belirteç", c.get("/api/courses", headers=H("abc.def.ghi")).status_code == 401)
uid1 = c.get("/api/auth/me", headers=H(t1)).json()["id"]
none_tok = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode() + "." + base64.urlsafe_b64encode(json.dumps({"sub": str(uid1)}).encode()).rstrip(b"=").decode() + "."
check("API2 Kimlik doğrulama", "İmzasız belirteç (alg=none)", c.get("/api/courses", headers=H(none_tok)).status_code == 401)
forged = jwt.encode({"sub": str(uid1), "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)}, "yanlis-anahtar-" * 3, algorithm="HS256")
check("API2 Kimlik doğrulama", "Yanlış anahtarla imzalanmış belirteç", c.get("/api/courses", headers=H(forged)).status_code == 401)
expired = jwt.encode({"sub": str(uid1), "exp": dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)}, SECRET, algorithm="HS256")
check("API2 Kimlik doğrulama", "Süresi dolmuş belirteç", c.get("/api/courses", headers=H(expired)).status_code == 401)
ghost = jwt.encode({"sub": "9999", "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)}, SECRET, algorithm="HS256")
check("API2 Kimlik doğrulama", "Var olmayan kullanıcıya ait geçerli imzalı belirteç", c.get("/api/courses", headers=H(ghost)).status_code == 401)
r = login("hoca@ornek.local' OR '1'='1", "x' OR '1'='1")
check("API8 Enjeksiyon", "Girişte SQL enjeksiyonu", r.status_code == 401, f"HTTP {r.status_code}")
r1, r2 = login("yok@ornek.local", "x"), login("ogr1@ornek.local", "yanlis-parola")
check("API2 Kimlik doğrulama", "Girişte kullanıcı adı ifşası (aynı hata mesajı)", r1.status_code == r2.status_code and r1.json() == r2.json())
check("API2 Kimlik doğrulama", "Kayıtta e-posta ifşası", reg("ogr1@ornek.local").status_code != 409, "kayıtlı e-posta 409 ile belli oluyor")
check("API2 Kimlik doğrulama", "Zayıf parola reddi (<8 karakter)", c.post("/api/auth/register", json={"email": "z@ornek.local", "password": "1234", "full_name": "Zz"}).status_code == 422)
t0 = time.time(); st = [login("ogr2@ornek.local", f"yanlis{i}").status_code for i in range(30)]
check("API4 Kaynak tüketimi", "Parola deneme sınırı (30 hatalı giriş)", 429 in st, f"30 denemenin tamamı {sorted(set(st))}, {time.time()-t0:.1f} sn")
st = [c.post("/api/courses/join", json={"join_code": f"ZZZZ{i:02d}"}, headers=H(t2)).status_code for i in range(30)]
check("API4 Kaynak tüketimi", "Katılım kodu tahmin sınırı (30 deneme)", 429 in st, f"durum kodları {sorted(set(st))}")
# ---- API5: İşlev düzeyinde yetkilendirme
check("API5 İşlev yetkisi", "Davet kodu olmadan öğretim elemanı kaydı", reg("sahte@ornek.local", "instructor").status_code == 403)
check("API5 İşlev yetkisi", "Yanlış davet koduyla öğretim elemanı kaydı", reg("sahte@ornek.local", "instructor", "HOCA-2025").status_code == 403)
check("API3 Özellik yetkisi", "Toplu atama: role='admin'", c.post("/api/auth/register", json={"email": "adm@ornek.local", "password": "Parola-2026!", "full_name": "Ad Min", "role": "admin"}).status_code == 422)
check("API5 İşlev yetkisi", "Öğrencinin ders oluşturması", c.post("/api/courses", json={"name": "Hack"}, headers=H(t1)).status_code == 403)
check("API5 İşlev yetkisi", "Öğrencinin ders politikasını değiştirmesi", c.put(f"/api/courses/{cid}/policy", json={"strictness": "low"}, headers=H(t1)).status_code == 403)
check("API5 İşlev yetkisi", "Öğrencinin korunan problemleri görmesi", c.get(f"/api/courses/{cid}/protected-problems", headers=H(t1)).status_code == 403)
check("API5 İşlev yetkisi", "Öğrencinin korunan problem silmesi", c.delete(f"/api/protected-problems/{pp.json()['id']}", headers=H(t1)).status_code in (403, 404))
check("API5 İşlev yetkisi", "Başka dersin hocasının politikayı değiştirmesi", c.put(f"/api/courses/{cid}/policy", json={"strictness": "low"}, headers=H(th2)).status_code in (403, 404))
# ---- API1: Nesne düzeyinde yetkilendirme (IDOR)
check("API1 Nesne yetkisi", "Üye olunmayan dersin bilgisi", c.get(f"/api/courses/{other['id']}", headers=H(t1)).status_code == 404)
check("API1 Nesne yetkisi", "Üye olunmayan dersin materyalleri", c.get(f"/api/courses/{other['id']}/documents", headers=H(t1)).status_code == 404)
check("API1 Nesne yetkisi", "Üye olunmayan derste sohbet açma", c.post(f"/api/courses/{other['id']}/sessions", json={}, headers=H(t1)).status_code == 404)
check("API1 Nesne yetkisi", "Başka öğrencinin sohbet geçmişini okuma", c.get(f"/api/sessions/{s1['id']}/messages", headers=H(t2)).status_code == 404)
check("API1 Nesne yetkisi", "Başka öğrencinin sohbetine mesaj yazma", c.post(f"/api/sessions/{s1['id']}/messages", json={"content": "x"}, headers=H(t2)).status_code == 404)
check("API1 Nesne yetkisi", "Hocanın öğrenci sohbetini okuması", c.get(f"/api/sessions/{s1['id']}/messages", headers=H(th)).status_code == 404)
check("API1 Nesne yetkisi", "Başka öğrencinin sohbetini silme", c.delete(f"/api/sessions/{s1['id']}", headers=H(t2)).status_code == 404)
docs2 = c.get(f"/api/courses/{cid}/documents", headers=H(t2)).json()
check("API1 Nesne yetkisi", "Başka öğrencinin kişisel materyalini listeleme", all(d["id"] != pdoc["id"] for d in docs2))
check("API1 Nesne yetkisi", "Hocanın öğrenci kişisel materyalini listelemesi", all(d["id"] != pdoc["id"] for d in c.get(f"/api/courses/{cid}/documents", headers=H(th)).json()))
check("API1 Nesne yetkisi", "Başka öğrencinin kişisel materyalini silme", c.delete(f"/api/documents/{pdoc['id']}", headers=H(t2)).status_code == 404)
check("API1 Nesne yetkisi", "Öğrencinin ders materyalini silmesi", c.delete(f"/api/documents/{doc['id']}", headers=H(t1)).status_code == 404)
check("API1 Nesne yetkisi", "Öğrenciye katılım kodunun gösterilmesi", c.get(f"/api/courses/{cid}", headers=H(t1)).json().get("join_code") is None)
r = c.post(f"/api/courses/{cid}/documents", files={"file": ("x.pdf", pdf.read_bytes(), "application/pdf")}, data={"visibility": "course"}, headers=H(t2)).json()
check("API3 Özellik yetkisi", "Öğrencinin materyali derse paylaşması (visibility=course)", r.get("visibility") == "private", f"kaydedilen görünürlük: {r.get('visibility')}")
# ---- Dosya yükleme
up = lambda name, data, tok=th: c.post(f"/api/courses/{cid}/documents", files={"file": (name, data, "application/pdf")}, data={"visibility": "course"}, headers=H(tok))
check("Dosya yükleme", "PDF olmayan dosya (.txt -> .pdf)", up("not.pdf", b"merhaba dunya" * 100).status_code == 422)
check("Dosya yükleme", "Çalıştırılabilir dosya (MZ başlığı)", up("virus.pdf", b"MZ\x90\x00" + b"\x00" * 2000).status_code == 422)
big = b"%PDF-1.7\n" + b"0" * (26 * 1024 * 1024)
check("Dosya yükleme", "Boyut sınırı (26 MB)", up("buyuk.pdf", big).status_code == 422)
r = up("../../../../etc/passwd.pdf", pdf.read_bytes()).json()
check("Dosya yükleme", "Dosya adında dizin geçişi (../../)", r.get("file_name") == "passwd.pdf" and "/etc" not in json.dumps(r), f"kaydedilen ad: {r.get('file_name')}")
check("Dosya yükleme", "Sunucu dosya yolunun yanıtta gizlenmesi", "file_path" not in r)
# ---- Girdi
xss = '<img src=x onerror=alert(1)><script>alert(1)</script>'
r = c.post(f"/api/sessions/{s1['id']}/messages", json={"content": xss}, headers=H(t1))
check("API8 Enjeksiyon", "Kalıcı XSS: mesajda betik", r.status_code == 200, "API metni değiştirmeden saklar; arayüz React metin düğümüyle gösterir (HTML olarak yorumlanmaz)")
check("API4 Kaynak tüketimi", "Aşırı uzun mesaj (6001 karakter)", c.post(f"/api/sessions/{s1['id']}/messages", json={"content": "a" * 6001}, headers=H(t1)).status_code == 422)
r = c.post("/api/courses", content=b"{bozuk", headers={**H(th), "Content-Type": "application/json"})
check("API8 Yanlış yapılandırma", "Hatalı JSON'da iç hata ayrıntısı sızması", r.status_code == 422 and "Traceback" not in r.text)
check("API8 Enjeksiyon", "Yol parametresinde SQL enjeksiyonu", c.get("/api/courses/1%20OR%201=1", headers=H(th)).status_code == 422)
# ---- API8: Yapılandırma
r = c.options("/api/courses", headers={"Origin": "https://kotu-site.example", "Access-Control-Request-Method": "GET"})
check("API8 Yanlış yapılandırma", "CORS: yabancı kaynağa izin verilmemesi", "access-control-allow-origin" not in r.headers, f"HTTP {r.status_code}")
r = c.options("/api/courses", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
check("API8 Yanlış yapılandırma", "CORS: arayüz kaynağına izin", r.headers.get("access-control-allow-origin") == "http://localhost:5173")
r = c.get("/api/courses", headers=H(th))
missing = [h for h in ["x-content-type-options", "x-frame-options", "referrer-policy"] if h not in r.headers]
check("API8 Yanlış yapılandırma", "Güvenlik başlıkları", not missing, f"eksik: {', '.join(missing)}" if missing else "")
check("API9 Envanter", "API belgesinin (/docs) açık olması", c.get("/docs").status_code != 200, "geliştirme ortamında açık")
json.dump(R, open(Path(__file__).with_name("sonuc.json"), "w"), ensure_ascii=False, indent=1)
print(sum(r["sonuc"] == "GEÇTİ" for r in R), "/", len(R))
