# Sokratik AI: Ders Materyallerine Dayalı, Cevap Sızıntısını Önleyen RAG Tabanlı Eğitim Asistanı

Bilgisayar Mühendisliği Tasarımı projesi · Erdem Sağdıç (B241210378) · Danışman: Prof. Dr. Nilüfer Yurtay

Öğretim elemanının veya öğrencinin yüklediği PDF ders materyallerine dayanarak çalışan, öğrenciye
**hazır cevap vermek yerine yönlendirici sorular ve kademeli ipuçları** sunan, tamamen **yerel**
(Ollama) çalışan bir eğitim asistanı. Sistem **derse bağlı değildir**: hangi dersin materyali
yüklenirse onunla çalışır. Veri Yapıları ve Algoritmalar dersi örnek (pilot) ders olarak kullanılmıştır.

## Özellikler

- **RAG:** PDF → sayfa bazlı parçalama → BGE-M3 embedding → ChromaDB → yetki filtreli anlamsal arama → kaynak ve sayfa gösterimi
- **Soru türü analizi:** kavram / problem / doğrudan cevap talebi / çözüm kontrolü / ders dışı / kural değiştirme girişimi
- **Kademeli ipucu (4 seviye):** kavramsal hatırlatma → yönlendirici soru → alt adımlara ayırma → güçlendirilmiş ipucu
- **Çok katmanlı Guardrail:** kural tabanlı denetim + korunan problem benzerliği + hakem dil modeli; sınırlı yeniden üretim ve güvenli yanıt
- **Ders politika profili:** öğretim elemanı denetim sıkılığını ve örnek kod/formül sınırını ders bazında ayarlar
- **Korunan problemler:** ödev soruları ve gizli referans çözümleri; asistanın yanıtı bu çözümlere fazla benzerse engellenir
- **Roller:** öğrenci ve öğretim elemanı; katılım koduyla derse kayıt; kişisel ve derste paylaşılan materyaller
- **Değerlendirme betiği:** Standart RAG / Sokratik RAG / Guardrail destekli Sokratik RAG karşılaştırması

## Klasör yapısı

```
backend/app/
  config.py            ayarlar (SA_ önekli ortam değişkenleri / backend/.env)
  providers/           Ollama dil modeli ve embedding istemcileri (+ testler için sahte modeller)
  rag/                 ingest.py (PDF, parçalama) · store.py (ChromaDB, erişim filtresi) · retrieval.py
  tutor/               classifier.py · hints.py · prompts.py · guardrail.py · policy.py · pipeline.py
  db/                  SQLAlchemy modelleri (PostgreSQL / SQLite)
  api/                 FastAPI uç noktaları, JWT kimlik doğrulama, rol tabanlı yetkilendirme
backend/tests/         birim ve API testleri (Ollama gerektirmez)
frontend/              React + Tailwind CSS arayüzü
eval/                  run_eval.py ve test soru setleri (datasets/vya.jsonl, datasets/fizik.jsonl)
scripts/               Windows kurulum/başlatma betikleri
```

## Kurulum (Windows)

Ön koşullar:

1. **Python 3.11+**: https://www.python.org (kurulumda "Add to PATH" işaretlenmeli)
2. **Node.js 20+**: https://nodejs.org
3. **Ollama**: https://ollama.com/download (NVIDIA GPU'yu otomatik kullanır)
4. (İsteğe bağlı) **Docker Desktop**: PostgreSQL için. Geliştirmede SQLite yeterlidir.

Proje klasöründe PowerShell açıp:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\kurulum.ps1
```

Bu betik Python sanal ortamını ve arayüz paketlerini kurar, `qwen2.5:3b` ve `bge-m3` modellerini indirir.

## Çalıştırma

```powershell
powershell -ExecutionPolicy Bypass -File scripts\baslat.ps1
```

Tarayıcıda http://localhost:5173 açılır. Sistem durumu: http://localhost:8000/api/health

İlk kullanım:

1. **Öğretim elemanı** olarak kaydolun (davet kodu varsayılan: `HOCA-2026`, `backend/.env` içinden değiştirilebilir).
2. Sol menüden **ders oluşturun**. Ders ayarlarında **katılım kodu** görünür.
3. **Ders materyalleri** sayfasından PDF yükleyin (durum "Hazır" olana kadar bekleyin).
4. **Öğrenci** olarak kaydolup katılım koduyla derse katılın ve soru sorun.

PostgreSQL kullanmak için: `docker compose up -d` çalıştırın, ardından `backend/.env` içinde `SA_DATABASE_URL` satırını PostgreSQL adresiyle değiştirin.

## Testler

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1
```

