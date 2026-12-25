# FM Alantor Evolution (FMAE) v2.0.0 — Kullanıcı Kılavuzu / User Guide / 使用指南

**Slogan:** Performans Yeteneği Şekillendirir · Performance Shapes Ability · 表现塑造能力

---

## Türkçe (TR)

### 1. Kurulum (Python ve BepInEx Gerekmez)
1. `FMAE_v2.0.0_Windows_x64.zip` dosyasını istediğiniz klasöre çıkarın.
2. **`FMAE.exe`** dosyasını doğrudan çalıştırın. Kurulum, Python, BepInEx veya oyun içi eklenti gerekmez.

### 2. Çalışma Biçimleri
- **Yalnızca Dynamic PA (`fmde_v2.2`):** Yalnızca Potansiyel Yetenek (PA) güncellenir; CA ve 54 oyuncu özelliği değiştirilmez.
- **Yalnızca Dynamic CA (`ca_v1.0`):** Performans, yaş, oynama süresi ve doğal gelişim gözlemiyle (Observer) yalnızca Mevcut Yetenek (CA) güncellenir. 54 oyuncu özelliğine doğrudan yazılmaz; FM27 özellikleri yeni CA değerine göre doğal olarak dengeler.
- **Dynamic CA + PA (Koordineli):** Her iki motor aynı başlangıç (`T0`) verisi üzerinden bağımsız hesaplanır ve ortak koordinatör ile birleştirilir (`1 ≤ CA ≤ PA ≤ 200` kuralı her zaman korunur).

### 3. Ortak Gelişim Dönemi ve CA Yoğunluğu
- **Ortak Dönemler (CA + PA):** Aylık, 2 Aylık, 3 Aylık, 6 Aylık, Transfer Dönemleri, Sezon Ortası ve Sonu, Tam Sezon (ve 1 Yıllık).
- **Yalnızca PA Geçmiş Dönemleri:** 2/3/5 Yıllık, Özel Tarih Aralığı, Tüm Erişilebilir Geçmiş (Dynamic CA yalnızca aktif sezon verisini kullandığı için bu dönemlerde yalnızca Dynamic PA çalışır).
- **CA Yoğunluğu:** Düşük (`0,65`, yıllık ±5 CA) · Dengeli (`1,00`, yıllık ±10 CA, varsayılan) · Yüksek (`1,35`, yıllık ±15 CA).
- **CA Veri Tabanı Dengelemesi (varsayılan Açık):** Dünya geneli aşırı CA enflasyonunu veya deflasyonunu yumuşak biçimde dengeler.

### 4. Adım Adım Manuel Kullanım
1. FM27'yi açın ve kariyerinizi yükleyin. *(Önerilen güvenlik adımı: Uygulamadan önce kariyerinizin yedeğini alın.)*
2. `FMAE.exe` içinde **Genel Bakış** sekmesinden aktif motorları (`Dynamic CA` / `Dynamic PA`), **Gelişim Dönemi**'ni ve CA ayarlarını seçin.
3. **Canlı Analizi Başlat (Salt-Okunur)** düğmesine tıklayın.
4. Sonuçları **Genel Bakış**, **Oyuncular**, **Global Analiz**, **Oyuncu Keşfi**, **Raporlar** ve **Oyuncu Gelişim Analizi** ekranlarında inceleyin; istemediğiniz oyuncuları hariç tutun.
5. **Canlı Oyuna Uygula** düğmesiyle kendi onayınızla uygulayın.
6. **İşlem Geçmişi & Undo:** Aynı FM27 oturumunda, oyun tarihi ilerlemeden ve oyuncu değerleri değişmeden son işlemi **Geri Al (Undo)** ile eksiksiz geri alabilirsiniz.

