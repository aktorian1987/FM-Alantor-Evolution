using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

namespace DynamicAbility.App
{
    public partial class MainWindow : Window
    {
        private readonly DispatcherTimer _timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        private int _tick;
        private long _pendingCommand;
        private string _pendingLabel;
        private DateTime _pendingSince;

        private static readonly Brush Green = Ui.Up;
        private static readonly Brush Yellow = Ui.Warn;
        private static readonly Brush Red = Ui.Down;
        private static readonly Brush Grey = Ui.Brush("#6F7486");

        private readonly LeaguesView _leagues = new LeaguesView();
        private readonly LeaguesView _report = new LeaguesView(true);
        private bool _reportReady;
        private bool _leaguesReady;
        private string _liveCareer;
        private string _ownPath;
        private string _overviewKey;

        private const int PageOverview = 0, PageLeagues = 1, PageReport = 2, PageLog = 3, PageSettings = 4;

        [DllImport("dwmapi.dll")] private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);

        public MainWindow()
        {
            InitializeComponent();
            // 10.12.2026 denetim: 1080p ekranda %150 ölçekte pencere ekrana sığmıyor, başlık çubuğu ekranın üstünde kalıyordu.
            var work = SystemParameters.WorkArea;
            MinWidth = Math.Min(MinWidth, work.Width); MinHeight = Math.Min(MinHeight, work.Height);
            Width = Math.Min(Width, work.Width); Height = Math.Min(Height, work.Height);
            GameFolder.Detect();
            LeaguesHost.Content = _leagues;
            ReportHost.Content = _report;
            HelpLegend.Content = Ui.Legend();
            WatchList.Changed += () => RefreshOverview();
            _timer.Tick += (s, e) => Tick();
            Nav.SelectionChanged += (s, e) =>
            {
                if (Nav.SelectedIndex == PageLeagues) EnsureLeagues();
                if (Nav.SelectedIndex == PageReport && !_reportReady) { _reportReady = true; _report.Init(DebugCareer ?? _liveCareer); }
                if (Nav.SelectedIndex == PageLog) RefreshLog();
                if (Nav.SelectedIndex == PageSettings) ReloadSettings(); // oyunda (Ctrl+F9) değişen ayarlar görünsün
            };
            SourceInitialized += (s, e) => DarkTitleBar();
            Loaded += (s, e) => { Tick(); ReloadSettings(); RefreshLog(); RefreshOverview(); _timer.Start(); };
        }

        /// <summary>Windows 11 başlık çubuğunu da koyu yapar (desteklenmiyorsa sessizce geçer).</summary>
        private void DarkTitleBar()
        {
            try
            {
                var h = new WindowInteropHelper(this).Handle;
                int on = 1; DwmSetWindowAttribute(h, 20, ref on, sizeof(int));
                int caption = 0x00211A16; // #12141B (BGR)
                DwmSetWindowAttribute(h, 35, ref caption, sizeof(int));
            }
            catch (Exception) { }
        }

        /// <summary>Geliştirme testi (App --render): sayfa seç.</summary>
        internal void DebugPage(int index) => Nav.SelectedIndex = index;
        internal void DebugReport(string season, string tab) { _report.DebugSelect(season); if (tab != null) _report.DebugOpen("sekme:" + tab); }
        internal static string DebugCareer; // --render: ana sayfa bu kariyerle çizilsin

        private void EnsureLeagues()
        {
            if (_leaguesReady) return;
            _leaguesReady = true;
            _leagues.Init(_liveCareer);
        }

        private sealed class LogItem
        {
            public string Level { get; set; }
            public string Text { get; set; }
            public Brush LevelBrush { get; set; }
            public Brush LevelBack { get; set; }
        }

        // ── Durum ────────────────────────────────────────────────────────

