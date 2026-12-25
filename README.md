<p align="center">
  <img src="docs/marketing/FMAE_v200_GitHub_Banner.png" alt="FM Alantor Evolution v2.0.0 — Beyond Potential. Performance Shapes Ability." width="100%">
</p>

<h1 align="center">FM Alantor Evolution (FMAE) v2.0.0</h1>

<p align="center">
  <strong>Beyond Potential. Performance Shapes Ability.</strong> &nbsp;•&nbsp; <strong>Performans Yeteneği Şekillendirir</strong> &nbsp;•&nbsp; <strong>表现塑造能力</strong>
</p>

<p align="center">
  Dynamic <strong>CA</strong> &amp; <strong>PA</strong> evolution for <strong>Football Manager 27</strong>.<br>
  Free, open-source, offline standalone Windows portable application — user-controlled manual evolution with Player Discovery, Evolution Insights, Transaction History, and Safe Undo. No BepInEx or game plugins required.
</p>

---

**v2.0.0 Stable Release · Dynamic CA (`ca_v1.0`) + Frozen Dynamic PA (`fmde_v2.2`)**

See [USER_GUIDE.md](USER_GUIDE.md) (TR / EN / 简体中文), [CHANGELOG.md](CHANGELOG.md), and [RELEASE_NOTES.md](RELEASE_NOTES.md).

## What's New in v2.0.0
- **Standalone Manual Evolution Architecture:** Zero BepInEx, zero in-game plugins, zero background workers — launch `FMAE.exe` whenever you want, choose your engines and development period, review every proposed change, and apply with explicit confirmation.
- **Dynamic CA + Dynamic PA + Coordinated CA+PA:** Run **Dynamic PA only**, **Dynamic CA only**, or **Dynamic CA + PA** together on the same `T0` snapshot. Attributes (54 raw bytes) are never directly written — FM27 naturally rebalances attributes around the updated CA.
- **Unified Development Period Selector:** One shared period selector (`Monthly`, `Bimonthly`, `Quarterly`, `Semiannual`, `Transfer Windows`, `Mid & End Season`, `Full Season`, plus PA-only multi-season & custom date ranges) cleanly mapped to both engines without altering CA or PA algorithms.
- **Persistent Native-Newgen Career Identity:** PID-free career fingerprinting using FM27's verified native newgen flag preserves CA annual budgets, Observer baselines, and duplicate-period protection across FM27 restarts, Save As, and old-save reloads.
- **Safe Live Writer & Same-Session Undo:** Preflight verification, readback of CA/PA/54 attribute bytes, automatic rollback, persistent Transaction History, and verified same-session Undo.
- **Zero Python Required:** Portable Windows x64 package — extract anywhere and run `FMAE.exe`.

### Visual Feature Showcase

#### Dynamic Current Ability (`ca_v1.0`)
<p align="center">
  <img src="docs/marketing/FMAE_v200_Feature_Dynamic_CA.png" alt="Dynamic Current Ability — Performance Changes Everything" width="100%">
</p>

#### Dynamic Potential Ability (`fmde_v2.2`)
<p align="center">
  <img src="docs/marketing/FMAE_v200_Feature_Dynamic_PA.png" alt="Dynamic Potential Ability — Potential Is No Longer Fixed" width="100%">
</p>

#### Unified CA + PA Evolution System
<p align="center">
  <img src="docs/marketing/FMAE_v200_Feature_Unified_CA_PA.png" alt="Two Engines. One Evolution System. Total User Control." width="100%">
</p>

## English Overview

**FM Alantor Evolution (FMAE)** is a free, open-source, offline Windows desktop application developed by **Cem Alantor** for **Football Manager 27**. It evaluates worldwide player performances, youth/reserve progression, substitute impact, and playing activity to dynamically update **Potential Ability (PA)** directly in your active career.

