using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;

namespace DynamicAbility
{
    /// <summary>
    /// Ctrl+F9 sade paneli (kullanıcı, 04.12.2026: "Ctrl+F9 ile sadece uygulamayı açıp kapama ve bazı ayarlar; geri kalanı portaldaki
    /// FMDY sekmesinde; özgün tema kullananlar için oyun dışı kullanma seçeneği, oyun içi görselleri kaldırma"). İngilizce.
    /// Durum + ayarlar (FMDY açık/kapalı, oyun içi görünüm, bildirimler, oyunu durdurmadan güncelleme) + "Update now" ve
    /// "Open FMDY app" (oyun dışındaki yönetim uygulaması; yolu, uygulama çalışırken görülüp kaydedilir).
    /// </summary>
    internal sealed partial class Controller
    {
        private const string AppPathFile = DataNames.AppPathFile;

        private GamePanel.CompactModel BuildCompact()
        {
            var m = new GamePanel.CompactModel();
            string career = CurrentCareerName ?? (_worldClock.IsRunning ? "Recognising the career… (leave the game idle for about 30 seconds)" : "No career loaded");
            if (CurrentCareerName != null) career += CareerActive == true ? "  (FMDY on in this career)" : "  (FMDY not started in this career)";
            m.Lines.Add(("Career", career));
            m.Lines.Add(("Game date", _lastSeenDate?.ToString("d MMM yyyy", CultureInfo.InvariantCulture) ?? "-"));
            // 07.12.2026 (son test): başlatılmamış kariyerde "Next update 14 Sep" + "Ready" yazıyordu (o tarih yalnızca yeniden
            // denetim zamanı, güncelleme yapılmayacak).
            bool notStarted = CurrentCareerName != null && CareerActive == false;
            m.Lines.Add(("Next update", notStarted ? "- (not started)" : _nextAutoCheck?.ToString("d MMM yyyy", CultureInfo.InvariantCulture) ?? "-"));
            bool busy = _reader.Busy || _cycle != null;
            m.Lines.Add(("Status", !Plugin.Enabled.Value ? "Off" : busy ? "Updating…" : notStarted ? "Not started in this career" : "Ready"));

            m.Toggles.Add(("FMDY", "Turn the whole mod on or off.", Plugin.Enabled.Value, () =>
            {
                Plugin.Enabled.Value = !Plugin.Enabled.Value;
                _nextAutoCheck = null; _readSoon = Plugin.Enabled.Value; if (!_readSoon) _askedRead = false;
                Plugin.L.LogInfo("Ctrl+F9: FMDY " + (Plugin.Enabled.Value ? "açıldı." : "kapatıldı."));
            }));
            m.Toggles.Add(("In-game display", "FMDY tab in the Portal and season form on player profiles. Turn off if you use a custom skin.",
                Plugin.InGameDisplay.Value, () =>
                {
                    Plugin.InGameDisplay.Value = !Plugin.InGameDisplay.Value;
                    if (!Plugin.InGameDisplay.Value) { RemoveNavElements(); RemoveProfileElements(); }
                    Plugin.L.LogInfo("Ctrl+F9: oyun içi görünüm " + (Plugin.InGameDisplay.Value ? "açıldı." : "kapatıldı."));
                }));
            m.Toggles.Add(("Notifications", "Short messages in the corner after an update.", Plugin.ShowToast.Value,
                () => Plugin.ShowToast.Value = !Plugin.ShowToast.Value));
            m.Toggles.Add(("Update without pausing", "Read the leagues one by one while the game is idle, instead of locking the screen.",
                Plugin.ChunkedUpdate.Value, () => Plugin.ChunkedUpdate.Value = !Plugin.ChunkedUpdate.Value));

            // Kariyer açık (dünya yüklü) ve bu kariyerde kapalı olduğu bilinmiyorsa (otomatik güncelleme kapalıyken kariyer ilk
            // okumada öğrenilir; denetim 04.12.2026: CareerActive null kalınca düğme hiç açılmıyordu).
            bool canUpdate = Plugin.Enabled.Value && !busy && CareerActive != false && _worldClock.IsRunning;
            // Lig seçimi (07.12.2026): başlatılmamış kariyerde liste doğrudan görünür (başlatırken seçilir); başlatılmışta "Leagues".
            var options = CurrentCareer != null && _optionsSave == CurrentCareer ? LeagueOptions : null;
            bool showLeagues = options != null && (notStarted || _leaguesOpen);
            if (showLeagues)
            {
                // Kısa etiket (ülke; ikinci lig "Ülke 2") + altında ligin adı ya da uyarı (21 lig iki sütuna sığsın).
                var shortNames = ShortLeagueLabels(options.Select(o => o.Key));
                m.Leagues = options.Select(o => ((o.Own ? "★ " : "") + shortNames[o.Key],
                                                 o.NotPlayed && !o.Own ? "NOT PLAYABLE in your save" : o.Own ? o.Name + " · your league" : o.Name,
                                                 o.On, o.Own, o.NotPlayed && !o.Own, o.Own ? (Action)null : () => ToggleLeague(o.Key))).ToList();
                m.LeaguesHint = notStarted
                    ? $"Choose up to {MaxLeaguesOn} leagues for FMDY to follow in this career ({options.Count(o => o.On)}/{MaxLeaguesOn} on). Only turn on leagues that are added as playable in your save. You can change this later."
                    : $"{options.Count(o => o.On)}/{MaxLeaguesOn} leagues on. Changes apply from the next update. A league you turn on is read at the next update; if its season is already under way, players can move by at most 1 at that first update.";
            }

            // Kutu açık kalır: sonuç (ör. "the game is busy") kutunun içinde görünür; kilitli güncelleme başlarsa kutu kendiliğinden kapanır.
            // Oyun içinden başlatma (07.12.2026 son test: uygulama kapalıyken kullanıcı FMDY'yi başlatamıyordu). Uygulamadaki gibi
            // onaylı: ilk tık uyarır, 10 sn içinde ikinci tık başlatır.
            if (notStarted && Plugin.Enabled.Value && !string.IsNullOrEmpty(CurrentCareer))
            {
                bool confirming = (DateTime.Now - _startAskedAt).TotalSeconds < 10;
                int on = options?.Count(o => o.On) ?? 0;
                m.Actions.Add((confirming ? "Click again: start (players will change)" : "Start FMDY in this career", true, () =>
                {
                    if (options != null && on == 0) { _panel.ShowMessage("Turn on at least one league first."); return; }
                    if (on > MaxLeaguesOn) { _panel.ShowMessage($"You can follow up to {MaxLeaguesOn} leagues. Turn {on - MaxLeaguesOn} off first."); return; }
                    if ((DateTime.Now - _startAskedAt).TotalSeconds >= 10)
                    {
                        _startAskedAt = DateTime.Now;
                        _panel.ShowMessage($"FMDY will start in \"{CurrentCareerName}\" with {on} leagues: players' ability will change every second month based on their form. "
                                           + "If the season is already under way, the first update can already move players by up to 1. Your save is backed up before the first write. Click again within 10 seconds to start.");
                        return;
                    }
                    _startAskedAt = DateTime.MinValue;
                    StartInThisCareer();
                }, false));
            }
            else if (showLeagues)
                m.Actions.Add(("Done", true, CloseLeagues, false));
            if (!notStarted && !showLeagues)
            {
                m.Actions.Add(("Update now", canUpdate, () => StartRead(auto: false), false));
                if (options != null) m.Actions.Add(($"Leagues ({options.Count(o => o.On)}/{MaxLeaguesOn} on)", true, () => { _leaguesOpen = true; _leaguesChanged = false; }, false));
            }
            m.Actions.Add(("Open FMDY app", true, OpenApp, false));

            m.Footer = !Plugin.Enabled.Value
                ? "FMDY is off: nothing is read or changed. Turn it back on here (Ctrl+F9) or in the FMDY app."
                : Plugin.InGameDisplay.Value
                ? "League tables and player pages are on the FMDY tab in the Portal. The FMDY app works outside the game too."
                : "In-game display is off: use the FMDY app for league tables and settings.";
            return m;
        }

