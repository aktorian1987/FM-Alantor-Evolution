using System;
using System.IO;
using System.Text;
using UnityEngine;

namespace DynamicAbility
{
    /// <summary>Unity ana iş parçacığında çalışır (yükleyicinin Update'inden çağrılır).</summary>
    internal sealed partial class Controller
    {
        private readonly GameReader _reader = new GameReader();
        private readonly GamePanel _panel = new GamePanel();
        private readonly Il2CppSystem.Object _owner;
        private Hotkey _hotkey, _writeHotkey, _discoveryHotkey;
        private string _parsedFrom, _writeParsedFrom, _discoveryParsedFrom;

        // Otomatik tetikleme (7. adım): oyun tarihi birkaç saniyede bir okunur (okuma isteği değil, oyunun zaten tuttuğu
        // değer). Yeni bir güne geçilince ve sıradaki kontrol tarihi geldiyse güncelleme kendiliğinden başlar.
        private readonly System.Diagnostics.Stopwatch _peekClock = System.Diagnostics.Stopwatch.StartNew();
        private readonly System.Diagnostics.Stopwatch _worldClock = new System.Diagnostics.Stopwatch();
        private string _lastPeekDate, _probeCandidate, _loggedDateSource;
        private DateTime? _lastSeenDate, _nextAutoCheck;
        private bool _sinceLoad = true; // kariyer (yeniden) yüklendi, ilk güncelleme döngüsü henüz yeni kayda dönüşü denetlemedi

        public Controller(Il2CppSystem.Object owner) => _owner = owner;

        /// <summary>Yeni sürüm yüklenebilir mi: okuma ya da lig döngüsü (yazma dahil) sürmüyorsa.</summary>
        public bool CanUnload => !_reader.Busy && _cycle == null;

        /// <summary>Yeniden yüklemeden önce: kendi arayüz nesnelerini kaldırır.</summary>
        public void Shutdown()
        {
            RemoveProfileElements(); // oyuncu profilindeki etiket ve kutu (yeni sürüm yeniden ekler)
            RemoveNavElements();     // portaldaki FMDY sekmesi ve sayfası
            _panel.Shutdown();
        }

        public void NotifyReloaded()
        {
            _readSoon = true; // panel boş kalmasın: oyun boşta görülünce bir kontrol (zamanı gelmemiş ligler yalnızca önizleme)
            _panel.Notify($"FMDY: new version loaded ({Plugin.Version}).");
        }

        private bool _readSoon;
        // Kullanıcı istedi (Başlat, "Update if due", ayar kaydı, lig seçimi): otomatik güncelleme kapalıyken de bir kontrol yapılır.
        private bool _askedRead;
        // Geçici ölçüm (01.12.2026): yeniden yüklemeden sonra bütün ligler tam okunur (elle güncelleme gibi; son güncellemeden
        // 14 gün geçmediyse hiçbir şey yazılmaz) -> kilit ekranının okumaya etkisi ölçülür.
        private const bool MeasureOnReload = false;

