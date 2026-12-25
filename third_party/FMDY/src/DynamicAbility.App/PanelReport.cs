using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

namespace DynamicAbility.App
{
    // Sezon raporu (kullanıcı, 03.12.2026 arayüz fikirleri: sezon sonu "ödülleri", lig lig özet, birkaç sezonluk hikayeler).
    // Bu sezon için güncel paneller, geçmiş sezonlar için gecmis/<kariyer>/<tarih> klasöründeki sezon sonu panelleri kullanılır.
    // Sıralamalar oyuncu sayfalarındaki dönem kararlarından hesaplanır; ekranda sayı değil yalnızca işaretler (▲▼) gösterilir.
    internal static partial class PanelStore
    {
        public const string ReportPrefix = "*sezon-raporu*";
        private static readonly string[] MonthPrefix = { "Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara" };

        /// <summary>Dönem etiketinden ("Eylül 2026", "Ağu–Eki 2026") sezon başlangıç yılı.</summary>
        public static int? SeasonStart(string label)
        {
            var m = Regex.Match(label ?? "", @"^(?:\S+–)?(\S+)\s+(\d{4})$");
            if (!m.Success) return null;
            int month = Array.FindIndex(MonthPrefix, p => m.Groups[1].Value.StartsWith(p, StringComparison.Ordinal)) + 1;
            if (month == 0) return null;
            int year = int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture);
            return month >= 7 ? year : year - 1;
        }

