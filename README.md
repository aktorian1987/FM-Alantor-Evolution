<p align="center">
  <img src="assets/fmae_banner.png?v=2" alt="FM Alantor Evolution Banner" width="760">
</p>

<p align="center">
  <img src="assets/alantor_shield.svg" alt="Alantor Shield Logo" width="84">
</p>

<h1 align="center">FM Alantor Evolution (FMAE) v1.0.2</h1>

<p align="center">
  <strong>Performance Shapes Potential</strong> &nbsp;•&nbsp; <strong>Performans Potansiyeli Şekillendirir</strong>
</p>

<p align="center">
  Dynamic player potential evolution for <strong>Football Manager 27</strong>.<br>
  Free, open-source, offline Windows desktop tool — updates <strong>Potential Ability (PA)</strong> live without touching <strong>CA</strong> or player attributes.
</p>

---

## English Overview

**FM Alantor Evolution (FMAE)** is a free, open-source, offline Windows desktop application developed by **Cem Alantor** for **Football Manager 27**. It evaluates worldwide player performances, youth/reserve progression, substitute impact, and playing activity to dynamically update **Potential Ability (PA)** directly in your active career.

### Key Features
- **Dynamic PA Evolution:** Updates Potential Ability (`PA`) only. Current Ability (`CA`) and all 54 technical, mental, physical, and goalkeeping attributes are never modified, preserving Football Manager's natural player development.
- **100% Live & Stateless:** Automatically connects to your running FM27 session. No `.fm` save file selection, no background service, no snapshot database, and no game injection or plugins.
- **Worldwide Coverage:** Evaluates all accessible players across your entire loaded career world.
- **12 User-Controlled Development Packages:** From **1 Month (±1 PA)** and **Half Season (±6 PA)** to **Full Season (±12 PA)**, **2–5 Years (±24 to ±60 PA)**, **Custom Date Range**, and **All Accessible History**.
- **Calibrated `fmde_v2.0` Algorithm:** `ReconcileRampStep = 0.05`, `Deadband = 0.08`, `SeasonCap = ±12`, potential breakthrough (`20%`), substitute performance (`50%`), dynamic non-competitive weighting (`5%–40%`), calibrated activity (`-1 PA/year` max with `60%` injury relief), and `RollSeason`.
- **Pre/Post Write Safety Verification:** Full preview before applying, per-player user exclusion checkboxes, automatic session/date/UID/CA/PA verification, and automatic write lock on unsupported builds.
- **Bilingual UI (TR / EN):** Instant Turkish and English switching with the Alantor Red-Black theme.
- **100% Local & Free:** No internet connection, no telemetry, no accounts, no paid APIs.

### Supported FM27 Versions (Epic Games)

| Platform | Verified Versions | Status |
|---|---|---|
| **Epic Games** | `27.2.0`, `27.2.1` | Fully Supported (Live Read & PA Write) |
| Steam / Game Pass / Other | Not yet verified | Live PA write is automatically disabled for safety |

### Quick Start (EN)
1. **Back up your save** inside Football Manager 27 before applying PA updates.
2. Download and extract **`FMAE_v1.0.2_Windows_x64.zip`** and run **`FMAE.exe`** (no Python required).
3. Launch FM27 and load your career — FMAE connects automatically.
4. Select a **Development Package** and click **Start Live Analysis (Read-Only)**.
5. Review the preview across **Overview**, **Players**, and **Reports** (exclude individual players if desired).
6. Click **Apply to Live Game** and confirm.
7. Save your career normally inside FM27.

Full English guide: [USER_GUIDE_EN.md](USER_GUIDE_EN.md)

---

## Türkçe Tanıtım

**FM Alantor Evolution (FMAE)**, **Cem Alantor** tarafından **Football Manager 27** için geliştirilmiş ücretsiz, açık kaynaklı ve çevrimdışı bir Windows masaüstü uygulamasıdır. Dünya genelindeki futbolcuların gerçek saha performanslarına, altyapı/rezerv gelişimine, yedek oyuncu katkısına ve aktiflik durumuna göre **Potential Ability (PA)** değerlerini aktif kariyerinizde dinamik olarak günceller.