### Key Features
- **Dynamic PA Evolution:** Updates Potential Ability (`PA`) only. Current Ability (`CA`) and all 54 technical, mental, physical, and goalkeeping attributes are never modified, preserving Football Manager's natural player development.
- **100% Live & Stateless:** Automatically connects to your running FM27 session. No `.fm` save file selection, no background service, no snapshot database, and no game injection or plugins.
- **Worldwide Coverage:** Evaluates all accessible players across your entire loaded career world.
- **12 User-Controlled Development Packages:** From **1 Month (±1 PA)** and **Half Season (±6 PA)** to **Full Season (±12 PA)**, **2–5 Years (±24 to ±60 PA)**, **Custom Date Range**, and **All Accessible History**.
- **Frozen `fmde_v2.2` Algorithm:** `ReconcileRampStep = 0.05`, `Deadband = 0.08`, `SeasonCap = ±12`, continuous symmetric **Playing Time Reliability** (`250 min → 25%`, `1,800+ min → 100%`), **Historical Injury Coverage Protection** (no unfair inactivity penalties on uncovered past seasons), **Gain-First Protective PA Balance** (preserves every positive PA gain verbatim; scales down excess losses only when `0 < G < L`), potential breakthrough (`20%`), substitute performance (`min(50%, reliability)`), dynamic non-competitive weighting (`5%–40%`), calibrated activity (`-1 PA/year` max with `60%` injury relief), and reliability-aware `RollSeason`.
- **Global Analysis Tab (5 Sub-Views):** Interactive worldwide CA/PA Overview (horizontal 100% stacked change ratio, gained/lost comparison, Protective Balance transparency card), Potential Distribution (8 buckets + cumulative elite thresholds `160+..200`), Demographics (age & localized position breakdowns), Geography (independent player nationality & club country filters), and Leagues & Clubs (UID-separated current league/club tables with country filter). Global Analysis reflects the active preview; player exclusions update the effective applied totals dynamically without altering other players' proposed PA values.
- **Pre/Post Write Safety Verification:** Full preview before applying, per-player user exclusion checkboxes, automatic session/date/UID/CA/PA verification, and automatic write lock on unsupported builds.
- **Players:** Combine filters, open a Global Analysis group in Players and preview bulk exclusions. Compare current PA, the algorithm's proposed PA and effective PA after exclusions and eligibility checks.
- **Player Discovery:** Explore six categories. Open Evolution Insights from Players or Discovery to review PA contributions, protective balance and available season performance records.
- **Languages:** Turkish, English, Simplified Chinese and external JSON language files.
- **Research:** The PA algorithm is unchanged from v1.1.0. The [elite PA audit](docs/EVOLUTION_COMPATIBILITY_RESEARCH.md) covers two independent careers. Long-term inflation remains an open question. There is no historical CA/PA time series.
- **100% Local & Free:** No internet connection, no telemetry, no accounts, no paid APIs.

### FM27 compatibility

| Platform | Verified Versions | Status |
|---|---|---|
| **Epic Games** | `27.2.0`, `27.2.1` | Fully Supported & Verified (Live Read & PA Write) |
| Steam / Game Pass | `27.2.1` | Experimental (Live Read & PA Write enabled; real-world write verification pending — back up your save first) |

### Match Rating mods

FMAE evaluates performance relative to expectations. The `fmde_v2.2` algorithm rebuilds its expected rating model from the available performance data. In two controlled tests, shifting all valid ratings by +0.20 or −0.20 left PA proposals unchanged for all 14,692 players in one career. Mods that change the spread of ratings or affect player groups differently can change PA results. We tested no third-party Match Rating mod and cannot guarantee compatibility with any specific mod.

### Quick Start (EN)
1. **Back up your save** inside Football Manager 27 before applying PA updates.
2. Extract **`FMAE_v1.2.0_Windows_x64.zip`** and run **`FMAE.exe`** (no Python required).
3. Launch FM27 and load your career — FMAE connects automatically.
4. Select a **Development Package** and click **Start Live Analysis (Read-Only)**.
5. Review the preview across **Overview**, **Players**, **Global Analysis**, **Player Discovery** and **Reports** (exclude individual players if desired — exclusions update effective totals dynamically).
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
- **Dondurulmuş `fmde_v2.2` Algoritması:** Sürekli ve simetrik **Oynama Süresi Güvenilirliği** (`250 dk → %25`, `1.800+ dk → %100`), **Geçmiş Sakatlık Kapsamı Koruması**, **Kazanım Öncelikli Koruyucu PA Dengesi** (pozitif PA kazanımlarını birebir korur, yalnızca `0 < G < L` olduğunda kayıpları oransal azaltır), `RollSeason` güvenilirlik iyileştirmesi, potansiyel kırılımı ve 12 gelişim paketi.
- **Global Analiz Sekmesi (5 Alt Bölüm):** Dünya geneli CA/PA Genel Bakış (yatay %100 oran grafiği, kazanım/kayıp karşılaştırması ve Koruyucu Denge kartı), Potansiyel dağılımı (8 aralık + kümülatif elit eşikler `160+..200`), Demografi (yaş ve pozisyon), Coğrafya (oyuncu uyruğu ve kulüp ülkesi) ve Ligler/Kulüpler (bağımsız arama, ülke ve minimum oyuncu filtreleri). Global Analiz güncel önizleme sonuçlarını gösterir; oyuncu istisnaları diğer oyuncuların önerilen PA'sını değiştirmeden uygulanacak efektif toplamları anlık günceller.
- **Güvenli Yazma Doğrulaması:** Uygulama öncesi tam önizleme, oyuncu bazlı hariç tutma, oturum/tarih/UID/CA/PA ön ve son doğrulaması, desteklenmeyen sürümlerde otomatik yazma kilidi. Epic Games (`27.2.0`, `27.2.1`) tam doğrulanmıştır; Steam ve Game Pass (`27.2.1`) deneysel destek kapsamındadır (yazmadan önce yedek alın).
- **Oyuncular:** Filtreleri birleştirin, Global Analiz gruplarını Oyuncular sekmesinde açın ve toplu istisnaları önizleyin. Mevcut PA, algoritmanın önerdiği PA ve istisnalarla yazma koşullarını yansıtan efektif PA değerlerini karşılaştırın.
- **Oyuncu Keşfi:** Altı kategoriyi inceleyin. Oyuncular veya Keşif üzerinden Gelişim Analizi’ni açarak PA katkılarını, koruyucu dengeyi ve erişilebilir sezon performans kayıtlarını görün.
- **Diller:** Türkçe, İngilizce, Basitleştirilmiş Çince ve harici JSON dil dosyaları.
- **Araştırma:** PA algoritması v1.1.0 ile aynı. Elit PA dağılımı iki bağımsız kariyerde incelendi. Uzun vadeli enflasyon sorusu açık. Tarihsel CA/PA zaman serisi yok.