        private void Tick()
        {
            _tick++;
            FmFolder.Text = GameFolder.Root ?? "not found — use \"Change\" to choose the FM 27 folder";
            if (GameFolder.Root == null)
            {
                SetState("FM folder not found", "Use the \"Change\" button in Settings to choose the folder where Football Manager 27 is installed.", Red, "No folder");
                EnableActions(false, false);
                return;
            }

            bool fm = GameFolder.FmRunning();
            var st = LiveStatus.Read();
            bool fresh = fm && st != null && LiveStatus.AgeSeconds() < 10;
            bool? door = Doorstop.Enabled();

            // Denetim (04.12.2026): BepInEx yoksa "FM açılıyor…" diye sonsuza dek beklemesin.
            bool bepinex = Directory.Exists(Path.Combine(GameFolder.Root, "BepInEx", "core")) && door != null;
            // Denetim (05.12.2026): BepInEx var ama FMDY eklentisi yoksa "FM açılıyor…" diye sonsuza dek bekliyordu.
            bool plugin = File.Exists(Path.Combine(GameFolder.Root, "BepInEx", "plugins", "DynamicAbility", "DynamicAbility.dll"))
                          && File.Exists(Path.Combine(GameFolder.Root, "BepInEx", "plugins", "DynamicAbility", "DynamicAbility.Logic.bin"));
            if (!bepinex)
                SetState("BepInEx is not installed", "For FMDY to work, BepInEx (IL2CPP) and the FMDY mod must be installed in the FM 27 folder. See the instructions on the page where you downloaded FMDY.", Red, "Not installed");
            else if (!plugin)
                SetState("The FMDY mod is not installed", "BepInEx is there, but the FMDY files are missing from BepInEx\\plugins\\DynamicAbility (DynamicAbility.dll and DynamicAbility.Logic.bin). Install FMDY again.", Red, "Not installed");
            else if (!fm)
                SetState("FM is closed", "FMDY connects on its own when Football Manager 27 opens. The details below are from the last session.", Grey, "FM is closed");
            else if (!fresh)
                SetState(door == false ? "FM is open without mods" : "FM is starting…",
                         door == false ? "FM was opened with mods turned off, so FMDY is not running in this session. Close FM and turn on \"Open FM with mods\" in Settings."
                                       : "Waiting for FMDY to connect to the game (the game can take a while to load).", Yellow, "Waiting");
            else if (!st.Acik)
                SetState("FMDY is off", "The FMDY mod is loaded in the game but turned off; nothing is read or written. You can turn it on in Settings.", Yellow, "Off");
            // Tanınmayan FM sürümü: eklenti güvenli modda (kariyer de "yüklü değil" görünür) -> önce bu uyarı.
            else if (!string.IsNullOrEmpty(st.Uyari) && st.Uyari.StartsWith("Oyun güncellenmiş", StringComparison.Ordinal))
                SetState("FMDY is paused: unsupported FM version", En.T(st.Uyari), Red, "Paused");
            else if (!st.KariyerYuklu)
                SetState("Waiting for a career", "FM is open. When you load a career, a \"Start in this career\" button appears here; FMDY only works in careers you start it in.", Yellow, "No career");
            else if (st.KariyerEtkin == null)
                SetState("Recognising the career…", "A career is loaded; FMDY is finding out which one it is (a few seconds while the game is idle). Nothing is being read yet.", Yellow, "Waiting");
            else if (st.KariyerEtkin == false)
                SetState("FMDY is off in this career", $"The \"{st.KariyerAdi}\" career is open. FMDY reads and changes nothing here; press the button below to start it.", Yellow, "Off in this career");
            else if (st.Mesgul)
                SetState(string.IsNullOrEmpty(st.Ilerleme) ? "Quick check…" : st.Ilerleme.StartsWith("Arka planda") ? "Updating in the background" : "Updating…",
                         string.IsNullOrEmpty(st.Ilerleme) ? "FMDY is checking the leagues while the game is idle; you can keep playing."
                         : st.Ilerleme.StartsWith("Arka planda") ? "The leagues are read one by one each time the game stops; you can keep playing. " + ProgressText(st.Ilerleme)
                         : "A waiting screen with a progress bar is open in the game; wait until the bar is full.", Yellow, "Updating");
            else if (!string.IsNullOrEmpty(st.Uyari))
                SetState("Heads up: players are not being changed", En.T(st.Uyari), Red, "Writing off");
            // Denetim (05.12.2026): Test/Kuru modunda "All good" diyordu ama oyuncular değişmiyordu.
            else if (!string.IsNullOrEmpty(st.YazmaModu) && ConfigValues.WriteMode(st.YazmaModu) == ConfigValues.WatchOnly)
                SetState("Watching only", "FMDY reads the leagues and shows how players are doing, but it never changes players (write mode: watch only). You can change this in Settings.", Yellow, "Watch only");
            else if (!string.IsNullOrEmpty(st.YazmaModu) && ConfigValues.WriteMode(st.YazmaModu) == ConfigValues.Test && !(st.KariyerAdi ?? "").ToLowerInvariant().Contains("test"))
                SetState("Watching only in this career", $"Write mode is Test, so players change only in saves with \"test\" in their name; \"{st.KariyerAdi}\" is only watched. To change players here, pick \"Change players in careers you started\" in Settings.", Yellow, "Watch only");
            else
                SetState("All good", "FMDY is running. Players are updated on their own every second month; you don't need to do anything.", Green, "Running");

            Progress.Visibility = fresh && st.Mesgul && !string.IsNullOrEmpty(st.Ilerleme) ? Visibility.Visible : Visibility.Collapsed;
            if (fresh && st.Mesgul) Progress.Text = ProgressText(st.Ilerleme);

            if (st != null && !string.IsNullOrEmpty(st.Kariyer) && st.Kariyer != _liveCareer)
            {
                // 10.12.2026 denetim: oyunda başka kariyer yüklenince Ligler / Season review sayfaları eskisini gösteriyordu.
                                _liveCareer = st.Kariyer;
                if (DebugCareer == null)
                {
                    if (_leaguesReady) _leagues.Init(_liveCareer);
                    if (_reportReady) _report.Init(_liveCareer);
                }
            }
            if (_leaguesReady && _tick % 10 == 0) _leagues.RefreshIfChanged();
            if (_reportReady && _tick % 10 == 5) _report.RefreshIfChanged();
            if (_tick % 15 == 0) RefreshOverview();
            if (st != null)
            {
                Career.Text = PanelStore.CareerName(st.Kariyer);
                GameDate.Text = FormatDate(st.OyunTarihi);
                var (last, next) = SplitSchedule(st.Takvim);
                LastUpdate.Text = last; NextUpdate.Text = next;
                SideDate.Text = string.IsNullOrEmpty(st.Kariyer) ? "" : $"{PanelStore.CareerName(st.Kariyer)} · {FormatDate(st.OyunTarihi)}";
                SetMode(st.YazmaModu);
                LastMessage.Text = string.IsNullOrEmpty(st.SonMesaj) ? "No notifications yet." : (FormatTime(st.SonMesajZamani) + En.T(st.SonMesaj.Replace("Dinamik Yetenek", "FMDY")));
                PluginVersion.Text = st.Surum ?? "-";
                SideVersion.Text = st.Surum == null ? "" : "mod " + st.Surum;
            }

            // Kariyer başına başlat / durdur
            bool known = fresh && st.Acik && st.KariyerYuklu && st.KariyerEtkin != null && !string.IsNullOrEmpty(st.KariyerOnek);
            StartBox.Visibility = known && st.KariyerEtkin == false ? Visibility.Visible : Visibility.Collapsed;
            StopRow.Visibility = known && st.KariyerEtkin == true ? Visibility.Visible : Visibility.Collapsed;
            if (known)
            {
                _openCareer = st.KariyerOnek; _openCareerName = st.KariyerAdi;
                bool writes = WillWrite(st.YazmaModu, st.KariyerAdi);
                StartTitle.Text = $"FMDY has not been started in the \"{st.KariyerAdi}\" career yet.";
                StartHint.Text = writes
                    ? "Once started, the leagues are read and players' ability changes every second month based on their form. Your save is backed up before the first write."
                    : $"Once started, the leagues are read and form/growth lists are kept; the write mode ({ModeName(st.YazmaModu)}) doesn't allow writing to this save, so players will NOT change.";
                StopText.Text = $"This career: \"{st.KariyerAdi}\" — FMDY is running" + (writes ? " and changing players." : " (watching only, not writing).");
            }
            UpdateLeaguePickers(st, known);

            if (_pendingCommand != 0 && st != null && st.KomutId == _pendingCommand)
            {
                ShowResult($"{_pendingLabel}: {CommandText(st.KomutSonucu)}");
                _pendingCommand = 0;
            }
            else if (_pendingCommand != 0 && (DateTime.Now - _pendingSince).TotalSeconds > 130)
            {
                // Denetim #28 (04.12.2026): eklenti 2 dakikadan eski komutu yok sayar; yanıt gelmediyse bekleme biter, düğmeler açılır.
                ShowResult($"{_pendingLabel}: FMDY didn't answer (the game was closed or busy). Try again if needed.");
                _pendingCommand = 0;
            }

            bool ready = fresh && st.Acik && st.KariyerYuklu && st.KariyerEtkin != false && !st.Mesgul; // başlatılmamış kariyerde düğmeler bir şey yapmaz (tanınıyorken açık)
            EnableActions(ready, !fm);
            ActionsHint.Text = ready
                ? $"Updates happen on their own {ScheduleWords(_updateDay)}; you normally don't need these buttons."
                : "These buttons only work while FM is open and FMDY is started in the loaded career.";
            ChkDoorstop.IsEnabled = !fm && door != null;
            ChkDoorstop.IsChecked = door == true;
            DoorstopNote.Text = door == null ? "doorstop_config.ini not found (BepInEx doesn't seem to be installed)."
                : "When off, FM opens completely normally (without mods)." + (fm ? " This can only be changed while FM is closed." : "");

            if (_tick % 5 == 0 && Nav.SelectedIndex == PageLog) RefreshLog();
            else if (_tick % 30 == 0) RefreshLog();
        }

        private static (string last, string next) SplitSchedule(string takvim)
        {
            if (string.IsNullOrWhiteSpace(takvim)) return ("-", "-");
            string last = "-", next = "-";
            foreach (var part in takvim.Split('·').Select(p => p.Trim()))
            {
                // Eklentinin yazdığı Türkçe başlıklar ayrıştırılır; tarih gösterimde İngilizceye çevrilir ("12 Ağustos 2026" → "12 August 2026").
                if (part.StartsWith("Son güncelleme:")) last = En.T(part.Substring("Son güncelleme:".Length).Trim());
                else if (part.StartsWith("Sıradaki güncelleme:")) next = En.T(part.Substring("Sıradaki güncelleme:".Length).Trim());
                else if (part.StartsWith("Henüz")) last = "None yet";
            }
            return (last, next);
        }

        /// <summary>Canlı durumdaki ilerleme metni (eklenti Türkçe yazabilir) gösterim için İngilizce.</summary>
        private static string ProgressText(string s)
        {
            if (string.IsNullOrEmpty(s)) return s;
            var m = System.Text.RegularExpressions.Regex.Match(s, @"^Arka planda güncelleniyor:\s*(.*?)\s*\((\d+)/(\d+) lig, bu durakta\)\s*$");
            if (m.Success) return $"Updating in the background: {m.Groups[1].Value} ({m.Groups[2].Value}/{m.Groups[3].Value} leagues, this stop)";
            if (s.StartsWith("Arka planda güncelleniyor", StringComparison.Ordinal)) return "Updating in the background" + En.T(s.Substring("Arka planda güncelleniyor".Length));
            return En.T(s);
        }

