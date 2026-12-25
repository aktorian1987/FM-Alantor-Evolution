using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Tatil fotoğrafları (kullanıcı, 30.11.2026: "tatildeyken arkada işletemez misin?"). Güvenlik denemesi başarılı: oyun tatilde
    /// gün işlerken bir lig 7 sn'de eksiksiz okundu, çökme yok. Tatilde YALNIZCA okunur: her lig için 18 günde bir oyuncuların o
    /// tarihe kadarki istatistikleri diske yazılır (tatil-&lt;kayıt&gt;-&lt;lig&gt;-&lt;tarih&gt;.json). Oyuna hiçbir şey yazılmaz.
    /// Dönüşte ilk güncellemede fotoğraflar tarih sırasıyla normal güncelleme gibi işlenir, sonra bekleyen fark yazılır
    /// (LeagueCycle.ApplyHolidaySnapshots). Tatil: "GameCurrentManager.IsOnHoliday" (5 sn'de bir küçük okuma).
    /// </summary>
    internal sealed partial class Controller
    {
        private const bool HolidaySnapshotsWork = false;
        private readonly Stopwatch _holidayThrottle = new Stopwatch();
        private string _holidayState, _holidaySave;
        private List<LeagueInfo> _holidayLeagues;
        private readonly Queue<LeagueInfo> _holidayQueue = new Queue<LeagueInfo>();

        /// <summary>Okuyucu boştayken: 5 sn'de bir tatil kontrolü; tatildeyse sıradaki ligin fotoğrafı.</summary>
        private void HolidayWatch()
        {
            // KAPALI (30.11.2026, oyunda denendi): tatilde okunan istatistikler DONMUŞ — oyun tatilde arayüz verisini tazelemiyor
            // (Saliba 20.01.2030 fotoğrafında 02.10.2029'daki 7 lig maçı). Fotoğraflar işe yaramıyor; config ne derse desin çalışmaz.
            if (!HolidaySnapshotsWork || !Plugin.HolidaySnapshots.Value) return;
            if (_holidayThrottle.IsRunning && _holidayThrottle.Elapsed.TotalSeconds < 5) return;
            _holidayThrottle.Restart();
            var bindings = GameReader.TryGetBindings();
            if (bindings == null || PlayerMemory.WorldLoaded() == false) { _holidayQueue.Clear(); return; }
            _reader.Start(bindings, _owner, new Spec().Value("CurrentGameDate", "GameName", "GameCurrentManager.IsOnHoliday"),
                raw => HolidayGuard(() => OnHolidayCheck(raw)));
        }

        private void HolidayGuard(Action action)
        {
            try { action(); }
            catch (Exception e) { Plugin.L.LogWarning("Tatil fotoğrafı hatası: " + e); _holidayQueue.Clear(); }
        }

        private void OnHolidayCheck(GameRecord raw)
        {
            bool holiday = raw.Get("GameCurrentManager.IsOnHoliday") == "True";
            string state = holiday ? "tatilde" : "tatilde değil";
            if (state != _holidayState) { _holidayState = state; Plugin.L.LogInfo($"Tatil izleme: {HDate(raw.Get("CurrentGameDate"))} — {state}."); }
            if (!holiday) { _holidayQueue.Clear(); return; }
            if (!GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var date)) return;
            _holidaySave = Output.SafeName(Snapshots.SaveKey(raw.Get("GameName")) ?? "kariyer");

            var bindings = GameReader.TryGetBindings();
            if (bindings == null) return;
            if (_holidayLeagues == null)
            {
                _reader.Start(bindings, _owner, Snapshots.BuildCatalog(), r => HolidayGuard(() =>
                {
                    // Güncelleme döngüsüyle aynı ligler: ayrıntılı oynatılmadığı görülmüş lig (bu ya da önceki sezon) listede yer tutmaz.
                    string hFolder = Plugin.OutputFolder(), hSave = _holidaySave;
                    _holidayLeagues = Choose(r, CurrentCareer ?? hSave, l => (Output.LoadMeta(System.IO.Path.Combine(hFolder, $"{DataNames.State}-{hSave}-{l.Slug}.json"))?.NotDetailedYear ?? 0) > 0);
                    Plugin.L.LogInfo($"Tatil fotoğrafları: {_holidayLeagues.Count} lig izlenecek.");
                }));
                return;
            }
            if (_holidayQueue.Count == 0)
            {
                int interval = Math.Max(Plugin.MinDaysBetweenUpdates.Value, Plugin.AutoIntervalDays.Value);
                foreach (var info in _holidayLeagues)
                {
                    var last = LastSeen(info, _holidaySave);
                    if (last == null || (date - last.Value).TotalDays >= interval) _holidayQueue.Enqueue(info);
                }
                if (_holidayQueue.Count == 0) return;
            }
            var next = _holidayQueue.Dequeue();
            int year = date.Month >= 7 ? date.Year : date.Year - 1;
            _reader.Start(bindings, _owner, Snapshots.BuildLeague(next.Index, year, Summer(date)), r => HolidayGuard(() => OnHolidayLeague(r, next)));
        }

        /// <summary>Ligin son güncellemesi ya da son fotoğrafı (hangisi yeniyse).</summary>
        private static DateTime? LastSeen(LeagueInfo info, string save)
        {
            DateTime? last = null;
            var known = Output.LoadState(Path.Combine(Plugin.OutputFolder(), $"{DataNames.State}-{save}-{info.Slug}.json"));
            if (known?.LastUpdate != null && ParseDay(known.LastUpdate, out var u)) last = u;
            foreach (var f in HolidayFiles(save, info.Slug))
                if (ParseDay(SnapshotDay(f), out var d) && (last == null || d > last)) last = d;
            return last;
        }

        private static string SnapshotDay(string file)
        {
            var name = Path.GetFileNameWithoutExtension(file);
            return name.Length >= 10 ? name.Substring(name.Length - 10) : "";
        }

        private static bool ParseDay(string text, out DateTime day) =>
            DateTime.TryParseExact(text, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out day);

        private static string[] HolidayFiles(string save, string slug)
        {
            var folder = Plugin.OutputFolder();
            return Directory.Exists(folder) ? Directory.GetFiles(folder, $"{DataNames.Holiday}-{save}-{slug}-*.json").OrderBy(f => f, StringComparer.Ordinal).ToArray() : new string[0];
        }

        private void OnHolidayLeague(GameRecord raw, LeagueInfo info)
        {
            if (!GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var date)) return;
            var league = Snapshots.LeagueRecord(raw);
            if (league == null || Snapshots.Text(league.Get("Name")) != info.Name) { _holidayLeagues = null; _holidayQueue.Clear(); return; } // katalog değişmiş
            var players = Snapshots.FromGame(league, out _);
            if (players.Count == 0) return;
            bool inSeason = Snapshots.InSeason(league, out var why);
            var snap = new HolidaySnapshot { Date = date.Iso(), Season = Snapshots.Text(league.Get("SeasonName")), InSeason = inSeason, Why = why, Players = players };
            File.WriteAllText(Path.Combine(Plugin.OutputFolder(), $"{DataNames.Holiday}-{_holidaySave}-{info.Slug}-{date.Iso()}.json"), snap.ToJson(), new UTF8Encoding(false));
            Plugin.L.LogInfo($"Tatil fotoğrafı: {info.Key} {date.Dmy()} — {players.Count} oyuncu, {(inSeason ? "sezonda" : why)}.");
        }

        private static string HDate(string raw) => GameText.TryParseGameDate(raw, out var d) ? d.Dmy() : raw ?? "?";
    }
}