### 5. Önceki Testlerden Kalan Bridge Eklentisinin Kaldırılması (İsteğe Bağlı)
Önceki ön-sürüm testlerinde `AlantorEvolutionBridge` kurduysanız, FM27 **kapalıyken** yalnızca şu klasörü silmeniz yeterlidir:
`<FM27_Klasörü>\BepInEx\plugins\AlantorEvolutionBridge\`
*(AlantorMatchVision / AMV ve BepInEx çekirdek dosyalarına dokunmayın.)*

---

## English (EN)

### 1. Setup (No Python or BepInEx Required)
1. Extract `FMAE_v2.0.0_Windows_x64.zip` to any folder.
2. Run **`FMAE.exe`** directly. No Python installation, BepInEx, or in-game plugin is required.

### 2. Evolution Modes
- **Dynamic PA Only (`fmde_v2.2`):** Updates Potential Ability (PA) only; CA and all 54 attributes are untouched.
- **Dynamic CA Only (`ca_v1.0`):** Updates Current Ability (CA) using match performance, age, playing time, annual budgets, and Natural Development Observer. Never writes directly to the 54 attributes — FM27 naturally rebalances attributes around the updated CA.
- **Dynamic CA + PA (Coordinated):** Evaluates both engines independently on the same `T0` snapshot and combines them via the coordinator while strictly enforcing `1 <= CA <= PA <= 200`.

### 3. Shared Development Period & CA Intensity
- **Shared Periods (CA + PA):** Monthly, Bimonthly, Quarterly, Semiannual, Transfer Windows, Mid & End Season, Full Season (and 1 Year).
- **PA-Only Historical Periods:** 2/3/5 Years, Custom Date Range, All Accessible History (Dynamic CA operates on active-season data only; the UI clearly explains when CA is unavailable for multi-season historical periods).
- **CA Intensity:** Low (`0.65`, ±5 CA/yr) · Balanced (`1.00`, ±10 CA/yr, default) · High (`1.35`, ±15 CA/yr).
- **CA Database Balancing (default ON):** Softly counters worldwide CA inflation or deflation.

### 4. Manual Workflow
1. Launch FM27 and load your career. *(Recommended: save a backup of your career first.)*
2. Open `FMAE.exe`, select your engines, shared Development Period, and CA settings on **Overview**.
3. Click **Start Live Analysis (Read-Only)**.
4. Inspect results across **Overview**, **Players**, **Global Analysis**, **Player Discovery**, **Reports**, and **Evolution Insights**; exclude any players if desired.
5. Click **Apply to Live Game** to write verified changes with your explicit confirmation.
6. **History & Undo:** Within the same FM27 session (before advancing the date or changing players), use **Undo** to restore exact pre-apply CA/PA and state.

### 5. Removing Legacy Test Bridge Plugin (If Previously Installed)
If you installed `AlantorEvolutionBridge` during an earlier release-candidate test, close FM27 and delete only:
`<FM27_Folder>\BepInEx\plugins\AlantorEvolutionBridge\`
*(Leave AlantorMatchVision / AMV and BepInEx core files untouched.)*

---

## 简体中文 (zh-CN)

1. **无需 Python 或 BepInEx：** 将 `FMAE_v2.0.0_Windows_x64.zip` 解压到任意文件夹，直接运行 **`FMAE.exe`** 即可。
2. **三种运行模式：** 仅 Dynamic PA（`fmde_v2.2`）、仅 Dynamic CA（`ca_v1.0`）或协同 Dynamic CA + PA。绝不直接改写 54 项球员属性，由 FM27 按新 CA 自然重新平衡属性。
3. **统一发展周期：** 支持月度、双月、季度、半年、转会窗口、赛季中与赛季末及完整赛季；多赛季历史与自定义日期范围仅适用于 Dynamic PA。
4. **安全与撤销：** 每次应用均执行前置校验、回读校验与持久化状态保存，并在 **历史与撤销** 中支持同会话安全撤销。如曾安装早期测试版 `AlantorEvolutionBridge`，请在关闭 FM27 后仅删除 `<FM27>\BepInEx\plugins\AlantorEvolutionBridge\`（勿动 AMV 或 BepInEx 核心文件）。
