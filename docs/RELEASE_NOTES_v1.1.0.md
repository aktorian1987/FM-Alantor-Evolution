# FM Alantor Evolution (FMAE) v1.1.0 — Release Notes (TR / EN)

## English

**FM Alantor Evolution (FMAE) v1.1.0** introduces the frozen **`fmde_v2.2`** algorithm and the new **Global Analysis** tab while preserving strict PA-only live safety (Current Ability and all 54 player attributes are never modified).

### Highlights Since v1.1.0-rc.2
- **Playing Time Reliability:** Continuous symmetric playing-time weighting (`250 min → 25%`, `1,800+ min → 100%`, scaled proportionally for short packages) prevents exaggerated PA swings from small minute samples while preserving full-season 1,800+ minute evaluations.
- **RollSeason Reliability Improvements:** Consecutive bad-season tracking uses reliability-adjusted season performance.
- **Historical Injury Coverage Protection:** Completed past seasons without verified injury coverage are protected from unfair Inactivity penalties; ongoing live seasons retain verified Inactivity and 60% Injury Relief.
- **Gain-First Protective PA Balance (`fmde_v2.2`):** Permanent post-package balance stage using deterministic, order-invariant Bounded Iterative Largest Remainder distribution. Every positive PA gain is preserved verbatim, negative changes are never worsened, and excess losses are proportionally reduced only when `0 < G < L` (respecting `CA <= PA <= 200` and package caps).
- **Global Analysis Tab (5 Sub-Views):** Explore worldwide CA/PA impact across **Overview** (12 KPIs, horizontal 100% stacked change ratio, gained/lost comparison, Protective Balance card), **Potential** (8 PA buckets + cumulative elite thresholds `160+..200`), **Demographics** (age & localized position charts/tables), **Geography** (independent player nationality & club country filters), and **Leagues & Clubs** (UID-separated current league/club tables with country filter).
- **Exclusion & Detail Transparency:** Global Analysis reflects the active preview; player exclusions dynamically update effective applied totals without changing other players' proposed PA. Player Detail shows league vs total stats, reliability %, raw vs adjusted pro PA impact, and separate `Performance change / Protective balance / Final change` lines for adjusted players.
- **Full TR / EN Localization:** Auto-detects Windows language on first launch and preserves analysis results, exclusions, filters, and active sub-views across language switches.

### Platform Compatibility
- **Epic Games (`27.2.0`, `27.2.1`):** Fully supported and live-verified (including real PA write and save/reload persistence on `fmde_v2.2`).
- **Steam & Game Pass (`27.2.1`):** Experimental support (live read & PA write enabled with full safety checks; real-world write verification is still pending — always back up your career before applying).

---

## Türkçe

**FM Alantor Evolution (FMAE) v1.1.0**, dondurulmuş **`fmde_v2.2`** algoritmasını ve yeni **Global Analiz** sekmesini sunar; yalnızca **PA** güncelleme güvenlik sınırını korur (Mevcut Yetenek `CA` ve 54 oyuncu özelliği kesinlikle değiştirilmez).

### v1.1.0-rc.2 Sonrası Yenilikler
- **Oynama Süresi Güvenilirliği:** Sürekli ve simetrik süre ağırlıklandırması (`250 dk → %25`, `1.800+ dk → %100`, kısa paketlerde orantılı) düşük dakikalı örneklerde aşırı PA sıçramalarını önler, 1.800+ dakikalık tam sezon sonuçlarını korur.
- **RollSeason Güvenilirlik İyileştirmeleri:** Ardışık kötü sezon takibi süre güvenilirliğine göre düzeltilmiş sezon performansını kullanır.
- **Geçmiş Sakatlık Kapsamı Koruması:** Doğrulanmış sakatlık kapsamı bulunmayan tamamlanmış geçmiş sezonlarda haksız Inactivity cezası engellenir; devam eden canlı sezonda doğrulanmış Inactivity ve %60 Sakatlık Hafifletmesi korunur.
- **Kazanım Öncelikli Koruyucu PA Dengesi (`fmde_v2.2`):** Paket sonrası kalıcı dengeleme aşaması (deterministik ve sıralamadan bağımsız Sınırlandırılmış En Büyük Kalan dağıtımı). Pozitif PA kazanımları oyuncu bazında birebir korunur, hiçbir negatif değişim ağırlaştırılmaz, yalnızca `0 < G < L` olduğunda fazla kayıplar `CA <= PA <= 200` ve paket limitleri içinde oransal azaltılır.
- **Global Analiz Sekmesi (5 Alt Bölüm):** **Genel Bakış** (12 KPI, yatay %100 yığılmış değişim oranı, kazanım/kayıp karşılaştırması, Koruyucu Denge kartı), **Potansiyel** (8 PA aralığı + kümülatif elit eşikler `160+..200`), **Demografi** (yaş ve yerelleştirilmiş pozisyon grafikleri/tabloları), **Coğrafya** (bağımsız oyuncu uyruğu ve kulüp ülkesi filtreleri) ve **Ligler ve Kulüpler** (ülke filtreli güncel lig/kulüp tabloları).
- **İstisna ve Oyuncu Detayı Şeffaflığı:** Global Analiz ekranları aktif analiz sonuçlarını temsil eder; oyuncu istisnaları diğer oyuncuların önerilen PA değerlerini değiştirmeden nihai uygulanacak toplamları dinamik olarak günceller. Oyuncu Detayı'nda lig/toplam istatistikler, güvenilirlik %, ham/düzeltilmiş profesyonel PA etkisi ve dengeden etkilenen oyuncular için `Performans değişimi / Koruyucu denge / Nihai değişim` ayrımı gösterilir.
- **Eksiksiz TR / EN Yerelleştirme:** İlk açılışta sistem diline göre otomatik seçim yapar; dil değişiminde analiz sonuçlarını, istisnaları, filtreleri ve aktif alt bölümü korur.

### Platform Uyumluluğu
- **Epic Games (`27.2.0`, `27.2.1`):** Tam destekli ve canlı ortamda doğrulanmış (`fmde_v2.2` üzerinde gerçek PA yazımı ve kaydet/yükle kalıcılığı doğrulandı).
- **Steam ve Game Pass (`27.2.1`):** Deneysel destek (canlı okuma ve güvenlik kontrollü PA yazma açık; gerçek ortam yazma doğrulaması henüz tamamlanmamıştır — uygulamadan önce kariyerinizin yedeğini alın).
