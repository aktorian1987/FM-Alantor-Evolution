using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;

namespace DynamicAbility
{
    /// <summary>
    /// Yönetim uygulaması bağlantısı (kullanıcı, Haziran 2027: "ayrı bir exe olsun, FM bekleniyor gibi arayüzü olsun, hatalar yazsın,
    /// her şeyi yönetebilelim"). Eklenti ~1,5 sn'de bir BepInEx/DynamicAbility/canli-durum.json yazar; uygulamanın bıraktığı
    /// komut.json'u ({"Id":n,"Komut":"guncelle|kontrol|ayarlar"}) okuyup uygular. Yalnızca dosya; ağ yok.
    /// </summary>
    internal sealed partial class Controller
    {
        private readonly System.Diagnostics.Stopwatch _liveClock = System.Diagnostics.Stopwatch.StartNew();
        private long _lastCommandId = -1;
        private string _lastCommandResult;
        private string _lastLiveJson;
        private double _lastLiveWrite = -10;

        private sealed class Command { public long Id { get; set; } public string Komut { get; set; } }

        private void TickLive()
        {
            double now = _liveClock.Elapsed.TotalSeconds;
            if (now - _lastLiveWrite < 1.5) return;
            _lastLiveWrite = now;
            try { ReadCommand(); } catch (Exception e) { _lastCommandResult = "komut okunamadı: " + e.Message; }
            try { WriteLive(); } catch (Exception) { /* uygulama dosyayı okuyorken çakışma: bir sonraki turda */ }
        }

        private void ReadCommand()
        {
            string path = Path.Combine(Plugin.OutputFolder(), DataNames.CommandFile);
            if (!File.Exists(path)) return;
            var cmd = JsonSerializer.Deserialize<Command>(File.ReadAllText(path));
            if (cmd == null || cmd.Id == _lastCommandId) return;
            // Araştırma (01.12.2026): komut dosyası silinmiyor, _lastCommandId her yüklemede −1 -> uygulamanın son komutu FM her
            // açıldığında yeniden çalışıyordu. Komut kimliği uygulamadaki gönderme anıdır (DateTime.Now.Ticks): 2 dakikadan eskisi yok sayılır.
            if (cmd.Id > 0 && cmd.Id < DateTime.Now.AddMinutes(-2).Ticks) { _lastCommandId = cmd.Id; return; }
            bool busy = _reader.Busy || _cycle != null;
            string komut = (cmd.Komut ?? "").Trim();
            switch (komut.ToLowerInvariant())
            {
                case "guncelle":
                    if (!Plugin.Enabled.Value) { _lastCommandResult = "Eklenti kapalı; önce aç."; break; }
                    if (busy) return; // meşgulken bekletilir (Id işlenmedi sayılır)
                    StartRead(auto: false);
                    _lastCommandResult = "Elle güncelleme başlatıldı.";
                    break;
                case "kontrol":
                    _nextAutoCheck = null; _readSoon = true; _askedRead = true;
                    _lastCommandResult = "Kontrol istendi (oyun boştayken yapılır).";
                    break;
                case "ayarlar":
                    bool wasStarted = CurrentCareer != null && InList(Plugin.ActiveCareers.Value, CurrentCareer);
                    Plugin.Cfg?.Reload();
                    ReloadSelectionFlags(); // uygulamada lig seçimi değişmiş olabilir
                    // Kariyer başlatıldı/durduruldu ya da ayar değişti: oyun boştayken hemen yeniden kontrol (başlatılan kariyerde ilk okuma).
                    _nextAutoCheck = null; _readSoon = true;
                    // Otomatik güncelleme kapalıyken yalnızca kariyer yeni başlatıldıysa kontrol (ayar kaydı yazma tetiklemesin; 10.12.2026).
                    if (CurrentCareer != null && !wasStarted && InList(Plugin.ActiveCareers.Value, CurrentCareer)) _askedRead = true;
                    _lastCommandResult = $"Ayarlar yeniden yüklendi (eklenti {(Plugin.Enabled.Value ? "açık" : "kapalı")}).";
                    Plugin.L.LogInfo("Yönetim uygulaması: " + _lastCommandResult);
                    break;
                case "kesif":
                    if (busy || !StartDiscovery()) return; // meşgul ya da oyun işlem yapıyor: sonra yeniden denenir
                    _lastCommandResult = "Keşif okuması başlatıldı.";
                    break;
                case "arayuz":
                    // Keşif tur 9: ekrandaki oyun arayüzünün dökümü (yalnızca okur). Okuma sürerken bağlama ağacında kendi düğümlerimiz olur: beklenir.
                    if (busy) return;
                    _lastCommandResult = "Arayüz dökümü yazıldı: " + Path.GetFileName(UiDump.Write("DynamicAbilityPanel", "DynamicAbilityMod"));
                    break;
                case "onizleme":
                    // Görünüm önizlemesi (04.12.2026): kilit ekranı 8 sn, sonra örnek "bitti" bildirimi. Okuma/yazma yok.
                    if (busy || _panel.BusyShown) return;
                    _previewUntil = _liveClock.Elapsed.TotalSeconds + PreviewSeconds;
                    _panel.ShowBusy("Leagues 3-4/10: Premier League, Süper Lig — 12,480 values read, 9 s. (PREVIEW — nothing is being read)", () => _previewUntil = 0);
                    _lastCommandResult = "Arayüz önizlemesi gösteriliyor.";
                    break;
                default:
                    _lastCommandResult = "Bilinmeyen komut: " + cmd.Komut;
                    break;
            }
            _lastCommandId = cmd.Id;
        }

