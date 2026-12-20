<p align="center">
  <img src="assets/fmae_banner.png?v=2" alt="FM Alantor Evolution Banner" width="760">
</p>

<p align="center">
  <img src="assets/alantor_shield.svg" alt="Alantor Shield Logo" width="84">
</p>

<h1 align="center">FM Alantor Evolution (FMAE) v1.1.0</h1>

<p align="center">
  <strong>Performance Shapes Potential</strong> &nbsp;â€¢&nbsp; <strong>Performans Potansiyeli Åekillendirir</strong>
</p>

<p align="center">
  Dynamic player potential evolution for <strong>Football Manager 27</strong>.<br>
  Free, open-source, offline Windows desktop tool â€” updates <strong>Potential Ability (PA)</strong> live without touching <strong>CA</strong> or player attributes.
</p>

---

**Stable Release `v1.1.0` (`fmde_v2.2`) / KararlÄ± SÃ¼rÃ¼m `v1.1.0` (`fmde_v2.2`)**

Includes **Global Analysis**, **Playing Time Reliability**, **Historical Injury Coverage Protection**, and **Gain-First Protective PA Balance**. See [USER_GUIDE_EN.md](USER_GUIDE_EN.md) / [USER_GUIDE_TR.md](USER_GUIDE_TR.md).

## English Overview

**FM Alantor Evolution (FMAE)** is a free, open-source, offline Windows desktop application developed by **Cem Alantor** for **Football Manager 27**. It evaluates worldwide player performances, youth/reserve progression, substitute impact, and playing activity to dynamically update **Potential Ability (PA)** directly in your active career.

### Key Features
- **Dynamic PA Evolution:** Updates Potential Ability (`PA`) only. Current Ability (`CA`) and all 54 technical, mental, physical, and goalkeeping attributes are never modified, preserving Football Manager's natural player development.
- **100% Live & Stateless:** Automatically connects to your running FM27 session. No `.fm` save file selection, no background service, no snapshot database, and no game injection or plugins.
- **Worldwide Coverage:** Evaluates all accessible players across your entire loaded career world.
- **12 User-Controlled Development Packages:** From **1 Month (Â±1 PA)** and **Half Season (Â±6 PA)** to **Full Season (Â±12 PA)**, **2â€“5 Years (Â±24 to Â±60 PA)**, **Custom Date Range**, and **All Accessible History**.
- **Frozen `fmde_v2.2` Algorithm:** `ReconcileRampStep = 0.05`, `Deadband = 0.08`, `SeasonCap = Â±12`, continuous symmetric **Playing Time Reliability** (`250 min â†’ 25%`, `1,800+ min â†’ 100%`), **Historical Injury Coverage Protection** (no unfair inactivity penalties on uncovered past seasons), **Gain-First Protective PA Balance** (preserves every positive PA gain verbatim; scales down excess losses only when `0 < G < L`), potential breakthrough (`20%`), substitute performance (`min(50%, reliability)`), dynamic non-competitive weighting (`5%â€“40%`), calibrated activity (`-1 PA/year` max with `60%` injury relief), and reliability-aware `RollSeason`.
- **Global Analysis Tab (5 Sub-Views):** Interactive worldwide CA/PA Overview (horizontal 100% stacked change ratio, gained/lost comparison, Protective Balance transparency card), Potential Distribution (8 buckets + cumulative elite thresholds `160+..200`), Demographics (age & localized position breakdowns), Geography (independent player nationality & club country filters), and Leagues & Clubs (UID-separated current league/club tables with country filter). Global Analysis reflects the active preview; player exclusions update the effective applied totals dynamically without altering other players' proposed PA values.
- **Pre/Post Write Safety Verification:** Full preview before applying, per-player user exclusion checkboxes, automatic session/date/UID/CA/PA verification, and automatic write lock on unsupported builds.
- **Bilingual UI (TR / EN):** Instant Turkish and English switching with the Alantor Red-Black theme.
- **100% Local & Free:** No internet connection, no telemetry, no accounts, no paid APIs.

### FM27 compatibility

| Platform | Verified Versions | Status |
|---|---|---|
| **Epic Games** | `27.2.0`, `27.2.1` | Fully Supported & Verified (Live Read & PA Write) |
| Steam / Game Pass | `27.2.1` | Experimental (Live Read & PA Write enabled; real-world write verification pending â€” back up your save first) |

