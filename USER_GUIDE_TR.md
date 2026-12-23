# FM Alantor Evolution (FMAE) v1.2.0 — Evolution & Discovery (RC) — Türkçe Kullanım Kılavuzu

**Performans Potansiyeli Şekillendirir**

---

## 1. FMAE Nedir?

**FM Alantor Evolution (FMAE)**, Football Manager 2027 kariyerlerinizde dünya genelindeki futbolcuların **Potential Ability (PA)** değerlerini gerçek saha performansına, altyapı/rezerv gelişimine, yedek oyuncu katkısına ve aktiflik durumuna göre dinamik olarak güncelleyen ücretsiz, açık kaynaklı ve çevrimdışı bir Windows masaüstü uygulamasıdır.

### Temel İlkeler
- **Yalnızca PA güncellenir:** Mevcut Yetenek (**CA**) ve hiçbir teknik, zihinsel, fiziksel veya kaleci özelliği değiştirilmez. FM'in doğal oyuncu gelişim sistemi korunur.
- **Tamamen canlı ve durumsuz çalışma:** `.fm` kayıt dosyası seçmeniz, arka planda servis çalıştırmanız veya snapshot almanız gerekmez.
- **Oyuna eklenti kurulmaz:** Harici ve enjeksiyonsuz çalışır.
- **İnternetsiz ve ücretsizdir:** Telemetri, abonelik, hesap veya harici sunucu bağlantısı yoktur.

---

## 2. Desteklenen Sürümler

| Platform | Doğrulanmış Sürümler | Durum |
|---|---|---|
| **Epic Games** | `27.2.0`, `27.2.1` | Tam destek ve doğrulanmış (Canlı Okuma + PA Yazma) |
| Steam / Game Pass | `27.2.1` | Deneysel destek (Canlı Okuma + PA Yazma açık; gerçek ortam yazma doğrulaması bekleniyor — önce yedek alın) |

Desteklenmeyen bir FM27 sürümü algılandığında FMAE canlı yazma işlemini otomatik olarak engeller.

---

## Uyumluluk, `fmde_v2.2` Algoritması ve Güvenli Kullanım

- **Algoritma (`fmde_v2.2`):** Oynama Süresi Güvenilirliği (`250 dk → %25`, `1.800+ dk → %100`), geçmiş sakatlık kapsamı doğrulaması olmayan sezonlarda inaktivite koruması ve **Kazanım Öncelikli Koruyucu Denge** (pozitif PA kazanımlarını birebir korur; yalnızca kayıplar kazanımları aştığında kayıpları oransal azaltır) standart olarak aktiftir.
- **Global Analiz Sekmesi:** 5 alt bölümle (*Genel Bakış*, *Potansiyel*, *Demografi*, *Coğrafya*, *Ligler ve Kulüpler*) aktif analiz önizlemesini ve Koruyucu Denge etkisini gösterir. Oyuncu istisnaları diğer oyuncuların önerilen PA değerlerini değiştirmeden yalnızca uygulanacak efektif toplamları anlık günceller.

Oyunu duraklatın ve ayrı bir kayıt alın. Uygulamadan sonra yalnızca tam başarı mesajı aldıysanız oyunu kaydedin. Kısmi hata veya bağlantı kaybında bazı PA değerleri değişmiş olabilir. Otomatik geri alma yoktur. Kaydetmeden yedeği yükleyip yeniden analiz edin. Yeni analiz aynı paketi tekrar uygulamanızı sağlar.

Tam sezon için tamamlanmış geçmiş gerekir. Kısa paketler yaklaşık sonuç verir. Özel aralıkta uzun dönemler, aralıkla kesişen Temmuz–Haziran sezonlarının tamamını kullanır. Maç bazında tarih filtresi uygulanmaz.

Bilinmeyen sürümde isteğe bağlı keşif için oyun açıkken FMAE klasöründe PowerShell ile `.\FMAE.exe --discover-profile aday.json` çalıştırın. Yeni bir dosya adı kullanın. JSON içindeki `candidate` bölümünde göreli adresler ve doğrulama seviyeleri bulunabilir. `AMBIGUOUS` birden çok aday, `UNVERIFIED` yetersiz kanıt demektir. Aday yüklenmez ve yazma açılmaz. Paylaşmadan önce raporu inceleyin. Oyuncu CSV/JSON dışa aktarımları kişisel kariyer ayrıntıları içerebilir.

## 3. Kurulum ve Başlatma

1. `FMAE_v1.2.0_Windows_x64.zip` arşivini bilgisayarınızda istediğiniz bir klasöre çıkartın.
2. Klasör içindeki **`FMAE.exe`** dosyasını çalıştırın.
3. Python veya ek kurulum gerekmez.

---

## 4. Adım Adım Kullanım

1. **Önce yedek alın:** PA değişikliği uygulamadan önce FM27 içinden kariyerinizi ayrı bir kayıt dosyası olarak yedeklemeniz önerilir.
2. **FM27'yi açın ve kariyerinizi yükleyin.**
3. **FMAE'yi başlatın:** Uygulama çalışan FM27 oturumunu otomatik olarak algılar. Oyun henüz açık değilse güvenli biçimde bekler; oyun açıldığında otomatik bağlanır.
4. **Gelişim Paketini seçin:** Genel Bakış sekmesinden uygulamak istediğiniz paketi belirleyin:
   - `1 Ay (±1)`, `2 Ay (±2)`, `3 Ay (±3)`
   - `6 Ay (±6)`, `Yarım Sezon (±6)`
   - `Tam Sezon (±12)`, `1 Yıl (±12)`
   - `2 Yıl (±24)`, `3 Yıl (±36)`, `5 Yıl (±60)`
   - `Özel Tarih Aralığı`
   - `Tüm Erişilebilir Geçmiş`