### Temel Özellikler
- **Dinamik PA Güncellemesi:** Mevcut Yetenek (**CA**) ve 54 oyuncu özelliği kesinlikle değiştirilmez; Football Manager'ın doğal gelişim mekanizması korunur.
- **Canlı ve Durumsuz Çalışma:** Çalışan FM27 oturumuna otomatik bağlanır. `.fm` dosyası seçimi, arka plan servisi, snapshot veritabanı veya oyun eklentisi gerekmez.
- **Dünya Geneli Kapsam:** Kariyerdeki tüm erişilebilir oyuncuları değerlendirir.
- **12 Bağımsız Gelişim Paketi:** `1 Ay (±1 PA)`, `Yarım Sezon (±6 PA)`, `Tam Sezon (±12 PA)`, `2–5 Yıl (±24 – ±60 PA)`, `Özel Tarih Aralığı` ve `Tüm Erişilebilir Geçmiş`.
- **Güvenli Yazma Doğrulaması:** Uygulama öncesi tam önizleme, oyuncu bazlı hariç tutma, oturum/tarih/UID/CA/PA ön ve son doğrulaması, desteklenmeyen sürümlerde otomatik yazma kilidi.
- **Türkçe / İngilizce Arayüz:** Kırmızı-siyah Alantor teması ve anlık dil değişimi.

### Hızlı Başlangıç (TR)
1. PA güncellemesi uygulamadan önce **FM27 içinde oyun kaydınızı yedekleyin**.
2. **`FMAE_v1.0.2_Windows_x64.zip`** dosyasını çıkartın ve **`FMAE.exe`** uygulamasını çalıştırın (Python kurulumu gerekmez).
3. FM27'yi açıp kariyerinizi yükleyin — FMAE otomatik bağlanır.
4. Bir **Gelişim Paketi** seçip **Canlı Analizi Başlat (Salt-Okunur)** butonuna basın.
5. **Genel Bakış**, **Oyuncular** ve **Raporlar** sekmelerinden önizlemeyi inceleyin.
6. **Canlı Oyuna Uygula** butonuna basıp onaylayın.
7. Değişikliklerin kalıcı olması için **FM27 içinde kariyerinizi normal şekilde kaydedin**.

Detaylı Türkçe kılavuz: [USER_GUIDE_TR.md](USER_GUIDE_TR.md)

---

## Screenshots / Ekran Görüntüleri

### Overview / Genel Bakış
![Overview](docs/screenshots/fmae_overview.png)

### Players Table & Breakdown / Oyuncular Tablosu
![Players](docs/screenshots/fmae_players.png)

### PA Distribution & Live Apply / PA Dağılımı ve Canlı Uygulama
![Distribution and Apply](docs/screenshots/fmae_apply.png)

---

## Known Limitations / Bilinen Kısıtlamalar
- Currently verified on **Epic Games FM27 27.2.0 and 27.2.1** only. Steam, Game Pass, and future FM27 patches are not yet verified; unsupported builds automatically disable live writing.
- Official youth/reserve matches and friendlies sharing the `non_competitive` bucket cannot always be separated 100% in live memory; FMAE applies a conservative dynamic `5%–40%` match-credit weight.
- Players lacking reliable league or activity data are safely excluded rather than given speculative PA edits.

---

## Source Code, License & Legal Notice / Kaynak Kodu, Lisans ve Yasal Uyarı
- **License:** Distributed free and open-source under the **GNU General Public License v3.0 (GPL-3.0)** — see [LICENSE](LICENSE).
- **Third-Party Notices & Credits:** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [CREDITS.md](CREDITS.md).
- **Corresponding Source:** Provided in this repository and as `FMAE_v1.0.2_Source.zip` in the release assets.
- **Disclaimer:** FM Alantor Evolution is an independent, unofficial community project developed by **Cem Alantor**. It is not affiliated with, endorsed by, or sponsored by Sports Interactive or SEGA. Football Manager is a registered trademark of Sports Interactive Limited / SEGA.