        private DateTime _startAskedAt = DateTime.MinValue;

        /// <summary>Açık kariyeri ActiveCareers'a ekler (uygulamadaki "Start in this career" ile aynı) ve hemen kontrol başlatır.</summary>
        private void StartInThisCareer()
        {
            PersistSelection(); // varsayılan seçim de kalıcı olsun
            var list = (Plugin.ActiveCareers.Value ?? "").Split(',').Select(x => x.Trim()).Where(x => x.Length > 0).ToList();
            if (!list.Contains(CurrentCareer)) list.Add(CurrentCareer);
            Plugin.ActiveCareers.Value = string.Join(",", list); // BepInEx ayar dosyasına hemen yazar
            Plugin.Cfg?.Save();
            _nextAutoCheck = null; _readSoon = true; _askedRead = true;
            CareerActive = true; // Ctrl+F9 hemen "başlatıldı" göstersin (sonraki kontrolü beklemeden)
            _leaguesOpen = false;
            string leagues = LeagueOptions == null ? "" : string.Join(", ", LeagueOptions.Where(o => o.On).Select(o => o.Key));
            Plugin.L.LogInfo($"Ctrl+F9: FMDY bu kariyerde başlatıldı (\"{CurrentCareerName}\", önek {CurrentCareer}). Ligler: {leagues}");
            _panel.ShowMessage($"FMDY started in \"{CurrentCareerName}\". The leagues are read while the game is idle.");
        }