5. **Analiz Et** butonuna basın: Dünya genelindeki tüm erişilebilir oyuncular okunur ve PA önerileri hesaplanır. Bu aşamada oyuna hiçbir şey yazılmaz.
6. **Önizlemeyi inceleyin:**
   - **Genel Bakış:** Özet istatistikler, PA dağılım grafiği ve mekanizma katkıları.
   - **Oyuncular:** Arama, yaş/lig/mevki/CA/PA filtreleri ve oyuncu bazlı detaylı tablo.
   - **Raporlar:** Mekanizma kırılımı, değerlendirme dışı kalma nedenleri ve CSV/JSON dışa aktarım.
7. **Canlı Oyuna PA Uygula** butonuna basın ve onay penceresini kabul edin.
8. **FM27'de kariyerinizi kaydedin:** Değişikliklerin kalıcı olması için FM27 içinden normal kaydetme işlemini yapın.

---

### Uygulamadan önce sonuçları inceleyin

- Global Analiz’de bir grubu Oyuncular sekmesinde açın. Yaş, mevki, uyruk, lig ve yetenek filtrelerini birleştirin. Toplu istisnayı onaylamadan önce sayıyı kontrol edin. Filtreli işlemler ekran dışında kalan eşleşmeleri de kapsar. Tüm istisnaları temizleme işlemi analizin tamamını etkiler.
- Mevcut PA oyundan okunan değerdir. Önerilen PA koruyucu dengeyi içerir. İstisna uygulanan veya yazma koşullarını karşılamayan oyuncularda efektif PA mevcut PA olarak kalır. İstisnalar algoritmayı yeniden çalıştırmaz ve Keşif üyeliklerini değiştirmez.
- Oyuncu Keşfi oyuncuları altı kategoride gösterir. Bu kategoriler Yükselen Yetenekler, Gizli Cevherler, Geç Parlayanlar, Çıkış Adayları, Beklentinin Altında ve Gerçekleşmemiş Potansiyel olarak adlandırılır. Oyuncuya çift tıklayarak Oyuncular sekmesine geçin. Her iki sekmenin detay alanından Gelişim Analizi’ni açabilirsiniz.
- Genel Bakış sonucu açıklar. Mekanizmalar katkıları ve yardımcı değerleri ayırır. Sezon Geçmişi erişilebilir performans satırlarını, aynı sezondaki farklı kulüpleri ayrı tutarak gösterir. Tarihsel CA/PA zaman serisi yoktur. Çok sezonlu analizde katkılar birikimlidir, performans paneli son değerlendirmeyi gösterir.
- PA algoritması v1.1.0 ile aynı. İki bağımsız kariyerdeki elit PA dağılımları uzun vadeli enflasyonu kanıtlamaz. Sentetik puan kaydırmaları ve dağılım değişiklikleri sınandı. Gerçek bir üçüncü taraf Match Rating modu test edilmedi ve tam uyumluluk garantisi yoktur.

## 5. Güvenlik Kontrolleri

FMAE, canlı yazma sırasında şu doğrulamaları otomatik yapar:
- Sürüm profili ve oturum kimliği doğrulaması.
- Analiz ile uygulama arasında oyun kapanır, kariyer değişir veya bağlantı koparsa eski önizleme otomatik olarak geçersiz kılınır.
- Her oyuncu için yazma öncesi UID, CA ve PA doğrulaması; yazma sonrası değer doğrulaması.
- Aynı önizlemeye çift tıklama veya mükerrer uygulama koruması.

---

## 6. Ayarlar ve Dil Seçimi

**Ayarlar** sekmesinden:
- Türkçe, İngilizce veya Basitleştirilmiş Çince seçin. Harici bir dil eklemek için JSON dosyasını FMAE.exe yanındaki `locales` klasörüne koyup uygulamayı yeniden başlatın. [Çeviri rehberi](docs/TRANSLATION_GUIDE.md).
- `fmde_v2.2` gelişmiş parametrelerini (`ReconcileRampStep`, `Deadband`, `Potansiyel Kırılımı`, `Yedek Performansı`, `Aktiflik Kaybı`, `Sakatlık Hafifletmesi` vb.) düzenleyebilirsiniz.
- **Varsayılanlara Dön** butonu ile onaylı fmde_v2.2 varsayılanlarına tek tıkla dönebilirsiniz.

---

## 7. Bilinen Sınırlar

- Yalnızca **Epic Games FM27 27.2.0 ve 27.2.1** sürümlerinde doğrulanmıştır. Yeni FM27 güncellemeleri için yeni sürüm profili gerekebilir.
- `non_competitive` kategorisindeki bazı altyapı ve hazırlık maçları canlı bellekte kesin olarak ayrılamadığında dinamik `%5–%40` ağırlık uygulanır.
- Yeterli ve güvenilir verisi bulunmayan oyunculara tahmini PA değişikliği yapılmaz; güvenli şekilde değerlendirme dışında bırakılır.

---

## 8. Lisans ve Yasal Uyarı

- FMAE, **GNU GPL-3.0** lisansı altında ücretsiz ve açık kaynak olarak dağıtılmaktadır ([LICENSE](LICENSE)).
- FM Alantor Evolution, **Cem Alantor** tarafından geliştirilen bağımsız bir topluluk aracıdır; Sports Interactive veya SEGA ile herhangi bir bağlantısı yoktur.
