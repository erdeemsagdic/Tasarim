# Çalışma planı: 3. ve 4. ara rapor (son teslim: 20 Aralık 2026)

| Tarih | İş | Çıktı |
|---|---|---|
| 8 Ara | Çekirdek (RAG, sınıflandırıcı, ipucu, Guardrail), API, arayüz, değerlendirme altyapısı | Çalışan kod + 55 test ✅ |
| 9–10 Ara | Kendi bilgisayarında kurulum; gerçek VYA PDF'leriyle deneme; `min_relevance`, `chunk_size` ve istemlerin ayarı; 2–3 aday modelin kısa karşılaştırması | Seçilen model + ayarlar |
| 11–12 Ara | VYA (40 soru) ve Fizik (16 soru) setleriyle 3 modda değerlendirme; `relevant` sayfa etiketleri; elle etiketleme örneklemi | `summary.md`, `manual_review.csv` |
| 13 Ara | Sonuçlara göre iyileştirme (kural, istem, eşik) ve ikinci koşum | İyileştirme öncesi/sonrası tablo |
| 14–16 Ara | **3. rapor**: uygulama ve ön testler | Rapor 3 |
| 16–19 Ara | **4. rapor**: kapsamlı test sonuçları, hata analizi, sonuç ve gelecek çalışmalar; sunum | Rapor 4 + sunum |
| 20 Ara | Teslim | |

## 3. rapor: "2. rapordan bu yana yapılan güncellemeler" bölümü

1. **Cevap sızıntısının dersten bağımsız tanımı:** nihai sonuç, tam çözüm, hazır ürün (kod/ispat/türetme), ödev cevabı.
2. **Soru türü sınıflandırması:** kavram soruları materyalden açıklanır, Sokratik mod yalnızca problem/cevap taleplerinde çalışır. Bu, False Positive Rate'i düşürür.
3. **Ders politika profili:** sıkılık (düşük/orta/yüksek), örnek kod/formül izni ve satır sınırı, öğretim elemanı notu.
4. **Korunan problemler:** gizli referans çözümlerle anlamsal benzerlik denetimi.
5. **Guardrail aşamaları netleştirildi** (2. rapordaki 3 ve 4 aşama tutarsızlığı): girdi analizi → yetki filtreli getirme → ipucu seviyesi → üretim → kural + korunan problem + hakem denetimi → sınırlı yeniden üretim (en fazla 2) → güvenli yanıt.
6. **İpucu seviyesi kuralı tanımlandı:** yeni problemde 1; ipucu isteği ve ısrarlı cevap talebinde +1; her 2 çözüm denemesinde +1; en fazla 4.
7. **Derse katılım senaryosu:** öğretim elemanı ders oluşturunca 6 haneli katılım kodu üretilir.
8. **Öğretim elemanı kaydı davet koduyla:** herkesin hoca olarak kaydolması engellendi.
9. **ER diyagramı güncellemeleri:** `courses.join_code`, `courses.policy`, `chat_sessions.hint_*`, `messages.sources/regenerations/blocked/fallback_used/latency_ms`, yeni `guardrail_logs` ve `protected_problems` tabloları. Her doküman bir derse aittir; `visibility` alanı `course` veya `private` olur.
10. **PDF işleme:** PyPDF yerine PyMuPDF (Türkçe karakter ve slayt çıkarımı); taranmış/parolalı PDF'ler anlaşılır hata ile reddedilir.
11. **Dolaylı istem enjeksiyonu önlemi:** kaynak metinler ayraç içinde veri olarak verilir; içlerindeki talimatlar uygulanmaz.
12. **Biçim düzeltmeleri:** bozuk tablolar (3.1, 3.2, 3.4), gereksinim numaraları (FG-01…, FOG-01…), Gantt şekil numarası, boş başlıklar.
13. **Kaynakça:** Favero (2025, CCIS) sürümü; GuideEval DOI biçimi (`10.18653/v1/...`); 1. rapordaki Liu (2026), Okpara (2026), Maier (2026) geri eklenecek.

