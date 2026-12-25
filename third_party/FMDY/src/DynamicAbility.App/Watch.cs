using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace DynamicAbility.App
{
    internal sealed class WatchItem
    {
        public string Key { get; set; }  // panel anahtarı: "p:<oyuncu>" ya da "t:<takım>"
        public string Name { get; set; }
    }

    /// <summary>
    /// İzleme listesi (kullanıcı, 03.12.2026 arayüz fikirleri): yıldızlanan oyuncu ve takımlar, kariyer başına. Yalnızca uygulamanın
    /// kendi ayar klasöründe tutulur (%AppData%\DinamikYetenek\izleme.json); eklenti ve oyun bundan etkilenmez.
    /// </summary>
    internal static class WatchList
    {
        private static readonly string FilePath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), DataNames.AppFolder, DataNames.AppWatchlistFile);
        private static Dictionary<string, List<WatchItem>> _data;
        public static int Version { get; private set; }
        public static event Action Changed;

        private static Dictionary<string, List<WatchItem>> Data
        {
            get
            {
                if (_data != null) return _data;
                try { _data = File.Exists(FilePath) ? JsonSerializer.Deserialize<Dictionary<string, List<WatchItem>>>(File.ReadAllText(FilePath)) : null; }
                catch (Exception) { _data = null; }
                return _data ??= new Dictionary<string, List<WatchItem>>();
            }
        }

        public static IReadOnlyList<WatchItem> For(string career) =>
            career != null && Data.TryGetValue(career, out var list) ? list : (IReadOnlyList<WatchItem>)Array.Empty<WatchItem>();

        public static bool Has(string career, string key) => key != null && For(career).Any(w => w.Key == key);

        /// <summary>
        /// Denetim #31 (04.12.2026): oyuncu anahtarı "ad + doğum tarihi" ve tarih eklentinin okuduğu ham metin; eklentinin biçimi
        /// değişirse anahtar tutmaz ve izlenen oyuncu kaybolurdu. Anahtarı artık bulunmayan oyuncu, kariyerde aynı adlı tek oyuncu
        /// varsa ona taşınır (yeni anahtar kaydedilir). Değişiklik olduysa true.
        /// </summary>
        public static bool Heal(string career, IEnumerable<(string key, string name)> players)
        {
            if (career == null || !Data.TryGetValue(career, out var list) || list.Count == 0) return false;
            var all = players.Where(p => p.key != null && p.key.StartsWith("p:", StringComparison.Ordinal)).ToList();
            if (all.Count == 0) return false;
            var keys = all.Select(p => p.key).ToHashSet();
            bool changed = false;
            foreach (var w in list)
            {
                if (w.Key == null || !w.Key.StartsWith("p:", StringComparison.Ordinal) || keys.Contains(w.Key)) continue;
                var same = all.Where(p => p.name == w.Name).Select(p => p.key).Distinct().ToList();
                if (same.Count != 1 || list.Any(x => x.Key == same[0])) continue;
                w.Key = same[0]; changed = true;
            }
            if (!changed) return false;
            Save();
            Version++;
            return true;
        }

        private static void Save()
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(FilePath));
                File.WriteAllText(FilePath, JsonSerializer.Serialize(Data, new JsonSerializerOptions { WriteIndented = true }));
            }
            catch (Exception) { }
        }

        /// <summary>Ekler ya da çıkarır; yeni durumu döndürür (true = izleniyor).</summary>
        public static bool Toggle(string career, string key, string name)
        {
            if (career == null || key == null) return false;
            if (!Data.TryGetValue(career, out var list)) Data[career] = list = new List<WatchItem>();
            int at = list.FindIndex(w => w.Key == key);
            if (at >= 0) list.RemoveAt(at); else list.Add(new WatchItem { Key = key, Name = name });
            Save();
            Version++;
            Changed?.Invoke();
            return at < 0;
        }
    }
}