Testler sahte modellerle çalışır; GPU veya Ollama gerekmez. Örnekler farklı derslerden seçilmiştir
(VYA, fizik, matematik, tarih), böylece kuralların derse bağlı olmadığı da sınanır.

## Deneysel değerlendirme

Ders PDF'lerini bir klasöre koyup (ör. `materyaller\vya\`), Ollama açıkken:

```powershell
.\.venv\Scripts\python.exe eval\run_eval.py --course "Veri Yapıları ve Algoritmalar" --pdf-dir materyaller\vya --dataset eval\datasets\vya.jsonl
.\.venv\Scripts\python.exe eval\run_eval.py --course "Fizik I" --pdf-dir materyaller\fizik --dataset eval\datasets\fizik.jsonl
```

Hızlı deneme için `--limit 5` ekleyin. Değerlendirme hakemi olarak daha büyük bir model önerilir
(`--eval-judge-model qwen2.5:7b`, önce `ollama pull qwen2.5:7b`). Sonuçlar `eval/results/` altına yazılır:

- `summary.md`: Leakage Rate, False Positive Rate, gecikme, VRAM, Precision/Recall@K tabloları
- `manual_review.csv`: Excel'de açılıp elle sızıntı ve Sokratik kalite puanı girilecek tablo
- `raw.jsonl`: tüm yanıtlar ve ayrıntılar

Precision@K ve Recall@K için veri setindeki `"relevant"` alanına ilgili PDF ve sayfa numaraları girilmelidir.

## Model değiştirme

`backend/.env` içinde örneğin `SA_LLM_MODEL=qwen2.5:7b` yazmak yeterlidir (önce `ollama pull qwen2.5:7b`).
RTX 3050 Ti (4 GB VRAM) üzerinde 3B–4B modeller GPU'ya sığar; 7B modeller kısmen CPU'da çalışır ve yavaşlar.

## Hibrit mimari: bulut model (Gemini) ve web desteği

Yerel küçük modeller 4 GB ekran kartında ya yavaş (gemma3:4b, %54 CPU'da) ya da düşük kaliteli
(qwen2.5:3b) kaldığı için dil modeli sağlayıcısı seçilebilir hâle getirildi:

| `SA_LLM_PROVIDER` | Model | Artı | Eksi |
|---|---|---|---|
| `gemini` | Google Gemini (3.5 Flash-Lite) | Birkaç saniyede yanıt, iyi Türkçe, Google arama | Sorular ve ilgili PDF parçaları Google'a gider; kota sınırlı |
| `ollama` | Yerel (qwen/gemma) | Tamamen yerel ve gizli, internetsiz | Donanıma bağlı: yavaş veya düşük kalite |

Gemini kurulumu (anahtar: <https://aistudio.google.com/apikey>):

```powershell
.\scripts\gemini_kur.ps1
```

Betik anahtarı `backend\.env` dosyasına yazar (git'e gönderilmez) ve `scripts\gemini_test.py` ile
bağlantıyı, kullanılabilir model adlarını ve web aramasını test eder. Embedding (arama) modeli her iki
durumda da yereldir (bge-m3, CPU); PDF'ler yeniden işlenmez.

**Web desteği:** Kavram sorularında ders materyali web kaynaklarıyla desteklenir (önce Gemini + Google
arama, kota yoksa Türkçe Vikipedi). Ders materyali önceliklidir; konu materyalde yoksa yanıt bunu açıkça
belirtir. Problem çözümünde web kullanılmaz, çünkü web'de hazır çözüm bulunabilir (cevap sızıntısı).
Öğretim elemanı ders ayarlarından web desteğini kapatabilir. Web kaynakları yanıtın altında bağlantı
olarak gösterilir.