        /// <summary>Ctrl+F9 lig listesini kapatır; seçim değiştiyse oyun boştayken yeniden kontrol (yeni lig ilk kez okunur).</summary>
        private void CloseLeagues()
        {
            _leaguesOpen = false;
            if (!_leaguesChanged) return;
            _leaguesChanged = false;
            if (CareerActive == true) { _nextAutoCheck = null; _readSoon = true; }
            _panel.ShowMessage("League choice saved. It applies from the next update.");
        }

        /// <summary>Oyun dışındaki FMDY uygulamasını açar (çalışıyorsa söyler).</summary>
        private void OpenApp()
        {
            if (FindApp(out bool running) is string path)
            {
                // Denetim #24 (04.12.2026): açıksa (küçültülmüş olsa da) öne getirilir.
                if (running) { _panel.ShowMessage(BringAppToFront() ? "The FMDY app is now in front (Alt+Tab to come back to the game)." : "The FMDY app is already open (check the taskbar)."); return; }
                try
                {
                    Process.Start(new ProcessStartInfo(path) { UseShellExecute = true, WorkingDirectory = Path.GetDirectoryName(path) ?? "" });
                    _panel.ShowMessage("Opening the FMDY app…");
                    Plugin.L.LogInfo("Ctrl+F9: FMDY uygulaması açılıyor: " + path);
                }
                catch (Exception e)
                {
                    _panel.ShowMessage("Could not open the FMDY app: " + e.Message);
                    Plugin.L.LogWarning("FMDY uygulaması açılamadı: " + e.Message);
                }
                return;
            }
            _panel.ShowMessage("FMDY app not found. Start it once from its folder or desktop shortcut; FMDY remembers it after that.");
        }

        /// <summary>
        /// Uygulamanın yolu: çalışıyorsa süreçten (ve kaydedilir), yoksa kaydedilen yol, yoksa masaüstündeki FMDY kısayolu.
        /// </summary>
        private static string FindApp(out bool running)
        {
            running = false;
            string saved = Path.Combine(Plugin.OutputFolder(), AppPathFile);
            try
            {
                foreach (var p in Process.GetProcessesByName("FMDY"))
                {
                    string path = null;
                    try { path = p.MainModule?.FileName; } catch (Exception) { }
                    if (path == null) continue;
                    running = true;
                    try { if (!File.Exists(saved) || File.ReadAllText(saved).Trim() != path) File.WriteAllText(saved, path); } catch (Exception) { }
                    return path;
                }
            }
            catch (Exception) { }
            try { if (File.Exists(saved)) { var s = File.ReadAllText(saved).Trim(); if (File.Exists(s)) return s; } } catch (Exception) { }
            // Sürükle-bırak paketi (08.12.2026; kullanıcı: "exe'yi açmak zorunda olmasın, Ctrl+F9'dan açabiliyor"): uygulama eklentinin yanında.
            try
            {
                var bundled = Path.Combine(BepInEx.Paths.PluginPath, "DynamicAbility", "FMDY.exe");
                if (File.Exists(bundled)) return bundled;
            }
            catch (Exception) { }
            // Kısayol: kullanıcının ve ortak masaüstü, Başlat menüsü.
            foreach (var place in new[] { Environment.SpecialFolder.DesktopDirectory, Environment.SpecialFolder.CommonDesktopDirectory,
                                          Environment.SpecialFolder.Programs, Environment.SpecialFolder.CommonPrograms })
            {
                try
                {
                    var lnk = Path.Combine(Environment.GetFolderPath(place), "FMDY.lnk");
                    if (File.Exists(lnk)) return lnk;
                }
                catch (Exception) { }
            }
            return null;
        }

        private static bool BringAppToFront()
        {
            try
            {
                foreach (var p in Process.GetProcessesByName("FMDY"))
                {
                    IntPtr h = p.MainWindowHandle;
                    if (h == IntPtr.Zero) continue;
                    if (IsIconic(h)) ShowWindow(h, 9); // SW_RESTORE
                    return SetForegroundWindow(h);
                }
            }
            catch (Exception) { }
            return false;
        }

        [System.Runtime.InteropServices.DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hWnd);
        [System.Runtime.InteropServices.DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr hWnd, int cmd);
        [System.Runtime.InteropServices.DllImport("user32.dll")] private static extern bool IsIconic(IntPtr hWnd);
    }
}
