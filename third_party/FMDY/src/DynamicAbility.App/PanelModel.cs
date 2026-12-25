using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace DynamicAbility.App
{
    // Eklentinin yazdığı panel-<kariyer>-<lig>.json (DynamicAbility.Core PanelData) ile aynı biçim.
    internal sealed class PanelDto
    {
        public string Title { get; set; }
        public string Subtitle { get; set; }
        public string Notice { get; set; }
        public string League { get; set; }
        public bool OwnLeague { get; set; }
        public List<TileDto> Tiles { get; set; } = new();
        public List<TableDto> Tabs { get; set; } = new();
        public Dictionary<string, TableDto> Details { get; set; } = new();
    }

    internal sealed class TileDto { public string Item1 { get; set; } public string Item2 { get; set; } }

    internal sealed class TableDto
    {
        public string Label { get; set; }
        public string Note { get; set; }
        public string[] Header { get; set; } = Array.Empty<string>();
        public float[] Widths { get; set; } = Array.Empty<float>();
        public List<string[]> Rows { get; set; } = new();
        public List<bool> Highlight { get; set; } = new();
        public List<string> Keys { get; set; } = new();
        public string Empty { get; set; }
        public bool Sortable { get; set; } = true;
    }

    /// <summary>Bir kariyerin panel dosyaları (lig başına bir dosya + milli turnuvalar).</summary>
    internal sealed class PanelFile
    {
        public string Career, Slug, Path;
        public bool National;
        public bool All; // "Tüm ligler": kariyerin bütün liglerinin birleşik görünümü (dosya değil)
        public bool Report, Current; // sezon raporu (dosya değil); Current: sürmekte olan sezon (güncel paneller)
        public int SeasonYear;       // rapor sezonunun başlangıç yılı
        public string Dir;           // geçmiş sezon raporu: gecmis/<kariyer>/<tarih> klasörü
        public string Display;
        public string Key;           // lig anahtarı "Ad (Ülke)" (panel verisinden)
        public string Short;         // tablolarda kısa ad: "Almanya", "Almanya 2"
        public override string ToString() => Display;
    }

    internal static partial class PanelStore
    {
        private static readonly JsonSerializerOptions Json = new() { IncludeFields = true };

        /// <summary>Kariyer önekleri: panel-ÖNEK-Lig-Ülke.json / panel-ÖNEK-milli.json (en son değişen önce).</summary>
        public static List<(string career, DateTime changed)> Careers()
        {
            var map = new Dictionary<string, DateTime>();
            foreach (var f in Files())
                if (!map.TryGetValue(f.Career, out var t) || File.GetLastWriteTime(f.Path) > t) map[f.Career] = File.GetLastWriteTime(f.Path);
            return map.OrderByDescending(kv => kv.Value).Select(kv => (kv.Key, kv.Value)).ToList();
        }

        public static List<PanelFile> Files(string career = null)
        {
            var list = new List<PanelFile>();
            if (GameFolder.Root == null || !Directory.Exists(GameFolder.DataFolder)) return list;
            // Denetim #32 (04.12.2026): lig/ülke adında tire varsa ("Bosna-Hersek") dosya adı yanlış bölünüyordu -> önce bilinen
            // kariyer öneklerinden (kariyerler.txt) en uzun eşleşen; yoksa eski kural (son iki parça lig ve ülke).
            var known = CareerEntry.Read().Select(c => c.Prefix).Where(p => !string.IsNullOrEmpty(p)).OrderByDescending(p => p.Length).ToList();
            foreach (var path in Directory.GetFiles(GameFolder.DataFolder, "panel-*.json"))
            {
                string name = System.IO.Path.GetFileNameWithoutExtension(path).Substring("panel-".Length);
                PanelFile pf;
                string prefix = known.FirstOrDefault(p => name.StartsWith(p + "-", StringComparison.Ordinal));
                string intl = "-" + DataNames.International;
                if (name.EndsWith(intl, StringComparison.Ordinal) && (prefix == null || name.Length - intl.Length == prefix.Length))
                    pf = new PanelFile { Career = name.Substring(0, name.Length - intl.Length), Slug = "milli", National = true, Display = "International tournaments" };
                else if (prefix != null)
                {
                    string slug = name.Substring(prefix.Length + 1);
                    int dash = slug.IndexOf('-');
                    pf = new PanelFile { Career = prefix, Slug = slug };
                    pf.Display = dash < 0 ? slug.Replace('_', ' ') : $"{slug.Substring(0, dash).Replace('_', ' ')} ({slug.Substring(dash + 1)})";
                }
                else
                {
                    var parts = name.Split('-');
                    if (parts.Length < 3) continue; // eski tek ligli düzen
                    pf = new PanelFile { Career = string.Join("-", parts.Take(parts.Length - 2)), Slug = string.Join("-", parts.Skip(parts.Length - 2)) };
                    pf.Display = $"{parts[parts.Length - 2].Replace('_', ' ')} ({parts[parts.Length - 1]})";
                }
                pf.Path = path;
                if (career == null || pf.Career == career)
                {
                    // Dosya adında noktalar "_" olur ("1__Lig"); okunur ad lig verisindeki adla (ör. "1. Lig (İspanya)").
                    if (!pf.National && career != null) { var league = Cached(path)?.League; if (!string.IsNullOrWhiteSpace(league)) { pf.Key = league; pf.Display = CountryFirst(league); } }
                    list.Add(pf);
                }
            }
            // 21 lig (07.12.2026): "Ülke · Lig" ve oyundaki lig listesinin sırası (itibar; ikinci ligler sonda), yoksa ülkeye göre.
            var order = career == null ? null : LiveStatus.Read() is { } st && st.KariyerOnek == career ? st.Ligler?.Select(l => l.Anahtar).ToList() : null;
            int Rank(PanelFile f) { int i = order == null || f.Key == null ? -1 : order.IndexOf(f.Key); return i < 0 ? int.MaxValue : i; }
            var sorted = list.OrderBy(f => f.National).ThenBy(Rank).ThenBy(f => f.Display, StringComparer.CurrentCulture).ToList();
            // Tablolardaki "League" sütunu için kısa ad: ülke; aynı ülkenin ikinci ligi "Ülke 2" (dar sütunda "Almanya · Bunde…" ile
            // Bundesliga 2 ayırt edilemiyordu). Sıra oyundaki listeden (birinci ligler önce), yoksa dosyalardan.
            var keys = order ?? sorted.Where(x => x.Key != null).Select(x => x.Key).ToList();
            foreach (var f in sorted.Where(f => f.Key != null)) f.Short = ShortName(f.Key, keys);
            return sorted;
        }

        /// <summary>
        /// Kısa lig adı: ülke; aynı ülkenin ikinci ligi "Ülke 2". <paramref name="keys"/> sırası (oyundaki liste: birinci ligler önce)
        /// belirler; anahtar listede yoksa aynı ülkenin ligleri ada göre sıralanır (Bundesliga &lt; Bundesliga 2, 1. Lig &lt; 2. Lig).
        /// </summary>
        public static string ShortName(string key, IList<string> keys)
        {
            string nation = Nation(key);
            if (nation == null) return key;
            var same = (keys != null && keys.Contains(key) ? keys : keys?.Append(key).OrderBy(k => k, StringComparer.CurrentCulture).ToList() ?? new List<string> { key })
                       .Where(k => Nation(k) == nation).ToList();
            int tier = same.IndexOf(key) + 1;
            return tier <= 1 ? nation : $"{nation} {tier}";
        }

        /// <summary>Panel bir önizleme mi (o okumada oyuna bir şey yazılmadı; eklentideki PanelDataBuilder Notice'i).</summary>
        public static bool IsPreview(PanelDto d) => d?.Notice != null && d.Notice.StartsWith("Önizleme", StringComparison.Ordinal);

        /// <summary>Panelin güncelleme tarihi (başlıktaki "FMDY — dd.MM.yyyy").</summary>
        public static DateTime? PanelDate(PanelDto d) =>
            DateTime.TryParseExact(Regex.Match(d?.Title ?? "", @"\d{2}\.\d{2}\.\d{4}").Value, "dd.MM.yyyy", CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt) ? dt : null;

        /// <summary>
        /// Panelin "bu dönem" sütunu son güncellemeye ait değil: önizleme ya da son güncellemeden eski (o lig son durakta okunamadı;
        /// sonn 15.06.2028: İspanya 2'nin Nisan değişiklikleri "son güncellemede 1029 yükselen" sayısına giriyordu). Ertesi gün
        /// yeniden okunan lig aynı güncellemeden sayılır (7 gün tolerans).
        /// </summary>
        public static bool PeriodStale(PanelDto d, DateTime latest) =>
            IsPreview(d) || (PanelDate(d) is DateTime dt && latest > DateTime.MinValue && dt < latest.AddDays(-7));

        public static DateTime LatestDate(IEnumerable<PanelFile> files) =>
            files.Where(f => !f.All && !f.National && !f.Report).Select(f => PanelDate(Cached(f.Path)) ?? DateTime.MinValue).DefaultIfEmpty(DateTime.MinValue).Max();

        private static string Nation(string key)
        {
            int cut = key.LastIndexOf(" (", StringComparison.Ordinal);
            return cut <= 0 || !key.EndsWith(")") ? null : key.Substring(cut + 2, key.Length - cut - 3);
        }

        /// <summary>"Premier League (İngiltere)" -> "İngiltere · Premier League" (açılır listede ülkeye göre bulunur).</summary>
        public static string CountryFirst(string key)
        {
            int cut = key.LastIndexOf(" (", StringComparison.Ordinal);
            if (cut <= 0 || !key.EndsWith(")")) return key;
            return $"{key.Substring(cut + 2, key.Length - cut - 3)} · {key.Substring(0, cut)}";
        }

        public static PanelDto Load(string path)
        {
            using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            // Geçmiş kopyalar 07.12.2026'dan beri sıkıştırılmış ("panel-....json.gz").
            using Stream body = path.EndsWith(".gz", StringComparison.OrdinalIgnoreCase)
                ? new System.IO.Compression.GZipStream(fs, System.IO.Compression.CompressionMode.Decompress) : fs;
            using var sr = new StreamReader(body, Encoding.UTF8);
            return Clean(JsonSerializer.Deserialize<PanelDto>(sr.ReadToEnd(), Json));
        }

        /// <summary>
        /// Sürpriz bozan ipuçlarını ve "ay" sözlerini gösterimden önce temizler (kullanıcı, 03.12.2026: "bilgi vericileri vermeyelim,
        /// CA/PA'ları açık etmeyelim ki oyun zevkini baltalamayalım"). Eklenti yeni panellerde bunları zaten yazmıyor; bu katman eski
        /// panel dosyaları ve eski kariyerler için.
        /// </summary>
        private static readonly (string from, string to)[] Reword =
        {
            ("; potansiyeli de yükseldi", ""),
            ("Potansiyelinin sınırında: tavanı ayrıca değerlendirilecek", "Beklentinin üstünde; artış birikiyor, henüz yetmedi"),
            ("Zaten dünya klasında: FMDY artırmaz (oyunun kendi gelişimi sürer)", "Beklentinin üstünde; bu dönem değişiklik yok"),
            ("; üst seviyede artış zorlaşır, birikiyor", "; artış birikiyor, henüz yetmedi"),
            ("; üst seviyede düşüş de zorlaşır, birikiyor", "; düşüş birikiyor, henüz yetmedi"),
            ("Bu ay ", "Bu dönem "), ("Aylardır ", "Bir süredir "), ("tek kötü ay yetmez", "tek kötü dönem yetmez"), ("tek iyi ay yetmez", "tek iyi dönem yetmez"),
        };

        private static PanelDto Clean(PanelDto d)
        {
            if (d == null) return null;
            foreach (var page in d.Details.Values)
            {
                if (page.Header.Length == 0 || page.Header[0] != "Ay") continue; // yalnızca oyuncu sayfaları
                if (page.Note != null && page.Note.Contains("Potansiyel:"))
                    page.Note = string.Join("\n", page.Note.Split('\n').Where(l => !l.TrimStart().StartsWith("Potansiyel:", StringComparison.Ordinal)));
                // Eski panellerde "▲ Güçlendi (+2)": miktar gösterilmez (CA ipucu; denetim 04.12.2026).
                int karar = Array.IndexOf(page.Header, "Karar");
                if (karar >= 0)
                    foreach (var row in page.Rows)
                        if (karar < row.Length && row[karar] != null && row[karar].Contains(" ("))
                            row[karar] = row[karar].StartsWith("▲") ? "▲ Belirgin güçlendi" : row[karar].StartsWith("▼") ? "▼ Belirgin geriledi" : row[karar];
                int why = Array.IndexOf(page.Header, "Neden");
                if (why < 0) continue;
                foreach (var row in page.Rows)
                {
                    if (why >= row.Length || string.IsNullOrEmpty(row[why])) continue;
                    string s = row[why];
                    foreach (var (from, to) in Reword) if (s.Contains(from)) s = s.Replace(from, to);
                    if (s.Contains(". ay (seri)")) s = s.Replace(". ay (seri)", ". dönem (seri)");
                    row[why] = s;
                }
            }
            return d;
        }

        /// <summary>
        /// Gösterim adları: veri "ay" diyor, güncelleme artık iki ayda bir (dönem). Uygulama İngilizce: En.T "Bu ay" -> "This period",
        /// "Ay" -> "Period", "Ayın puanı" -> "Rating" ... (bilinmeyen etiket olduğu gibi kalır).
        /// </summary>
        public static string Show(string label) => En.T(label);

        public const string AllPrefix = "*tum-ligler*";

        /// <summary>"Tüm ligler" girdisi (kariyerin en az iki ligi varsa listenin başına).</summary>
        public static List<PanelFile> WithAll(string career, List<PanelFile> files)
        {
            if (career == null || files.Count(f => !f.National) < 2) return files;
            var list = new List<PanelFile> { new PanelFile { Career = career, Slug = "*", Path = AllPrefix + career, All = true, Display = "All leagues" } };
            list.AddRange(files);
            return list;
        }

        public static DateTime AllStamp(IEnumerable<PanelFile> files) =>
            files.Where(f => !f.All && !f.National && File.Exists(f.Path)).Select(f => File.GetLastWriteTime(f.Path)).DefaultIfEmpty(DateTime.MinValue).Max();

        private static int Squares(string cell) => cell == null ? -1 : cell.Length > 0 && (cell[0] == '■' || cell[0] == '□') ? cell.Count(ch => ch == '■') : -1;

        private static double RatingDiff(string cell)
        {
            var m = Regex.Match(cell ?? "", @"(\d+[.,]\d+)\s*/\s*(\d+[.,]\d+)");
            return m.Success && double.TryParse(m.Groups[1].Value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var a)
                   && double.TryParse(m.Groups[2].Value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var b)
                   && a >= 3 ? a - b : 0; // 0,00 gibi geçersiz puanlar (tek kısa giriş) sıralamaları bozmasın
        }

        /// <summary>
        /// Kariyerin bütün liglerini tek ekranda toplar (kullanıcı, 03.12.2026: "lig lig görüyoruz ya gelişen düşenleri, bir de hepsini
        /// toplu gördüğümüz ekran olursa; takım lig oyuncu yazar, en formda kimmiş toplam tüm liglerde"). Lig panellerinin "Oyuncular"
        /// ve "Takımlar" tablolarından kurulur; oyuncu ve takım sayfaları liglerin kendi sayfalarıdır.
        /// </summary>
        public static PanelDto BuildAll(IEnumerable<PanelFile> files, HashSet<string> watched = null)
        {
            var all = new PanelDto();
            var header = new[] { "Oyuncu", "Takım", "Lig", "Yaş", "Mevki", "Maç", "Puan / beklenti", "Son form", "Sezon gelişimi", "Bu ay" };
            var widths = new[] { 14f, 11f, 13f, 4f, 9f, 5f, 10f, 14f, 15f, 9f };
            var rows = new List<(string[] cells, bool own, string key, int squares, double diff, double growth, int apps)>();
            var teams = new TableDto
            {
                Label = "Takımlar", Header = new[] { "Takım", "Lig", "Oyuncu", "Sezon puanı", "Gelişen", "Gerileyen", "Formdaki" },
                Widths = new[] { 22f, 20f, 9f, 12f, 11f, 11f, 11f }, Empty = "No team data.",
                Note = "Clubs in every league (by season average rating). Click a club's row for its squad; click a header to sort.",
            };
            var tileOrder = new List<string>(); var tileSum = new Dictionary<string, int>();
            DateTime latest = DateTime.MinValue; string season = null; int leagues = 0;
            files = files.ToList();
            DateTime latestAll = LatestDate(files);
            foreach (var f in files.Where(f => !f.All && !f.National))
            {
                var d = Cached(f.Path);
                var t = d?.Tabs.FirstOrDefault(x => x.Label == "Oyuncular");
                if (t == null) continue;
                leagues++;
                string lig = f.Short ?? f.Display;
                bool preview = PeriodStale(d, latestAll); // yazılmamış ya da eski okuma: "bu dönem" sayıları ve sütunu toplama girmez
                foreach (var tile in d.Tiles)
                    if (tile.Item1 != null && int.TryParse(tile.Item2, out int n))
                    {
                        if (preview && tile.Item1.StartsWith("Bu ay", StringComparison.Ordinal)) n = 0;
                        if (!tileSum.ContainsKey(tile.Item1)) { tileOrder.Add(tile.Item1); tileSum[tile.Item1] = 0; }
                        tileSum[tile.Item1] += n;
                    }
                if (DateTime.TryParseExact(Regex.Match(d.Title ?? "", @"\d{2}\.\d{2}\.\d{4}").Value, "dd.MM.yyyy", CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt) && dt > latest) latest = dt;
                season ??= Regex.Match(d.Subtitle ?? "", @"\d{4}/\d{2,4} sezonu").Value is { Length: > 0 } sv ? sv : null;
                int name = Column(t, "Oyuncu"), team = Column(t, "Takım"), age = Column(t, "Yaş"), pos = Column(t, "Mevki"), apps = Column(t, "Maç"),
                    re = Column(t, "Puan / beklenti"), form = Column(t, "Son form"), growth = Column(t, "Sezon gelişimi"), month = Column(t, "Bu ay");
                for (int i = 0; i < t.Rows.Count; i++)
                {
                    var r = t.Rows[i];
                    var cells = new[] { Cell(r, name), Cell(r, team), lig, Cell(r, age), Cell(r, pos), Cell(r, apps), Cell(r, re), Cell(r, form), Cell(r, growth), preview ? "—" : Cell(r, month) };
                    rows.Add((cells, i < t.Highlight.Count && t.Highlight[i], i < t.Keys.Count ? t.Keys[i] : null,
                              Squares(cells[7]), RatingDiff(cells[6]), SortKey(cells[8]).value, int.TryParse(cells[5], out int ap) ? ap : 0));
                }
                var tt = d.Tabs.FirstOrDefault(x => x.Label == "Takımlar");
                if (tt != null)
                {
                    int tn = Column(tt, "Takım"), tp = Column(tt, "Oyuncu"), ts = Column(tt, "Sezon puanı"), tu = Column(tt, "Gelişen"), td = Column(tt, "Gerileyen"), tf = Column(tt, "Formdaki");
                    for (int i = 0; i < tt.Rows.Count; i++)
                    {
                        var r = tt.Rows[i];
                        teams.Rows.Add(new[] { Cell(r, tn), lig, Cell(r, tp), Cell(r, ts), Cell(r, tu), Cell(r, td), Cell(r, tf) });
                        teams.Highlight.Add(i < tt.Highlight.Count && tt.Highlight[i]);
                        teams.Keys.Add(i < tt.Keys.Count ? tt.Keys[i] : null);
                    }
                }
                foreach (var kv in d.Details) all.Details.TryAdd(kv.Key, kv.Value);
            }
            // Takımlar: sezon puanına göre (boşlar sonda).
            var order = Enumerable.Range(0, teams.Rows.Count).OrderByDescending(i => SortKey(teams.Rows[i][3]).value).ToList();
            teams.Rows = order.Select(i => teams.Rows[i]).ToList(); teams.Highlight = order.Select(i => teams.Highlight[i]).ToList(); teams.Keys = order.Select(i => teams.Keys[i]).ToList();

            // Form listelerinde tek maçlık oyuncular öne geçmesin: en çok oynayanların maç sayısının ~%40'ı kadar maç (en az 3).
            var played = rows.Where(x => x.apps > 0).Select(x => x.apps).OrderBy(x => x).ToList();
            int minApps = played.Count == 0 ? 0 : Math.Max(3, (int)Math.Round(played[(int)(played.Count * 0.9)] * 0.4));
            if (rows.Count(x => x.apps >= minApps && x.squares >= 0) < 30) minApps = 1;
            TableDto Table(string label, string note, string empty, IEnumerable<(string[] cells, bool own, string key, int squares, double diff, double growth, int apps)> items)
            {
                var t = new TableDto { Label = label, Note = note, Header = header, Widths = widths, Empty = empty };
                foreach (var x in items) { t.Rows.Add(x.cells); t.Highlight.Add(x.own); t.Keys.Add(x.key); }
                return t;
            }
            // Sekme etiketleri ve sütun adları Türkçe kalır (uygulama onlara bakar; gösterimde En.T çevirir); notlar İngilizce.
            const string click = " Click a row for the player's page; click a header to sort.";
            int least = Math.Max(1, minApps);
            string minText = least == 1 ? "1 league app" : $"{least} league apps";
            all.Tabs.Add(Table("En formdakiler", $"The 100 players across all leagues playing furthest above their own level in recent matches (at least {minText} this season)." + click, "No player is in clear form right now.",
                rows.Where(x => x.squares >= 4 && x.apps >= minApps).OrderByDescending(x => x.squares).ThenByDescending(x => x.diff).Take(100)));
            all.Tabs.Add(Table("Formdan düşenler", $"The 100 players across all leagues playing furthest below their own level in recent matches (at least {minText} this season)." + click, "No player is clearly out of form right now.",
                rows.Where(x => x.squares >= 0 && x.squares <= 2 && x.apps >= minApps).OrderBy(x => x.squares).ThenBy(x => x.diff).Take(100)));
            all.Tabs.Add(Table("Yükselenler", "The 100 players across all leagues who improved most this season (by performance; the game's own development not included)." + click, "No player has improved yet this season.",
                rows.Where(x => x.growth > 0).OrderByDescending(x => x.growth).ThenByDescending(x => x.diff).Take(100)));
            all.Tabs.Add(Table("Düşenler", "The 100 players across all leagues who declined most this season (by performance)." + click, "No player has declined yet this season.",
                rows.Where(x => x.growth < 0).OrderBy(x => x.growth).ThenBy(x => x.diff).Take(100)));
            all.Tabs.Add(Table("Bu ay", "Players who improved or declined in the last update, all leagues." + click, "No player changed in the last update.",
                rows.Where(x => x.cells[9] != null && (x.cells[9].StartsWith("▲") || x.cells[9].StartsWith("▼")))
                    .OrderByDescending(x => SortKey(x.cells[9]).value).ThenByDescending(x => x.diff)));
            all.Tabs.Add(teams);
            all.Tabs.Add(Table("Oyuncular", "Players in every league (default: by season growth)." + click, "No players.",
                rows.OrderByDescending(x => x.growth).ThenByDescending(x => x.diff)));
            if (watched != null && watched.Count > 0)
            {
                var mine = rows.Where(x => x.key != null && watched.Contains(x.key)).OrderByDescending(x => x.growth).ThenByDescending(x => x.diff).ToList();
                if (mine.Count > 0) all.Tabs.Insert(0, Table("İzlediklerim", "Players on your watchlist (add or remove them with the ★ button on a player's page)." + click, "Your watchlist is empty.", mine));
            }
            foreach (var label in tileOrder) all.Tiles.Add(new TileDto { Item1 = label, Item2 = tileSum[label].ToString(CultureInfo.InvariantCulture) });
            all.Title = latest > DateTime.MinValue ? $"FMDY — {latest.Dmy()}" : "FMDY";
            string seasonEn = season != null ? Regex.Match(season, @"\d{4}/\d{2,4}").Value + " season" : null;
            all.Subtitle = $"All leagues · {leagues} {(leagues == 1 ? "league" : "leagues")}" + (seasonEn != null ? " · " + seasonEn : "");
            all.League = "All leagues";
            return all;
        }

        private static readonly Dictionary<string, (DateTime stamp, PanelDto dto)> Cache = new(StringComparer.OrdinalIgnoreCase);

        /// <summary>Dosya değişmediyse önceki okumayı verir (genel bakış ve bütün liglerde arama için). Okunamazsa null.</summary>
        public static PanelDto Cached(string path)
        {
            lock (Cache) // genel bakış arka planda okur
            {
                try
                {
                    var stamp = File.GetLastWriteTime(path);
                    if (Cache.TryGetValue(path, out var c) && c.stamp == stamp) return c.dto;
                    var dto = Load(path);
                    Cache[path] = (stamp, dto);
                    return dto;
                }
                catch (Exception) { return Cache.TryGetValue(path, out var old) ? old.dto : null; }
            }
        }

        private static (DateTime stamp, Dictionary<string, string> map) _names;

        /// <summary>
        /// Kariyerin okunur adı: kariyerler.txt'deki kayıt adı (kullanıcı, 01.12.2026: "arayüzde Yeni test yazıyor" — yeni kariyer önce
        /// önceki kaydın adıyla tanınıp "Yeni_test-kimlik" öneki aldı, sonra "Corumtest" olarak kaydedildi; önek değişmez, ad değişir).
        /// Aynı adlı iki kariyer varsa ilk görülme tarihi eklenir. Haritada yoksa önekten ("Super_Lig_test" → "Super Lig test").
        /// </summary>
        public static string CareerName(string prefix)
        {
            if (string.IsNullOrEmpty(prefix)) return "-";
            try
            {
                if (GameFolder.Root != null && File.Exists(GameFolder.CareerMapFile))
                {
                    var stamp = File.GetLastWriteTime(GameFolder.CareerMapFile);
                    if (_names.map == null || _names.stamp != stamp)
                    {
                        var entries = CareerEntry.Read();
                        var map = new Dictionary<string, string>();
                        foreach (var e in entries)
                        {
                            bool twin = entries.Count(x => x.SaveName == e.SaveName) > 1;
                            map[e.Prefix] = twin && !string.IsNullOrEmpty(e.FirstSeen) ? $"{e.SaveName} ({e.FirstSeen})" : e.SaveName;
                        }
                        _names = (stamp, map);
                    }
                    if (_names.map.TryGetValue(prefix, out var name) && !string.IsNullOrWhiteSpace(name)) return name;
                }
            }
            catch (Exception) { }
            return prefix.Replace('_', ' ');
        }

        public static int Column(TableDto t, string header) => t == null ? -1 : Array.IndexOf(t.Header, header);

        public static string Cell(string[] row, int i) => i >= 0 && i < row.Length ? row[i] : null;

        /// <summary>Eklentinin oyun içi panel için yazdığı ("Gör" düğmesi, 150 satır sınırı) notları uygulamaya uyarlar.</summary>
        // Uygulama İngilizce: temizlikten sonra her satır En.T ile çevrilir (önce bütün satır, kalan Türkçe için tümce tümce).
        public static string Note(string note)
        {
            if (string.IsNullOrEmpty(note)) return note;
            string s = note.Replace("; ilk 150 satır gösterilir.", ".").Replace(" ilk 150 satır gösterilir.", "").Trim();
            s = s.Replace("Başlığa tıklayarak sırala.", "Click a header to sort.");
            s = string.Join("\n", s.Split('\n').Select(NoteLine));
            return s.Replace("\"Gör\"", "click its row");
        }

        // Tümce sonu: harf, ")" ya da tırnaktan sonra nokta ("1. Lig" bölünmez).
        private static readonly Regex SentenceEnd = new(@"(?<=[\p{L})""]\.)\s+", RegexOptions.Compiled);

        private static string NoteLine(string line)
        {
            string whole = En.T(line); // çok tümceli kalıplar (ör. "Sezon" sekmesinin notu) bütün satırda eşleşir
            if (!En.LooksTurkish(whole)) return whole;
            return string.Join(" ", SentenceEnd.Split(whole).Select(En.T));
        }

        /// <summary>Sıralama anahtarı (eklentinin PanelTable.SortKey'iyle aynı): sayı, "a → b", ■ sayısı, ▲−▼.</summary>
        public static (bool empty, bool numeric, double value, string text) SortKey(string cell)
        {
            if (string.IsNullOrWhiteSpace(cell) || cell.Trim() == "-") return (true, false, 0, "");
            string s = cell.Trim();
            if (s[0] == '■' || s[0] == '□') return (false, true, s.Count(ch => ch == '■'), s);
            if (s[0] == '▲' || s[0] == '▼' || s[0] == '—') return (false, true, s.Count(ch => ch == '▲') - s.Count(ch => ch == '▼'), s);
            int arrow = s.LastIndexOf('→');
            if (arrow >= 0) s = s.Substring(arrow + 1);
            var m = Regex.Match(s.Trim(), @"^[+-]?\d+([.,]\d+)?");
            if (m.Success && double.TryParse(m.Value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var v)) return (false, true, v, s);
            return (false, false, 0, s);
        }

        public static int Compare(string a, string b)
        {
            var ka = SortKey(a); var kb = SortKey(b);
            if (ka.empty != kb.empty) return ka.empty ? 1 : -1;
            if (ka.numeric && kb.numeric) return ka.value.CompareTo(kb.value);
            if (ka.numeric != kb.numeric) return ka.numeric ? -1 : 1;
            return string.Compare(ka.text, kb.text, StringComparison.CurrentCultureIgnoreCase);
        }

        public static double? Number(string cell) =>
            !string.IsNullOrWhiteSpace(cell) && double.TryParse(cell.Trim().Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var v) ? v : null;
    }
}