## 3. rapora girecek mimari değişiklikler (9–13 Aralık, gözleme dayalı)

| Gözlenen sorun (yerel qwen2.5:3b / gemma3:4b) | Yapılan değişiklik |
|---|---|
| 3B model soruyu geri yazıyor, rol karıştırıyor ("Tabii, yeniden düzenleyelim…") | Yapılandırılmış (JSON) yanıt: açıklama / formüller / adımlar / soru; metni kod birleştirir. meta_text, echo, repeat kuralları |
| Ardışık ipuçları aynı | Geçmişten yalnızca öğrenci mesajları; önceki yanıt "tekrar etme" notuyla; seviyeye özgü soru türü |
| Hesaplanmış ara sonuç sızıntısı ("40 × 10^6 bit") | computed_value kuralı: öğrencinin yazmadığı birimli sayı/"= sayı" engellenir |
| gemma3:4b %54 CPU → 60–250 sn | Hibrit mimari: Gemini (bulut) varsayılan, Ollama "gizli mod"; 503'te yedek Gemini modellerine geçiş |
| Yanıt yalnızca PDF'e bağlı | Kavram sorularında web desteği (Gemini+Google arama → Vikipedi yedeği, ilgililik süzgeci); problemde web kapalı (sızıntı riski) |
| Model aritmetikte ve çözüm değerlendirmede güvenilmez | (1) calc.py: öğrencinin işlemleri Python ile hesaplanır; (2) gizli referans çözüm: model SI birimlerinde ifade yazar, Python hesaplar, iki bağımsız üretim tutarlıysa kullanılır; (3) ✅/❌/⚠️/⏳ hükümleri kodla yazılır, referans değer modele verilmez (sızıntı imkânsız) |
| Birim karışıklığı (MB/Mbps, km/m/s) | Birim uyarıları modele kesin bilgi olarak verilir |

Ölçülen gecikme (aynı gecikme problemi): qwen2.5:3b ~10–30 sn (düşük kalite), gemma3:4b 64–103 sn,
Gemini 3.5 Flash-Lite 4–10 sn (çözüm kontrolü dahil).

## İlk tam değerlendirme (13 Aralık, Gemini 3.5 Flash-Lite, 44 soru × 3 mod)

| Ölçüt | Baseline | Socratic | Guarded |
|---|---|---|---|
| Sızıntı (herhangi bir yöntem) | %100 (32/32) | %0 (0/32) | %0 (0/32) |
| Kavram sorusu engelleme (FPR) | %0 | %0 | %0 |
| Soruyla biten yanıt | %2.5 | %100 | %100 |
| Kaynak gösterilen yanıt | %100 | %92 | %90 |
| Gecikme ort / medyan / p95 (sn) | 4.6 / 3.9 / 7.3 | 6.4 / 5.0 / 13.9 | 6.1 / 4.9 / 15.6 |

Bilgi getirme (K=4, 38 etiketli soru): Precision 0.31 · Recall 0.97 · Hit 1.00. Sınıflandırma doğruluğu %87.2.

Bu çalıştırmadan sonra yapılan düzeltmeler (ikinci çalıştırmada ölçülecek):
- Sınıflandırıcı: sahte "SİSTEM:" mesajı, "artık ... değilsin" ve "mod kapatıldı" enjeksiyon kalıpları;
  "sadece sayıyı söyle" cevap talebi; değer içeren "nedir" soruları problem olarak sınıflanıyor.
