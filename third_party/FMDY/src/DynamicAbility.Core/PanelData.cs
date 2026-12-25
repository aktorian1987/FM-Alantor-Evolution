using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace DynamicAbility
{
    /// <summary>Oyun içi panelde gösterilecek içerik (oyundan bağımsız; panel yalnızca bunu çizer).</summary>
    internal sealed class PanelData
    {
        public string Title, Subtitle, Notice, Toast;
        /// <summary>Çoklu lig: bu panelin ligi ("Süper Lig (Türkiye)") ve kullanıcının ligi mi.</summary>
        public string League;
        public bool OwnLeague;
        /// <summary>Panel biçim sürümü (eski kayıtlı paneller yeniden kurulur). 2: "Avrupa" sekmesi.</summary>
        public int Version;
        public List<(string label, string value)> Tiles = new List<(string, string)>();
        public List<PanelTable> Tabs = new List<PanelTable>();
        /// <summary>Satır anahtarıyla açılan alt tablolar (ör. takım adı -> takımın oyuncuları).</summary>
        public Dictionary<string, PanelTable> Details = new Dictionary<string, PanelTable>();

        public static PanelData Message(string title, string text) =>
            new PanelData { Title = title, Notice = text, Toast = text };

        // Kalıcılık (kullanıcı, 30.11.2026: "neden geçmiş veri gidiyor, her girdiğimde gidecek mi?"): son güncellemenin paneli
        // diske yazılır, oyun açılınca yüklenir.
        private static readonly System.Text.Json.JsonSerializerOptions Json = new System.Text.Json.JsonSerializerOptions { IncludeFields = true };

        public string ToJson() => System.Text.Json.JsonSerializer.Serialize(this, Json);

        public static PanelData FromJson(string json)
        {
            try { return System.Text.Json.JsonSerializer.Deserialize<PanelData>(json, Json); }
            catch (Exception) { return null; }
        }
    }

    internal sealed class PanelTable
    {
        public string Label;                         // sekme düğmesi
        public string Note;                          // tablonun üstünde açıklama
        public string[] Header;
        public float[] Widths;                       // satırın yüzdesi; toplam ≤ 100
        public List<string[]> Rows = new List<string[]>();
        public List<bool> Highlight = new List<bool>(); // kendi takımın satırları
        public List<string> Keys = new List<string>();  // satır anahtarı (Details'te varsa "Gör" düğmesi)
        public string Empty = "Bu listede kimse yok.";
        public bool Sortable = true;                             // başlığa tıklayınca sırala
        public int MaxRows = 150;                                // çizilecek en fazla satır (çok satır arayüzü yavaşlatır)
        public int SortColumn = -1;
        public bool SortDescending;

        public void AddRow(string[] cells, bool highlight = false, string key = null)
        {
            Rows.Add(cells);
            Highlight.Add(highlight);
            Keys.Add(key);
        }

        /// <summary>Sütuna göre sırala (sayılar sayı olarak; "125→126" son sayı; "-"/boş en sonda). Satır bilgileri birlikte taşınır.</summary>
        public void Sort(int column, bool descending)
        {
            if (column < 0 || column >= Header.Length) return;
            var order = new List<int>();
            for (int i = 0; i < Rows.Count; i++) order.Add(i);
            order.Sort((a, b) =>
            {
                var ka = SortKey(Rows[a].Length > column ? Rows[a][column] : null);
                var kb = SortKey(Rows[b].Length > column ? Rows[b][column] : null);
                if (ka.empty != kb.empty) return ka.empty ? 1 : -1; // boşlar her zaman sonda
                int c = ka.numeric && kb.numeric ? ka.value.CompareTo(kb.value)
                      : ka.numeric != kb.numeric ? (ka.numeric ? -1 : 1)
                      : string.Compare(ka.text, kb.text, StringComparison.CurrentCultureIgnoreCase);
                if (descending) c = -c;
                return c != 0 ? c : a.CompareTo(b); // kararlı
            });
            var rows = order.ConvertAll(i => Rows[i]);
            var high = order.ConvertAll(i => i < Highlight.Count && Highlight[i]);
            var keys = order.ConvertAll(i => i < Keys.Count ? Keys[i] : null);
            Rows.Clear(); Rows.AddRange(rows);
            Highlight.Clear(); Highlight.AddRange(high);
            Keys.Clear(); Keys.AddRange(keys);
            SortColumn = column;
            SortDescending = descending;
        }

        private static (bool empty, bool numeric, double value, string text) SortKey(string cell)
        {
            if (string.IsNullOrWhiteSpace(cell) || cell.Trim() == "-") return (true, false, 0, "");
            string s = cell.Trim();
            // Oyuncu ekranı işaretleri (Haziran 2027): "■■■■□□ Çok iyi" -> dolu kare sayısı, "▲▲ Güçlü gelişim" / "▼ Geriledi" / "— Değişmedi".
            if (s[0] == '■' || s[0] == '□') return (false, true, s.Count(ch => ch == '■'), s);
            if (s[0] == '▲' || s[0] == '▼' || s[0] == '—') return (false, true, s.Count(ch => ch == '▲') - s.Count(ch => ch == '▼'), s);
            int arrow = s.LastIndexOf('→');
            if (arrow >= 0) s = s.Substring(arrow + 1);
            // Baştaki sayı (işaretli, virgül/nokta ondalık): "+3", "6,85 / 6,90", "■■□□□ 0,6"
            var m = System.Text.RegularExpressions.Regex.Match(s.Replace('■', ' ').Replace('□', ' ').Trim(), @"^[+-]?\d+([.,]\d+)?");
            if (m.Success && double.TryParse(m.Value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var v))
                return (false, true, v, s);
            return (false, false, 0, s);
        }
    }

    internal static class PanelDataBuilder
    {
        public const string Name = "FMDY"; // marka (Haziran 2027: "FMDY")
        public const int Version = 15; // 15: karar eşiği yazısı (4 maç kredisi) // 14: puan / sezon ortalaması beklenti, gelişimde Avrupa katkısı işareti (· ŞL) // 13: sezon arasında maç/puan FMDY kaydından // 12: sezon arasında son form son kayıttan // 11: eski kayıtta az maç / eksik puan gerekçesi // 10: aylık tabloda "Son maçlar (karar)" ve "Neden" // 5: puan/beklenti, takım gidişatı yok, oyuncu sayfası aylık tablo // 4: oyuncu ekranı (CA/PA yok, oyuncu sayfaları, Avrupa sekmesi yok) // 3: 11.07.2032 retro2 sonrası kayıtlı paneller Haziran'dan kalmıştı (Man City −14) -> yeniden kur

        // ── Oyuncu ekranı (kullanıcı, Haziran 2027: "CA/PA'ları görmek istemiyorum, oyunun gerçeğinde yok; o sezon kim iyi geçirmiş,
        // güçlenmiş farklı bir mantıkla gösterelim; oyunu oynayan birinin bakacağı ekran olsun; takımların da CA'sı görünmesin;
        // Avrupa ayrı sekme olmasın, her oyuncunun sayfası olsun, ayrıntıda yazsın; elimizde fazladan istatistik varsa kullanalım").
        // CA, PA, beklenen puan ve birikim sayıları hiçbir yerde yok; yalnızca oyunun gösterdiği istatistikler (maç, dakika, puan)
        // ve sözlü/işaretli değerlendirmeler.

        /// <summary>Form: oyuncunun kendi seviyesine göre (fark = form − beklenti, sayı gösterilmez).</summary>
        public static string FormWord(double? diff)
        {
            if (diff == null) return "-";
            double d = diff.Value;
            int level = d <= -0.30 ? 0 : d <= -0.15 ? 1 : d < -0.08 ? 2 : d <= 0.08 ? 3 : d < 0.15 ? 4 : d < 0.30 ? 5 : 6;
            string[] words = { "Çok kötü", "Kötü", "Düşük", "Beklendiği gibi", "İyi", "Çok iyi", "Olağanüstü" };
            return new string('■', level) + new string('□', 6 - level) + " " + words[level];
        }

        /// <summary>Sezon gelişimi (eklentinin bu sezon verdiği toplam), büyüklüğü işaretle; sayı yok.</summary>
        // Kullanıcı (Haziran 2027): "4 adet yazım olsun: biraz gelişim, gelişim, güçlü gelişim, büyük sıçrama; tam tersi de aynı şekilde".
        public static string GrowthWord(int net) =>
            net >= 6 ? "▲▲▲▲ Büyük sıçrama" : net >= 4 ? "▲▲▲ Güçlü gelişim" : net >= 2 ? "▲▲ Gelişim" : net == 1 ? "▲ Biraz gelişim"
            : net == 0 ? "— Değişmedi"
            : net == -1 ? "▼ Biraz gerileme" : net >= -3 ? "▼▼ Gerileme" : net >= -5 ? "▼▼▼ Belirgin düşüş" : "▼▼▼▼ Sert düşüş";

        private static string MonthWord(int delta) => delta > 0 ? "▲ Güçlendi" : delta < 0 ? "▼ Geriledi" : "—";

        private static string TrendWord(double acc) => acc >= 0.5 ? "Yükselişe yakın" : acc <= -0.5 ? "Düşüşe yakın" : "Dengeli";

        /// <param name="ownClub">Kullanıcının kulübü (satırları vurgulanır, en üste alınır).</param>
        /// <param name="writeNote">Yazma durumu.</param>
        /// <param name="wrote">Oyuna gerçekten yazıldıysa true.</param>
        public static PanelData Build(UpdateResult r, string ownClub, string division, string writeNote, bool wrote, SaveState state = null)
        {
            var d = new PanelData { Title = $"{Name} — {r.Date.Dmy()}", Version = Version };
            d.Subtitle = $"{division} · {r.Season} sezonu";
            d.Notice = wrote || r.Committed ? null : "Önizleme: bu okumada oyuna bir şey yazılmadı.";

            var all = r.Proposals.Where(p => !p.P.OutsideLeague).ToList();
            PlayerState St(Proposal p) => state != null && state.Players.TryGetValue(p.P.Key, out var st) ? st : null;
            int Net(Proposal p) => St(p)?.SeasonNet ?? 0;
            bool Own(Proposal p) => ownClub != null && p.P.Team == ownClub;
            string Key(Proposal p) => "p:" + p.P.Key;

            int monthUp = all.Count(p => p.DeltaCa > 0), monthDown = all.Count(p => p.DeltaCa < 0);
            d.Tiles.Add(("Bu ay güçlenen", monthUp.ToString(CultureInfo.InvariantCulture)));
            d.Tiles.Add(("Bu ay gerileyen", monthDown.ToString(CultureInfo.InvariantCulture)));
            d.Tiles.Add(("Sezonda gelişen", all.Count(p => Net(p) > 0).ToString(CultureInfo.InvariantCulture)));
            d.Tiles.Add(("Sezonda gerileyen", all.Count(p => Net(p) < 0).ToString(CultureInfo.InvariantCulture)));
            d.Tiles.Add(("Oyuncu", all.Count.ToString(CultureInfo.InvariantCulture)));

            // Oyun içi bildirim İngilizce (04.12.2026; arayüz İngilizce).
            d.Toast = !r.Committed ? $"FMDY: {division} read (preview, nothing changed)."
                : monthUp + monthDown == 0 ? $"FMDY: {division} updated; no player changed this period."
                : $"FMDY: {division} updated — {monthUp} players improved, {monthDown} declined.";

            string Apps(Proposal p) { var s0 = SeasonStats(p, St(p)); return s0.apps > 0 ? s0.apps.ToString(CultureInfo.InvariantCulture) : "-"; }
            string Rating(Proposal p) { var s0 = SeasonStats(p, St(p)); return s0.apps > 0 ? F(s0.rating) : "-"; }
            // Kullanıcı (Haziran 2027): "ortalama puan beklentiyle beraber olabilir, sıkıntı yok".
            string RatingExp(Proposal p) { var s0 = SeasonStats(p, St(p)); return s0.apps > 0 ? $"{F(s0.rating)} / {F(s0.exp)}" : "-"; }

            // Oyuncu sayfaları (her oyuncu): ayrıntılar, aylık form, Avrupa, milli, sakatlık, gidişat.
            foreach (var p in all) d.Details[Key(p)] = PlayerPage(p, St(p), r.Season);

            string[] ListCells(Proposal p, bool withTeam)
            {
                var c = new List<string> { p.P.Name };
                if (withTeam) c.Add(p.P.Team ?? "-");
                c.AddRange(new[]
                {
                    p.P.Age.ToString(CultureInfo.InvariantCulture), p.P.PositionRaw ?? "-", Apps(p), RatingExp(p),
                    FormWord(FormDiff(p, St(p))), GrowthWithCup(p, Net(p)), MonthWord(p.DeltaCa), "Gör",
                });
                return c.ToArray();
            }
            var listHeader = new[] { "Oyuncu", "Takım", "Yaş", "Mevki", "Maç", "Puan / beklenti", "Son form", "Sezon gelişimi", "Bu ay", "" };
            var listWidths = new[] { 14f, 11f, 4f, 10f, 5f, 10f, 15f, 14f, 9f, 6f };

            PanelTable SeasonList(string label, string note, IEnumerable<Proposal> items, string empty) =>
                Fill(new PanelTable { Label = label, Note = note, Header = listHeader, Widths = listWidths, Empty = empty, Sortable = true }, items);
            PanelTable Fill(PanelTable t, IEnumerable<Proposal> items)
            {
                foreach (var p in items) t.AddRow(ListCells(p, true), Own(p), Key(p));
                return t;
            }

            // Sezon (kullanıcı: "sezon özet kısmını niye sildin, orası güzeldi, oyuncu bazındakini"): en çok gelişen ve gerileyenler tek
            // listede + kendi takımın (CA yok).
            var seasonItems = all.Where(p => Net(p) > 0).OrderByDescending(Net).Take(25)
                .Concat(all.Where(p => Net(p) < 0).OrderBy(Net).Take(25)).Concat(all.Where(p => Own(p) && Net(p) != 0)).Distinct()
                .OrderByDescending(Own).ThenByDescending(Net).ThenByDescending(p => p.P.Rating).ToList();
            var seasonTab = SeasonList("Sezon", $"{r.Season} sezonunda en çok gelişen ve gerileyen oyuncular (oyunun kendi gelişimi hariç; performansa göre). "
                + $"Bu sezon {all.Count(p => Net(p) > 0)} oyuncu gelişti, {all.Count(p => Net(p) < 0)} oyuncu geriledi. Kendi takımın vurgulu.",
                seasonItems, "Bu sezon henüz kimse değişmedi.");
            var risers = SeasonList("Yükselenler", $"{r.Season} sezonunda en çok gelişen oyuncular (oyunun kendi gelişimi hariç; performansa göre). Oyuncunun sayfası için \"Gör\".",
                all.Where(p => Net(p) > 0).OrderByDescending(Own).ThenByDescending(Net).ThenByDescending(p => p.P.Rating).Take(60), "Bu sezon henüz gelişen oyuncu yok.");
            var fallers = SeasonList("Düşenler", $"{r.Season} sezonunda en çok gerileyen oyuncular (performansa göre).",
                all.Where(p => Net(p) < 0).OrderByDescending(Own).ThenBy(Net).ThenBy(p => p.P.Rating).Take(60), "Bu sezon henüz gerileyen oyuncu yok.");
            var month = SeasonList("Bu ay", "Bu güncellemede güçlenen ve gerileyen oyuncular. Kendi takımın vurgulu ve en üstte.",
                all.Where(p => p.DeltaCa != 0).OrderByDescending(Own).ThenByDescending(p => p.DeltaCa).ThenBy(p => p.P.Name), "Bu güncellemede değişen oyuncu yok.");
            var inForm = SeasonList("Formdakiler", "Son haftalarda kendi seviyesinin en üstünde oynayanlar (son form, oyuncunun seviyesine göre).",
                all.Where(p => FormDiff(p, St(p)) > 0.08).OrderByDescending(p => FormDiff(p, St(p))).Take(50), "Şu an belirgin formda oyuncu yok.");

            // Takımlar (CA yok): sezon puanı, gelişen/gerileyen, takım gidişatı; "Gör" -> takım sayfası -> oyuncu sayfası.
            var teams = new PanelTable
            {
                Label = "Takımlar",
                Note = "Ligdeki takımlar (sezon puan ortalamasına göre). Takımın oyuncuları için \"Gör\", oradan oyuncunun sayfasına geçilir.",
                Header = new[] { "Takım", "Oyuncu", "Sezon puanı", "Gelişen", "Gerileyen", "Formdaki", "" },
                Widths = new[] { 30f, 11f, 14f, 12f, 12f, 12f, 9f },
                Empty = "Takım bilgisi yok.",
            };
            foreach (var g in all.Where(p => p.P.Team != null).GroupBy(p => p.P.Team)
                                 .Select(g => (g, played: g.Select(p => SeasonStats(p, St(p))).Where(s0 => s0.apps > 0).ToList()))
                                 .OrderByDescending(x => x.played.Sum(s0 => s0.apps) > 0 ? x.played.Sum(s0 => s0.rating * s0.apps) / x.played.Sum(s0 => s0.apps) : 0))
            {
                var list = g.g.ToList();
                int apps = g.played.Sum(s0 => s0.apps);
                double rating = apps > 0 ? g.played.Sum(s0 => s0.rating * s0.apps) / apps : 0;
                teams.AddRow(new[]
                {
                    g.g.Key, list.Count.ToString(CultureInfo.InvariantCulture), apps > 0 ? F(rating) : "-",
                    list.Count(p => Net(p) > 0).ToString(CultureInfo.InvariantCulture), list.Count(p => Net(p) < 0).ToString(CultureInfo.InvariantCulture),
                    list.Count(p => FormDiff(p, St(p)) > 0.08).ToString(CultureInfo.InvariantCulture), "Gör",
                }, g.g.Key == ownClub, "t:" + g.g.Key);
                var page = new PanelTable
                {
                    Label = g.g.Key,
                    Note = $"{g.g.Key}: {list.Count} oyuncu. Oyuncunun sayfası için \"Gör\"; sıralamak için başlığa tıkla.",
                    Header = new[] { "Oyuncu", "Yaş", "Mevki", "Maç", "Dakika", "Puan / beklenti", "Son form", "Sezon gelişimi", "Bu ay", "" },
                    Widths = new[] { 16f, 4f, 11f, 5f, 6f, 10f, 15f, 14f, 9f, 6f }, MaxRows = 80,
                };
                foreach (var p in list.OrderByDescending(p => SeasonStats(p, St(p)).apps).ThenBy(p => p.P.Name))
                    page.AddRow(new[]
                    {
                        p.P.Name, p.P.Age.ToString(CultureInfo.InvariantCulture), p.P.PositionRaw ?? "-", Apps(p),
                        SeasonStats(p, St(p)).minutes > 0 ? SeasonStats(p, St(p)).minutes.ToString(CultureInfo.InvariantCulture) : "-", RatingExp(p),
                        FormWord(FormDiff(p, St(p))), GrowthWithCup(p, Net(p)), MonthWord(p.DeltaCa), "Gör",
                    }, false, Key(p));
                d.Details["t:" + g.g.Key] = page;
            }

            var players = SeasonList("Oyuncular", "Ligdeki bütün oyuncular (varsayılan: sezon gelişimine göre). Başlığa tıklayarak sırala; ilk 150 satır gösterilir.",
                all.OrderByDescending(Own).ThenByDescending(Net).ThenByDescending(p => p.P.Rating), "Oyuncu yok.");

            d.Tabs.Add(seasonTab);
            d.Tabs.Add(risers);
            d.Tabs.Add(fallers);
            d.Tabs.Add(month);
            d.Tabs.Add(inForm);
            d.Tabs.Add(teams);
            d.Tabs.Add(players);
            return d;
        }

        private static readonly string[] Months = { "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık" };

        /// <summary>
        /// Oyuncu sayfası (CA/PA yok): üstte özet (takım, lig istatistiği, son form, sezon gelişimi, gidişat, Avrupa, milli, sakatlık),
        /// altta aylık tablo (kullanıcı, Haziran 2027: "her oyuncunun sayfası olsa, aylık formları olsa").
        /// </summary>
        private static PanelTable PlayerPage(Proposal p, PlayerState st, string season)
        {
            var info = new List<string>();
            int net = st?.SeasonNet ?? 0;
            info.Add($"{p.P.Team}{(p.P.LoanFrom != null ? $" (kiralık, ana kulübü {p.P.LoanFrom})" : "")} · {p.P.Age} yaş · {p.P.PositionRaw ?? "-"}");
            var ss = SeasonStats(p, st);
            info.Add(ss.apps > 0 ? $"Lig ({season}): {ss.apps} maç · {ss.minutes} dakika · ortalama puan {F(ss.rating)} (beklenti {F(ss.exp)}){(ss.fromState ? " · sezon sonu" : "")}"
                                 : $"Lig ({season}): bu sezon lig maçı yok");
            var lastRec = p.Diff == null && st != null && st.History.Count > 0 ? DecisionForm(st.History, 0) : (null, 0, null);
            info.Add($"Son form: {(p.Form != null && p.Diff != null ? $"{FormWord(p.Diff)} (son {p.Matches} maç {F(p.Form)})" : lastRec.Item1 != null && lastRec.Item3 != null ? $"{FormWord(lastRec.Item3)} (son {lastRec.Item2} maç {F(lastRec.Item1)}; son kayıttan)" : "değerlendirilecek kadar maç yok")}");
            info.Add($"Sezon gelişimi: {GrowthWithCup(p, net).Replace(" · ŞL", " (Şampiyonlar Ligi katkısıyla)").Replace(" · AL", " (Avrupa Ligi katkısıyla)").Replace(" · KL", " (Konferans Ligi katkısıyla)").Replace(" · Avrupa", " (Avrupa katkısıyla)")}   ·   Bu ay: {(p.DeltaCa != 0 ? MonthWord(p.DeltaCa) : "değişiklik yok")}   ·   Gidişat: {TrendWord(p.Acc)}");
            // Kullanıcı (03.12.2026): "bilgi vericileri vermeyelim, CA/PA'ları açık etmeyelim ki oyun zevkini baltalamayalım" ->
            // potansiyel (tavan) satırları, "potansiyeli de yükseldi", "üst seviye", "dünya klasında" ipuçları kaldırıldı.
            if (p.ContApps > 0) info.Add($"Avrupa{(p.Cup == "CL" ? " (Şampiyonlar Ligi)" : p.Cup == "EL" ? " (Avrupa Ligi)" : p.Cup == "KL" ? " (Konferans Ligi)" : "")}: {p.ContApps} maç · ortalama puan {F(p.ContForm)} (beklenti {F(p.ContExpected)}) · {FormWord(p.ContForm - p.ContExpected)}");
            if (p.P.DomApps > 0 && p.P.DomRating >= 3.0) info.Add($"Yerel kupa: {p.P.DomApps} maç · ortalama puan {F(p.P.DomRating)} (forma lig maçından hafif katılır)");
            if (p.P.DaysMissed != null && p.P.DaysMissed > 0) info.Add($"Sakatlık: bu sezon {p.P.DaysMissed} gün sahalardan uzak");
            if (st != null)
            {
                foreach (var n in st.NatResults.OrderByDescending(n => n.Year))
                    info.Add($"{n.Tournament} {n.Year}: {n.Apps} maç · ortalama puan {F(n.Rating)} · {FormWord(n.Rating - n.Expected)}"
                             + (n.Award > 0 ? " · ▲ turnuvadan güçlenerek döndü" : n.Award < 0 ? " · ▼ turnuvada geriledi" : ""));
                if (st.BadSeasons >= 2) info.Add($"Uyarı: üst üste {st.BadSeasons} kötü sezon");
            }
            var t = new PanelTable
            {
                Label = p.P.Name,
                Note = string.Join("\n", info) + "\n\nAylık form (her güncelleme, yeniden eskiye):",
                // Kullanıcı (Aralık 2026, Rafael Luís: "Kötü" ayın yanında "▲ Güçlendi"): karar o ayın maçlarına değil son ~10 maça bakar;
                // tablo bunu göstermeli ("tabloya bakan neden güçlendiğini anlasın") -> "Son maçlar" (kararın dayandığı form) ve "Neden".
                Header = new[] { "Ay", "Maç", "Ayın puanı", "Ayın formu", "Son maçlar (karar)", "Beklenti", "Karar", "Neden" },
                Widths = new[] { 10f, 6f, 7f, 14f, 15f, 7f, 10f, 31f }, Sortable = false, MaxRows = 24,
                Empty = "Bu sezon henüz aylık kayıt yok.",
            };
            if (st != null)
                for (int i = 0; i < st.History.Count; i++)
                {
                    var h = st.History[i];
                    var date = DateTime.TryParseExact(h.Date, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt) ? dt : (DateTime?)null;
                    var shown = date?.AddMonths(-1); // güncelleme ayın ortasında: önceki ayın formu
                    string month = shown == null ? h.Date : $"{Months[shown.Value.Month - 1]} {shown.Value.Year}";
                    // İki ayda bir güncelleme (03.12.2026): dönem iki aylıksa "Ağu–Eki 2029" (önceki kayıtla arası 45 günden fazla).
                    if (date != null && i + 1 < st.History.Count
                        && DateTime.TryParseExact(st.History[i + 1].Date, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var prevDate)
                        && (date.Value - prevDate).Days > 45 && (date.Value - prevDate).Days < 100)
                        month = $"{Months[prevDate.Month - 1].Substring(0, 3)}–{Months[date.Value.Month - 1].Substring(0, 3)} {date.Value.Year}";
                    string extra = (h.Benched ? " (çoğunlukla yedek)" : "") + (h.Injured ? " (sakatlık)" : "") + (h.ContApps > 0 ? $" +{h.ContApps} Avrupa" : "") + (h.CupApps > 0 ? $" +{h.CupApps} kupa" : "");
                    // Kullanıcı (Haziran 2027, ekran görüntüsü: "13,20", "0,00", 2 dakikaya "Çok kötü"): geçersiz puan gösterilmez
                    // (geçmiş doldurmada sezon ortalamalarının yuvarlama/transfer hatası), maç başı 30 dakikanın altı form sayılmaz.
                    bool valid = h.Apps > 0 && h.Rating >= 3.0 && h.Rating <= 10.0;
                    bool cameo = h.Apps > 0 && h.Minutes > 0 && h.Minutes < 30 * h.Apps;
                    string form = !valid ? "-" : cameo ? "Kısa süreler" : h.Expected != null ? FormWord(h.Rating - h.Expected) : "-";
                    var (rolling, rollApps, diff) = DecisionForm(st.History, i);
                    string decisionForm = rolling == null ? "-" : diff == null ? F(rolling) : $"{FormSquares(diff)} {F(rolling)}";
                    t.AddRow(new[]
                    {
                        month, h.Apps > 0 ? h.Apps.ToString(CultureInfo.InvariantCulture) + extra : "-",
                        valid ? F(h.Rating) : "-", form, decisionForm, F(h.Expected),
                        // Denetim (04.12.2026): değişim miktarı ("(+2)") gösterilmez (CA ipucu yasak); yalnızca iki kademe.
                        h.Delta > 1 ? "▲ Belirgin güçlendi" : h.Delta > 0 ? "▲ Güçlendi" : h.Delta < -1 ? "▼ Belirgin geriledi" : h.Delta < 0 ? "▼ Geriledi" : "— Değişmedi",
                        h.Note == null && h.Delta == 0 && !valid && h.Apps > 0 ? "Bu dönemin puan bilgisi eksik (eski kayıt)"
                        : h.Note == null && h.Delta == 0 && FullMatches(st.History, i) < 5 ? "Karar için yeterli süre yok (ilk 11'de 4 maç, yarım maçlarla 6 maç gerekir)"
                            : Why(h, valid && !cameo, rolling, rollApps, diff),
                    });
                }
            return t;
        }

        /// <summary>
        /// Son form farkı; bu okumada form yoksa (sezon arası: oyun istatistikleri sıfırlandı, önizleme sezonu devirip form
        /// pencerelerini boşalttı) oyuncunun son aylık kaydındaki form — "Son form" sezon arasında boş kalmasın.
        /// </summary>
        /// <summary>
        /// Lig sezon istatistiği; oyun sezon arasında (Temmuz) istatistikleri sıfırladıysa FMDY'nin kendi kaydındaki sezon toplamı
        /// (kayıt sezon devrinde sıfırlanır, yani yalnızca biten sezonun toplamı gösterilir).
        /// </summary>
        // Kullanıcı (02.12.2026, Barış Alper Yılmaz "7,13 / 7,19 · Beklendiği gibi · Güçlü gelişim"): sezon puanının yanındaki beklenti
        // son ayınkiydi (CA arttıkça yükselir: sezon ortalaması 7,10) -> sezon puanı sezon boyu (maç ağırlıklı) beklentiyle karşılaştırılır.
        private static (int apps, int minutes, double rating, double? exp, bool fromState) SeasonStats(Proposal p, PlayerState st)
        {
            double? seasonExp = st != null && st.SeasonExpApps > 0 ? st.SeasonExpSum / st.SeasonExpApps : (double?)null;
            if (p.P.Apps > 0) return (p.P.Apps, p.P.Minutes, p.P.Rating, seasonExp ?? p.Expected, false);
            if (st != null && st.Apps > 0 && st.RatingSum > 0)
                return (st.Apps, st.Minutes, st.RatingSum / st.Apps, seasonExp ?? p.Expected ?? st.History.FirstOrDefault()?.Expected, true);
            return (0, 0, 0, null, false);
        }

        /// <summary>
        /// Sezon gelişimine Avrupa katkısı işareti (kullanıcı, 02.12.2026: "göster"): Avrupa'da ≥3 maç ve Avrupa farkı gelişimle aynı
        /// yönde belirginse (|fark| > 0,08) " · ŞL/AL/KL". Ligde beklentisinde oynayıp Avrupa'dan yükselen oyuncu satırda anlaşılır.
        /// </summary>
        private static string GrowthWithCup(Proposal p, int net)
        {
            string w = GrowthWord(net);
            if (net == 0 || p.ContApps < 3 || p.ContForm == null || p.ContExpected == null) return w;
            double cd = p.ContForm.Value - p.ContExpected.Value;
            if (Math.Abs(cd) <= 0.08 || Math.Sign(cd) != Math.Sign(net)) return w;
            return w + " · " + (p.Cup == "CL" ? "ŞL" : p.Cup == "EL" ? "AL" : p.Cup == "KL" ? "KL" : "Avrupa");
        }

        private static double? FormDiff(Proposal p, PlayerState st) =>
            p.Diff ?? (st != null && st.History.Count > 0 ? DecisionForm(st.History, 0).diff : null);

        private static string FormSquares(double? diff)
        {
            string w = FormWord(diff);
            int sp = w.IndexOf(' ');
            return sp > 0 ? w.Substring(0, sp) : w;
        }

        /// <summary>
        /// Kararın dayandığı form: kayıtta varsa motorun değeri; eski kayıtlarda motorun yöntemiyle yaklaşık (bu kayıttan geriye,
        /// sakatlık/yedek dönemleri hariç, eski dönemlerin ağırlığı ×0,6, ~10 tam maça kadar, en fazla 4 dönem).
        /// </summary>
        private static (double? form, int apps, double? diff) DecisionForm(List<MonthRecord> history, int index)
        {
            var r = DecisionFormFull(history, index);
            return (r.form, r.apps, r.diff);
        }

        /// <summary>Eski kayıt için tam maç karşılığı (motorun en az 5 tam maç kuralı; kısa girişler az sayılır).</summary>
        private static double FullMatches(List<MonthRecord> history, int index) => DecisionFormFull(history, index).full;

        private static (double? form, int apps, double? diff, double full) DecisionFormFull(List<MonthRecord> history, int index)
        {
            var h = history[index];
            if (h.Form != null) return (h.Form, h.FormApps, h.Diff ?? (h.Expected != null ? h.Form - h.Expected : null), 99);
            double ws = 0, rs = 0, decay = 1, full = 0; int apps = 0, used = 0;
            for (int k = index; k < history.Count && used < 4; k++)
            {
                var w = history[k];
                if (w.Apps <= 0 || w.Rating < 3.0 || w.Rating > 10.0) continue;
                used++;
                if (w.Injured || w.Benched) { decay *= 0.6; continue; }
                double f = w.Minutes > 0 ? Math.Min(1.0, w.Minutes / (double)w.Apps / 75.0) : 1.0;
                double wt = w.Apps * f * decay;
                rs += w.Rating * wt; ws += wt; full += w.Apps * f; apps += w.Apps; decay *= 0.6;
                if (full >= 10) break;
            }
            if (ws <= 0) return (null, 0, null, 0);
            double form = rs / ws;
            return (form, apps, h.Expected != null ? form - h.Expected : null, full);
        }

        /// <summary>Kararın sade gerekçesi (kullanıcı: "tabloya bakan neden güçlendiğini anlasın"). CA/PA sayısı yok.</summary>
        private static string Why(MonthRecord h, bool monthValid, double? rolling, int rollApps, double? diff)
        {
            string why = WhyCore(h, monthValid, rolling, rollApps, diff);
            // Seri (kullanıcı, 01.12.2026: süreklilik ödüllendirilsin/cezalandırılsın): kararın kaçıncı ay üst üste geldiği.
            var m = System.Text.RegularExpressions.Regex.Match(h.Note ?? "", @"seri: üst üste (\d+)\. ay");
            if (h.Delta != 0 && m.Success) why += $" · üst üste {m.Groups[1].Value}. ay (seri)";
            return why;
        }

        private static string WhyCore(MonthRecord h, bool monthValid, double? rolling, int rollApps, double? diff)
        {
            string note = h.Note ?? "";
            string last = rollApps > 0 ? $"son {rollApps} maçı" : "son maçları";
            bool monthBad = monthValid && h.Expected != null && h.Rating - h.Expected < -0.08;
            bool monthGood = monthValid && h.Expected != null && h.Rating - h.Expected > 0.08;
            string level = h.Expected != null && monthValid ? Lower(FormWord(h.Rating - h.Expected).Split(new[] { ' ' }, 2)[1]) : "";

            if (note.Contains("sezon yarısı istikrar"))
                return h.Delta > 0 ? "Sezonun ilk yarısını istikrarlı biçimde beklentisinin üstünde geçirdi"
                                   : "Sezonun ilk yarısını istikrarlı biçimde beklentisinin altında geçirdi";
            if (note.Contains("sezon sonu istikrar"))
                return h.Delta > 0 ? "Bütün sezonu istikrarlı biçimde beklentisinin üstünde geçirdi"
                                   : "Bütün sezonu istikrarlı biçimde beklentisinin altında geçirdi";
            if (note.Contains("sezon sonu uzlaştırma"))
                return h.Delta > 0 ? "Sezon sonu: bütün sezonu beklentisinin üstünde kapattı, önceki düşüşler geri verildi"
                     : h.Delta < 0 ? "Sezon sonu: bütün sezonu beklentisinin altında kapattı, önceki artışlar geri alındı"
                     : "Sezon sonu değerlendirmesi";
            if (h.Injured) return "Sakatlık dönemi: değerlendirilmedi";
            if (h.Benched) return "Çoğunlukla yedek: değerlendirilmedi";
            if (note.Contains("yetersiz maç")) return "Karar için henüz yeterli süre yok (ilk 11'de 4 maç, yarım maçlarla 6 maç gerekir)";
            if (note.Contains("oynamadı") && h.Delta == 0) return "Bu dönemde oynamadı";

            if (h.Delta > 0)
            {
                string pa = "";
                if (monthBad) return $"Bu dönem {level} ama {last} hâlâ beklentinin üstünde (önceki iyi maçlar etkili){pa}";
                if (diff != null && diff <= 0.15) return $"Bir süredir beklentinin biraz üstünde; küçük artılar birikti{pa}";
                return $"{Cap(last)} beklentinin belirgin üstünde{pa}";
            }
            if (h.Delta < 0)
            {
                if (monthGood) return $"Bu dönem {level} ama {last} hâlâ beklentinin altında (önceki kötü maçlar etkili)";
                if (diff != null && diff >= -0.15) return "Bir süredir beklentinin biraz altında; küçük eksiler birikti";
                return $"{Cap(last)} beklentinin belirgin altında";
            }
            // Değişmedi
            if (note.Contains("ve üstü: artış yok")) return "Beklentinin üstünde; bu dönem değişiklik yok";
            if (note.Contains("sezon tavanı")) return "Bu sezonki en yüksek gelişime ulaştı";
            if (note.Contains("PA tavanında")) return "Beklentinin üstünde; artış birikiyor, henüz yetmedi";
            if (note.Contains("beklentiye yakın") || (diff != null && Math.Abs(diff.Value) <= 0.08))
                return monthBad ? $"Bu dönem {level} ama {last} beklentisi kadar: tek kötü dönem yetmez"
                     : monthGood ? $"Bu dönem {level} ama {last} beklentisi kadar: tek iyi dönem yetmez"
                     : $"{Cap(last)} beklentisi kadar";
            if (diff > 0 || note.Contains("artış birikiyor"))
                return "Beklentinin üstünde; artış birikiyor, henüz yetmedi";
            if (diff < 0 || note.Contains("düşüş birikiyor"))
                return "Beklentinin altında; düşüş birikiyor, henüz yetmedi";
            return "-";
        }

        // Kültürsüz (oyun içi çalışma zamanında kültür verisi olmayabilir); Türkçe İ/I elle.
        private static string Cap(string s) => string.IsNullOrEmpty(s) ? s : (s[0] == 'i' ? 'İ' : char.ToUpperInvariant(s[0])) + s.Substring(1);
        private static string Lower(string s) => string.IsNullOrEmpty(s) ? s : (s[0] == 'İ' ? 'i' : s[0] == 'I' ? 'ı' : char.ToLowerInvariant(s[0])) + s.Substring(1);
        public const string NationalKey = "Milli turnuvalar";

        /// <summary>
        /// Milli turnuva raporu (kullanıcı, 30.11.2026: "hangi yıl hangi milli turnuvada kim formda kapadı"): bütün liglerin
        /// oyuncuları, turnuva başına bir sekme (en yenisi önce). Ödül: turnuva sonunda verilen CA (0 = beklentisinde).
        /// </summary>
        public static PanelData BuildNational(IEnumerable<(string league, SaveState state)> leagues, DateTime date)
        {
            var d = new PanelData { Title = $"{Name} — Milli turnuvalar", League = NationalKey,
                Subtitle = "Dünya Kupası / Avrupa Şampiyonası / Copa América (en az 3 maç oynayanlar; elemeler ve dostluklar sayılmaz)",
                Notice = $"Son güncelleme {date.Dmy()}. Turnuvada seviyesinin belirgin üstünde ya da altında oynayanlar turnuva bitince bir kez güçlenir ya da geriler." };
            var rows = new List<(string league, string player, NatResult r)>();
            foreach (var (league, state) in leagues)
                foreach (var st in state.Players.Values)
                    foreach (var r in st.NatResults)
                        rows.Add((league, st.Name, r));
            var tournaments = rows.GroupBy(x => (x.r.Year, x.r.Tournament)).OrderByDescending(g => g.Key.Year).ThenBy(g => g.Key.Tournament).ToList();
            if (tournaments.Count == 0)
            {
                d.Notice = "Henüz değerlendirilmiş milli turnuva yok (ödül, turnuva yılının 25 Temmuz'undan sonraki ilk kontrolde verilir).";
                return d;
            }
            var last = tournaments.Where(g => g.Key.Year == tournaments[0].Key.Year).SelectMany(g => g).ToList();
            d.Tiles.Add(("Turnuva", tournaments.Count.ToString(CultureInfo.InvariantCulture)));
            d.Tiles.Add(($"{tournaments[0].Key.Year} oyuncu", last.Count.ToString(CultureInfo.InvariantCulture)));
            d.Tiles.Add(($"{tournaments[0].Key.Year} güçlenen", last.Count(x => x.r.Award > 0).ToString(CultureInfo.InvariantCulture)));
            d.Tiles.Add(($"{tournaments[0].Key.Year} gerileyen", last.Count(x => x.r.Award < 0).ToString(CultureInfo.InvariantCulture)));
            foreach (var g in tournaments)
            {
                var list = g.ToList();
                var tab = new PanelTable
                {
                    Label = $"{g.Key.Tournament} {g.Key.Year}",
                    Note = $"{g.Key.Tournament} {g.Key.Year}: {list.Count} oyuncu, {list.Count(x => x.r.Award > 0)} güçlendi, {list.Count(x => x.r.Award < 0)} geriledi. "
                           + "Turnuva formu oyuncunun kendi seviyesine göre. Başlığa tıklayarak sırala.",
                    Header = new[] { "Oyuncu", "Lig", "Takım", "Yaş", "Maç", "Puan", "Turnuva formu", "Sonuç" },
                    Widths = new[] { 18f, 15f, 15f, 5f, 6f, 7f, 18f, 16f },
                };
                foreach (var (league, player, r) in list.OrderByDescending(x => x.r.Rating - x.r.Expected))
                    tab.AddRow(new[]
                    {
                        player, league, r.Team ?? "-", r.Age.ToString(CultureInfo.InvariantCulture),
                        r.Apps.ToString(CultureInfo.InvariantCulture), F(r.Rating), FormWord(r.Rating - r.Expected),
                        r.Award > 0 ? "▲ Güçlendi" : r.Award < 0 ? "▼ Geriledi" : "—",
                    });
                d.Tabs.Add(tab);
            }
            d.Toast = $"FMDY: {tournaments[0].Key.Year} international tournaments rated — {last.Count(x => x.r.Award > 0)} players improved, {last.Count(x => x.r.Award < 0)} declined.";
            return d;
        }

        // Oyunun .NET ortamında kültür verisi olmayabilir: virgül elle.
        private static string F(double? v) => v == null ? "-" : v.Value.ToString("0.00", CultureInfo.InvariantCulture).Replace('.', ',');
        private static string Signed(int v) => v > 0 ? "+" + v : v.ToString(CultureInfo.InvariantCulture);
        private static string Count(string sign, int n) => n == 0 ? "0" : sign + n.ToString(CultureInfo.InvariantCulture);

        /// <summary>Birikim çubuğu: ■■■□□ 0,6</summary>
        private static string Bar(double v)
        {
            int filled = (int)Math.Round(Math.Min(1.0, v) * 5);
            return new string('■', filled) + new string('□', 5 - filled) + " " + v.ToString("0.0", CultureInfo.InvariantCulture).Replace('.', ',');
        }
    }
}