### Quick Start (EN)
1. **Back up your save** inside Football Manager 27 before applying PA updates.
2. Download and extract **`FMAE_v1.1.0_Windows_x64.zip`** and run **`FMAE.exe`** (no Python required).
3. Launch FM27 and load your career â€” FMAE connects automatically.
4. Select a **Development Package** and click **Start Live Analysis (Read-Only)**.
5. Review the preview across **Overview**, **Players**, **Global Analysis**, and **Reports** (exclude individual players if desired â€” exclusions update effective totals dynamically).
6. Click **Apply to Live Game** and confirm.
7. Save your career normally inside FM27.

Full English guide: [USER_GUIDE_EN.md](USER_GUIDE_EN.md)

---

## TÃ¼rkÃ§e TanÄ±tÄ±m

**FM Alantor Evolution (FMAE)**, **Cem Alantor** tarafÄ±ndan **Football Manager 27** iÃ§in geliÅŸtirilmiÅŸ Ã¼cretsiz, aÃ§Ä±k kaynaklÄ± ve Ã§evrimdÄ±ÅŸÄ± bir Windows masaÃ¼stÃ¼ uygulamasÄ±dÄ±r. DÃ¼nya genelindeki futbolcularÄ±n gerÃ§ek saha performanslarÄ±na, altyapÄ±/rezerv geliÅŸimine, yedek oyuncu katkÄ±sÄ±na ve aktiflik durumuna gÃ¶re **Potential Ability (PA)** deÄŸerlerini aktif kariyerinizde dinamik olarak gÃ¼nceller.

### Temel Ã–zellikler
- **Dinamik PA GÃ¼ncellemesi:** Mevcut Yetenek (**CA**) ve 54 oyuncu Ã¶zelliÄŸi kesinlikle deÄŸiÅŸtirilmez; Football Manager'Ä±n doÄŸal geliÅŸim mekanizmasÄ± korunur.
- **CanlÄ± ve Durumsuz Ã‡alÄ±ÅŸma:** Ã‡alÄ±ÅŸan FM27 oturumuna otomatik baÄŸlanÄ±r. `.fm` dosyasÄ± seÃ§imi, arka plan servisi, snapshot veritabanÄ± veya oyun eklentisi gerekmez.
- **DÃ¼nya Geneli Kapsam:** Kariyerdeki tÃ¼m eriÅŸilebilir oyuncularÄ± deÄŸerlendirir.
- **12 BaÄŸÄ±msÄ±z GeliÅŸim Paketi:** `1 Ay (Â±1 PA)`, `YarÄ±m Sezon (Â±6 PA)`, `Tam Sezon (Â±12 PA)`, `2â€“5 YÄ±l (Â±24 â€“ Â±60 PA)`, `Ã–zel Tarih AralÄ±ÄŸÄ±` ve `TÃ¼m EriÅŸilebilir GeÃ§miÅŸ`.
- **DondurulmuÅŸ `fmde_v2.2` AlgoritmasÄ±:** SÃ¼rekli ve simetrik **Oynama SÃ¼resi GÃ¼venilirliÄŸi** (`250 dk â†’ %25`, `1.800+ dk â†’ %100`), **GeÃ§miÅŸ SakatlÄ±k KapsamÄ± KorumasÄ±**, **KazanÄ±m Ã–ncelikli Koruyucu PA Dengesi** (pozitif PA kazanÄ±mlarÄ±nÄ± birebir korur, yalnÄ±zca `0 < G < L` olduÄŸunda kayÄ±plarÄ± oransal azaltÄ±r), `RollSeason` gÃ¼venilirlik iyileÅŸtirmesi, potansiyel kÄ±rÄ±lÄ±mÄ± ve 12 geliÅŸim paketi.
- **Global Analiz Sekmesi (5 Alt BÃ¶lÃ¼m):** DÃ¼nya geneli CA/PA Genel BakÄ±ÅŸ (yatay %100 oran grafiÄŸi, kazanÄ±m/kayÄ±p karÅŸÄ±laÅŸtÄ±rmasÄ± ve Koruyucu Denge kartÄ±), Potansiyel daÄŸÄ±lÄ±mÄ± (8 aralÄ±k + kÃ¼mÃ¼latif elit eÅŸikler `160+..200`), Demografi (yaÅŸ ve pozisyon), CoÄŸrafya (oyuncu uyruÄŸu ve kulÃ¼p Ã¼lkesi) ve Ligler/KulÃ¼pler (baÄŸÄ±msÄ±z arama, Ã¼lke ve minimum oyuncu filtreleri). Global Analiz gÃ¼ncel Ã¶nizleme sonuÃ§larÄ±nÄ± gÃ¶sterir; oyuncu istisnalarÄ± diÄŸer oyuncularÄ±n Ã¶nerilen PA'sÄ±nÄ± deÄŸiÅŸtirmeden uygulanacak efektif toplamlarÄ± anlÄ±k gÃ¼nceller.
- **GÃ¼venli Yazma DoÄŸrulamasÄ±:** Uygulama Ã¶ncesi tam Ã¶nizleme, oyuncu bazlÄ± hariÃ§ tutma, oturum/tarih/UID/CA/PA Ã¶n ve son doÄŸrulamasÄ±, desteklenmeyen sÃ¼rÃ¼mlerde otomatik yazma kilidi. Epic Games (`27.2.0`, `27.2.1`) tam doÄŸrulanmÄ±ÅŸtÄ±r; Steam ve Game Pass (`27.2.1`) deneysel destek kapsamÄ±ndadÄ±r (yazmadan Ã¶nce yedek alÄ±n).
- **TÃ¼rkÃ§e / Ä°ngilizce ArayÃ¼z:** KÄ±rmÄ±zÄ±-siyah Alantor temasÄ± ve anlÄ±k dil deÄŸiÅŸimi.