        public void Update()
        {
            try
            {
                TickLive();
                if (!Plugin.Enabled.Value) { TickDisabled(); return; } // Ctrl+F9'dan ya da uygulamadan kapatıldı
                var text = Plugin.HotkeyText.Value;
                if (text != _parsedFrom)
                {
                    _parsedFrom = text;
                    if (!Hotkey.TryParse(text, out _hotkey))
                    {
                        Plugin.L.LogWarning($"Geçersiz kısayol '{text}', Ctrl+F6 kullanılıyor.");
                        Hotkey.TryParse("Ctrl+F6", out _hotkey);
                    }
                    Plugin.L.LogInfo($"Kısayol: {_hotkey}");
                }

                var writeText = Plugin.WriteTestHotkey.Value;
                if (writeText != _writeParsedFrom)
                {
                    _writeParsedFrom = writeText;
                    _writeHotkey = null;
                    if (!string.IsNullOrWhiteSpace(writeText))
                    {
                        if (Hotkey.TryParse(writeText, out var parsed)) _writeHotkey = parsed;
                        else Plugin.L.LogWarning($"Geçersiz yazma testi kısayolu '{writeText}'; yazma testi kapalı.");
                    }
                    Plugin.L.LogInfo("Yazma testi kısayolu: " + (_writeHotkey?.ToString() ?? "kapalı"));
                }

                var discoveryText = Plugin.DiscoveryHotkey.Value;
                if (discoveryText != _discoveryParsedFrom)
                {
                    _discoveryParsedFrom = discoveryText;
                    _discoveryHotkey = !string.IsNullOrWhiteSpace(discoveryText) && Hotkey.TryParse(discoveryText, out var dk) ? dk : null;
                }

                _panel.CompactSource ??= BuildCompact; // Ctrl+F9: sade panel (CompactPanel.cs)
                _panel.Tick();
                TickProfile(); // oyuncu profilinde FMDY etiketi ve kutusu
                TickNav();     // portalda FMDY sekmesi ve sayfası
                _reader.Tick();
                WatchChunk(); // parçalı güncelleme: Devam'a basıldıysa süren okuma hemen bırakılır
                TickBusy();
                // Kilit ekranı güvenliği: döngü bittiyse/durduysa ya da 6 dakikayı aştıysa kalkar (oyun asla kilitli kalmaz).
                TickPreview();
                if (_panel.BusyShown && !PreviewActive && !_panel.BusyFinishing && ((_cycle == null && !_reader.Busy) || _panel.BusySeconds > 360))
                {
                    if (_cycle != null) { Plugin.L.LogWarning("Güncelleme 6 dakikayı aştı; kilit kaldırıldı, döngü bırakıldı."); SnapshotIfWritten(_cycle); _cycle = null; }
                    _panel.HideBusy();
                }
                bool pressed = _hotkey.PressedThisFrame();
                bool writePressed = _writeHotkey != null && _writeHotkey.PressedThisFrame();
                bool discoveryPressed = _discoveryHotkey != null && _discoveryHotkey.PressedThisFrame();
                if (_reader.Busy)
                {
                    if (pressed) _panel.Notify("FMDY: an update is already running (leagues are read one by one); you will get a message here when it is done.");
                    return;
                }
                if (pressed) StartRead(auto: false);
                else if (writePressed) StartWriteTest();
                else if (discoveryPressed) StartDiscovery();
                else if (!PreviewActive && !_panel.BusyFinishing) { HolidayWatch(); if (!_reader.Busy) AutoWatch(); } // önizleme/"Done" sırasında yeni döngü başlamaz
            }
            catch (Exception e)
            {
                // Oyunun güncelleme döngüsüne asla istisna sızdırma.
                Plugin.L.LogWarning($"Dynamic Ability güncellemesi başarısız: {e.Message}");
            }
        }

        /// <summary>
        /// FMDY kapalıyken (denetim 04.12.2026: Ctrl+F9'dan kapatınca oyunda geri açılamıyordu, sekme/sayfa takılı kalıyordu, süren
        /// okuma donuyordu): süren güncelleme bırakılır, portal sekmesi/sayfası ve profil bölümü kaldırılır; Ctrl+F9 çalışmaya devam
        /// eder (yeniden açmak için). Okuma, yazma ve otomatik kontrol yapılmaz.
        /// </summary>
        private void TickDisabled()
        {
            if (_cycle != null)
            {
                if (_cycle.Chunked) PauseCycle(_cycle, "FMDY kapatıldı");
                else CancelCycle();
            }
            if (_reader.Busy) _reader.Abort("FMDY kapatıldı");
            if (_panel.BusyShown) _panel.HideBusy();
            if (_navTab != null || _navPage != null) RemoveNavElements();
            if (_badge != null || _section != null) RemoveProfileElements();
            _nextAutoCheck = null;
            _panel.CompactSource ??= BuildCompact;
            _panel.Tick(); // Ctrl+F9 / Esc
        }