        /// <summary>Eklentinin komut yanıtları (Türkçe) gösterim için İngilizce.</summary>
        private static readonly Dictionary<string, string> CommandResults = new(StringComparer.Ordinal)
        {
            ["Elle güncelleme başlatıldı."] = "Update started.",
            ["Kontrol istendi (oyun boştayken yapılır)."] = "Check requested (done when the game is idle).",
            ["Ayarlar yeniden yüklendi (eklenti açık)."] = "Settings reloaded (the mod is on).",
            ["Ayarlar yeniden yüklendi (eklenti kapalı)."] = "Settings reloaded (the mod is off).",
            ["Eklenti kapalı; önce aç."] = "The mod is off; turn it on first.",
            ["Keşif okuması başlatıldı."] = "Discovery read started.",
            ["Arayüz önizlemesi gösteriliyor."] = "Showing the in-game display preview.",
        };

        private static string CommandText(string s)
        {
            if (string.IsNullOrEmpty(s)) return s;
            if (CommandResults.TryGetValue(s.Trim(), out var en)) return en;
            if (s.StartsWith("komut okunamadı: ", StringComparison.Ordinal)) return "could not read the command: " + s.Substring("komut okunamadı: ".Length);
            if (s.StartsWith("Arayüz dökümü yazıldı: ", StringComparison.Ordinal)) return "UI dump written: " + s.Substring("Arayüz dökümü yazıldı: ".Length);
            if (s.StartsWith("Bilinmeyen komut: ", StringComparison.Ordinal)) return "Unknown command: " + s.Substring("Bilinmeyen komut: ".Length);
            return En.T(s);
        }

        private void SetMode(string mode)
        {
            switch (string.IsNullOrEmpty(mode) ? "" : ConfigValues.WriteMode(mode))
            {
                case ConfigValues.Test:
                    ModeChipText.Text = "Test mode"; ModeChipText.Foreground = Green; ModeChip.Background = Ui.Brush("#1C3322");
                    ModeChip.ToolTip = "Only saves with \"test\" in their name are changed; your main career is not touched.";
                    break;
                case ConfigValues.WatchOnly:
                    ModeChipText.Text = "Dry mode (no writing)"; ModeChipText.Foreground = Ui.Dim; ModeChip.Background = Ui.Brush("#232733");
                    ModeChip.ToolTip = "FMDY calculates but doesn't write to any save.";
                    break;
                case ConfigValues.Started:
                    ModeChipText.Text = "Started careers"; ModeChipText.Foreground = Green; ModeChip.Background = Ui.Brush("#1C3322");
                    ModeChip.ToolTip = "FMDY changes players only in the careers you started it in.";
                    break;
                default:
                    ModeChipText.Text = "Write mode: -"; ModeChipText.Foreground = Ui.Dim; ModeChip.Background = Ui.Brush("#232733"); ModeChip.ToolTip = null;
                    break;
            }
        }

        private void SetState(string big, string sub, Brush color, string header)
        {
            BigState.Text = big; SubState.Text = sub;
            BigState.Foreground = color == Grey ? Ui.Normal : color;
            HeroBar.Background = color;
            Dot.Fill = color; HeaderState.Text = header;
        }

        private void EnableActions(bool ready, bool fmClosed)
        {
            BtnUpdate.IsEnabled = ready && _pendingCommand == 0;
            BtnCheck.IsEnabled = ready && _pendingCommand == 0;
            BtnLaunch.IsEnabled = fmClosed && GameFolder.Root != null;
        }

        private void ShowResult(string text)
        {
            CommandResult.Text = text;
            SetupResult.Text = text; // "Eklenti ve kurulum" kartı Ayarlar sayfasında
            ResultBox.Visibility = string.IsNullOrEmpty(text) ? Visibility.Collapsed : Visibility.Visible;
        }

        // Gösterilen tarih İngilizce: "13 July 2026" (Son/Sıradaki güncelleme kutularıyla aynı biçim).
        private static string FormatDate(string iso) =>
            DateTime.TryParse(iso, System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out var d) ? d.ToString("d MMMM yyyy", System.Globalization.CultureInfo.InvariantCulture) : "-";

        private static string FormatTime(string iso) =>
            DateTime.TryParse(iso, System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out var d) ? $"{d:HH:mm}  " : "";

        private void Send(string command, string label)
        {
            try
            {
                _pendingCommand = Commands.Send(command);
                _pendingLabel = label;
                _pendingSince = DateTime.Now;
                ShowResult($"{label}: sent to FMDY, waiting…");
            }
            catch (Exception e) { ShowResult($"{label}: could not send ({e.Message})"); }
        }

        private void BtnUpdate_Click(object sender, RoutedEventArgs e) => Send("guncelle", "Refresh lists");
        private void BtnCheck_Click(object sender, RoutedEventArgs e) => Send("kontrol", "Update if due");

        private void BtnLaunch_Click(object sender, RoutedEventArgs e)
        {
            try { Process.Start(new ProcessStartInfo($"steam://rungameid/{GameFolder.SteamAppId}") { UseShellExecute = true }); ShowResult("Launching FM through Steam…"); }
            catch (Exception ex) { ShowResult("Could not launch FM: " + ex.Message); }
        }

        private void BtnFolder_Click(object sender, RoutedEventArgs e)
        {
            if (GameFolder.Root == null) return;
            Directory.CreateDirectory(GameFolder.DataFolder);
            Process.Start(new ProcessStartInfo(GameFolder.DataFolder) { UseShellExecute = true });
        }

        private void BtnChangeFolder_Click(object sender, RoutedEventArgs e)
        {
            var dlg = new Microsoft.Win32.OpenFolderDialog { Title = "Choose the Football Manager 27 folder (the one with fm.exe in it)" };
            if (dlg.ShowDialog(this) != true) return;
            if (!GameFolder.IsValid(dlg.FolderName)) { MessageBox.Show(this, "There is no fm.exe in this folder. Choose the folder where Football Manager 27 is installed.", "FMDY"); return; }
            GameFolder.Save(dlg.FolderName);
            ReloadSettings(); RefreshLog(); Tick(); RefreshOverview();
            if (_leaguesReady) _leagues.Init(_liveCareer);
        }

        private void ChkEnabled_Click(object sender, RoutedEventArgs e)
        {
            if (GameFolder.Root == null || !File.Exists(GameFolder.ConfigFile))
            {
                ChkEnabled.IsChecked = true;
                ShowResult("Open FM with mods once first: the settings file is created then (FMDY is on by default).");
                return;
            }
            try
            {
                CfgFile.Write(new Dictionary<string, string> { ["General.Enabled"] = ChkEnabled.IsChecked == true ? "true" : "false" });
                if (GameFolder.FmRunning()) Send("ayarlar", ChkEnabled.IsChecked == true ? "Turn FMDY on" : "Turn FMDY off");
                else ShowResult("Saved; it will apply when FM opens.");
            }
            catch (Exception ex) { ShowResult("Could not save the setting: " + ex.Message); }
        }

        private void ChkDoorstop_Click(object sender, RoutedEventArgs e)
        {
            if (GameFolder.FmRunning()) { Tick(); return; }
            try { Doorstop.Set(ChkDoorstop.IsChecked == true); ShowResult(ChkDoorstop.IsChecked == true ? "FM will open with mods next time." : "FM will open without mods (normally) next time."); }
            catch (Exception ex) { ShowResult("Could not change it: " + ex.Message); }
            Tick();
        }

        // ── Genel bakış: takımın ya da öne çıkanlar ──────────────────────

        private sealed class Pick
        {
            public string Name, Sub, Form, Growth, Path, Key, Month, Team, League;
            public double Score, Rating, Diff;
            public int Age, Apps, Squares = -1, Streak;
        }

        private bool _overviewBusy;

        /// <summary>Lig dosyaları (~1 MB JSON) arka planda okunur; pencere açılışta donmaz.</summary>
        private async void RefreshOverview()
        {
            if (_overviewBusy || GameFolder.Root == null) return;
            _overviewBusy = true;
            try
            {
                string live = DebugCareer ?? _liveCareer;
                if (_overviewKey == null) OwnSub.Text = "Loading player lists…";
                var data = await System.Threading.Tasks.Task.Run(() => Collect(live));
                if (data.key != _overviewKey) { _overviewKey = data.key; RenderOverview(data.career, data.files, data.picks); }
            }
            catch (Exception ex) { OwnSub.Text = "Could not read the player list: " + ex.Message; }
            finally { _overviewBusy = false; }
        }

