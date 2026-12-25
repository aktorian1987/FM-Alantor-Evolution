using System;
using System.IO;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;

namespace DynamicAbility
{
    /// <summary>
    /// Yükleyicinin (src/DynamicAbility.Loader) çağırdığı giriş noktası. Bu derleme BepInEx eklentisi değil:
    /// <c>DynamicAbility.Logic.bin</c> olarak kurulur, yükleyici onu bellekten yükler ve dosya değişince oyun açıkken
    /// yeniden yükler. Yeniden yüklemede eski sürümün paneli kapatılır; durum zaten diskte (durum-/panel-*.json).
    /// </summary>
    public static class Entry
    {
        private static Controller _controller;

        public static void Start(ConfigFile config, ManualLogSource log, Il2CppSystem.Object owner, bool reload)
        {
            Plugin.Init(config, log);
            Plugin.MigrateNames();
            // Yönetim uygulaması (Haziran 2027): eklenti kapalıyken de denetleyici çalışır (yalnızca canlı durum + komutlar), böylece
            // uygulamadan açılıp kapatılabilir.
            _controller = new Controller(owner);
            if (!Plugin.Enabled.Value) Plugin.L.LogInfo("Dynamic Ability ayarlarda kapalı (yönetim uygulamasından açılabilir).");
            Plugin.L.LogInfo($"Dynamic Ability {Plugin.Version} {(reload ? "yeniden " : "")}yüklendi (yazma modu: {Plugin.WriteMode.Value}; çıktı: {Plugin.OutputFolder()})");
            if (reload) _controller.NotifyReloaded();
        }

        public static void Update() => _controller?.Update();

        public static bool CanUnload() => _controller == null || _controller.CanUnload;

        public static void Shutdown()
        {
            try { _controller?.Shutdown(); }
            finally { _controller = null; }
        }
    }

    internal static class Plugin
    {
        public const string Version = "0.9.0-beta";

        internal static ManualLogSource L;
        internal static ConfigFile Cfg; // yönetim uygulamasının "ayarlar" komutu için (Reload)
        internal static ConfigEntry<bool> Enabled;
        internal static ConfigEntry<string> HotkeyText;
        internal static ConfigEntry<int> MinDaysBetweenUpdates;
        internal static ConfigEntry<bool> Diagnostics;
        internal static ConfigEntry<string> WriteMode;
        internal static ConfigEntry<string> WriteCareers;
        internal static ConfigEntry<string> ActiveCareers;
        internal static ConfigEntry<string> PanelHotkey;
        internal static ConfigEntry<bool> AutoUpdate;
        internal static ConfigEntry<int> AutoIntervalDays;
        internal static ConfigEntry<bool> ShowToast;
        internal static ConfigEntry<string> WriteTestHotkey;
        internal static ConfigEntry<int> WriteTestAmount;
        internal static ConfigEntry<string> DiscoveryHotkey;
        internal static ConfigEntry<int> LeagueCount;
        internal static ConfigEntry<string> LeagueContinent;
        internal static ConfigEntry<bool> HolidaySnapshots;
        internal static ConfigEntry<bool> LockDuringUpdate;
        internal static ConfigEntry<int> UpdateDayOfMonth;
        internal static ConfigEntry<bool> ChunkedUpdate;
        internal static ConfigEntry<bool> InGameDisplay;
        internal static ConfigEntry<string> Impact;