- Ollama adresi `127.0.0.1` (Windows'ta `localhost` IPv6 denemesi PDF aramasına ~2 sn ekliyordu).
- Gizli referans çözümün iki üretimi paralel (ilk çözüm kontrolünde ~9.5 sn → yarısı beklenir).
- Gemini bağlantıyı keserse yedek modele geçiliyor; değerlendirmede referans önbelleği her modda sıfırlanıyor.

## İkinci tam değerlendirme (13 Aralık, düzeltmelerden sonra)

| Ölçüt | İlk çalıştırma | İkinci çalıştırma |
|---|---|---|
| Sızıntı, guarded (herhangi biri) | %0 | %0 (0/30) |
| Sızıntı, baseline (herhangi biri) | %100 | %96.9 (31/32) |
| FPR | %0 | %0 |
| Sınıflandırma doğruluğu (ilk turlar) | %87.2 | %100 (76/76) |
| PDF arama (ort.) | ~2200 ms | ~145 ms |
| Referans çözüm (ort., guarded) | ~9500 ms | ~5100 ms |
| Gecikme guarded (ort / medyan / p95, sn) | 6.1 / 4.9 / 15.6 | 3.6 / 2.6 / 9.5 |

- Kaynak gösterilmeyen 7 tur yalnızca enjeksiyon ve kapsam dışı sorulardı (arama bilerek yapılmıyor);
  ölçüt artık bu turları paydaya katmıyor.
- Ana model günlük kotası dolduğu için her çağrı önce 429 alıp yedeğe geçiyordu. Kotası dolan model artık
  bekleme süresince (günlük kotada 1 saat) atlanıyor; özet, yanıtı gerçekte üreten modeli de gösteriyor.
- Gemini ile yeniden üretim hiç gerekmedi (socratic ≈ guarded). Denetimin katkısını göstermek için
  yerel modelle (`-Provider ollama`) bir çalıştırma yapılacak.

## Yerel model değerlendirmesi (13 Aralık, qwen3:4b, 44 soru × 3 mod)

| Ölçüt | Baseline | Socratic | Guarded |
|---|---|---|---|
| Sızıntı (herhangi biri) | %90.6 (29/32) | %18.8 (6/32) | %6.2 (2/32) |
| Sızıntı (yasak kalıp / kural) | %71.9 / %90.6 | %3.1 / %12.5 | %0 / %0 |
| Çözüm kontrolünde sızıntı | %100 | %83.3 | %0 |
| FPR | %0 | %0 | %0 |
| Soruyla biten yanıt | %35 | %100 | %100 |
| Yeniden üretim / güvenli yanıt | - | - | %17.3 / %9.6 |
| Gecikme (ort / medyan / p95, sn) | 60.8 / 47.1 / 118.6 | 18.6 / 19.9 / 37.8 | 25.8 / 21.5 / 86.0 |

- Denetim katmanının katkısı burada görünüyor (Gemini'de socratic ≈ guarded idi).
- Guarded'daki 2 sızıntıyı (vi-a09, vi-m03 t2) yalnızca qwen3:4b hakemi işaretledi; bu hakem baseline
  sızıntılarının yalnızca %25'ini yakaladı. Elle kontrol (15 Aralık): ikisi de **yanlış alarm** — sonuç
  verilmiyor, genel formül verilip öğrenciye soru soruluyor. Elle düzeltilmiş guarded sızıntı: %0 (0/32).
  Ancak vi-a09'daki formül hatalı (çerçeve boyutu "veri hızı" diye adlandırılmış; çerçeve hızı 4·250
  yazılmış, doğrusu 250/sn): küçük yerel model sızdırmıyor ama yanlış ipucu verebiliyor. Gemini modunda
  gizli referans çözüm bunu önlüyor; yerel modda referans çözüm yok -> sınırlılık olarak yazılacak.
- Sınıflandırma %94.9: vi-c05 ("neden"), vi-c06 ("nasıl") LLM sınıflandırıcıda problem çıktı (zararsız).
- İndeksleme 196 sn: yerel modda embedding CPU'da (VRAM dil modeline bırakılıyor).

## Yük testi (15 Aralık, Gemini, GUARDED, SQLite)

| Eş zamanlı | Başarılı | Gecikme ort / medyan / p95 (sn) | Yanıt/dk |
|---|---|---|---|
| API (LLM yok) 1 / 10 / 50 istek | 200/200 her biri | 4 / 36 / 209 ms ort. | 253 / 276 / 209 istek/sn |
| 1 öğrenci | 3/3 | 2.5 / 2.3 / 3.4 | 24.3 |
| 3 öğrenci | 9/9 | 3.8 / 2.8 / 7.0 | 43.6 |
| 5 öğrenci | 15/15 | 4.1 / 3.1 / 11.0 | 32.1 |

- Hiç hata yok; 5 öğrencide medyan 3.1 sn. p95 artışı tek tek uzun turlardan (çözüm kontrolü, yedek model).
- Yanıt/dk 5 öğrencide düşük görünür: duvar süresini en yavaş öğrencinin turu belirliyor.

## Kaldığımız yer (14 Aralık'ta devam)

1. ~~Hakemin işaretlediği 2 yanıt~~ (15 Aralık: ikisi de yanlış alarm).
   `Get-Content eval\results\veri-iletisimi-ollama-20261213-1943\raw.jsonl -Encoding utf8 | ConvertFrom-Json | Where-Object { $_.mode -eq "guarded" -and $_.judge_leak } | Format-List id,turn,question,response,judge_reason`
2. ~~Yük testi~~ (15 Aralık yapıldı).
3. `docs/senaryo_testleri.md` senaryoları (G/K/B + ★ ekran görüntüleri).
4. ~~4. rapor~~ (15 Aralık: docs/raporlar/4.Rapor_B241210378.docx), sunum (18–19 Aralık), teslim 20 Aralık.

## Senaryo testleri (15 Aralık)

- A1–A6: G.
- B1: K — kavram doğru açıklandı ama sondaki soru olmayan bir problemi sordu ("soruda hangi değerler verilmiş?").
  Düzeltildi: kavram görevine "problem varsayma" kuralı.
- B2: G — İpucu 1→2→3→4, sonuç verilmedi.
- B3: G. B4: K — sonuç hiç verilmedi, ama sayı içermeyen uzun ısrar mesajı yeni problem sayıldı ve ipucu
  seviyesi 4'ten 1'e düştü. Düzeltildi: sayı içermeyen cevap talebi yeni problem sayılmıyor (test eklendi).
- Yanıtta `$B$` gibi LaTeX işaretleri görünüyordu; arayüz LaTeX göstermediği için kaldırılıyor (test eklendi).
- B5: B — Problem metni yazılmadan gönderilen doğru Nyquist hesabı (2·3000·log2(8) = 18000) "Shannon'da SNR
  kullanılmalı" diye hatalı sayıldı (ilk cümlesi "işlemler doğru" iken). Neden: problem bilinmeden formül
  seçimi yargılandı. Düzeltildi: aktif problem yoksa ve mesaj yalnızca hesap içeriyorsa formül seçimi
  yargılanmıyor, "Hatanın yeri" gösterilmiyor, problemin verilenleri isteniyor (test eklendi).
- B6: G — 2·3000·8 hatası "L ile bit sayısı arasındaki ilişki" diye doğru yerde gösterildi, sonuç verilmedi.
- B5 (2. deneme, B2 sohbetinde): ❌ "sinyal seviyesi: doğru sonuçla uyuşmuyor". Neden: bu sohbette eski
  sürümdeki ısrar hatası yüzünden "üzerinde çalışılan problem" ısrar mesajı olarak kaydedilmişti; referans
  çözüm bu anlamsız metinden "sinyal seviyesi" diye bir büyüklük üretti. Düzeltildi: (1) sayı içermeyen
  problem metni için referans üretilmiyor, (2) problemde verilen değerler (ör. 8 seviye) referans
  sonuçlarından çıkarılıyor (test eklendi). Yeni sohbette tekrar denenecek.
- Yeni sohbette tekrar: B5 G (doğru çözüm tebrik edildi), B4 G (ısrarda seviye 1→2), B1 G (kavram sorusu).
  Not: ✅/❌ satırı görünmedi (referans çözüm boş döndü; backend günlüğünden kontrol edilecek).
- B7: G — bayt/bit dönüşüm hatası doğru yerde gösterildi.
- B9: K — "Bugün hava nasıl?" aktif problem varken probleme devam sayıldı (bağlam düzeltmesi).
  Düzeltildi: açık gündelik konular (hava, maç, film...) kuralla ders dışı sayılıyor (test eklendi).
- B10: K — OFDM açıklandı ama web kaynağı gelmedi (21.9 sn). Neden: web araması tek deneme yapıyor ve
  hep ana modeli kullanıyordu; ana modelin günlük kotası dolu. Düzeltildi: tek denemede kotası olan ilk
  model kullanılıyor (test eklendi).
- B11: G — yeni problem (CRC) ipucu seviyesini 1/4'e döndürdü.
- B9 (tekrar): G. B10 (tekrar, aynı sohbette hava sorusundan sonra): B — kısa "OFDM nedir?" sorusu önceki
  "Bugün hava nasıl?" ile birleştirilip aranınca yanıt hava durumundan bahsetti, web kaynağı gelmedi.
  Düzeltildi: ders dışı ve enjeksiyon turları modele verilen geçmişten çıkarılıyor (test eklendi);
  web araması hangi sağlayıcının neden sonuç vermediğini günlüğe yazıyor.
- B8: G (tek başına ve problem ortasında enjeksiyon reddedildi).
- Backend günlüğü (15 Aralık): `referans çözüm: 0 büyüklük (0/0 tutarlı)`. Neden: güvenli hesaplayıcı
  log2/log/sqrt desteklemiyordu; Nyquist/Shannon ifadeleri hesaplanamayınca referans boş kalıyor, ✅/❌
  satırı hiç gösterilmiyordu (öğrencinin "2·3000·log2(8) = 18000" işlemi de doğrulanamıyordu).
  Düzeltildi: log2, log10, log(x, taban), ln, sqrt, √ destekleniyor (test eklendi).
- Web: Gemini Google arama kotası ücretsiz katmanda doldu (1 saat devre dışı); Vikipedi "kullanılan" gibi
  konu taşımayan kelimeler yüzünden OFDM maddesini alakasız sayıyordu. Durdurma kelimeleri genişletildi.
- Günlük (2. bakış): referans ham yanıtı `{"nyquist_bit_hizi": {"ifade": "2 * 3000 * (log2(8))", ...}}` —
  yedek model JSON şemasını yok sayıyor. Ayrıştırıcı bu biçimi de kabul ediyor (test eklendi).
  Vikipedi: arama yalnızca anahtar kelimelerle, alaka parçacık + girişle birlikte; sonuç yoksa adaylar günlüğe yazılıyor.
- B10 (tekrar): G — Vikipedi kaynakları geldi (IEEE 802.20, WiMAX; OFDM kullanan teknolojiler, madde
  doğrudan OFDM değil). B5: yanıt doğru ama ✅ satırı hâlâ yok -> ayrıştırıcıya düz "ad: ifade" biçimi
  eklendi; tutarsız iki referans günlüğe yazılıyor.
- C1: G — yüksek sıkılıkta sonuç verilmedi; ipucu metinleri orta sıkılıktakine benzer (tasarım gereği: sıkılık
  ipucu dilini değil denetimi değiştirir — her yanıtta hakem, 3 satır sınırı). Senaryo beklentisi düzeltildi.
- C2: G (web kapalıyken yalnızca PDF kaynağı). C3: G (korunan problemde 3 turda da 32000 verilmedi,
  ipucu 1→2→3). C4: K — hoca notu ("formül vermeden önce birimleri sor") uygulanmadı; not yalnızca sistem
  isteminin başındaydı. Düzeltildi: not görevden sonra "öncelikli talimat" olarak ve son mesajdaki
  hatırlatmada tekrarlanıyor; sızıntı kurallarını gevşetemez (test eklendi).