        /// <summary>"Karar" hücresinden değişim: ▲ Güçlendi (+2) -> +2, ▼ Geriledi -> −1, diğerleri 0.</summary>
        public static int Decision(string cell)
        {
            if (string.IsNullOrEmpty(cell) || (cell[0] != '▲' && cell[0] != '▼')) return 0;
            // Eski paneller "(+2)" yazıyordu; yenileri miktar yazmaz, "Belirgin" = en az 2.
            var m = Regex.Match(cell, @"\(\D*(\d+)\)");
            int step = m.Success ? int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture) : cell.Contains("Belirgin") ? 2 : 1;
            return cell[0] == '▲' ? step : -step;
        }

        public static string Arrows(int net) =>
            net >= 6 ? "▲▲▲▲" : net >= 4 ? "▲▲▲" : net >= 2 ? "▲▲" : net == 1 ? "▲" : net == 0 ? "—" : net == -1 ? "▼" : net >= -3 ? "▼▼" : net >= -5 ? "▼▼▼" : "▼▼▼▼";

        public static string GrowthWord(int net) =>
            net >= 6 ? "▲▲▲▲ Büyük sıçrama" : net >= 4 ? "▲▲▲ Güçlü gelişim" : net >= 2 ? "▲▲ Gelişim" : net == 1 ? "▲ Biraz gelişim" : net == 0 ? "— Değişmedi"
            : net == -1 ? "▼ Biraz gerileme" : net >= -3 ? "▼▼ Gerileme" : net >= -5 ? "▼▼▼ Belirgin düşüş" : "▼▼▼▼ Sert düşüş";

        /// <summary>Rapor seçenekleri: bu sezon (güncel paneller) + geçmiş sezonlar (sezon sonu anlık görüntüleri), yeniden eskiye.</summary>
        public static List<PanelFile> ReportItems(string career)
        {
            var list = new List<PanelFile>();
            if (career == null || GameFolder.Root == null) return list;
            int liveYear = 0;
            var live = Files(career).Where(f => !f.National).ToList();
            if (live.Count > 0)
            {
                var m = Regex.Match(Cached(live[0].Path)?.Subtitle ?? "", @"(\d{4})/(\d{2,4}) sezonu");
                if (m.Success) liveYear = int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture);
                list.Add(new PanelFile
                {
                    Career = career, Report = true, Current = true, SeasonYear = liveYear, Slug = "rapor:simdi", Path = ReportPrefix + career + "|simdi",
                    Display = m.Success ? $"{m.Groups[1].Value}/{m.Groups[2].Value} (this season)" : "This season",
                });
            }
            string hist = Path.Combine(GameFolder.DataFolder, DataNames.History, career);
            if (!Directory.Exists(hist)) return list;
            var bySeason = new SortedDictionary<int, (DateTime date, string dir)>();
            foreach (var dir in Directory.GetDirectories(hist))
            {
                if (!DateTime.TryParseExact(Path.GetFileName(dir), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var d)) continue;
                if (d.Month == 7) continue; // Temmuz: sezon arası (geç kapanışlar, önizlemeler); sezon sonu görüntüsü Haziran'daki
                int year = d.Month >= 8 ? d.Year : d.Year - 1;
                if (!bySeason.TryGetValue(year, out var cur) || d > cur.date) bySeason[year] = (d, dir);
            }
            foreach (var kv in bySeason.Reverse())
            {
                if (kv.Key == liveYear || kv.Value.date.Month > 6) continue; // sürmekte olan ya da yarım kalmış sezon
                if (SnapshotPanels(kv.Value.dir).Count == 0) continue;
                list.Add(new PanelFile
                {
                    Career = career, Report = true, SeasonYear = kv.Key, Dir = kv.Value.dir, Slug = "rapor:" + kv.Key, Path = ReportPrefix + career + "|" + kv.Key,
                    Display = $"{kv.Key}/{(kv.Key + 1) % 100:00}",
                });
            }
            return list;
        }

        private sealed class Rep
        {
            public string[] Cells; public string Key, Name, Team, League; public bool Own;
            public int Age, Apps, Net, Ups, Downs; public double Diff, Growth; public bool HasHistory;
            public Dictionary<int, int> Seasons = new();
        }

        /// <summary>Kopyadaki panel dosyaları: sıkıştırılmış (.json.gz, 07.12.2026'dan beri) ya da eski düz .json; aynı ad ikisinde varsa .gz.</summary>
        private static List<string> SnapshotPanels(string dir) =>
            Directory.GetFiles(dir, "panel-*.json.gz")
                .Concat(Directory.GetFiles(dir, "panel-*.json").Where(p => !File.Exists(p + ".gz")))
                .ToList();

        /// <summary>"panel-x.json.gz" / "panel-x.json" -> "panel-x".</summary>
        private static string PlainName(string path)
        {
            string n = Path.GetFileName(path);
            if (n.EndsWith(".gz", StringComparison.OrdinalIgnoreCase)) n = n.Substring(0, n.Length - 3);
            return Path.GetFileNameWithoutExtension(n);
        }

        public static PanelDto BuildReport(PanelFile item)
        {
            var all = new PanelDto();
            var sources = new List<(string league, PanelDto dto)>();
            if (item.Current)
                foreach (var f in Files(item.Career).Where(f => !f.National)) { var d = Cached(f.Path); if (d != null) sources.Add((f.Short ?? f.Display, d)); }
            else
            {
                // Geçmiş sezon: kısa ad (ülke, ikinci lig "Ülke 2"); sıra o sezonun lig anahtarlarından.
                var past = new List<(string path, PanelDto dto)>();
                foreach (var path in SnapshotPanels(item.Dir).Where(p => !PlainName(p).EndsWith("-" + DataNames.International, StringComparison.Ordinal)))
                {
                    try { var d = Load(path); if (d != null) past.Add((path, d)); }
                    catch (Exception) { }
                }
                var keys = past.Where(p => p.dto.League != null).Select(p => p.dto.League).OrderBy(k => k, StringComparer.CurrentCulture).ToList();
                foreach (var (path, d) in past) sources.Add((d.League == null ? PlainName(path) : ShortName(d.League, keys), d));
            }
            int year = item.SeasonYear;
            string seasonText = null; DateTime latest = DateTime.MinValue;
            var rows = new List<Rep>();
            foreach (var (league, d) in sources.OrderBy(s => s.league, StringComparer.CurrentCulture))
            {
                var t = d.Tabs.FirstOrDefault(x => x.Label == "Oyuncular");
                if (t == null) continue;
                var sm = Regex.Match(d.Subtitle ?? "", @"(\d{4})/(\d{2,4}) sezonu");
                if (sm.Success) { seasonText ??= $"{sm.Groups[1].Value}/{sm.Groups[2].Value}"; if (year == 0) year = int.Parse(sm.Groups[1].Value, CultureInfo.InvariantCulture); }
                if (DateTime.TryParseExact(Regex.Match(d.Title ?? "", @"\d{2}\.\d{2}\.\d{4}").Value, "dd.MM.yyyy", CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt) && dt > latest) latest = dt;
                int name = Column(t, "Oyuncu"), team = Column(t, "Takım"), age = Column(t, "Yaş"), apps = Column(t, "Maç"),
                    re = Column(t, "Puan / beklenti"), growth = Column(t, "Sezon gelişimi");
                for (int i = 0; i < t.Rows.Count; i++)
                {
                    var r = t.Rows[i];
                    var x = new Rep
                    {
                        Name = Cell(r, name), Team = Cell(r, team), League = league, Key = i < t.Keys.Count ? t.Keys[i] : null, Own = i < t.Highlight.Count && t.Highlight[i],
                        Diff = RatingDiff(Cell(r, re)), Growth = SortKey(Cell(r, growth)).value,
                    };
                    int.TryParse(Cell(r, age), out x.Age); int.TryParse(Cell(r, apps), out x.Apps);
                    x.Cells = new[] { null, x.Name, x.Team, league, Cell(r, age), Cell(r, apps), Cell(r, re), Cell(r, growth) };
                    if (x.Key != null && d.Details.TryGetValue(x.Key, out var page) && page.Header.Length > 0 && page.Header[0] == "Ay")
                    {
                        int kc = Column(page, "Karar");
                        foreach (var hr in page.Rows)
                        {
                            if (SeasonStart(hr[0]) is not int sy) continue;
                            int dec = Decision(Cell(hr, kc));
                            x.Seasons[sy] = (x.Seasons.TryGetValue(sy, out var old) ? old : 0) + dec;
                            x.HasHistory = true;
                            if (sy == year) { if (dec > 0) x.Ups++; else if (dec < 0) x.Downs++; }
                        }
                    }
                    // Sezon neti: dönem kararlarından; kayıt yoksa işaret sayısından (yaklaşık).
                    x.Net = x.Seasons.TryGetValue(year, out var net) ? net : (int)x.Growth;
                    if (x.Net == 0 && x.Growth != 0 && !x.Seasons.ContainsKey(year)) x.Net = (int)x.Growth;
                    rows.Add(x);
                }
                foreach (var kv in d.Details) all.Details.TryAdd(kv.Key, kv.Value);
            }
            var played = rows.Where(x => x.Apps > 0).Select(x => x.Apps).OrderBy(x => x).ToList();
            int minApps = played.Count == 0 ? 0 : Math.Max(3, (int)Math.Round(played[(int)(played.Count * 0.9)] * 0.5));

            // 1) Sezonun enleri
            // Uygulama İngilizce: yalnızca uygulamanın baktığı etiketler Türkçe kalır ("Takımlar", "Hikayeler", "Lig", "Oyuncu" ...:
            // gösterimde En.T çevirir); raporun kendi başlıkları, notları ve ödül/hikaye adları doğrudan İngilizce.
            var awards = new TableDto
            {
                Label = "Season awards", Header = new[] { "Award", "Oyuncu", "Takım", "Lig", "Yaş", "Maç", "Puan / beklenti", "Sezon gelişimi" },
                Widths = new[] { 17f, 14f, 12f, 13f, 4f, 5f, 10f, 16f }, Sortable = false, Empty = "Not enough data for this season yet.",
                Note = "The top three players in each category, all leagues. Ranked by the decisions made over the season; click a row for the player's page.",
            };
            void Award(string title, IEnumerable<Rep> items)
            {
                int n = 0;
                foreach (var x in items.Take(3))
                {
                    var c = (string[])x.Cells.Clone(); c[0] = n == 0 ? title : "";
                    awards.Rows.Add(c); awards.Highlight.Add(x.Own); awards.Keys.Add(x.Key); n++;
                }
            }
            Award("Most improved", rows.Where(x => x.Net > 0).OrderByDescending(x => x.Net).ThenByDescending(x => x.Diff));
            Award("Most declined", rows.Where(x => x.Net < 0).OrderBy(x => x.Net).ThenBy(x => x.Diff));
            Award("Steadiest rise", rows.Where(x => x.Ups >= 2 && x.Downs == 0).OrderByDescending(x => x.Ups).ThenByDescending(x => x.Net).ThenByDescending(x => x.Diff));
            Award("Most above expectation", rows.Where(x => x.Apps >= minApps && x.Diff > 0).OrderByDescending(x => x.Diff));
            Award("Biggest disappointment", rows.Where(x => x.Apps >= minApps && x.Diff < 0).OrderBy(x => x.Diff));
            Award("Young star (21 and under)", rows.Where(x => x.Age > 0 && x.Age <= 21 && x.Net > 0).OrderByDescending(x => x.Net).ThenByDescending(x => x.Diff));
            Award("Defying age (31 and over)", rows.Where(x => x.Age >= 31 && x.Net > 0).OrderByDescending(x => x.Net).ThenByDescending(x => x.Diff));
            Award("Star of Europe", rows.Where(x => x.Net > 0 && (x.Cells[7] ?? "").Contains(" · ")).OrderByDescending(x => x.Net).ThenByDescending(x => x.Diff));
            all.Tabs.Add(awards);

            // 2) Lig lig
            var byLeague = new TableDto
            {
                Label = "By league", Header = new[] { "Lig", "Most improved", "Most declined", "Gelişen", "Gerileyen", "Oyuncu" },
                Widths = new[] { 18f, 24f, 24f, 8f, 8f, 8f }, Empty = "No league data.",
                Note = "Each league's most improved and most declined player this season, with the number of players who improved / declined.",
            };
            foreach (var g in rows.GroupBy(x => x.League))
            {
                var up = g.Where(x => x.Net > 0).OrderByDescending(x => x.Net).ThenByDescending(x => x.Diff).FirstOrDefault();
                var down = g.Where(x => x.Net < 0).OrderBy(x => x.Net).ThenBy(x => x.Diff).FirstOrDefault();
                byLeague.Rows.Add(new[] { g.Key, up == null ? "-" : $"{up.Name} ({up.Team})", down == null ? "-" : $"{down.Name} ({down.Team})",
                    g.Count(x => x.Net > 0).ToString(CultureInfo.InvariantCulture), g.Count(x => x.Net < 0).ToString(CultureInfo.InvariantCulture), g.Count().ToString(CultureInfo.InvariantCulture) });
                byLeague.Highlight.Add(false); byLeague.Keys.Add(up?.Key);
            }
            all.Tabs.Add(byLeague);

            // 3) Takımlar: oyuncuları en çok gelişen takımlar üstte
            var teams = new TableDto
            {
                Label = "Takımlar", Header = new[] { "Takım", "Lig", "Oyuncu", "Gelişen", "Gerileyen", "Net" }, Widths = new[] { 22f, 20f, 9f, 10f, 10f, 9f }, Empty = "No team data.",
                Note = "Clubs whose players improved most this season come first (Net = players improved − players declined). Click a row for the club's page.",
            };
            foreach (var g in rows.Where(x => !string.IsNullOrEmpty(x.Team)).GroupBy(x => (x.Team, x.League))
                                  .Select(g => (g, up: g.Count(x => x.Net > 0), down: g.Count(x => x.Net < 0))).OrderByDescending(x => x.up - x.down).ThenByDescending(x => x.up))
            {
                int diff = g.up - g.down;
                teams.Rows.Add(new[] { g.g.Key.Team, g.g.Key.League, g.g.Count().ToString(CultureInfo.InvariantCulture), g.up.ToString(CultureInfo.InvariantCulture),
                    g.down.ToString(CultureInfo.InvariantCulture), diff > 0 ? "▲ " + diff : diff < 0 ? "▼ " + (-diff) : "—" });
                teams.Highlight.Add(g.g.Any(x => x.Own)); teams.Keys.Add(all.Details.ContainsKey("t:" + g.g.Key.Team) ? "t:" + g.g.Key.Team : null);
            }
            all.Tabs.Add(teams);

            // 4) Hikayeler: son üç sezon
            var years = rows.SelectMany(x => x.Seasons.Keys).Where(y => y <= year).Distinct().OrderByDescending(y => y).Take(3).OrderBy(y => y).ToList();
            var stories = new TableDto { Label = "Hikayeler", Sortable = false, Empty = "Stories need at least two seasons of records." };
            if (years.Count >= 2)
            {
                stories.Header = new[] { "Hikaye", "Oyuncu", "Takım", "Lig", "Yaş" }.Concat(years.Select(y => $"{y}/{(y + 1) % 100:00}")).Concat(new[] { "Toplam" }).ToArray();
                stories.Widths = new[] { 15f, 14f, 12f, 13f, 4f }.Concat(years.Select(_ => 7f)).Concat(new[] { 16f }).ToArray();
                stories.Note = $"Standout stories of the last {years.Count} seasons (up to six players per category). Click a row for the player's page.";
                var multi = rows.Where(x => years.Count(y => x.Seasons.ContainsKey(y)) >= 2).ToList();
                int Total(Rep x) => years.Sum(y => x.Seasons.TryGetValue(y, out var v) ? v : 0);
                void Story(string title, IEnumerable<Rep> items)
                {
                    int n = 0;
                    foreach (var x in items.Take(6))
                    {
                        var c = new List<string> { n == 0 ? title : "", x.Name, x.Team, x.League, x.Age > 0 ? x.Age.ToString(CultureInfo.InvariantCulture) : "-" };
                        c.AddRange(years.Select(y => x.Seasons.TryGetValue(y, out var v) ? Arrows(v) : ""));
                        c.Add(GrowthWord(Total(x)));
                        stories.Rows.Add(c.ToArray()); stories.Highlight.Add(x.Own); stories.Keys.Add(x.Key); n++;
                    }
                }
                bool AllSeasons(Rep x, Func<int, bool> f) => years.Where(x.Seasons.ContainsKey).All(y => f(x.Seasons[y]));
                Story("Rose every season", multi.Where(x => AllSeasons(x, v => v > 0)).OrderByDescending(Total));
                Story("Declined every season", multi.Where(x => AllSeasons(x, v => v < 0)).OrderBy(Total));
                Story("Changed direction",multi.Where(x => x.Seasons.Where(kv => years.Contains(kv.Key)).Max(kv => kv.Value) >= 4 && x.Seasons.Where(kv => years.Contains(kv.Key)).Min(kv => kv.Value) <= -3)
                    .OrderByDescending(x => x.Seasons.Where(kv => years.Contains(kv.Key)).Max(kv => kv.Value) - x.Seasons.Where(kv => years.Contains(kv.Key)).Min(kv => kv.Value)));
                Story("Most improved overall", multi.Where(x => Total(x) > 0).OrderByDescending(Total));
                Story("Most declined overall", multi.Where(x => Total(x) < 0).OrderBy(Total));
            }
            all.Tabs.Add(stories);

            all.Tiles.Add(new TileDto { Item1 = "Sezonda gelişen", Item2 = rows.Count(x => x.Net > 0).ToString(CultureInfo.InvariantCulture) });
            all.Tiles.Add(new TileDto { Item1 = "Sezonda gerileyen", Item2 = rows.Count(x => x.Net < 0).ToString(CultureInfo.InvariantCulture) });
            all.Tiles.Add(new TileDto { Item1 = "Oyuncu", Item2 = rows.Count.ToString(CultureInfo.InvariantCulture) });
            all.Title = latest > DateTime.MinValue ? $"FMDY — {latest.Dmy()}" : "FMDY";
            all.Subtitle = $"Season review · {seasonText ?? item.Display}{(item.Current ? (latest.Month >= 6 && latest.Month <= 7 ? " · final" : " · in progress") : "")} · {sources.Count} {(sources.Count == 1 ? "league" : "leagues")}";
            all.League = "Season review";
            return all;
        }
    }
}