        /// <summary>Keşif tur 4 (takımın Avrupa kupası). Yalnızca okur; oyun boştayken.</summary>
        private bool StartDiscovery()
        {
            var bindings = GameReader.TryGetBindings();
            if (bindings == null || PlayerMemory.WorldLoaded() == false) { Plugin.L.LogWarning("Keşif: önce bir kariyer yükle."); return false; }
            if (GameReader.Peek(bindings, "GameProcessing") == "True"
                || GameReader.Peek(bindings, "IsDuringMatch") == "True"
                || GameReader.Peek(bindings, "IsViewingMatch") == "True") { Plugin.L.LogInfo("Keşif: oyun işlem yapıyor, sonra."); return false; }
            if (_lastSeenDate == null) { Plugin.L.LogInfo("Keşif: oyun tarihi henüz görülmedi, sonra."); return false; }
            var d = _lastSeenDate.Value;
            int seasonYear = d.Month >= 7 ? d.Year : d.Year - 1;
            bool started = _reader.Start(bindings, _owner, Discovery.Build(seasonYear), raw => Discovery.OnRead(raw));
            if (started) { Plugin.L.LogInfo($"Keşif (tur 4) başladı (sezon {seasonYear})."); _panel.Notify("FMDY: discovery read (read only)..."); }
            return started;
        }

        private void StartWriteTest()
        {
            var bindings = GameReader.TryGetBindings();
            if (bindings == null) { Plugin.L.LogWarning("Yazma testi: önce bir kariyer yükle."); return; }
            if (GameReader.Peek(bindings, "GameProcessing") == "True"
                || GameReader.Peek(bindings, "IsDuringMatch") == "True"
                || GameReader.Peek(bindings, "IsViewingMatch") == "True")
            {
                Plugin.L.LogWarning("Yazma testi: oyun şu an işlem yapıyor ya da maçta; boştayken tekrar dene.");
                return;
            }
            if (_reader.Start(bindings, _owner, WriteTest.Build(), raw =>
                {
                    try { WriteTest.OnRead(raw); }
                    catch (Exception e) { Plugin.L.LogWarning($"Yazma testi başarısız: {e}"); }
                }))
                Plugin.L.LogInfo("Yazma testi: kadro okunuyor...");
        }

        /// <summary>Yeni bir oyun gününde, oyun boştayken, sıradaki kontrol tarihi geldiyse otomatik okuma başlatır.</summary>
        private void AutoWatch()
        {
            if (_peekClock.Elapsed.TotalSeconds < 5) return;
            _peekClock.Restart();

            var bindings = GameReader.TryGetBindings();
            // Ana menüde / kariyer yüklenirken hiçbir okuma yapılmaz (30.11.2026: ana menüde başlayan okuma oyunu çökertti).
            // Kariyer bellekte görüldükten sonra 20 sn beklenir (arayüz yerleşsin).
            // Denetim (04.12.2026): kariyerden çıkış otomatik güncelleme kapalıyken de izlenir ve önceki kariyerin tabloları silinir
            // (yoksa portal sekmesi ve profiller yeni yüklenen kariyerde eskisinin verisini gösteriyordu).
            bool world = bindings != null && !SafeMode() && PlayerMemory.WorldLoaded() != false;
            if (!world) { _worldClock.Reset(); LeaveCareer(); _sinceLoad = true; }
            else if (!_worldClock.IsRunning) _worldClock.Start();
            if (!world || _worldClock.Elapsed.TotalSeconds < 20)
            { _lastSeenDate = null; _nextAutoCheck = null; _lastPeekDate = null; _probeCandidate = null; return; }
            if (!Plugin.AutoUpdate.Value && !_askedRead) return;
            if (GameReader.Peek(bindings, "GameProcessing") == "True"
                || GameReader.Peek(bindings, "IsDuringMatch") == "True"
                || GameReader.Peek(bindings, "IsViewingMatch") == "True") return;

            var peeked = GameReader.Peek(bindings, "CurrentGameDate");
            if (peeked != null) { LogDateSource("oyunun arayüz ağacından doğrudan"); OnDateSeen(peeked); return; }

            // Oyunun arayüzü tarihi o an tutmuyor (Windows/27.1.1'de gözlendi): yalnızca tarihi okuyan küçük bir okuma
            // (1 değer, ~1 kare). Kariyer yüklü değilse "game" düğümü yoktur ve okuma başlamaz.
            _reader.Start(bindings, _owner, new Spec().Value("CurrentGameDate"), raw =>
            {
                try
                {
                    var value = raw.Get("CurrentGameDate");
                    if (value == null) return;
                    LogDateSource("küçük okuma ile (5 sn'de bir)");
                    OnDateSeen(value);
                }
                catch (Exception e) { Plugin.L.LogWarning("Otomatik kontrol: tarih işlenemedi: " + e.Message); }
            });
        }