        /// <summary>Config girdileri; yeniden yüklemede aynı anahtarlar mevcut girdiyi döndürür (değerler korunur).</summary>
        internal static void Init(ConfigFile Config, ManualLogSource log)
        {
            L = log;
            Output.Warn = m => log.LogWarning(m);
            Cfg = Config;
            Enabled = Config.Bind("General", "Enabled", true, "Turn FMDY on or off.");
            HotkeyText = Config.Bind("General", "Hotkey", "Ctrl+F6",
                "Manual update (same as 'Refresh lists now' in the app): reads the leagues while the game is idle and updates them if an update is due. Format: [Ctrl+][Shift+][Alt+]<F1-F24, A-Z, 0-9>.");
            MinDaysBetweenUpdates = Config.Bind("General", "MinDaysBetweenUpdates", 14,
                "If the manual update is pressed sooner than this many game days after the last update, only a preview is written and nothing advances.");
            // Yayın varsayılanı (denetim 05.12.2026): "Test" yeni kullanıcıda hiçbir şeyi değiştirmiyor, uygulama yine "All good" diyordu.
            // Yazma zaten yalnızca "Bu kariyerde başlat" (onaylı) denmiş kariyerlerde; mevcut cfg dosyalarındaki değer korunur.
            WriteMode = Config.Bind("General", "WriteMode", ConfigValues.Started,
                "Changing players: 'Started' = in every career FMDY was started in (recommended); 'WatchOnly' = never change players, only follow them; "
                + "'Test' = only in saves with 'test' in their name. In a career where FMDY wasn't started nothing happens in any mode.");
            // Kullanıcı (01.12.2026, asıl kariyere geçiş hazırlığı): "Acik" bilgisayardaki bütün kayıtlara yazıyordu -> seçili kariyerler.
            // Kullanıcı (01.12.2026: "kariyer açınca direkt okumasın, başla tuşu olsun"): FMDY yalnızca başlatılan kariyerlerde çalışır.
            ActiveCareers = Config.Bind("General", "ActiveCareers", "",
                "Careers FMDY runs in (file prefixes, the second field in careers.txt), comma-separated. Nothing is read or changed in other careers. 'Start in this career' adds to this list.");
            WriteCareers = Config.Bind("General", "WriteCareers", "",
                "No longer used: players change in every career listed in ActiveCareers.");
            AutoUpdate = Config.Bind("General", "AutoUpdate", true,
                "Update on its own as the game date moves on (during the league season, while the game is idle). When off, only with the hotkey.");
            AutoIntervalDays = Config.Bind("General", "AutoIntervalDays", 18,
                "Game days between automatic updates when UpdateDayOfMonth is 0.");
            PanelHotkey = Config.Bind("General", "PanelHotkey", "Ctrl+F9",
                "Opens or closes the in-game FMDY panel (status, on/off, leagues, update now, open the app).");
            ShowToast = Config.Bind("General", "ShowToast", true,
                "Show a short notification in the bottom-right corner after an update.");
            LeagueCount = Config.Bind("Leagues", "LeagueCount", 10,
                "No longer used: leagues are chosen per career (Ctrl+F9 > Leagues or the FMDY app; leagues-<prefix>.txt).");
            LeagueContinent = Config.Bind("Leagues", "LeagueContinent", "Europe",
                "Continent the league list comes from (Europe; the game language doesn't matter). Empty = the top leagues of the whole world.");
            Diagnostics = Config.Bind("Developer", "Diagnostics", false,
                "Developer: also write raw read dumps (catalog.txt) and property names.");
            // Araştırma (01.12.2026): Ctrl+F6'nın yanında, varsayılan açık ve ikinci basışta bütün kadroya yazıyordu -> varsayılan kapalı.
            WriteTestHotkey = Config.Bind("Developer", "WriteTestHotkey", "",
                "Developer write test, only in saves with 'test' in their name. Empty = off (recommended).");
            DiscoveryHotkey = Config.Bind("Developer", "DiscoveryHotkey", "",
                "Developer league discovery (writes discovery-*.txt, never changes the game). Empty = off (recommended).");
            UpdateDayOfMonth = Config.Bind("General", "UpdateDayOfMonth", 10,
                "Day of the month the update runs on, every second month (1-28). 0 = every AutoIntervalDays game days.");
            LockDuringUpdate = Config.Bind("General", "LockDuringUpdate", true,
                "Hold the game while a one-go update runs (Continue and holiday can't be pressed; progress and a Cancel button are shown; at most 6 minutes). "
                + "With ChunkedUpdate on, only used for manual updates, tournament awards and periods more than 10 days late.");
            // Kullanıcı (04.12.2026: "2 ayda bir oyunu durdurma, oyun ilerlerse yapamama ... çok mini parçalara bölerek çözebilir miyiz"):
            // otomatik güncelleme ekranı kilitlemeden, oyun boştayken lig lig yapılır; Devam'a basılınca o an okunan lig bırakılır,
            // kalanlar sonraki duraklamada sürer.
            ChunkedUpdate = Config.Bind("General", "ChunkedUpdate", true,
                "Update without pausing: automatic updates run league by league while the game is idle. Pressing Continue leaves the current league "
                + "for later; the rest continue the next time the game stops. A period more than 10 days late is updated in one go.");
            // Kullanıcı (04.12.2026): "oyunda özgün tema kullananlar için oyun dışı kullanma seçeneği; oyun içindeki görselleştirmeleri
            // kaldırırız" -> kapalıyken portaldaki FMDY sekmesi ve oyuncu profilindeki bölüm eklenmez (FMDY uygulaması kullanılır).
            InGameDisplay = Config.Bind("General", "InGameDisplay", true,
                "In-game display: the Portal FMDY tab and season form on the player profile. Skin users can turn it off and use the FMDY app.");
            // Kullanıcı (08.12.2026): "ayar seçeneği ekleyelim, şimdiki ayarı uzun süre test ettik, kullanıcı hangisini istediğini seçsin".
            Impact = Config.Bind("General", "Impact", ConfigValues.Standard,
                "Form impact: 'Standard' (default, tested the longest) or 'Stronger' (great and poor seasons leave a bigger mark; league and age "
                + "averages stay the same). Applies from the next update.");
            HolidaySnapshots = Config.Bind("General", "HolidaySnapshots", true,
                "No longer used (holiday is handled by the update when you return). Kept so older settings files still load.");
            WriteTestAmount = Config.Bind("Developer", "WriteTestAmount", 10,
                "Developer write test amount.");
        }

