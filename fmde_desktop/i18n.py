"""Bilingual Localization (Turkish & English) for FM Alantor Evolution (FMAE)."""
from __future__ import annotations

from datetime import date

SUPPORTED_LANGUAGES = ("tr", "en")

STRINGS: dict[str, dict[str, str]] = {
    "tr": {
        "app_title": "FM Alantor Evolution (FMAE)",
        "slogan": "Performans Potansiyeli Şekillendirir",
        "slogan_sub": "Performance Shapes Potential",
        "window_title": "FM Alantor Evolution (FMAE) — v{ver}",
        # Tabs (5)
        "tab_overview": "Genel Bakış",
        "tab_players": "Oyuncular",
        "tab_reports": "Raporlar",
        "tab_settings": "Ayarlar",
        "tab_about": "Hakkında",
        # Overview sections
        "grp_live_conn": "1. Canlı FM27 Bağlantısı",
        "lbl_conn_status": "Bağlantı Durumu:",
        "lbl_fm_ver": "FM Sürümü:",
        "lbl_platform": "Platform:",
        "lbl_game_date": "Oyun Tarihi:",
        "lbl_players_live": "Aktif Oyuncu:",
        "btn_refresh_conn": "Bağlantıyı Yenile",
        "btn_save_diag": "Uyumluluk Raporu Kaydet",
        "btn_save_diag_busy": "Rapor Oluşturuluyor...",
        "btn_open_folder": "Klasörü Aç",
        "btn_copy_report": "Raporu Kopyala",
        "btn_ok": "Tamam",
        "dlg_diag_copied": "Okunabilir teşhis raporu panoya kopyalandı.",
        "dlg_diag_err_title": "Uyumluluk Raporu Hatası",
        "dlg_diag_err_body": "Uyumluluk raporu oluşturulamadı veya kaydedilemedi:\n\n{err}",
        "status_waiting": "FM27 bekleniyor... Oyun açıldığında otomatik bağlanılır.",
        "status_no_career": "FM27 açık ancak aktif kariyer yüklü değil. Bir kariyer yükleyin.",
        "status_unsupported": "Desteklenmeyen FM27 sürümü — canlı yazma güvenlik nedeniyle kapalı.",
        "status_unsupported_detail": "Desteklenmeyen FM27 sürümü ({plat} • {ver}) — canlı yazma güvenlik nedeniyle kapalı.",
        "status_ready": "Canlı bağlantı hazır",
        "status_ready_rc": "Canlı bağlantı hazır (RC — İlk PA uygulamasından önce kariyer yedeği önerilir)",
        "status_ready_readonly_beta": "Canlı bağlantı hazır (Salt-Okunur Beta — PA Yazma Kapalı)",
        "status_disconnected": "FM27 bağlantısı kesildi — yeniden açıldığında otomatik bağlanılır.",
        "status_checking": "FM27 bağlantısı kontrol ediliyor...",
        "grp_package": "2. Gelişim Paketi ve Canlı Analiz",
        "lbl_package": "Gelişim Paketi:",
        "pkg_combo_tooltip": (
            "Paket sınırı uygulama başınadır (örn. ±12 PA).\n"
            "PA güncellemeleri otomatik gerçekleşmez; yalnızca siz 'Canlı Oyuna Uygula' butonuna bastığınızda uygulanır."
        ),
        "pkg_tip_suffix": "Sınır uygulama başınadır. PA güncellemeleri otomatik yapılmaz; yalnızca siz uyguladığınızda geçerli olur.",
        "lbl_apply_readonly_beta": (
            "Salt-Okunur Beta Modu ({prof}): Analiz tamamlandı ({chg} oyuncu). "
            "Gerçek Steam 27.2.1 doğrulaması tamamlanana kadar canlı PA yazma güvenlik nedeniyle kapalıdır."
        ),
        "dlg_diag_dir": "Uyumluluk Raporlarının Kaydedileceği Klasörü Seçin",
        "dlg_diag_saved_title": "Uyumluluk Raporu Kaydedildi",
        "dlg_diag_saved_body": "Gizlilik korumalı uyumluluk raporları kaydedildi:\n• {json_path}\n• {txt_path}",
        "lbl_custom_start": "Başlangıç:",
        "lbl_custom_end": "Bitiş:",
        "btn_analyze": "Canlı Analizi Başlat (Salt-Okunur)",
        "btn_cancel": "İptal Et",
        "lbl_ready_hint": "Dinamik PA güncellemesi yapılır. CA ve 54 oyuncu özelliği değiştirilmez.",
        "lbl_eff_cap": "Etkin Paket Sınırı:",
        "lbl_reliability": "Veri Güvenilirliği:",
        "lbl_scope": "Değerlendirme Kapsamı:",
        # KPIs
        "kpi_total": "Toplam Oyuncu",
        "kpi_eval": "Değerlendirilen",
        "kpi_up": "PA Artışı (↑)",
        "kpi_down": "PA Azalışı (↓)",
        "kpi_unch": "PA Değişmeyen",
        "kpi_skip": "Değerlendirme Dışı",
        "kpi_world_pa": "Dünya Ort. PA (Önce → Sonra)",
        "kpi_net": "Net PA Değişimi",
        "kpi_minmax": "Maks. Artış / Azalış",
        "chk_zero_chart": "Grafikte sıfır değişimleri (0) göster",
        "chart_title": "FMAE PA Değişim Dağılımı (Etkin Sınır: ±{cap} PA)",
        "chart_empty": "Henüz analiz verisi yok",
        # Apply section
        "grp_apply": "3. PA Güncellemesini Canlı Oyuna Uygula",
        "btn_apply": "Canlı Oyuna Uygula",
        "lbl_apply_idle": "Önce canlı bağlantıyı doğrulayın ve bir gelişim paketi için önizleme başlatın.",
        "lbl_apply_ready": "Uygulamaya hazır: {chg} oyuncu değişecek (Etkin Sınır: ±{cap} PA, {rel}).",
        "lbl_apply_stale": "Bağlantı veya oyun oturumu değişti; güvenlik nedeniyle eski önizleme geçersiz kılındı. Yeniden analiz edin.",
        "dlg_confirm_title": "Canlı PA Güncellemesini Onayla",
        "dlg_confirm_backup_warn": (
            "Uyarı ({plat}): Bu platformda canlı PA yazma henüz gerçek ortamda doğrulanmamıştır. "
            "İlk PA uygulamasından önce kariyerinizin yedeğini almanız önerilir."
        ),
        "dlg_confirm_body": (
            "Paket: {pkg}\n"
            "Güncellenecek oyuncu: {chg} (hariç tutulan: {excl})\n"
            "Kazanılan / Kaybedilen PA: +{gained} / -{lost} (Net {net})\n\n"
            "• Potential Ability (PA) değerleri güncellenecektir.\n"
            "• Gerçek CA ve 54 oyuncu özelliği KESİNLİKLE değiştirilmez.\n"
            "• Uygulama öncesinde oyun kaydınızı yedeklemeniz önerilir.\n"
            "• İşlem sonrasında FM27 içinde normal kayıt (Save) alın.\n\n"
            "Canlı PA güncellemesini onaylıyor musunuz?"
        ),
        "dlg_done_title": "Canlı PA Güncellemesi Tamamlandı",
        "dlg_done_body": "Toplam {cnt} oyuncunun PA değeri canlı oturuma güvenle uygulandı ve doğrulandı.\nCA ve oyuncu özellikleri %100 korundu.\n\nDeğişikliklerin kalıcı olması için FM27 içinde kariyerinizi kaydedin.",
        "dlg_err_title": "İşlem Hatası",
        # Players tab
        "lbl_search": "Ara (İsim/ID):",
        "lbl_club": "Kulüp:",
        "lbl_pos": "Mevki:",
        "lbl_status": "Durum:",
        "btn_clear_filters": "Filtreleri Temizle",
        "all_opt": "Tümü",
        "st_up": "PA Artışı",
        "st_down": "PA Azalışı",
        "st_unch": "Değişmedi",
        "st_skip": "Değerlendirme Dışı",
        "st_excl": "Kullanıcı İstisnası",
        "det_title": "Oyuncu Detayı ve Mekanizma Kırılımı",
        "det_hint": "Ayrıntıları görmek için tablodan bir oyuncu seçin.",
        "chk_exclude": "Bu oyuncuyu canlı güncelleme dışında bırak (Kullanıcı İstisnası)",
        # Table columns
        "col_excl": "Hariç",
        "col_name": "Oyuncu Adı",
        "col_uid": "Benzersiz ID",
        "col_age": "Yaş",
        "col_pos": "Mevki",
        "col_club": "Kulüp",
        "col_league": "Lig",
        "col_season": "Sezon",
        "col_apps": "Maç",
        "col_mins": "Dakika",
        "col_rat": "Ort. Puan",
        "col_ca": "CA",
        "col_old_pa": "Mevcut PA",
        "col_new_pa": "Önerilen PA",
        "col_delta": "PA Değişimi",
        "col_status": "Durum",
        "col_pro": "Pro",
        "col_sub": "Yedek",
        "col_yr": "Altyapı/Haz.",
        "col_bt": "Kırılım",
        "col_act": "Temel Aktiflik",
        "col_rel": "Sak. Hafif.",
        "col_rs": "RollSeason",
        "col_conf": "Güvenilirlik",
        "col_reason": "Değerlendirme Nedeni",
        # Reports tab
        "rep_title": "Mekanizma ve Yaş Grubu Özeti",
        "btn_export_csv": "CSV Raporu Dışa Aktar",
        "btn_export_json": "JSON Raporu Dışa Aktar",
        "rep_mech_hdr": "Mekanizma",
        "rep_val_hdr": "Toplam PA Etkisi",
        "rep_age_hdr": "Yaş Grubu",
        "rep_cnt_hdr": "Değerlendirilen",
        "rep_up_dn_hdr": "Artan / Azalan",
        "rep_net_hdr": "Net PA",
        "rep_saved": "Rapor kaydedildi: {path}",
        # Settings tab
        "grp_general_set": "Genel Ayarlar",
        "lbl_language": "Arayüz Dili:",
        "lbl_version_info": "Sürüm Bilgisi:",
        "version_info_val": "FM Alantor Evolution v{ver}  |  Algoritma: fmde_v2.0 (Dinamik PA)",
        "grp_v2_params": "Gelişmiş fmde_v2.0 Parametreleri",
        "p_ramp": "ReconcileRampStep (varsayılan 0,05):",
        "p_sub": "Yedek Oyuncu Performans Ağırlığı (0,50 = %50):",
        "p_bt": "Potansiyel Kırılımı Maks. Katsayı (0,20 = %20):",
        "p_youth": "Altyapı Dinamik Taban Ağırlığı (0,30):",
        "p_ambig_dyn": "Dinamik maç kredisi ağırlığı (%5–%40) kullan",
        "p_ambig_min": "Dinamik Ağırlık Alt Sınırı (0,05 = %5):",
        "p_ambig_max": "Dinamik Ağırlık Üst Sınırı (0,40 = %40):",
        "p_ambig_step": "Dinamik Kredi Adımı (5,0 kredi = +%5):",
        "p_ambig_fix": "Sabit Ağırlık Yedeği (dinamik kapalıysa):",
        "p_act_max": "Yıllık Temel Aktiflik Kaybı (1,0 PA):",
        "p_inj_rel": "Sakatlık Hafifletme Katsayısı (0,60 = %60):",
        "p_age_18_20": "Aktiflik Yaş Katsayısı (18–20, varsayılan 0,10):",
        "p_age_21_23": "Aktiflik Yaş Katsayısı (21–23, varsayılan 0,40):",
        "p_age_24_30": "Aktiflik Yaş Katsayısı (24–30, varsayılan 1,00):",
        "p_age_31_33": "Aktiflik Yaş Katsayısı (31–33, varsayılan 0,50):",
        "p_age_34": "Aktiflik Yaş Katsayısı (34+, varsayılan 0,25):",
        "btn_save_settings": "Ayarları Kaydet",
        "btn_reset_defaults": "Varsayılanlara Dön",
        "dlg_saved_title": "Ayarlar Kaydedildi",
        "dlg_saved_body": "FMAE ayarları başarıyla kaydedildi.",
        "dlg_invalid_cfg": "Geçersiz Konfigürasyon",
        # About tab
        "about_dev": "Geliştirici: Cem Alantor",
        "about_ver": "Sürüm: v{ver}  •  Algoritma: fmde_v2.0  •  Lisans: GNU GPL v3.0",
        "about_desc": (
            "FM Alantor Evolution (FMAE), Football Manager 27 için tamamen ücretsiz, açık kaynaklı ve "
            "enjeksiyonsuz çalışan bağımsız bir topluluk projesidir. Oyuncuların gerçek performanslarına, "
            "aktiflik durumlarına ve sakatlık geçmişlerine göre Potential Ability (PA) değerlerini "
            "dinamik biçimde günceller; gerçek CA ve 54 oyuncu özelliğine asla müdahale etmez."
        ),
        "about_disclaimer": (
            "Yasal Uyarı: FM Alantor Evolution bağımsız bir topluluk projesidir; Sports Interactive veya SEGA "
            "ile hiçbir resmi bağlantısı yoktur. Football Manager, Sports Interactive Limited / SEGA'nın tescilli markasıdır."
        ),
        "about_licenses_title": "Açık Kaynak Lisansları ve Atıflar (GNU GPL v3.0)",
        "about_source_note": "Kaynak kodu paketi ve lisans metinleri (LICENSE, THIRD_PARTY_NOTICES.md, CREDITS.md) dağıtım paketiyle birlikte sunulur.",
        # Packages
        "pkg_1m": "1 Aylık (±1 PA)",
        "pkg_2m": "2 Aylık (±2 PA)",
        "pkg_3m": "3 Aylık (±3 PA)",
        "pkg_6m": "6 Aylık (±6 PA)",
        "pkg_half_season": "Yarım Sezon (±6 PA)",
        "pkg_full_season": "Tam Sezon (±12 PA)",
        "pkg_1y": "1 Yıllık (±12 PA)",
        "pkg_2y": "2 Yıllık (±24 PA)",
        "pkg_3y": "3 Yıllık (±36 PA)",
        "pkg_5y": "5 Yıllık (±60 PA)",
        "pkg_custom_range": "Özel Tarih Aralığı",
        "pkg_all_career": "Tüm Erişilebilir Geçmiş",
        # Reliability
        "rel_KESIN_DEGERLENDIRME": "Kesin Değerlendirme",
        "rel_YAKLASIK_DEGERLENDIRME": "Yaklaşık Değerlendirme",
        "rel_YETERSIZ_VERI": "Yetersiz Veri",
        # Progress
        "prog_starting": "Canlı FM27 oturumu okunuyor ve analiz başlatılıyor...",
        "prog_done": "Analiz tamamlandı: +{gained} / -{lost} (Net {net} PA, {chg} oyuncu değişti).",
        "prog_cancelled": "Analiz iptal edildi.",
    },
    "en": {
        "app_title": "FM Alantor Evolution (FMAE)",
        "slogan": "Performance Shapes Potential",
        "slogan_sub": "Performans Potansiyeli Şekillendirir",
        "window_title": "FM Alantor Evolution (FMAE) — v{ver}",
        # Tabs (5)
        "tab_overview": "Overview",
        "tab_players": "Players",
        "tab_reports": "Reports",
        "tab_settings": "Settings",
        "tab_about": "About",
        # Overview sections
        "grp_live_conn": "1. Live FM27 Connection",
        "lbl_conn_status": "Connection Status:",
        "lbl_fm_ver": "FM Version:",
        "lbl_platform": "Platform:",
        "lbl_game_date": "Game Date:",
        "lbl_players_live": "Active Players:",
        "btn_refresh_conn": "Refresh Connection",
        "btn_save_diag": "Save Compatibility Report",
        "btn_save_diag_busy": "Generating Report...",
        "btn_open_folder": "Open Folder",
        "btn_copy_report": "Copy Report",
        "btn_ok": "OK",
        "dlg_diag_copied": "The plain-text diagnostic report has been copied to your clipboard.",
        "dlg_diag_err_title": "Compatibility Report Error",
        "dlg_diag_err_body": "Could not generate or save the compatibility report:\n\n{err}",
        "status_waiting": "Waiting for FM27... Connects automatically when the game starts.",
        "status_no_career": "FM27 is running, but no career is loaded. Load a career to continue.",
        "status_unsupported": "Unsupported FM27 build — live PA writing is safely disabled.",
        "status_unsupported_detail": "Unsupported FM27 build ({plat} • {ver}) — live PA writing is safely disabled.",
        "status_ready": "Live connection ready",
        "status_ready_rc": "Live connection ready (RC — Career backup recommended before first PA apply)",
        "status_ready_readonly_beta": "Live connection ready (Read-Only Beta — PA Write Disabled)",
        "status_disconnected": "FM27 disconnected — will reconnect automatically when reopened.",
        "status_checking": "Checking FM27 connection...",
        "grp_package": "2. Development Package & Live Analysis",
        "lbl_package": "Development Package:",
        "pkg_combo_tooltip": (
            "Package caps apply per manual run (e.g. ±12 PA).\n"
            "PA updates do NOT run automatically — changes are only applied when you click 'Apply to Live Game'."
        ),
        "pkg_tip_suffix": "Cap applies per run. PA updates are never automatic — applied only when you confirm.",
        "lbl_apply_readonly_beta": (
            "Read-Only Beta Mode ({prof}): Analysis completed ({chg} players). "
            "Live PA writing remains safely disabled until Steam 27.2.1 live verification is completed."
        ),
        "dlg_diag_dir": "Select Folder to Save Compatibility Reports",
        "dlg_diag_saved_title": "Compatibility Report Saved",
        "dlg_diag_saved_body": "Privacy-safe compatibility reports saved:\n• {json_path}\n• {txt_path}",
        "lbl_custom_start": "Start:",
        "lbl_custom_end": "End:",
        "btn_analyze": "Start Live Analysis (Read-Only)",
        "btn_cancel": "Cancel",
        "lbl_ready_hint": "Updates Potential Ability (PA). Current Ability (CA) and all 54 attributes remain untouched.",
        "lbl_eff_cap": "Effective Package Cap:",
        "lbl_reliability": "Data Reliability:",
        "lbl_scope": "Evaluation Scope:",
        # KPIs
        "kpi_total": "Total Players",
        "kpi_eval": "Evaluated",
        "kpi_up": "PA Increased (↑)",
        "kpi_down": "PA Decreased (↓)",
        "kpi_unch": "PA Unchanged",
        "kpi_skip": "Excluded / Skipped",
        "kpi_world_pa": "World Mean PA (Before → After)",
        "kpi_net": "Net PA Change",
        "kpi_minmax": "Max Gain / Drop",
        "chk_zero_chart": "Show zero-change players (0) on chart",
        "chart_title": "FMAE PA Change Distribution (Effective Cap: ±{cap} PA)",
        "chart_empty": "No analysis data yet",
        # Apply section
        "grp_apply": "3. Apply PA Update to Live Game",
        "btn_apply": "Apply to Live Game",
        "lbl_apply_idle": "Verify live connection and run a package preview first.",
        "lbl_apply_ready": "Ready to apply: {chg} players will be updated (Effective Cap: ±{cap} PA, {rel}).",
        "lbl_apply_stale": "Connection or game session changed; previous preview was invalidated for safety. Please re-analyze.",
        "dlg_confirm_title": "Confirm Live PA Update",
        "dlg_confirm_backup_warn": (
            "Notice ({plat}): Live PA writing on this platform has not yet been verified in a real environment. "
            "We recommend backing up your career save before your first PA apply."
        ),
        "dlg_confirm_body": (
            "Package: {pkg}\n"
            "Players to update: {chg} (user excluded: {excl})\n"
            "PA Gained / Lost: +{gained} / -{lost} (Net {net})\n\n"
            "• Potential Ability (PA) values will be modified.\n"
            "• Current Ability (CA) and all 54 player attributes are NEVER touched.\n"
            "• Backing up your save before applying is strongly recommended.\n"
            "• Save your career normally inside FM27 afterwards to persist changes.\n\n"
            "Do you confirm applying this live PA update?"
        ),
        "dlg_done_title": "Live PA Update Completed",
        "dlg_done_body": "Successfully updated and verified PA for {cnt} players in the live FM27 session.\nCA and all player attributes were 100% preserved.\n\nSave your career normally inside FM27 to persist the changes.",
        "dlg_err_title": "Operation Error",
        # Players tab
        "lbl_search": "Search (Name/ID):",
        "lbl_club": "Club:",
        "lbl_pos": "Position:",
        "lbl_status": "Status:",
        "btn_clear_filters": "Clear Filters",
        "all_opt": "All",
        "st_up": "PA Up",
        "st_down": "PA Down",
        "st_unch": "Unchanged",
        "st_skip": "Skipped",
        "st_excl": "User Excluded",
        "det_title": "Player Details & Mechanism Breakdown",
        "det_hint": "Select a player from the table to inspect full calculation details.",
        "chk_exclude": "Exclude this player from live update (User Exception)",
        # Table columns
        "col_excl": "Excl.",
        "col_name": "Player Name",
        "col_uid": "Unique ID",
        "col_age": "Age",
        "col_pos": "Pos",
        "col_club": "Club",
        "col_league": "League",
        "col_season": "Season",
        "col_apps": "Apps",
        "col_mins": "Mins",
        "col_rat": "Avg Rat.",
        "col_ca": "CA",
        "col_old_pa": "Curr. PA",
        "col_new_pa": "New PA",
        "col_delta": "ΔPA",
        "col_status": "Status",
        "col_pro": "Pro",
        "col_sub": "Sub",
        "col_yr": "Youth/NonComp",
        "col_bt": "Breakthrough",
        "col_act": "Base Activity",
        "col_rel": "Inj. Relief",
        "col_rs": "RollSeason",
        "col_conf": "Reliability",
        "col_reason": "Evaluation Reason",
        # Reports tab
        "rep_title": "Mechanism & Age Group Summary",
        "btn_export_csv": "Export CSV Report",
        "btn_export_json": "Export JSON Report",
        "rep_mech_hdr": "Mechanism",
        "rep_val_hdr": "Total PA Impact",
        "rep_age_hdr": "Age Group",
        "rep_cnt_hdr": "Evaluated",
        "rep_up_dn_hdr": "Up / Down",
        "rep_net_hdr": "Net PA",
        "rep_saved": "Report exported: {path}",
        # Settings tab
        "grp_general_set": "General Settings",
        "lbl_language": "Interface Language:",
        "lbl_version_info": "Version Info:",
        "version_info_val": "FM Alantor Evolution v{ver}  |  Algorithm: fmde_v2.0 (Dynamic PA)",
        "grp_v2_params": "Advanced fmde_v2.0 Parameters",
        "p_ramp": "ReconcileRampStep (default 0.05):",
        "p_sub": "Substitute Performance Weight (0.50 = 50%):",
        "p_bt": "Potential Breakthrough Max Bonus (0.20 = 20%):",
        "p_youth": "Youth Dynamic Base Weight (0.30):",
        "p_ambig_dyn": "Use dynamic match-credit weight (5%–40%)",
        "p_ambig_min": "Dynamic Weight Min (0.05 = 5%):",
        "p_ambig_max": "Dynamic Weight Max (0.40 = 40%):",
        "p_ambig_step": "Dynamic Credit Step (5.0 credit = +5%):",
        "p_ambig_fix": "Fixed Fallback Weight (when dynamic off):",
        "p_act_max": "Annual Base Activity Loss (1.0 PA):",
        "p_inj_rel": "Injury Relief Max Factor (0.60 = 60%):",
        "p_age_18_20": "Activity Age Multiplier (18–20, default 0.10):",
        "p_age_21_23": "Activity Age Multiplier (21–23, default 0.40):",
        "p_age_24_30": "Activity Age Multiplier (24–30, default 1.00):",
        "p_age_31_33": "Activity Age Multiplier (31–33, default 0.50):",
        "p_age_34": "Activity Age Multiplier (34+, default 0.25):",
        "btn_save_settings": "Save Settings",
        "btn_reset_defaults": "Reset to Defaults",
        "dlg_saved_title": "Settings Saved",
        "dlg_saved_body": "FMAE settings saved successfully.",
        "dlg_invalid_cfg": "Invalid Configuration",
        # About tab
        "about_dev": "Developer: Cem Alantor",
        "about_ver": "Version: v{ver}  •  Algorithm: fmde_v2.0  •  License: GNU GPL v3.0",
        "about_desc": (
            "FM Alantor Evolution (FMAE) is a free, open-source, injection-free independent community tool "
            "for Football Manager 27. It dynamically updates Potential Ability (PA) based on real match "
            "performance, activity, and injury context — without ever touching Current Ability (CA) or player attributes."
        ),
        "about_disclaimer": (
            "Disclaimer: FM Alantor Evolution is an independent community project and is not affiliated with, "
            "endorsed by, or sponsored by Sports Interactive or SEGA. Football Manager is a registered trademark of Sports Interactive Limited / SEGA."
        ),
        "about_licenses_title": "Open-Source Licenses & Attributions (GNU GPL v3.0)",
        "about_source_note": "Full corresponding source code and license files (LICENSE, THIRD_PARTY_NOTICES.md, CREDITS.md) are distributed with this package.",
        # Packages
        "pkg_1m": "1 Month (±1 PA)",
        "pkg_2m": "2 Months (±2 PA)",
        "pkg_3m": "3 Months (±3 PA)",
        "pkg_6m": "6 Months (±6 PA)",
        "pkg_half_season": "Half Season (±6 PA)",
        "pkg_full_season": "Full Season (±12 PA)",
        "pkg_1y": "1 Year (±12 PA)",
        "pkg_2y": "2 Years (±24 PA)",
        "pkg_3y": "3 Years (±36 PA)",
        "pkg_5y": "5 Years (±60 PA)",
        "pkg_custom_range": "Custom Date Range",
        "pkg_all_career": "All Accessible History",
        # Reliability
        "rel_KESIN_DEGERLENDIRME": "Exact Evaluation",
        "rel_YAKLASIK_DEGERLENDIRME": "Approximate Evaluation",
        "rel_YETERSIZ_VERI": "Insufficient Data",
        # Progress
        "prog_starting": "Reading live FM27 session and running analysis...",
        "prog_done": "Analysis complete: +{gained} / -{lost} (Net {net} PA, {chg} players changed).",
        "prog_cancelled": "Analysis cancelled.",
    },
}