        /// <summary>Kariyer kapandı (ana menü / yükleme): kariyer kimliği, lig tabloları ve profil verisi unutulur.</summary>
        private void LeaveCareer()
        {
            bool had = CurrentCareer != null || _panelSave != null;
            ForgetCareer();
            if (!had) return;
            _panelSave = null;
            _panel.ClearLeagues();
            RemoveProfileElements();
            Plugin.L.LogInfo("Kariyer kapandı: önceki kariyerin tabloları ve profil verisi temizlendi.");
        }

        private void LogDateSource(string how)
        {
            if (_loggedDateSource != null) return; // bir kez yeter (iki yol arasında gidip gelebiliyor)
            _loggedDateSource = how;
            Plugin.L.LogInfo($"Otomatik güncelleme: oyun tarihi {how} izleniyor (aralık {Plugin.AutoIntervalDays.Value} gün).");
        }

        /// <summary>
        /// Tarih iki ardışık kontrolde aynıysa oyun o günde duruyor (boşta) demektir; yeni bir günse ve kontrol
        /// tarihi geldiyse otomatik okuma başlar. Gün ilerlerken araya girilmez.
        /// </summary>
        private bool _tidyStarted;

        private void OnDateSeen(string rawDate)
        {
            if (rawDate != _probeCandidate) { _probeCandidate = rawDate; return; } // yeni değer: bir kontrol daha bekle
            if (rawDate == _lastPeekDate && !_readSoon) return; // bu gün zaten işlendi
            if (!GameText.TryParseGameDate(rawDate, out var date)) return;
            _lastPeekDate = rawDate;
            // Kariyer açık ve oyun boşta: eski biçimdeki geçmiş kopyalar arka planda sıkıştırılır (oturumda bir kez; dosya işi, oyuna dokunmaz).
            if (!_tidyStarted) { _tidyStarted = true; StartDiskTidy(); }
            if (_readSoon) { _readSoon = false; _askedRead = false; _lastSeenDate = date; StartRead(auto: !MeasureOnReload); return; }

            // Tarih geri gittiyse ya da çok ileri sıçradıysa başka bir kayıt yüklenmiş olabilir: yeniden değerlendir.
            if (_lastSeenDate != null && (date < _lastSeenDate.Value || (date - _lastSeenDate.Value).TotalDays > 60)) _nextAutoCheck = null;
            _lastSeenDate = date;
            if (_nextAutoCheck != null && date < _nextAutoCheck.Value) return;
            StartRead(auto: true);
        }


        /// <summary>Tanı: okunan takımlar ve kiralık görünen oyuncular.</summary>
        private static string Diagnose(GameRecord raw)
        {
            var sb = new StringBuilder();
            sb.AppendLine("## Takımlar (kadro listesinde okunan oyuncu sayısı)");
            foreach (var stage in raw.Items("Stages"))
                foreach (var row in stage.Items("LeagueTable"))
                    sb.AppendLine($"{Snapshots.Text(row.Get("Team.Name"))};{row.Items("Players").Count}");
            sb.AppendLine();
            sb.AppendLine("## Kiralık görünen oyuncular (Kadrosunda göründüğü takım;Oyuncu;Ana kulüp;Kiralık oynadığı kulüp;KulüpMaç;KulüpPuan)");
            foreach (var stage in raw.Items("Stages"))
                foreach (var row in stage.Items("LeagueTable"))
                {
                    string team = Snapshots.Text(row.Get("Team.Name"));
                    foreach (var p in row.Items("Players"))
                    {
                        string from = Snapshots.Text(p.Get("OnLoanFrom.Name")), to = Snapshots.Text(p.Get("LoanClub.Name"));
                        if (from != null || to != null)
                            sb.AppendLine($"{team};{Snapshots.Text(p.Get("Name"))};{from};{to};"
                                          + $"{p.Get("ClubAppearancesThisSeason")};{p.Get("ClubAverageRatingThisSeason")}");
                    }
                }
            return sb.ToString();
        }
    }
}
