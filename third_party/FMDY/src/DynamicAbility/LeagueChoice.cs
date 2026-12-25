using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Kariyer başına lig seçimi (kullanıcı, 07.12.2026: "ilk 20 lig olsun; Bundesliga 2, Serie B ve LaLiga 2 de girsin, başka ikinci
    /// lig olmasın; varsayılan ilk 8 açık, kullanıcı FMDY'yi açarken kendisi açıp kapatsın; diğerleri de ekranda görünsün").
    /// Liste: kıtanın itibara göre en güçlü birinci ligleri (Kıbrıs hariç, 17) + İngiltere/Almanya/İtalya/İspanya'nın ikinci ligleri, toplam 21. Seçim
    /// "ligler-&lt;önek&gt;.txt" dosyasında (satır başına "Ad (Ülke)"); Ctrl+F9 ve yönetim uygulaması aynı dosyayı değiştirir.
    /// Dosyası olmayan, daha önce okunmuş kariyer: okunmuş ligleri seçili sayılır (eski "ilk 10" davranışı bozulmaz).
    /// </summary>
    internal sealed partial class Controller
    {
        // 17 birinci lig + ikinci ligler (kullanıcı, 07.12.2026: "Championship kesinlikle ekleyelim"; İskoçya da kalsın -> 21 lig).
        internal const int TopLeagueCount = 17, LeagueDefaultOn = 8;

        // İkinci ligi listeye giren ülkeler; FM ülke adını arayüz dilinde verir.
        private static readonly string[] SecondDivisionNations =
        {
            "England", "İngiltere", "Inglaterra", "Angleterre", "Inghilterra", "Anglia", "Engeland", "Anglie",
            "Germany", "Almanya", "Deutschland", "Allemagne", "Alemania", "Alemanha", "Germania", "Niemcy", "Duitsland", "Tyskland", "Německo",
            "Italy", "İtalya", "Italien", "Italie", "Italia", "Itália", "Włochy", "Italië", "Itálie",
            "Spain", "İspanya", "Spanien", "Espagne", "España", "Espanha", "Spagna", "Hiszpania", "Spanje", "Španělsko",
        };

        // Listeye alınmayan ülkeler (kullanıcı, 07.12.2026: "Kıbrıs ligine gerek yok, yerine İskoçya"): itibarı yüksek ama küçük lig;
        // yerine itibar sırasındaki sıradaki birinci lig (İskoçya) girer.
        private static readonly string[] ExcludedNations =
        {
            "Cyprus", "Kıbrıs", "Zypern", "Chypre", "Chipre", "Cipro", "Cypr", "Cyprus (Republic)", "Cyprus Republic", "Kypr", "Cyprus, Republic of",
        };

        /// <summary>
        /// Bir kariyerde en fazla bu kadar lig izlenir (kullanıcı, 07.12.2026: "21 lig olsa bile en fazla 15'i seçilsin"; sonn'da
        /// 20 lig ~10.500 oyuncuyla okuma süre sınırına takılmıştı). Uygulamadaki seçici de aynı sınırı kullanır (MainWindow.Leagues).
        /// </summary>
        internal const int MaxLeaguesOn = 15;

        internal sealed class LeagueOption
        {
            public string Key, Name, Nation;
            public bool On, Own, NotPlayed;
        }

        /// <summary>Açık kariyerin seçilebilir ligleri (son katalog okumasından); Ctrl+F9 ve canlı durum için.</summary>
        internal List<LeagueOption> LeagueOptions;
        private string _optionsSave;
        private bool _leaguesOpen; // Ctrl+F9'da lig listesi açık (başlatılmış kariyerde "Leagues")
        private bool _leaguesChanged;

        private static string SelectionPath(string save) => Path.Combine(Plugin.OutputFolder(), $"{DataNames.Leagues}-{save}.txt");

        /// <summary>Katalog (itibar sıralı) okuması.</summary>
        private static List<LeagueInfo> ReadCatalog(GameRecord raw)
        {
            var catalog = new List<LeagueInfo>();
            var world = raw.Items("World");
            var items = world.Count > 0 ? world[0].Items("Leagues") : new List<GameRecord>();
            for (int i = 0; i < items.Count; i++)
            {
                string name = Snapshots.Text(items[i].Get("Name"));
                if (name == null) continue;
                catalog.Add(new LeagueInfo
                {
                    Index = i, Name = name, Nation = Snapshots.Text(items[i].Get("Nation.Name")) ?? "-",
                    Continent = Snapshots.Text(items[i].Get("Continent.Name")) ?? "-",
                    Reputation = Snapshots.Int(items[i], "Reputation") ?? 0,
                });
            }
            return catalog;
        }

        /// <summary>Seçilebilir ligler: kıtanın en güçlü 17 birinci ligi, sonra dört ikinci lig.</summary>
        private static List<LeagueInfo> Candidates(List<LeagueInfo> catalog, ICollection<string> continents)
        {
            var seen = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            var tops = new List<LeagueInfo>();
            var seconds = new List<LeagueInfo>();
            foreach (var l in catalog) // katalog itibara göre sıralı: ülkenin ilk ligi birinci lig
            {
                if (l.Nation == "-" || (continents.Count > 0 && !continents.Contains(l.Continent))) continue;
                if (ExcludedNations.Contains(l.Nation, StringComparer.OrdinalIgnoreCase)) continue;
                seen.TryGetValue(l.Nation, out int n);
                seen[l.Nation] = n + 1;
                if (n == 0) tops.Add(l);
                else if (n == 1 && SecondDivisionNations.Contains(l.Nation, StringComparer.OrdinalIgnoreCase)) seconds.Add(l);
            }
            return tops.Take(TopLeagueCount).Concat(seconds).ToList();
        }

        /// <summary>Kariyerin seçili ligleri; dosya yoksa okunmuş ligleri (eski kariyer) ya da listenin ilk 8'i.</summary>
        private static HashSet<string> LoadSelection(string save, List<LeagueInfo> catalog, List<LeagueInfo> candidates, out bool fromFile)
        {
            var set = new HashSet<string>(StringComparer.Ordinal);
            string path = SelectionPath(save);
            fromFile = false;
            try
            {
                if (File.Exists(path))
                {
                    foreach (var line in File.ReadAllLines(path, Encoding.UTF8))
                    {
                        var t = line.Trim();
                        if (t.Length > 0 && !t.StartsWith("#")) set.Add(t);
                    }
                    fromFile = true;
                    return set;
                }
            }
            catch (Exception e) { Plugin.L.LogWarning("Lig seçimi okunamadı: " + e.Message); }
            string folder = Plugin.OutputFolder();
            foreach (var l in catalog)
                if (File.Exists(Path.Combine(folder, $"{DataNames.State}-{save}-{l.Slug}.json"))) set.Add(l.Key);
            if (set.Count == 0) foreach (var l in candidates.Take(LeagueDefaultOn)) set.Add(l.Key);
            return set;
        }

        private static void SaveSelection(string save, IEnumerable<string> keys)
        {
            string path = SelectionPath(save);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            var lines = new List<string> { "# FMDY: bu kariyerde izlenen ligler (Ctrl+F9 ya da FMDY uygulamasından değiştirilir)" };
            lines.AddRange(keys);
            string tmp = path + ".tmp";
            File.WriteAllLines(tmp, lines, new UTF8Encoding(false));
            File.Copy(tmp, path, true);
            File.Delete(tmp);
        }

        private readonly HashSet<string> _missingNotified = new HashSet<string>(StringComparer.Ordinal);

        /// <summary>Katalogdan seçilebilir ligleri ve kariyerin seçimini kurar (başlatılmamış kariyerde de: başlatırken seçilir).</summary>
        private void RefreshLeagueOptions(GameRecord raw, string save)
        {
            try
            {
                var catalog = ReadCatalog(raw);
                if (catalog.Count == 0) return;
                var candidates = Candidates(catalog, ContinentSet(catalog, raw));
                var sel = LoadSelection(save, catalog, candidates, out bool selFromFile);
                // 10.12.2026 denetim: lig adı değişince (sponsor ya da oyunun dili) seçim sessizce düşüyordu. Kullanıcıya bir kez söylenir;
                // yeniden seçilince eski veri AdoptRenamedLeague ile geri gelir.
                var missing = selFromFile ? sel.Where(k => !catalog.Any(l => l.Key == k)).ToList() : new List<string>();
                if (missing.Count > 0 && _missingNotified.Add(save))
                {
                    Plugin.L.LogWarning($"Seçili ligler oyunda bulunamadı (adı değişmiş ya da oyun dili değişmiş olabilir): {string.Join(", ", missing)}");
                    _panel.ShowSummaryToast($"FMDY: {missing.Count} league(s) you follow weren't found in this game ({string.Join(", ", missing.Take(3))}{(missing.Count > 3 ? ", …" : "")}). "
                                            + "They may have been renamed, or the game language changed. Choose them again in Ctrl+F9 > Leagues; FMDY keeps their history.", important: true);
                }
                var own = OwnLeague(raw, catalog);
                var list = new List<LeagueInfo>(candidates);
                _candidateCount = candidates.Count;
                if (own != null && !list.Any(l => l.Key == own.Key)) list.Add(own);
                // Listede olmayan ama seçili ligler (ör. itibar sırası değişti) de görünür kalır.
                foreach (var l in catalog) if (sel.Contains(l.Key) && !list.Any(x => x.Key == l.Key)) list.Add(l);
                string folder = Plugin.OutputFolder();
                LeagueOptions = list.Select(l =>
                {
                    var st = Output.LoadMeta(Path.Combine(folder, $"{DataNames.State}-{save}-{l.Slug}.json"));
                    return new LeagueOption
                    {
                        Key = l.Key, Name = l.Name, Nation = l.Nation,
                        Own = own != null && l.Key == own.Key,
                        On = sel.Contains(l.Key) || (own != null && l.Key == own.Key),
                        // Ayrıntılı oynatılmıyor ya da sezon boyunca tablosu yok (08.12.2026 Serie BKT): kırmızı.
                        NotPlayed = st != null && (st.NotDetailedYear > 0 || st.NoTableCount >= 2),
                    };
                }).ToList();
                _optionsSave = save;
                _pgDirty = true; // FMDY sayfasındaki lig listesi de yenilensin
            }
            catch (Exception e) { Plugin.L.LogWarning("Lig listesi kurulamadı: " + e.Message); }
        }

        /// <summary>Ctrl+F9'dan bir ligi açar/kapatır; seçim hemen dosyaya yazılır.</summary>
        private void ToggleLeague(string key)
        {
            if (LeagueOptions == null || _optionsSave == null) return;
            var o = LeagueOptions.FirstOrDefault(x => x.Key == key);
            if (o == null || o.Own) return;
            if (!o.On && LeagueOptions.Count(x => x.On) >= MaxLeaguesOn)
            {
                _panel.ShowMessage($"You can follow up to {MaxLeaguesOn} leagues in a career. Turn one off first.");
                return;
            }
            o.On = !o.On;
            try
            {
                // Kendi ligi de dosyaya yazılır (denetim 07.12.2026): menajer kulüp değiştirince eski ligi sessizce düşmesin.
                SaveSelection(_optionsSave, LeagueOptions.Where(x => x.On).Select(x => x.Key));
                _leaguesChanged = true;
                _pgDirty = true;
                Plugin.L.LogInfo($"Ctrl+F9: {o.Key} {(o.On ? "izlenecek" : "artık izlenmeyecek")}.");
                if (o.On && o.NotPlayed)
                    _panel.ShowMessage($"{o.Name} ({o.Nation}) is not a playable league in your save, so FMDY will skip it. "
                                       + "Add it as a playable league in FM first; FMDY checks it again every new season.");
            }
            catch (Exception e) { o.On = !o.On; _panel.ShowMessage("Could not save the league choice: " + e.Message); }
        }

        /// <summary>"Premier League (İngiltere)" -> "Premier League · İngiltere".</summary>
        internal static string FullLeagueName(string key)
        {
            SplitKey(key, out var name, out var nation);
            return nation == null ? key : $"{name} · {nation}";
        }

        private static void SplitKey(string key, out string name, out string nation)
        {
            name = key; nation = null;
            if (key == null) return;
            int cut = key.LastIndexOf(" (", StringComparison.Ordinal);
            if (cut <= 0 || !key.EndsWith(")")) return;
            name = key.Substring(0, cut);
            nation = key.Substring(cut + 2, key.Length - cut - 3);
        }

        /// <summary>
        /// Kısa lig etiketleri: ülke adı; ikinci lig "Ülke 2" (seçilebilir lig listesindeki sırasından: birinci ligler önce). Listede
        /// olmayan lig (ör. kendi alt ligin) tam adıyla.
        /// </summary>
        internal Dictionary<string, string> ShortLeagueLabels(IEnumerable<string> keys)
        {
            var options = LeagueOptions ?? new List<LeagueOption>();
            var result = new Dictionary<string, string>();
            foreach (var k in keys.Where(k => k != null).Distinct())
            {
                int i = options.FindIndex(o => o.Key == k);
                if (i < 0) { result[k] = FullLeagueName(k); continue; }
                var o = options[i];
                if (!Candidate(o)) { result[k] = FullLeagueName(k); continue; }
                int tier = 1 + options.Take(i).Count(x => x.Nation == o.Nation && Candidate(x));
                result[k] = tier == 1 ? o.Nation : $"{o.Nation} {tier}";
            }
            return result;
        }

        /// <summary>Seçilebilir listenin (17+4) bir ligi mi (kendi ligi ya da eski seçim olarak sona eklenenler değil).</summary>
        private bool Candidate(LeagueOption o) => LeagueOptions != null && LeagueOptions.IndexOf(o) < _candidateCount;
        private int _candidateCount;

        /// <summary>Uygulama seçimi dosyaya yazdı ("ayarlar" komutu): Ctrl+F9 ve canlı durum hemen güncel olsun.</summary>
        private void ReloadSelectionFlags()
        {
            if (LeagueOptions == null || _optionsSave == null) return;
            try
            {
                string path = SelectionPath(_optionsSave);
                if (!File.Exists(path)) return;
                var set = new HashSet<string>(File.ReadAllLines(path, Encoding.UTF8).Select(x => x.Trim()).Where(x => x.Length > 0 && !x.StartsWith("#")));
                foreach (var o in LeagueOptions) if (!o.Own) o.On = set.Contains(o.Key);
                _pgDirty = true;
            }
            catch (Exception e) { Plugin.L.LogWarning("Lig seçimi okunamadı: " + e.Message); }
        }

        /// <summary>Başlatırken seçimin dosyada olduğundan emin olur (varsayılan/geçirilen seçim kalıcı olur).</summary>
        private void PersistSelection()
        {
            if (LeagueOptions == null || _optionsSave == null) return;
            if (File.Exists(SelectionPath(_optionsSave))) return;
            try { SaveSelection(_optionsSave, LeagueOptions.Where(x => x.On).Select(x => x.Key)); }
            catch (Exception e) { Plugin.L.LogWarning("Lig seçimi yazılamadı: " + e.Message); }
        }
    }
}