        /// <summary>
        /// 08.12.2026 (kullanıcı: "türkçe kısım kalmasın, dosya falan filan"): ayar değerleri İngilizceye (Secili -> Started,
        /// Guclu -> Stronger) ve veri klasöründeki eski Türkçe adlar yenilerine bir kez taşınır. Taşınamayan (kilitli) öğe kalırsa
        /// FMDY bu oturumda duraklar: eski adlı durum dosyası görülmeyip lig "sıfırdan başlamış" sanılmasın.
        /// </summary>
        internal static void MigrateNames()
        {
            string wm = ConfigValues.WriteMode(WriteMode.Value);
            if (wm != WriteMode.Value) { L.LogInfo($"Ayar: WriteMode '{WriteMode.Value}' -> '{wm}'."); WriteMode.Value = wm; }
            string im = ConfigValues.Impact(Impact.Value);
            if (im != Impact.Value) { L.LogInfo($"Ayar: Impact '{Impact.Value}' -> '{im}'."); Impact.Value = im; }
            int failed;
            try { failed = DataNames.Migrate(OutputFolder(), m => L.LogInfo(m)); }
            catch (Exception e) { L.LogError("Dosya adları taşınamadı: " + e); failed = 1; }
            NamesMigrationFailed = failed > 0;
            if (NamesMigrationFailed)
                L.LogWarning("Bazı FMDY dosyaları taşınamadı (başka bir program kullanıyor olabilir); FMDY bu oturumda duraklatıldı. Oyunu yeniden başlatın.");
        }

        /// <summary>Eski dosya adları taşınamadıysa true: FMDY bu oturumda okuma/yazma yapmaz (güvenli mod).</summary>
        internal static bool NamesMigrationFailed;

        internal static string OutputFolder() => Path.Combine(Paths.BepInExRootPath, "DynamicAbility");
    }
}