### Match Rating modları

FMAE, oyuncunun performansını beklentiye göre değerlendirir. `fmde_v2.2` algoritması beklenen puan modelini mevcut performans verilerinden yeniden kurar. Aynı kariyerde yapılan iki kontrollü testte tüm geçerli puanları 0,20 artırmak veya azaltmak 14.692 oyuncunun hiçbirinin PA önerisini değiştirmedi. Puan dağılımını genişleten, daraltan veya oyuncu gruplarını farklı etkileyen modlar PA sonuçlarını değiştirebilir. Gerçek bir üçüncü taraf Match Rating modu test edilmedi. Belirli bir mod için tam uyumluluk garantisi verilmiyor.

### Hızlı Başlangıç (TR)
1. PA güncellemesi uygulamadan önce **FM27 içinde oyun kaydınızı yedekleyin**.
2. **`FMAE_v1.2.0_Windows_x64.zip`** dosyasını çıkartın ve **`FMAE.exe`** uygulamasını çalıştırın (Python kurulumu gerekmez).
3. FM27'yi açıp kariyerinizi yükleyin — FMAE otomatik bağlanır.
4. Bir **Gelişim Paketi** seçip **Canlı Analizi Başlat (Salt-Okunur)** butonuna basın.
5. **Genel Bakış**, **Oyuncular**, **Global Analiz**, **Oyuncu Keşfi** ve **Raporlar** sekmelerinden önizlemeyi inceleyin.
6. **Canlı Oyuna Uygula** butonuna basıp onaylayın.
7. Değişikliklerin kalıcı olması için **FM27 içinde kariyerinizi normal şekilde kaydedin**.

Detaylı Türkçe kılavuz: [USER_GUIDE_TR.md](USER_GUIDE_TR.md)

---

## Screenshots / Ekran Görüntüleri

Earlier interface with masked identities and simulated connection. / Önceki arayüzden, kimlikleri maskelenmiş örnekler.

### Overview / Genel Bakış
![Overview](docs/screenshots/fmae_overview.png)

### Players Table & Breakdown / Oyuncular Tablosu
![Players](docs/screenshots/fmae_players.png)

### Reports / Raporlar
![Reports](docs/screenshots/fmae_reports.png)

---

## Known Limitations / Bilinen Kısıtlamalar
- Currently verified on **Epic Games FM27 27.2.0 and 27.2.1** only. Steam, Game Pass, and future FM27 patches are not yet verified; unsupported builds automatically disable live writing.
- Official youth/reserve matches and friendlies sharing the `non_competitive` bucket cannot always be separated 100% in live memory; FMAE applies a conservative dynamic `5%–40%` match-credit weight.
- Players lacking reliable league or activity data are safely excluded rather than given speculative PA edits.

---

## Source Code, License & Legal Notice / Kaynak Kodu, Lisans ve Yasal Uyarı
- **License:** Distributed free and open-source under the **GNU General Public License v3.0 (GPL-3.0)** — see [LICENSE](LICENSE).
- **Third-Party Notices & Credits:** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [CREDITS.md](CREDITS.md).
- **Corresponding source** must include the matching application code, build script, profiles, fmsave source and licenses with every distribution.
- **Disclaimer:** FM Alantor Evolution is an independent, unofficial community project developed by **Cem Alantor**. It is not affiliated with, endorsed by, or sponsored by Sports Interactive or SEGA. Football Manager is a registered trademark of Sports Interactive Limited / SEGA.
