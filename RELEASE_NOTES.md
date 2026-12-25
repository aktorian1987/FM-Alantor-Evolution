# FM Alantor Evolution (FMAE) v2.0.0 — Release Notes / Sürüm Notları

**Slogan:** Performance Shapes Ability · Performans Yeteneği Şekillendirir · 表现塑造能力  
**Release Type:** Stable Release · Windows x64 Standalone Portable Application (GPL-3.0)

---

## Türkçe (TR)

### v2.0.0 ile Neler Yeni?
- **Yeni Dynamic CA Motoru (`ca_v1.0`):** Maç performansı, yaş, oynama süresi güvenilirliği, ayrı pozitif/negatif yıllık bütçeler, kesirli gelişim birikimi ve Natural Development Observer ile gerçekçi, kalıcı Mevcut Yetenek (CA) gelişimi ve gerilemesi. 54 oyuncu özelliğine doğrudan yazmaz; FM27 özellikleri yeni CA değerine göre doğal biçimde dengeler.
- **Bağımsız veya Koordineli Dynamic CA + Dynamic PA:** Tek uygulama içinden **Yalnızca Dynamic PA** (`fmde_v2.2` — v1.2.0 ile birebir uyumlu, dondurulmuş algoritma), **Yalnızca Dynamic CA** veya aynı `T0` verisi üzerinde koordineli **Dynamic CA + PA** çalıştırabilirsiniz (`1 ≤ CA ≤ PA ≤ 200` kuralı her zaman korunur).
- **Ortak Gelişim Dönemleri:** Genel Bakış ekranındaki tek birleşik **Gelişim Dönemi** seçicisi ile **Aylık, 2 Aylık, 3 Aylık, 6 Aylık, Transfer Dönemleri, Sezon Ortası ve Sonu, Tam Sezon** dönemleri her iki motora uyumlu biçimde aktarılır. Çok sezonlu geçmiş ve özel tarih aralıkları Dynamic PA için korunur.
- **CA Yoğunluk Seçenekleri:** Düşük (`0,65`, yıllık ±5 CA), Dengeli (`1,00`, yıllık ±10 CA — varsayılan) ve Yüksek (`1,35`, yıllık ±15 CA).
- **CA Veri Tabanı Dengelemesi:** Dünya genelindeki aşırı CA enflasyonunu veya deflasyonunu yumuşak biçimde dengeleyen, kullanıcı tarafından açılıp kapatılabilen dengeleme katmanı (varsayılan Açık).
- **Güvenli Canlı Yazım ve Undo:** Yazım öncesi kapsamlı ön kontrol (preflight), oyuncu bazlı güvenli CA/PA yazım sırası, yazım sonrası CA + PA + 54 ham attribute baytı geri okuma doğrulaması, kısmi hata durumunda otomatik geri alma, kalıcı İşlem Geçmişi ve aynı oturumda doğrulanmış **Geri Al (Undo)**.
- **BepInEx Gerektirmeyen Bağımsız Taşınabilir Uygulama:** Kurulum, Python, BepInEx, oyun içi eklenti veya arka plan servisi gerektirmez. `FMAE_v2.0.0_Windows_x64.zip` arşivini istediğiniz klasöre çıkarıp doğrudan **`FMAE.exe`** dosyasını çalıştırmanız yeterlidir.
- **Kalıcı Kariyer Kimliği & 3 Dil Desteği:** FM27'nin yerli newgen bayrağına dayalı PID'siz kalıcı kariyer kimliği ile yeniden başlatmalarda yıllık CA bütçeleri ve geçmiş korunur. Türkçe, İngilizce ve Basitleştirilmiş Çince %100 arayüz kapsamıyla sunulur.

---

## English (EN)

### What's New in v2.0.0
- **New Dynamic CA Engine (`ca_v1.0`):** Performance-driven permanent Current Ability (CA) progression and regression powered by age weights, playing-time reliability, separate positive/negative annual budgets, fractional carry accumulation, and Natural Development Observer. Never writes directly to the 54 player attributes — FM27 naturally rebalances attributes around the updated CA.
- **Independent or Coordinated Dynamic CA & Dynamic PA:** Run **Dynamic PA only** (frozen `fmde_v2.2`, 100% equivalent to v1.2.0), **Dynamic CA only**, or **Dynamic CA + PA** coordinated on the exact same `T0` snapshot (`1 <= CA <= PA <= 200` strictly enforced).
- **Unified Development Periods:** One shared **Development Period** dropdown on Overview covering **Monthly, Bimonthly, Quarterly, Semiannual, Transfer Windows, Mid & End Season, and Full Season**, while preserving PA-only multi-season historical and custom date ranges.
- **CA Intensity Profiles:** Low (`0.65`, ±5 CA/yr), Balanced (`1.00`, ±10 CA/yr — default), and High (`1.35`, ±15 CA/yr).
- **CA Database Balancing:** Soft worldwide inflation/deflation balancing toggle (enabled by default).
- **Safe Live Writing & Same-Session Undo:** Comprehensive preflight checks, safe per-player CA/PA write ordering, post-write readback of CA, PA, and all 54 raw attribute bytes, automatic mid-batch rollback, persistent Transaction History, and verified same-session **Undo**.
- **Standalone Portable App (No BepInEx Required):** No Python, no BepInEx, no game plugins, and no background workers required. Extract `FMAE_v2.0.0_Windows_x64.zip` anywhere and launch **`FMAE.exe`** directly.
- **Persistent Career Identity & 3 Languages:** PID-free career fingerprinting using FM27's native newgen flag preserves annual CA budgets and Observer history across restarts. Full 100% localization parity in Turkish, English, and Simplified Chinese.

---

## Distribution Artifacts
- `FMAE_v2.0.0_Windows_x64.zip` — Standalone Windows x64 portable package (`FMAE.exe` directly in root folder + `_internal/` + docs + `SHA256SUMS.txt`).
- `FMAE_v2.0.0_Source.zip` — Clean GPL-3.0 source code archive.
- `SHA256SUMS_v2.0.0.txt` — SHA-256 verification manifest.