        private static (string key, string career, List<PanelFile> files, List<(PanelFile file, Pick pick, bool own)> picks) Collect(string live)
        {
            string career = live ?? PanelStore.Careers().Select(c => c.career).FirstOrDefault();
            var files = career == null ? new List<PanelFile>() : PanelStore.Files(career).Where(f => !f.National).ToList();
            string key = (career ?? "") + "|" + WatchList.Version + "|" + string.Join("|", files.Select(f => f.Path + File.GetLastWriteTime(f.Path).Ticks));
            var picks = new List<(PanelFile file, Pick pick, bool own)>();
            DateTime latest = PanelStore.LatestDate(files);
            foreach (var f in files)
            {
                var d = PanelStore.Cached(f.Path);
                var t = d?.Tabs.FirstOrDefault(x => x.Label == "Oyuncular");
                if (t == null) continue;
                // Önizleme paneli (oyuna yazılmadı; ör. yeni eklenen ligin ilk okuması): "bu dönem" değişiklikleri varsayımsal, öne çıkanlara
                // "improved" diye girmesin (07.12.2026: Bundesliga 2 ilk okumada "Luca Kerber improved" görünüyordu).
                bool preview = PanelStore.PeriodStale(d, latest); // önizleme ya da son güncellemeden eski (o lig okunamadı)
                int name = PanelStore.Column(t, "Oyuncu"), team = PanelStore.Column(t, "Takım"), pos = PanelStore.Column(t, "Mevki"), apps = PanelStore.Column(t, "Maç"),
                    re = PanelStore.Column(t, "Puan / beklenti"), form = PanelStore.Column(t, "Son form"), growth = PanelStore.Column(t, "Sezon gelişimi"),
                    month = PanelStore.Column(t, "Bu ay"), age = PanelStore.Column(t, "Yaş");
                for (int i = 0; i < t.Rows.Count; i++)
                {
                    var r = t.Rows[i];
                    bool own = i < t.Highlight.Count && t.Highlight[i];
                    var p = new Pick
                    {
                        Name = PanelStore.Cell(r, name), Form = PanelStore.Cell(r, form) ?? "-", Growth = PanelStore.Cell(r, growth) ?? "-",
                        Path = f.Path, Key = i < t.Keys.Count ? t.Keys[i] : null,
                        Score = PanelStore.SortKey(PanelStore.Cell(r, growth)).value,
                        Rating = PanelStore.SortKey(PanelStore.Cell(r, re)).value,
                    };
                    p.Sub = own ? $"{En.T(PanelStore.Cell(r, pos))} · {PanelStore.Cell(r, apps)} apps" : $"{PanelStore.Cell(r, team)} · {En.T(f.Display)}";
                    p.Month = preview ? "" : PanelStore.Cell(r, month) ?? ""; p.Team = PanelStore.Cell(r, team); p.League = f.Display;
                    int.TryParse(PanelStore.Cell(r, age), out p.Age); int.TryParse(PanelStore.Cell(r, apps), out p.Apps);
                    if (p.Form.Length > 0 && (p.Form[0] == '■' || p.Form[0] == '□')) p.Squares = p.Form.Count(ch => ch == '■');
                    var rm = System.Text.RegularExpressions.Regex.Match(PanelStore.Cell(r, re) ?? "", @"(\d+[.,]\d+)\s*/\s*(\d+[.,]\d+)");
                    if (rm.Success) p.Diff = (PanelStore.Number(rm.Groups[1].Value) ?? 0) - (PanelStore.Number(rm.Groups[2].Value) ?? 0);
                    // Seri: oyuncunun sayfasında en üstten aynı yönde üst üste kaç karar var.
                    if ((p.Month.StartsWith("▲") || p.Month.StartsWith("▼")) && p.Key != null && d.Details.TryGetValue(p.Key, out var page))
                    {
                        int kc = PanelStore.Column(page, "Karar");
                        foreach (var hr in page.Rows)
                        {
                            string c = PanelStore.Cell(hr, kc) ?? "";
                            if (c.Length > 0 && c[0] == p.Month[0]) p.Streak++; else break;
                        }
                    }
                    picks.Add((f, p, own));
                }
            }
            return (key, career, files, picks);
        }

        private void RenderOverview(string career, List<PanelFile> files, List<(PanelFile file, Pick pick, bool own)> picks)
        {
            OwnList.Items.Clear();
            _ownPath = null;
            RenderHot(career, picks.Select(x => x.pick).ToList());
            RenderWatch(career, picks.Select(x => x.pick).ToList());
            OwnCard.Visibility = picks.Any(x => x.own) || files.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            if (files.Count == 0)
            {
                OwnTitle.Text = "Highlights";
                OwnSub.Text = "No player data yet. When a career is open in FM, FMDY reads the leagues; a summary of your club and the leagues shows up here.";
                OwnOpenLeague.Visibility = Visibility.Collapsed;
                return;
            }

            var ownPicks = picks.Where(x => x.own).ToList();
            OwnOpenLeague.Visibility = Visibility.Visible;
            List<Pick> shown;
            if (ownPicks.Count > 0)
            {
                var file = ownPicks[0].file;
                _ownPath = file.Path;
                var d = PanelStore.Cached(file.Path);
                var t = d.Tabs.First(x => x.Label == "Oyuncular");
                string teamName = PanelStore.Cell(t.Rows[t.Highlight.IndexOf(true)], PanelStore.Column(t, "Takım"));
                OwnTitle.Text = $"{teamName} — this season";
                int up = ownPicks.Count(x => x.pick.Score > 0), down = ownPicks.Count(x => x.pick.Score < 0);
                OwnSub.Text = $"{En.T(file.Display)} · {Count(ownPicks.Count, "player", "players")} · this season {up} of your players improved and {down} declined. Click a player for their page.";
                OwnOpenLeague.Content = "See the whole league ›";
                shown = ownPicks.Select(x => x.pick).OrderByDescending(p => p.Score).ThenByDescending(p => p.Rating).Take(14).ToList();
            }
            else
            {
                OwnTitle.Text = "Highlights of this season";
                OwnSub.Text = "Your club wasn't found in the tracked leagues (the manager doesn't seem to be at a club right now). Instead, here are the players who improved and declined most this season across all leagues:";
                OwnOpenLeague.Content = "See all leagues ›";
                var all = picks.Select(x => x.pick).ToList();
                shown = all.Where(p => p.Score > 0).OrderByDescending(p => p.Score).ThenByDescending(p => p.Rating).Take(7)
                    .Concat(all.Where(p => p.Score < 0).OrderBy(p => p.Score).ThenBy(p => p.Rating).Take(5)).ToList();
            }

            OwnList.Items.Add(PickHeader());
            foreach (var p in shown) OwnList.Items.Add(PickRow(career, p));
            if (shown.Count == 0) OwnList.Items.Add(new TextBlock { Text = "No player has changed yet this season.", Foreground = Ui.Dim, Margin = new Thickness(10, 6, 0, 0) });
        }

        /// <summary>İngilizce tekil/çoğul: "1 player", "5 players".</summary>
        private static string Count(int n, string one, string many) => n == 1 ? $"1 {one}" : $"{n} {many}";