        private double _previewUntil = -1;
        private const double PreviewSeconds = 10;
        private bool PreviewActive => _previewUntil > 0 && _liveClock.Elapsed.TotalSeconds < _previewUntil;

        /// <summary>Önizleme bitti (süre doldu ya da Cancel): kilit kalkar, örnek bildirim gösterilir.</summary>
        private void TickPreview()
        {
            if (_previewUntil < 0) return;
            if (PreviewActive) { _panel.SetBusyProgress(Math.Min(0.97, 1 - (_previewUntil - _liveClock.Elapsed.TotalSeconds) / PreviewSeconds)); return; }
            bool cancelled = _previewUntil == 0;
            _previewUntil = -1;
            if (cancelled) _panel.HideBusy();
            else _panel.CompleteBusy("FMDY: update done. The summary is in the corner. (PREVIEW)");
            _panel.ShowSummaryToast("FMDY: update done — 10 leagues, 520 players improved, 580 declined. Next update: 12 Aug 2027. "
                                    + "Going on holiday? Set your return to this date. (PREVIEW)");
        }

        private void WriteLive()
        {
            var status = new
            {
                Zaman = DateTime.Now.ToString("o"),
                Surum = Plugin.Version,
                Uyari = WriteWarning ?? BackupWarning,
                KariyerOnek = CurrentCareer,
                KariyerAdi = CurrentCareerName,
                KariyerEtkin = CareerActive,
                Acik = Plugin.Enabled.Value,
                KariyerYuklu = PlayerMemory.WorldLoaded() == true,
                Kariyer = _panelSave,
                OyunTarihi = _lastSeenDate?.Iso(),
                Mesgul = _reader.Busy || _cycle != null,
                Ilerleme = _panel.BusyText ?? _chunkProgress,
                Takvim = _panel.Schedule,
                SonMesaj = _panel.LastMessage,
                SonMesajZamani = _panel.LastMessage == null ? null : _panel.LastMessageAt.ToString("o"),
                YazmaModu = Plugin.WriteMode.Value,
                KomutId = _lastCommandId,
                KomutSonucu = _lastCommandResult,
                // Açık kariyerin seçilebilir ligleri (07.12.2026): uygulama başlatırken ve Ayarlar'da seçtirir; seçimi ligler-<önek>.txt'ye
                // yazıp "ayarlar" komutu gönderir.
                Ligler = CurrentCareer != null && _optionsSave == CurrentCareer && LeagueOptions != null
                    ? LeagueOptions.Select(o => new { Anahtar = o.Key, Ad = o.Name, Ulke = o.Nation, Acik = o.On, Kendi = o.Own, Oynanmiyor = o.NotPlayed }).ToArray()
                    : null,
            };
            string json = JsonSerializer.Serialize(status);
            string folder = Plugin.OutputFolder();
            string path = Path.Combine(folder, DataNames.LiveFile);
            // İçerik değişmese de ~5 sn'de bir yazılır (uygulama "eklenti çalışıyor" diye zamana bakar).
            if (json == _lastLiveJson && File.Exists(path) && (DateTime.Now - File.GetLastWriteTime(path)).TotalSeconds < 5) return;
            Directory.CreateDirectory(folder);
            string tmp = path + ".tmp";
            File.WriteAllText(tmp, json, new UTF8Encoding(false));
            File.Copy(tmp, path, true);
            File.Delete(tmp);
            _lastLiveJson = json;
        }
    }
}