### HÄ±zlÄ± BaÅŸlangÄ±Ã§ (TR)
1. PA gÃ¼ncellemesi uygulamadan Ã¶nce **FM27 iÃ§inde oyun kaydÄ±nÄ±zÄ± yedekleyin**.
2. **`FMAE_v1.1.0_Windows_x64.zip`** dosyasÄ±nÄ± Ã§Ä±kartÄ±n ve **`FMAE.exe`** uygulamasÄ±nÄ± Ã§alÄ±ÅŸtÄ±rÄ±n (Python kurulumu gerekmez).
3. FM27'yi aÃ§Ä±p kariyerinizi yÃ¼kleyin â€” FMAE otomatik baÄŸlanÄ±r.
4. Bir **GeliÅŸim Paketi** seÃ§ip **CanlÄ± Analizi BaÅŸlat (Salt-Okunur)** butonuna basÄ±n.
5. **Genel BakÄ±ÅŸ**, **Oyuncular**, **Global Analiz** ve **Raporlar** sekmelerinden Ã¶nizlemeyi inceleyin.
6. **CanlÄ± Oyuna Uygula** butonuna basÄ±p onaylayÄ±n.
7. DeÄŸiÅŸikliklerin kalÄ±cÄ± olmasÄ± iÃ§in **FM27 iÃ§inde kariyerinizi normal ÅŸekilde kaydedin**.

DetaylÄ± TÃ¼rkÃ§e kÄ±lavuz: [USER_GUIDE_TR.md](USER_GUIDE_TR.md)

---

## Screenshots / Ekran GÃ¶rÃ¼ntÃ¼leri

Reference preview with masked identities and simulated connection. / Kimlikleri maskelenmiÅŸ referans Ã¶nizlemesi ve temsili baÄŸlantÄ±.

### Overview / Genel BakÄ±ÅŸ
![Overview](docs/screenshots/fmae_overview.png)

### Players Table & Breakdown / Oyuncular Tablosu
![Players](docs/screenshots/fmae_players.png)

### Reports / Raporlar
![Reports](docs/screenshots/fmae_reports.png)

---

## Known Limitations / Bilinen KÄ±sÄ±tlamalar
- Currently verified on **Epic Games FM27 27.2.0 and 27.2.1** only. Steam, Game Pass, and future FM27 patches are not yet verified; unsupported builds automatically disable live writing.
- Official youth/reserve matches and friendlies sharing the `non_competitive` bucket cannot always be separated 100% in live memory; FMAE applies a conservative dynamic `5%â€“40%` match-credit weight.
- Players lacking reliable league or activity data are safely excluded rather than given speculative PA edits.

---

## Source Code, License & Legal Notice / Kaynak Kodu, Lisans ve Yasal UyarÄ±
- **License:** Distributed free and open-source under the **GNU General Public License v3.0 (GPL-3.0)** â€” see [LICENSE](LICENSE).
- **Third-Party Notices & Credits:** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [CREDITS.md](CREDITS.md).
- **Corresponding source** must include the matching application code, build script, profiles, fmsave source and licenses with every distribution.
- **Disclaimer:** FM Alantor Evolution is an independent, unofficial community project developed by **Cem Alantor**. It is not affiliated with, endorsed by, or sponsored by Sports Interactive or SEGA. Football Manager is a registered trademark of Sports Interactive Limited / SEGA.