        private static Grid PickColumns()
        {
            var g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(2.2, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.4, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.4, GridUnitType.Star) });
            return g;
        }

        private static FrameworkElement PickHeader()
        {
            var g = PickColumns();
            g.Margin = new Thickness(12, 0, 12, 6);
            string[] heads = { "Player", "Recent form", "Season growth" };
            for (int i = 0; i < 3; i++)
            {
                var tb = new TextBlock { Text = heads[i], Foreground = Ui.Brush("#6F7486"), FontSize = 12, FontWeight = FontWeights.SemiBold };
                Grid.SetColumn(tb, i); g.Children.Add(tb);
            }
            return g;
        }

        private FrameworkElement PickRow(string career, Pick p)
        {
            var g = PickColumns();
            var name = new StackPanel();
            name.Children.Add(new TextBlock { Text = p.Name, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
            name.Children.Add(new TextBlock { Text = p.Sub, Foreground = Ui.Dim, FontSize = 12.5, TextTrimming = TextTrimming.CharacterEllipsis });
            g.Children.Add(name);
            var form = new TextBlock { Text = En.T(p.Form), Foreground = Ui.CellColor(p.Form), VerticalAlignment = VerticalAlignment.Center, FontSize = 13.5 };
            Grid.SetColumn(form, 1); g.Children.Add(form);
            var growth = new TextBlock { Text = En.T(p.Growth), Foreground = Ui.CellColor(p.Growth), VerticalAlignment = VerticalAlignment.Center, FontSize = 13.5 };
            Grid.SetColumn(growth, 2); g.Children.Add(growth);
            var row = new Border { Child = g, Padding = new Thickness(12, 7, 12, 7), CornerRadius = new CornerRadius(6), Background = Brushes.Transparent, Cursor = Cursors.Hand, ToolTip = "Open page" };
            row.MouseEnter += (s, e) => row.Background = Ui.Brush("#232733");
            row.MouseLeave += (s, e) => row.Background = Brushes.Transparent;
            row.MouseLeftButtonUp += (s, e) =>
            {
                Nav.SelectedIndex = PageLeagues;
                _leaguesReady = true;
                _leagues.OpenPlayer(career, p.Path, p.Key);
            };
            return row;
        }

        // ── Ana sayfa: dönemin öne çıkanları ve izleme listesi ───────────

        private static string FormName(int squares) => squares < 0 ? "" : En.T(Ui.FormLevels[6 - Math.Max(0, Math.Min(6, squares))].word).ToLowerInvariant();

        /// <summary>Son güncellemeden kısa başlıklar: seriler, dönemin yıldızları, yaşına rağmen güçlenenler, formdan düşenler.</summary>
        private void RenderHot(string career, List<Pick> all)
        {
            HotList.Items.Clear();
            var ups = all.Where(p => p.Month.StartsWith("▲")).ToList();
            var downs = all.Where(p => p.Month.StartsWith("▼")).ToList();
            HotOpen.Visibility = all.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
            var rows = new List<(Pick p, string tag, Brush color)>();
            void Add(IEnumerable<Pick> items, Func<Pick, string> tag, Brush color)
            {
                foreach (var p in items) if (rows.Count < 9 && !rows.Any(r => ReferenceEquals(r.p, p))) rows.Add((p, tag(p), color));
            }
            if (ups.Count + downs.Count > 0)
            {
                HotSub.Text = $"In the last update {Count(ups.Count, "player", "players")} improved and {downs.Count} declined.";
                Add(ups.Where(p => p.Streak >= 3).OrderByDescending(p => p.Streak).ThenByDescending(p => p.Squares).Take(2), p => $"▲ improved {p.Streak} periods in a row", Ui.Up);
                Add(ups.Where(p => p.Squares >= 5).OrderByDescending(p => p.Squares).ThenByDescending(p => p.Diff).Take(3), p => $"▲ improved · form: {FormName(p.Squares)}", Ui.Up);
                Add(ups.Where(p => p.Age >= 32).OrderByDescending(p => p.Age).ThenByDescending(p => p.Diff).Take(1), p => $"▲ improved at {p.Age}", Ui.Up);
                Add(ups.Where(p => p.Age > 0 && p.Age <= 20).OrderByDescending(p => p.Squares).ThenByDescending(p => p.Diff).Take(1), p => $"▲ {p.Age} and on the rise", Ui.Up);
                Add(downs.Where(p => p.Streak >= 3).OrderByDescending(p => p.Streak).Take(1), p => $"▼ declined {p.Streak} periods in a row", Ui.Down);
                Add(downs.Where(p => p.Squares >= 0).OrderBy(p => p.Squares).ThenBy(p => p.Diff).Take(2), p => $"▼ declined · form: {FormName(p.Squares)}", Ui.Down);
                if (rows.Count < 4) Add(ups.OrderByDescending(p => p.Diff).Take(4), p => "▲ improved", Ui.Up);
            }
            else
            {
                var inForm = all.Where(p => p.Squares >= 5 && p.Apps >= 3).OrderByDescending(p => p.Squares).ThenByDescending(p => p.Diff).Take(6).ToList();
                HotSub.Text = all.Count == 0 ? "No player data yet. This fills up once you open a career in FM and start FMDY."
                    : inForm.Count > 0 ? "No player changed in the last update. In the best form right now:" : "The season has just started; this fills up once enough matches are played for the first review.";
                Add(inForm, p => $"form: {FormName(p.Squares)}", Ui.Up);
            }
            foreach (var (p, tag, color) in rows) HotList.Items.Add(TagRow(career, p.Name, $"{p.Team} · {En.T(p.League)}", tag, color, p.Path, p.Key));
        }

        private void RenderWatch(string career, List<Pick> all)
        {
            WatchItems.Items.Clear();
            WatchList.Heal(career, all.Select(p => (p.Key, p.Name)));
            var items = WatchList.For(career);
            WatchSub.Text = items.Count == 0 ? "Add players or clubs here with the ☆ Watch button on their page; their latest status shows up here."
                                             : $"{Count(items.Count, "entry", "entries")}. To remove one, press the ★ button on its page.";
            foreach (var w in items)
            {
                if (w.Key.StartsWith("t:", StringComparison.Ordinal))
                {
                    var squad = all.Where(p => p.Team == w.Name).ToList();
                    int up = squad.Count(p => p.Month.StartsWith("▲")), down = squad.Count(p => p.Month.StartsWith("▼"));
                    WatchItems.Items.Add(squad.Count == 0 ? TagRow(career, w.Name, "club · not in this career's leagues", "", Ui.Dim, null, null)
                        : TagRow(career, w.Name, $"club · {En.T(squad[0].League)}", $"{up} ▲ · {down} ▼", up > down ? Ui.Up : down > up ? Ui.Down : Ui.Normal, squad[0].Path, w.Key));
                    continue;
                }
                var p = all.FirstOrDefault(x => x.Key == w.Key);
                if (p == null) { WatchItems.Items.Add(TagRow(career, w.Name, "not in this career's leagues", "", Ui.Dim, null, null)); continue; }
                string tag = p.Month.StartsWith("▲") || p.Month.StartsWith("▼") ? p.Month : p.Growth;
                WatchItems.Items.Add(TagRow(career, p.Name, p.Team, En.T(tag), Ui.CellColor(tag), p.Path, p.Key));
            }
        }

        /// <summary>Ad + alt satır solda, renkli etiket sağda; tıklanınca sayfası açılır.</summary>
        private FrameworkElement TagRow(string career, string name, string sub, string tag, Brush color, string path, string key)
        {
            var g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var left = new StackPanel();
            left.Children.Add(new TextBlock { Text = name, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
            left.Children.Add(new TextBlock { Text = sub, Foreground = Ui.Dim, FontSize = 12.5, TextTrimming = TextTrimming.CharacterEllipsis });
            g.Children.Add(left);
            var right = new TextBlock { Text = tag, Foreground = color, VerticalAlignment = VerticalAlignment.Center, FontSize = 13.5, Margin = new Thickness(12, 0, 0, 0), FontFamily = new FontFamily("Segoe UI, Segoe UI Symbol") };
            Grid.SetColumn(right, 1); g.Children.Add(right);
            var row = new Border { Child = g, Padding = new Thickness(12, 7, 12, 7), CornerRadius = new CornerRadius(6), Background = Brushes.Transparent };
            if (path == null || key == null) return row;
            row.Cursor = Cursors.Hand; row.ToolTip = "Open page";
            row.MouseEnter += (s, e) => row.Background = Ui.Brush("#232733");
            row.MouseLeave += (s, e) => row.Background = Brushes.Transparent;
            row.MouseLeftButtonUp += (s, e) =>
            {
                Nav.SelectedIndex = PageLeagues;
                _leaguesReady = true;
                _leagues.OpenPlayer(career, path, key);
            };
            return row;
        }

        private void HotOpen_Click(object sender, RoutedEventArgs e)
        {
            Nav.SelectedIndex = PageLeagues;
            _leaguesReady = true;
            _leagues.OpenAll(_liveCareer);
        }

        private void OwnOpenLeague_Click(object sender, RoutedEventArgs e)
        {
            Nav.SelectedIndex = PageLeagues;
            _leaguesReady = true;
            _leagues.Init(_liveCareer, _ownPath);
        }

        // ── Bildirimler ──────────────────────────────────────────────────

        private void RefreshLog_Click(object sender, RoutedEventArgs e) => RefreshLog();

        private void RefreshLog()
        {
            try
            {
                var entries = LogReader.Read();
                var filtered = ChkImportant.IsChecked == true ? entries.Where(x => x.Important).ToList() : entries;
                // Art arda aynı satırlar tek satır + "(×N)" (denetim 04.12.2026: aynı "Döngü bitti" satırı 25 kez görünüyordu).
                var shown = new List<LogEntry>();
                var counts = new List<int>();
                foreach (var x in filtered)
                {
                    if (shown.Count > 0 && shown[^1].Level == x.Level && shown[^1].Text == x.Text) { counts[^1]++; continue; }
                    shown.Add(x); counts.Add(1);
                }
                LogList.ItemsSource = shown.Select((x, i) => new LogItem
                {
                    // Düzey ("Hata"/"Uyarı"/"Bilgi") karşılaştırmada Türkçe kalır; yalnızca gösterimde çevrilir.
                    Level = x.Level == "Hata" ? "Error" : x.Level == "Uyarı" ? "Warning" : x.Level == "Bilgi" ? "Info" : En.T(x.Level),
                    Text = counts[i] > 1 ? $"{En.T(x.Text)}  (×{counts[i]})" : En.T(x.Text),
                    LevelBrush = x.Level == "Hata" ? Red : x.Level == "Uyarı" ? Yellow : x.Success ? Green : Ui.Dim,
                    LevelBack = Ui.Brush(x.Level == "Hata" ? "#3A2226" : x.Level == "Uyarı" ? "#3A3322" : x.Success ? "#1C3322" : "#232733"),
                }).ToList();
                LogEmpty.Visibility = shown.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
                LogEmpty.Text = GameFolder.Root != null && File.Exists(GameFolder.LogFile) ? "No notifications to show." : "Log file not found (FM has to be opened with mods at least once).";
                int warn = entries.Count(x => x.Level == "Uyarı"), err = entries.Count(x => x.Level == "Hata");
                if (err > 0)
                {
                    HealthBox.Background = Ui.Brush("#3A2226"); HealthIcon.Text = ""; HealthIcon.Foreground = Red;
                    HealthTitle.Text = Count(err, "error", "errors") + (warn > 0 ? ", " + Count(warn, "warning", "warnings") : "");
                    HealthSub.Text = "Latest error: " + En.T(entries.First(x => x.Level == "Hata").Text);
                }
                else if (warn > 0)
                {
                    HealthBox.Background = Ui.Brush("#3A3322"); HealthIcon.Text = ""; HealthIcon.Foreground = Yellow;
                    HealthTitle.Text = Count(warn, "warning", "warnings");
                    HealthSub.Text = "Latest warning: " + En.T(entries.First(x => x.Level == "Uyarı").Text);
                }
                else
                {
                    HealthBox.Background = Ui.Brush("#1A2E1F"); HealthIcon.Text = ""; HealthIcon.Foreground = Green;
                    bool noLog = GameFolder.Root == null || !File.Exists(GameFolder.LogFile);
                    if (noLog) { HealthBox.Background = Ui.Brush("#232733"); HealthIcon.Foreground = Ui.Dim; }
                    HealthTitle.Text = noLog ? "Nothing to check yet" : "No problems found";
                    HealthSub.Text = noLog ? "FM hasn't been opened with mods yet, so there is no log to check."
                        : entries.Count == 0 ? "No notifications yet in this FM session." : "No errors or warnings in the last FM session.";
                }
                NavLogText.Text = err + warn > 0 ? $"Notifications ({err + warn})" : "Notifications";
            }
            catch (Exception ex) { HealthTitle.Text = "Could not read the log"; HealthSub.Text = ex.Message; }
        }

        private void OpenLog_Click(object sender, RoutedEventArgs e)
        {
            if (GameFolder.Root != null && File.Exists(GameFolder.LogFile))
                Process.Start(new ProcessStartInfo(GameFolder.LogFile) { UseShellExecute = true });
        }

        // ── Ayarlar ──────────────────────────────────────────────────────

        private void ReloadSettings_Click(object sender, RoutedEventArgs e) { ReloadSettings(); SettingsResult.Text = "Saved settings reloaded."; }

        private void ReloadSettings()
        {
            // 10.12.2026 denetim: ayar dosyası yokken form boş kalıp "her şey kapalı" görünüyordu; artık varsayılanlar gösterilir
            // (kaydetme yine ilk FM açılışından sonra), kayıt yedekleri listesi de dolar.
            bool noFile = GameFolder.Root == null || !File.Exists(GameFolder.ConfigFile);
            Dictionary<string, string> v;
            if (noFile) v = new Dictionary<string, string>();
            else try { v = CfgFile.Read(); }
            catch (Exception ex) { SettingsResult.Foreground = Ui.Down; SettingsResult.Text = "The settings file can't be read right now (the game may be writing it); try again in a moment. " + ex.Message; return; }
            string Get(string k, string def = "") => v.TryGetValue(k, out var x) ? x : def;
            SetDay.Text = Get("General.UpdateDayOfMonth", "10");
            string impact = ConfigValues.Impact(Get("General.Impact", ConfigValues.Standard));
            SetImpact.SelectedItem = SetImpact.Items.Cast<ComboBoxItem>().FirstOrDefault(i => string.Equals((string)i.Tag, impact, StringComparison.OrdinalIgnoreCase))
                                     ?? SetImpact.Items[0];
            string mode = ConfigValues.WriteMode(Get("General.WriteMode", ConfigValues.Started));
            SetWriteMode.SelectedItem = SetWriteMode.Items.Cast<ComboBoxItem>().FirstOrDefault(i => string.Equals((string)i.Tag, mode, StringComparison.OrdinalIgnoreCase))
                                        ?? SetWriteMode.Items[0];
            var selected = Get("General.ActiveCareers", "").Split(',').Select(x => x.Trim()).Where(x => x.Length > 0).ToHashSet();
            CareerChecks.Children.Clear();
            foreach (var ce in CareerEntry.Read())
                CareerChecks.Children.Add(new CheckBox
                {
                    // ce.Display Türkçe ek içerir ("ilk görülme"); gösterim burada İngilizce kurulur.
                    Content = $"{ce.SaveName}  ·  {ce.Manager}" + (string.IsNullOrEmpty(ce.FirstSeen) ? "" : $"  ·  first seen {ce.FirstSeen}"),
                    Tag = ce.Prefix, IsChecked = selected.Contains(ce.Prefix), ToolTip = $"file prefix: {ce.Prefix} · manager ID {ce.Uid}",
                });
            CareerEmpty.Visibility = CareerChecks.Children.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            UpdateCareerPanel();
            RefreshBackups();
            SetPanelKey.Text = Get("General.PanelHotkey", "Ctrl+F9");
            SetUpdateKey.Text = Get("General.Hotkey", "Ctrl+F6");
            HelpPanelKey.Text = $"• {SetPanelKey.Text}: turn FMDY on or off, In-game display and notification settings, the leagues FMDY follows, \"Update now\" and \"Open FMDY app\".";
            _updateDay = Get("General.UpdateDayOfMonth", "10");
            HelpSchedule.Text = _updateDay == "0"
                ? "• About every 18 days, the players in the tracked leagues are read."
                : $"• Every second month (August, October, December, February, April, June; on the {DayOrdinal(_updateDay)}), the players in the tracked leagues are read.";
            SetAuto.IsChecked = Get("General.AutoUpdate", "true").Equals("true", StringComparison.OrdinalIgnoreCase);
            SetLock.IsChecked = Get("General.LockDuringUpdate", "true").Equals("true", StringComparison.OrdinalIgnoreCase);
            SetToast.IsChecked = Get("General.ShowToast", "true").Equals("true", StringComparison.OrdinalIgnoreCase);
            SetChunked.IsChecked = Get("General.ChunkedUpdate", "true").Equals("true", StringComparison.OrdinalIgnoreCase);
            SetInGame.IsChecked = Get("General.InGameDisplay", "true").Equals("true", StringComparison.OrdinalIgnoreCase);
            ChkEnabled.IsChecked = Get("General.Enabled", "true").Equals("true", StringComparison.OrdinalIgnoreCase);
            _shownSettings = FormSettings();
            SettingsResult.Text = noFile ? "These are the default settings. Open FM with mods once; after that you can change them here." : "";
        }

        // Denetim (04.12.2026): Kaydet bütün formu yazıyordu -> oyunda Ctrl+F9'dan değişen ayarlar (bildirimler vb.) eski değerle
        // eziliyordu; kariyer listesi de yalnızca ekrandaki kutulardan kuruluyordu (kariyerler.txt o an okunamazsa liste boşalıp FMDY
        // her kariyerde duruyordu). Artık yalnızca formda değiştirilen ayarlar yazılır; kariyer listesine yalnızca kutusu olan kariyerler
        // eklenir/çıkarılır, gerisi korunur.
        private Dictionary<string, string> _shownSettings = new();
        private string _updateDay = "10"; // ayardaki güncelleme günü (metinler sabit "12'si" yazıyordu; denetim 04.12.2026)

        /// <summary>Ayardaki gün için İngilizce sıra: "12" → "12th".</summary>
        private static string DayOrdinal(string day) => int.TryParse(day, out int n) ? En.Ordinal(n) : day;

        /// <summary>Güncelleme takvimi sözle: "every second month, on the 12th of the month" ya da gün 0 ise "about every 18 days".</summary>
        private static string ScheduleWords(string day) =>
            !int.TryParse(day, out int n) || n <= 0 ? "about every 18 days" : $"every second month, on the {En.Ordinal(n)} of the month";

        /// <summary>Formdaki değerler, ayar dosyasındaki biçimde (kariyer listesi hariç).</summary>
        private Dictionary<string, string> FormSettings()
        {
            string B(bool? b) => b == true ? "true" : "false";
            return new Dictionary<string, string>
            {
                ["General.UpdateDayOfMonth"] = SetDay.Text.Trim(),
                ["General.Impact"] = (SetImpact.SelectedItem as ComboBoxItem)?.Tag as string ?? ConfigValues.Standard,
                ["General.WriteMode"] = (SetWriteMode.SelectedItem as ComboBoxItem)?.Tag as string ?? ConfigValues.Started,
                ["General.PanelHotkey"] = SetPanelKey.Text.Trim(), ["General.Hotkey"] = SetUpdateKey.Text.Trim(),
                ["General.AutoUpdate"] = B(SetAuto.IsChecked), ["General.LockDuringUpdate"] = B(SetLock.IsChecked), ["General.ShowToast"] = B(SetToast.IsChecked),
                ["General.ChunkedUpdate"] = B(SetChunked.IsChecked), ["General.InGameDisplay"] = B(SetInGame.IsChecked),
            };
        }

        private static List<string> SplitList(string s) => (s ?? "").Split(',').Select(x => x.Trim()).Where(x => x.Length > 0).Distinct().ToList();

        // ── Kariyer başına başlatma ──────────────────────────────────────

        private string _openCareer, _openCareerName;

        private static bool WillWrite(string mode, string saveName) => ConfigValues.WriteMode(mode) switch
        {
            ConfigValues.WatchOnly => false,
            ConfigValues.Started => true,
            _ => (saveName ?? "").ToLowerInvariant().Contains("test"),
        };

        private static string ModeName(string mode) => ConfigValues.WriteMode(mode) switch
        {
            ConfigValues.WatchOnly => "watch only", ConfigValues.Started => "all careers you started", _ => "Test: only saves with \"test\" in their name",
        };

        private static List<string> ActiveList()
        {
            var v = CfgFile.Read();
            return (v.TryGetValue("General.ActiveCareers", out var s) ? s : "").Split(',').Select(x => x.Trim()).Where(x => x.Length > 0).Distinct().ToList();
        }

        private void BtnStartCareer_Click(object sender, RoutedEventArgs e)
        {
            if (string.IsNullOrEmpty(_openCareer)) return;
            var leagueKeys = CheckedLeagues(StartLeagues, out int leagueCount);
            if (leagueKeys != null && leagueCount == 0) { ShowResult("Turn on at least one league first."); return; }
            if (leagueKeys != null && leagueCount > MaxLeaguesOn) { ShowResult($"You can follow up to {MaxLeaguesOn} leagues. Turn {leagueCount - MaxLeaguesOn} off first."); return; }
            string withLeagues = leagueKeys == null ? "" : $" with {leagueCount} leagues";
            var mode = CfgFile.Read().TryGetValue("General.WriteMode", out var m) ? m : ConfigValues.Started;
            if (WillWrite(mode, _openCareerName) && !(_openCareerName ?? "").ToLowerInvariant().Contains("test")
                && MessageBox.Show(this, $"FMDY will start in the \"{_openCareerName}\" career{withLeagues}, and players' ability WILL CHANGE every second month based on their form.\n\n"
                                         + "Your save is backed up automatically before the first write. Continue?",
                                   "FMDY — Start in this career", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes)
                return;
            try
            {
                if (leagueKeys != null) { LiveStatus.WriteLeagueChoice(_openCareer, leagueKeys); _settingsPicker.Keys = null; }
                var list = ActiveList();
                if (!list.Contains(_openCareer)) list.Add(_openCareer);
                CfgFile.Write(new Dictionary<string, string> { ["General.ActiveCareers"] = string.Join(",", list) });
                Send("ayarlar", $"Start in \"{_openCareerName}\"");
                ReloadSettings();
            }
            catch (Exception ex) { ShowResult("Could not start: " + ex.Message); }
        }

        private void BtnStopCareer_Click(object sender, RoutedEventArgs e)
        {
            if (string.IsNullOrEmpty(_openCareer)) return;
            if (MessageBox.Show(this, $"Stop FMDY in the \"{_openCareerName}\" career?\n\nChanges made so far stay in the game; from now on FMDY won't read or change anything in this career. You can start it again any time.",
                                "FMDY — Stop in this career", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                return;
            try
            {
                var list = ActiveList();
                list.Remove(_openCareer);
                CfgFile.Write(new Dictionary<string, string> { ["General.ActiveCareers"] = string.Join(",", list) });
                Send("ayarlar", $"Stop in \"{_openCareerName}\"");
                ReloadSettings();
            }
            catch (Exception ex) { ShowResult("Could not stop: " + ex.Message); }
        }

        private void SetWriteMode_Changed(object sender, SelectionChangedEventArgs e) => UpdateCareerPanel();

        private void UpdateCareerPanel()
        {
            if (CareerPanel == null) return;
            CareerPanel.Visibility = Visibility.Visible; // kariyer listesi her modda (FMDY'nin çalıştığı kariyerler)
        }

        // ── Kayıt yedekleri ──────────────────────────────────────────────

        private void RefreshBackups()
        {
            try
            {
                var saves = Directory.Exists(GameFolder.SavesFolder)
                    ? new DirectoryInfo(GameFolder.SavesFolder).GetFiles("*.fm").OrderByDescending(f => f.LastWriteTime).ToList()
                    : new List<FileInfo>();
                string keep = (BackupSave.SelectedItem as ComboBoxItem)?.Tag as string;
                BackupSave.Items.Clear();
                foreach (var s in saves)
                    BackupSave.Items.Add(new ComboBoxItem { Content = $"{Path.GetFileNameWithoutExtension(s.Name)}  ({Stamp(s.LastWriteTime)})", Tag = s.FullName });
                BackupSave.SelectedItem = BackupSave.Items.Cast<ComboBoxItem>().FirstOrDefault(i => (string)i.Tag == keep) ?? BackupSave.Items.Cast<ComboBoxItem>().FirstOrDefault();
                BtnBackup.IsEnabled = BackupSave.Items.Count > 0;
                var backups = GameFolder.Root != null && Directory.Exists(GameFolder.BackupFolder)
                    ? new DirectoryInfo(GameFolder.BackupFolder).GetFiles("*.fm", SearchOption.AllDirectories).OrderByDescending(f => f.LastWriteTime).ToList()
                    : new List<FileInfo>();
                BackupInfo.Text = saves.Count == 0 ? $"FM save folder not found or empty: {GameFolder.SavesFolder}"
                    : backups.Count == 0 ? "No backups yet."
                    : $"Latest backups ({Count(backups.Count, "file", "files")}, {backups.Sum(b => b.Length) / (1024 * 1024)} MB):\n"
                      + string.Join("\n", backups.Take(5).Select(b => $"• {Path.GetFileNameWithoutExtension(b.Name)}  —  {Stamp(b.LastWriteTime)}, {b.Length / (1024 * 1024)} MB"));
            }
            catch (Exception ex) { BackupInfo.Text = "Could not read the backups: " + ex.Message; }
        }

        /// <summary>Gösterilen dosya zamanı: "13 Jul 2026 18:05".</summary>
        private static string Stamp(DateTime t) => En.Date(t) + t.ToString(" HH:mm", System.Globalization.CultureInfo.InvariantCulture);

        private async void BtnBackup_Click(object sender, RoutedEventArgs e)
        {
            if (!((BackupSave.SelectedItem as ComboBoxItem)?.Tag is string src) || GameFolder.Root == null) return;
            BtnBackup.IsEnabled = false;
            BackupInfo.Text = "Backing up…";
            try
            {
                string dir = Path.Combine(GameFolder.BackupFolder, DataNames.Manual);
                // Denetim (04.12.2026): aynı dakikadaki ikinci yedek birincinin üstüne yazıyordu -> saniyeli ad, üstüne yazma yok.
                // FM kaydı o sırada yazıyorsa (boyut/tarih kopya sırasında değişti) yarım kopya silinir ve kullanıcı uyarılır.
                string dest = Path.Combine(dir, $"{DateTime.Now.ToString("yyyy-MM-dd HHmmss", System.Globalization.CultureInfo.InvariantCulture)} {Path.GetFileName(src)}");
                await System.Threading.Tasks.Task.Run(() =>
                {
                    Directory.CreateDirectory(dir);
                    var before = new FileInfo(src);
                    long size = before.Length; DateTime stamp = before.LastWriteTimeUtc;
                    File.Copy(src, dest, false);
                    var after = new FileInfo(src);
                    if (after.Length != size || after.LastWriteTimeUtc != stamp || new FileInfo(dest).Length != size)
                    {
                        try { File.Delete(dest); } catch (Exception) { }
                        throw new IOException("FM was writing the save file at that very moment; try again in a few seconds.");
                    }
                });
                RefreshBackups();
                BackupInfo.Text = "✓ Backed up: " + Path.GetFileName(dest) + "\n" + BackupInfo.Text;
            }
            catch (Exception ex) { BackupInfo.Text = "Backup failed: " + ex.Message; }
            finally { BtnBackup.IsEnabled = true; }
        }

        private void BtnBackupFolder_Click(object sender, RoutedEventArgs e)
        {
            if (GameFolder.Root == null) return;
            Directory.CreateDirectory(GameFolder.BackupFolder);
            Process.Start(new ProcessStartInfo(GameFolder.BackupFolder) { UseShellExecute = true });
        }

        private void SaveSettings_Click(object sender, RoutedEventArgs e)
        {
            SettingsResult.Foreground = Ui.Down;
            // Denetim (05.12.2026): ilk FM açılışından önce alanlar boş, "Kaydet" gün hatası veriyordu.
            if (GameFolder.Root == null || !File.Exists(GameFolder.ConfigFile))
            { SettingsResult.Text = "Open FM with mods once first: the settings file is created then, and you can change settings here afterwards."; return; }
            if (!int.TryParse(SetDay.Text.Trim(), out int day) || day < 0 || day > 28) { SettingsResult.Text = "The update day must be between 1 and 28 (0 = about every 18 days)."; SetDay.Focus(); return; }
            string mode = (SetWriteMode.SelectedItem as ComboBoxItem)?.Tag as string ?? ConfigValues.Started;
            Dictionary<string, string> current;
            try { current = CfgFile.Read(); }
            catch (Exception ex) { SettingsResult.Text = "The settings file can't be read right now (the game may be writing it); try again in a moment. " + ex.Message; return; }

            // Yalnızca formda değiştirilenler (açılıştan beri oyunda değişen ayarlar korunur).
            var form = FormSettings();
            form["General.UpdateDayOfMonth"] = day.ToString();
            var changes = form.Where(kv => !_shownSettings.TryGetValue(kv.Key, out var shown) || shown != kv.Value)
                              .ToDictionary(kv => kv.Key, kv => kv.Value);

            // Kariyer listesi: dosyadaki listeden başla, yalnızca ekranda kutusu olanları ekle/çıkar.
            var oldActive = SplitList(current.TryGetValue("General.ActiveCareers", out var al) ? al : "");
            var active = new List<string>(oldActive);
            var boxes = CareerChecks.Children.OfType<CheckBox>().ToList();
            foreach (var box in boxes)
            {
                var prefix = (string)box.Tag;
                if (box.IsChecked == true) { if (!active.Contains(prefix)) active.Add(prefix); }
                else active.Remove(prefix);
            }
            if (!active.SequenceEqual(oldActive)) changes["General.ActiveCareers"] = string.Join(",", active);

            // Gerçek (adında "test" geçmeyen) bir kariyerin oyuncuları ilk kez değişecekse onay.
            bool wasWriting = current.TryGetValue("General.WriteMode", out var oldMode) && ConfigValues.WriteMode(oldMode) == ConfigValues.Started;
            var newlyWritten = boxes.Where(c => c.IsChecked == true && !c.Content.ToString().ToLowerInvariant().Contains("test")
                                                && (!wasWriting || !oldActive.Contains((string)c.Tag))).ToList();
            if (mode == ConfigValues.Started && newlyWritten.Count > 0
                && MessageBox.Show(this, "FMDY will regularly CHANGE the players in these careers:\n\n• " + string.Join("\n• ", newlyWritten.Select(c => c.Content.ToString()))
                                         + "\n\nYour save is backed up automatically before the first write (Settings > Save backups). Continue?",
                                   "FMDY — Main career", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes)
                return;
            if (changes.Count == 0) { SettingsResult.Foreground = Ui.Dim; SettingsResult.Text = "No changes."; return; }
            try
            {
                CfgFile.Write(changes);
                ReloadSettings(); // formu dosyayla eşle (oyunda değişenler de görünsün)
                SettingsResult.Foreground = Ui.Up;
                if (GameFolder.FmRunning()) { Send("ayarlar", "Settings"); SettingsResult.Text = "✓ Saved; applying to FMDY in the game."; }
                else SettingsResult.Text = "✓ Saved; it will apply when FM opens.";
            }
            catch (Exception ex) { SettingsResult.Text = "Could not save: " + ex.Message; }
        }
    }
}
