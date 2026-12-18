## English

**Windows x64 · Pre-release · No BepInEx required.** Extract the entire Windows ZIP and run FMAE.exe. Pause FM and make a separate career backup before applying changes.

- **Epic Games FM27 27.2.1 passed a live write acceptance test.** Two PA changes persisted after saving and reloading. Two excluded players retained their PA. CA and all 54 attributes were unchanged for all four players.
- **Steam and Game Pass 27.2.1 remain experimental.** PA writing is enabled with a backup warning. Real-world writes on these platforms have not been verified.
- FMAE-007 preserves exclusions across language changes, checks the session during writes, stops after hard failures and reports partial results. After a partial failure, reload your backup without saving.
- Custom ranges exclude unrelated seasons. Current-season analysis includes combined youth, reserve and friendly minutes. Missing injury information and overlapping totals are handled more safely. All 12 packages retain the fmde_v2.0 calibration.
- Single-pass collection reduces repeated memory reads. Optional read-only discovery can report candidate structures on unknown versions. Writing stays locked on unknown versions.

## Türkçe

**Windows x64 · Ön sürüm · BepInEx gerekmez.** Windows arşivinin tamamını çıkartıp FMAE.exe dosyasını çalıştırın. Uygulamadan önce oyunu duraklatıp ayrı bir kariyer yedeği alın.

- **Epic Games FM27 27.2.1 canlı yazma kabul testini geçti.** İki PA değişikliği kayıt ve yeniden yükleme sonrasında korundu. Hariç tutulan iki oyuncunun PA değeri sabit kaldı. Dört oyuncunun CA ve 54 özelliği değişmedi.
- **Steam ve Game Pass 27.2.1 desteği deneyseldir.** PA yazma yedek uyarısıyla açık. Bu platformlarda gerçek yazma henüz doğrulanmadı.
- FMAE-007 ile dil değişiminde istisnalar korunuyor, yazma sırasında oturum denetleniyor, ciddi hatalarda işlem duruyor ve kısmi sonuçlar bildiriliyor. Kısmi hatada kaydetmeden yedeği yükleyin.
- Özel dönemlerde kapsam dışı sezonlar eleniyor. Mevcut sezonun birleşik altyapı, rezerv ve hazırlık dakikaları hesaba katılıyor. Eksik sakatlık verisi ve çakışan toplamlar için kontroller iyileştirildi. 12 paketin fmde_v2.0 kalibrasyonu korundu.
- Tek geçişli veri toplama tekrarlanan bellek okumalarını azaltıyor. İsteğe bağlı salt okunur keşif bilinmeyen sürümlerde aday yapıları raporlayabiliyor. Bu sürümlerde yazma kapalı kalıyor.

**GPL-3.0** · FMAE_v1.1.0-rc.2_Z_Source.zip · SHA256SUMS.txt