def tr(lang: str, key: str, **kwargs) -> str:
    table = STRINGS.get(lang, STRINGS["tr"])
    text = table.get(key, STRINGS["tr"].get(key, key))
    return text.format(**kwargs) if kwargs else text


def fmt_int(val: int, lang: str = "tr") -> str:
    s = f"{val:,}"
    return s.replace(",", ".") if lang == "tr" else s


def fmt_float(val: float, decimals: int = 2, lang: str = "tr") -> str:
    s = f"{val:.{decimals}f}"
    return s.replace(".", ",") if lang == "tr" else s


def fmt_date(d: date | str | None, lang: str = "tr") -> str:
    if d is None:
        return "-"
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except ValueError:
            return d
    return d.strftime("%d.%m.%Y") if lang == "tr" else d.strftime("%Y-%m-%d")


def translate_reason(reason: str, lang: str) -> str:
    """Translate core Turkish engine reason strings cleanly into English when `lang == 'en'`."""
    if lang != "en" or not reason:
        return reason
    replacements = [
        ("beklentinin üstünde", "above expectation"),
        ("beklentinin altında", "below expectation"),
        ("fark ", "diff "),
        ("sanal net ", "virtual net "),
        ("genç iki yönlü PA artışı (≤24 yaş):", "young two-way PA gain (≤24):"),
        ("genç iki yönlü PA düşüşü (≤24 yaş):", "young two-way PA drop (≤24):"),
        ("tavanında iyi oynuyor", "outperforming at PA ceiling"),
        ("potansiyel kırılımı", "potential breakthrough"),
        ("alternatif yedek performansı", "substitute performance"),
        ("ayrıştırılamayan altyapı/hazırlık", "non-competitive youth/friendly"),
        ("resmi altyapı", "official youth"),
        ("resmi rezerv", "official reserve"),
        ("düşük aktiflik kaybı", "low-activity decay"),
        ("kulüpsüzlük aktiflik kaybı", "free-agent activity decay"),
        ("sakatlık hafifletmesi", "injury relief"),
        ("dönem ölçeği", "period scale"),
        ("üst üste", "consecutive"),
        ("kötü sezon", "bad seasons"),
        ("PA değişmedi", "PA unchanged"),
        ("sezon kronolojik", "seasons chronological"),
        ("tamamlanmış sezon lig istatistiği bulunamadı", "no completed-season league stats"),
        ("yetersiz maç/dakika", "insufficient apps/minutes"),
        ("eksik veya geçersiz lig puanı", "missing or invalid league rating"),
        ("çoğunlukla yedek", "mostly substitute"),
        ("doğrulanmış maç fırsatı / kulüpsüzlük süresi kanıtı yok", "no verified match-opportunity evidence"),
        ("yaş altı aktiflik muafiyeti", "under-age activity exemption"),
        ("yeterli toplam dakika", "sufficient total minutes"),
        ("ağırlık", "weight"),
        ("temel", "base"),
        ("ham", "raw"),
        ("yaş×", "age×"),
        ("dk=", "min="),
    ]
    out = reason
    for src, dst in replacements:
        out = out.replace(src, dst)
    return out
