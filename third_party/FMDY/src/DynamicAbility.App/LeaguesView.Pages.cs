using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;

namespace DynamicAbility.App
{
    // Takım ve oyuncu sayfalarının üst bölümleri (kullanıcı, 03.12.2026: daha ayrıntılı ama boğmayan arayüz, takım istatistikleri).
    // Bütün veriler eklentinin panel tablolarındaki metinlerden çıkarılır; CA/PA ya da potansiyel bilgisi kullanılmaz ve gösterilmez.
    internal sealed partial class LeaguesView
    {
        private static readonly Brush UpTint = Brush("#2A2340"), DownTint = Brush("#3A2426");

        private static FrameworkElement Tile(string label, string value, string sub = null, Brush color = null, string help = null)
        {
            var card = new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(16, 10, 16, 10), Margin = new Thickness(0, 0, 10, 8), MinWidth = 150, ToolTip = help };
            var sp = new StackPanel();
            sp.Children.Add(new TextBlock { Text = label, Foreground = Dim, FontSize = 12.5 });
            sp.Children.Add(new TextBlock { Text = value, FontSize = 17, FontWeight = FontWeights.SemiBold, Foreground = color ?? Normal, Margin = new Thickness(0, 3, 0, 0), FontFamily = new FontFamily("Segoe UI, Segoe UI Symbol") });
            if (!string.IsNullOrEmpty(sub)) sp.Children.Add(new TextBlock { Text = sub, Foreground = Dim, FontSize = 12, Margin = new Thickness(0, 2, 0, 0) });
            card.Child = sp;
            return card;
        }

        private static FrameworkElement Badge(string text, string help = null) => new Border
        {
            Background = Brush("#243247"), CornerRadius = new CornerRadius(8), Padding = new Thickness(10, 3, 10, 4), Margin = new Thickness(12, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center, ToolTip = help,
            Child = new TextBlock { Text = text, FontSize = 12.5, Foreground = Brush("#9CC4F2") },
        };

        private static string Squares(double mean)
        {
            int n = (int)Math.Round(Math.Max(0, Math.Min(6, mean)));
            return new string('■', n) + new string('□', 6 - n) + " " + Ui.FormLevels[6 - n].word;
        }

        // Yalnızca gösterim için (renk ▲/▼ işaretinden gelir); hiçbir yerde ayrıştırılmaz.
        private static string GrowthWord(int net) =>
            net >= 6 ? "▲▲▲▲ Big leap" : net >= 4 ? "▲▲▲ Strong growth" : net >= 2 ? "▲▲ Growth" : net == 1 ? "▲ Slight growth" : net == 0 ? "— No change"
            : net == -1 ? "▼ Slight decline" : net >= -3 ? "▼▼ Decline" : net >= -5 ? "▼▼▼ Clear decline" : "▼▼▼▼ Big decline";

        /// <summary>Dönem etiketi grafik ekseni için: önce çeviri ("Ağu–Eki 2026" → "Aug–Oct 2026"), sonra kısaltma ("Aug–Oct 26").</summary>
        private static string ShortPeriod(string raw)
        {
            string m = En.T(raw ?? "");
            var parts = m.Split(' ');
            return parts.Length == 2 && parts[1].Length == 4 ? $"{(parts[0].Length > 3 && !parts[0].Contains('–') ? parts[0].Substring(0, 3) : parts[0])} {parts[1].Substring(2)}" : m;
        }

        /// <summary>Avrupa kupası adı (eklentinin "Avrupa (Şampiyonlar Ligi)" etiketinden) gösterim için.</summary>
        private static string CupEn(string cup) => cup switch
        {
            "Şampiyonlar Ligi" => "Champions League", "Avrupa Ligi" => "Europa League", "Konferans Ligi" => "Conference League", "Avrupa" => "Europe",
            _ => En.T(cup),
        };

        /// <summary>Mevki grubu (PositionGroup'un Türkçe adları) gösterim için.</summary>
        private static readonly Dictionary<string, string> PosGroupEn = new()
        {
            ["Kaleciler"] = "Goalkeepers", ["Defans"] = "Defenders", ["Orta saha"] = "Midfielders", ["Hücum"] = "Attackers", ["Diğer"] = "Other",
        };

        private static (double rating, double exp)? RatingExp(string cell)
        {
            var m = Regex.Match(cell ?? "", @"(\d+[.,]\d+)\s*/\s*(\d+[.,]\d+)");
            if (!m.Success) return null;
            double? a = PanelStore.Number(m.Groups[1].Value), b = PanelStore.Number(m.Groups[2].Value);
            return a != null && b != null ? (a.Value, b.Value) : null;
        }

        private static int LeadingInt(string cell)
        {
            var m = Regex.Match(cell ?? "", @"^\s*(\d+)");
            return m.Success ? int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture) : 0;
        }

        private static string F2(double v) => v.ToString("0.00", CultureInfo.InvariantCulture);

        /// <summary>Geliştirme testi (App --render): lig/sezon listesinden adı içeren girdiyi seçer.</summary>
        internal void DebugSelect(string text)
        {
            var item = (_league.ItemsSource as IEnumerable<PanelFile>)?.FirstOrDefault(f => f.Display != null && f.Display.Contains(text));
            if (item != null) _league.SelectedItem = item;
        }

        /// <summary>Geliştirme testi (App --render): adı verilen takımın ya da oyuncunun sayfasını açar.</summary>
        internal void DebugOpen(string name)
        {
            if (_data == null) return;
            if (name.StartsWith("@", StringComparison.Ordinal)) name = System.IO.File.ReadAllText(name.Substring(1), System.Text.Encoding.UTF8).Trim();
            if (name.Contains(";;"))
            {
                // Birden fazla adım: "sekme:Oyuncular;;sirala:Sezon gelişimi;;sirala:Sezon gelişimi"
                foreach (var part in name.Split(new[] { ";;" }, StringSplitOptions.RemoveEmptyEntries))
                {
                    DebugOpen(part.Trim());
                    Dispatcher.Invoke(() => { }, System.Windows.Threading.DispatcherPriority.ApplicationIdle);
                }
                return;
            }
            if (name.StartsWith("sirala:", StringComparison.Ordinal))
            {
                // Başlığa tıklamanın aynısı (WPF'nin kendi yolu: DataGrid.PerformSort -> Sorting olayı).
                DataGrid Find(DependencyObject d)
                {
                    if (d is DataGrid g) return g;
                    foreach (var ch in LogicalTreeHelper.GetChildren(d).OfType<DependencyObject>()) { var r = Find(ch); if (r != null) return r; }
                    return null;
                }
                var grid = _tabs.SelectedContent is DependencyObject root ? Find(root) : null;
                string sortName = name.Substring(7), sortEn = En.T(sortName); // başlıklar İngilizce gösterilir; Türkçe ad da kabul
                var col = grid?.Columns.FirstOrDefault(c => (c.Header as TextBlock)?.Tag is string tag && (tag == sortName || tag == sortEn));
                if (col != null)
                    typeof(DataGrid).GetMethod("PerformSort", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)?.Invoke(grid, new object[] { col });
                return;
            }
            if (name.StartsWith("kiyas:", StringComparison.Ordinal))
            {
                var two = name.Substring(6).Split('|');
                var pa = _data.Details.Values.FirstOrDefault(p => p.Label == two[0]); var pb = _data.Details.Values.FirstOrDefault(p => p.Label == two[1]);
                if (pa == null || pb == null) return;
                var c = new TableDto { Label = $"{pa.Label}  ×  {pb.Label}", Header = new[] { "Karşılaştırma" } };
                _compares[c] = (pa, pb);
                ShowDetail(c);
                return;
            }
            if (name.StartsWith("sekme:", StringComparison.Ordinal))
            {
                string tabName = name.Substring(6), tabEn = En.T(tabName);
                for (int i = 0; i < _tabs.Items.Count; i++)
                    if ((_tabs.Items[i] as TabItem)?.Header is TextBlock tb && tb.Inlines.FirstInline is System.Windows.Documents.Run r && (r.Text == tabName || r.Text == tabEn)) _tabs.SelectedIndex = i;
                return;
            }
            var page = _data.Details.TryGetValue("t:" + name, out var team) ? team : _data.Details.Values.FirstOrDefault(p => p.Label == name);
            if (page != null) ShowDetail(page);
        }

        // ── Takım sayfası ────────────────────────────────────────────────

        private bool IsTeamPage(TableDto page) =>
            _data != null && page?.Label != null && _data.Details.TryGetValue("t:" + page.Label, out var p) && ReferenceEquals(p, page);

        private sealed class TeamStats
        {
            public int Players, Up, Down, MonthUp, MonthDown, Apps, FormCount;
            public double RatingSum, ExpSum, FormSum;
            public double? Diff => Apps > 0 ? (RatingSum - ExpSum) / Apps : null;
        }

        private static TeamStats Stats(TableDto page)
        {
            int apps = PanelStore.Column(page, "Maç"), re = PanelStore.Column(page, "Puan / beklenti"), form = PanelStore.Column(page, "Son form"),
                growth = PanelStore.Column(page, "Sezon gelişimi"), month = PanelStore.Column(page, "Bu ay");
            var s = new TeamStats();
            foreach (var r in page.Rows)
            {
                s.Players++;
                string g = PanelStore.Cell(r, growth) ?? "", mo = PanelStore.Cell(r, month) ?? "", f = PanelStore.Cell(r, form) ?? "";
                if (g.StartsWith("▲")) s.Up++; else if (g.StartsWith("▼")) s.Down++;
                if (mo.StartsWith("▲")) s.MonthUp++; else if (mo.StartsWith("▼")) s.MonthDown++;
                if (f.Length > 0 && (f[0] == '■' || f[0] == '□')) { s.FormSum += f.Count(ch => ch == '■'); s.FormCount++; }
                int a = LeadingInt(PanelStore.Cell(r, apps));
                if (a > 0 && RatingExp(PanelStore.Cell(r, re)) is { } x && x.rating >= 3) { s.Apps += a; s.RatingSum += x.rating * a; s.ExpSum += x.exp * a; }
            }
            return s;
        }

        private static string PositionGroup(string pos)
        {
            string s = (pos ?? "").TrimStart();
            if (s.StartsWith("KL", StringComparison.Ordinal)) return "Kaleciler";
            if (s.StartsWith("DOS", StringComparison.Ordinal)) return "Orta saha";
            if (s.StartsWith("D", StringComparison.Ordinal) || s.StartsWith("KB", StringComparison.Ordinal)) return "Defans";
            if (s.StartsWith("OOS", StringComparison.Ordinal) || s.StartsWith("ST", StringComparison.Ordinal)) return "Hücum";
            if (s.StartsWith("OS", StringComparison.Ordinal)) return "Orta saha";
            return "Diğer";
        }

        /// <summary>Takımın ligi ("Tüm ligler" açıkken Takımlar tablosundan); tek lig açıkken null (hepsi aynı lig).</summary>
        private string LeagueOfTeam(string team)
        {
            var tt = _data.Tabs.FirstOrDefault(x => x.Label == "Takımlar");
            int lig = PanelStore.Column(tt, "Lig"), name = PanelStore.Column(tt, "Takım");
            if (tt == null || lig < 0) return null;
            return tt.Rows.FirstOrDefault(r => PanelStore.Cell(r, name) == team) is { } row ? PanelStore.Cell(row, lig) : null;
        }

        private List<TableDto> LeagueTeamPages(string team, out string league)
        {
            league = LeagueOfTeam(team);
            var tt = _data.Tabs.FirstOrDefault(x => x.Label == "Takımlar");
            int lig = PanelStore.Column(tt, "Lig"), name = PanelStore.Column(tt, "Takım");
            var pages = new List<TableDto>();
            if (tt == null) return pages;
            foreach (var r in tt.Rows)
            {
                if (lig >= 0 && league != null && PanelStore.Cell(r, lig) != league) continue;
                if (_data.Details.TryGetValue("t:" + PanelStore.Cell(r, name), out var p)) pages.Add(p);
            }
            return pages;
        }

        private FrameworkElement TeamPage(TableDto page)
        {
            var scroll = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
            var content = new StackPanel { Margin = new Thickness(0, 0, 8, 0) };
            scroll.Content = content;
            var st = Stats(page);
            int name = PanelStore.Column(page, "Oyuncu"), pos = PanelStore.Column(page, "Mevki"), form = PanelStore.Column(page, "Son form"),
                apps = PanelStore.Column(page, "Maç"), re = PanelStore.Column(page, "Puan / beklenti");

            // Üst satır: lig, Avrupa kupası
            var teamPages = LeagueTeamPages(page.Label, out string league);
            string cup = null;
            for (int i = 0; i < page.Rows.Count && cup == null; i++)
                if (i < page.Keys.Count && page.Keys[i] != null && _data.Details.TryGetValue(page.Keys[i], out var pp) && pp.Note != null)
                {
                    var m = Regex.Match(pp.Note, @"Avrupa \(([^)]+)\):");
                    if (m.Success) cup = m.Groups[1].Value;
                }
            var top = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 10) };
            top.Children.Add(new TextBlock { Text = En.T(league ?? _data.League ?? _file?.Display ?? "") + $" · {st.Players} {(st.Players == 1 ? "player" : "players")}", Foreground = Dim, FontSize = 13.5, VerticalAlignment = VerticalAlignment.Center });
            if (cup != null) top.Children.Add(Badge(CupEn(cup), "European competition played this season"));
            content.Children.Add(top);

            // Kutular
            var tiles = new WrapPanel();
            var diff = st.Diff;
            tiles.Children.Add(Tile("Season rating / exp.", st.Apps > 0 ? $"{F2(st.RatingSum / st.Apps)} / {F2(st.ExpSum / st.Apps)}" : "-",
                diff == null ? "no league matches yet" : diff > 0.03 ? "team above expectation" : diff < -0.03 ? "team below expectation" : "team as expected",
                diff > 0.03 ? Up : diff < -0.03 ? Down : Normal, "Players' average league match rating / expected average for their level (weighted by matches played)"));
            tiles.Children.Add(Tile("Team form", st.FormCount > 0 ? En.T(Squares(st.FormSum / st.FormCount)) : "-", "recent matches",
                st.FormCount == 0 ? Normal : Ui.CellColor(Squares(st.FormSum / st.FormCount)), "Players' average recent form"));
            tiles.Children.Add(Tile("Improved / declined this season", $"{st.Up} ▲  ·  {st.Down} ▼", $"this period {st.MonthUp} ▲ · {st.MonthDown} ▼",
                st.Up > st.Down ? Up : st.Down > st.Up ? Down : Normal, "Players with a net gain / net loss from FMDY this season"));
            if (diff != null && teamPages.Count > 1)
            {
                var ranked = teamPages.Select(p => (p, d: Stats(p).Diff)).Where(x => x.d != null).OrderByDescending(x => x.d).ToList();
                int rank = ranked.FindIndex(x => ReferenceEquals(x.p, page)) + 1;
                if (rank > 0)
                    tiles.Children.Add(Tile("League performance rank", $"{rank} / {ranked.Count}", "against expectation",
                        rank <= ranked.Count / 4.0 ? Up : rank > ranked.Count * 0.75 ? Down : Normal,
                        "The league's clubs, ranked by how far their players' season ratings beat expectation.\nNot the league table: the club playing best relative to its squad is on top."));
            }
            content.Children.Add(tiles);

            // En formdakiler / formdan düşenler
            var withForm = Enumerable.Range(0, page.Rows.Count)
                .Select(i => (i, f: PanelStore.Cell(page.Rows[i], form) ?? "", d: RatingExp(PanelStore.Cell(page.Rows[i], re)) is { } x ? x.rating - x.exp : 0))
                .Where(x => x.f.Length > 0 && (x.f[0] == '■' || x.f[0] == '□')).Select(x => (x.i, sq: x.f.Count(ch => ch == '■'), x.d)).ToList();
            FrameworkElement Chips(string title, IEnumerable<(int i, int sq, double d)> items, Brush color)
            {
                var wp = new WrapPanel { Margin = new Thickness(0, 0, 0, 6) };
                wp.Children.Add(new TextBlock { Text = title, Foreground = Dim, FontSize = 13, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 8, 0), Width = 120 });
                foreach (var x in items)
                {
                    var b = new Button { Style = (Style)Application.Current.FindResource("Ghost"), Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 8, 4) };
                    var tb = new TextBlock();
                    tb.Inlines.Add(new System.Windows.Documents.Run(PanelStore.Cell(page.Rows[x.i], name) + "  "));
                    tb.Inlines.Add(new System.Windows.Documents.Run(new string('■', x.sq) + new string('□', 6 - x.sq)) { Foreground = color, FontFamily = new FontFamily("Segoe UI Symbol"), FontSize = 11 });
                    b.Content = tb;
                    string key = x.i < page.Keys.Count ? page.Keys[x.i] : null;
                    if (key != null && _data.Details.TryGetValue(key, out var playerPage)) b.Click += (s, e) => OpenDetail(playerPage);
                    wp.Children.Add(b);
                }
                return wp;
            }
            var best = withForm.Where(x => x.sq >= 4).OrderByDescending(x => x.sq).ThenByDescending(x => x.d).Take(3).ToList();
            var worst = withForm.Where(x => x.sq <= 2).OrderBy(x => x.sq).ThenBy(x => x.d).Take(3).ToList();
            if (best.Count + worst.Count > 0)
            {
                var card = new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(16, 10, 16, 6), Margin = new Thickness(0, 4, 0, 12) };
                var sp = new StackPanel();
                if (best.Count > 0) sp.Children.Add(Chips("Top form", best, Up));
                if (worst.Count > 0) sp.Children.Add(Chips("Out of form", worst, Down));
                card.Child = sp;
                content.Children.Add(card);
            }

            var trend = TeamTrend(page);
            if (trend != null) content.Children.Add(trend);

            // Kadro, mevkiye göre
            foreach (var groupName in new[] { "Kaleciler", "Defans", "Orta saha", "Hücum", "Diğer" })
            {
                var idx = Enumerable.Range(0, page.Rows.Count).Where(i => PositionGroup(PanelStore.Cell(page.Rows[i], pos)) == groupName)
                    .OrderByDescending(i => LeadingInt(PanelStore.Cell(page.Rows[i], apps))).ToList();
                if (idx.Count == 0) continue;
                var sub = new TableDto
                {
                    Label = groupName, Header = page.Header, Widths = page.Widths, Sortable = true,
                    Rows = idx.Select(i => page.Rows[i]).ToList(),
                    Highlight = idx.Select(i => i < page.Highlight.Count && page.Highlight[i]).ToList(),
                    Keys = idx.Select(i => i < page.Keys.Count ? page.Keys[i] : null).ToList(),
                };
                var title = new TextBlock { FontSize = 15, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 10, 0, 6) };
                title.Inlines.Add(new System.Windows.Documents.Run(PosGroupEn.TryGetValue(groupName, out var groupEn) ? groupEn : groupName));
                title.Inlines.Add(new System.Windows.Documents.Run("  " + idx.Count.ToString(CultureInfo.InvariantCulture)) { FontSize = 12, Foreground = Brush("#6F7486"), FontWeight = FontWeights.Normal });
                content.Children.Add(title);
                var g = Grid(sub, true);
                g.VerticalScrollBarVisibility = ScrollBarVisibility.Disabled;
                g.PreviewMouseWheel += (s, e) => { e.Handled = true; scroll.ScrollToVerticalOffset(scroll.VerticalOffset - e.Delta); };
                content.Children.Add(g);
            }
            return scroll;
        }

        /// <summary>Kadrodaki oyuncuların dönem dönem ortalama farkı (puan − beklenti, maç ağırlıklı): son 6 dönem, çubuk grafik.</summary>
        private FrameworkElement TeamTrend(TableDto page)
        {
            var sums = new Dictionary<string, (double diff, int apps)>();
            List<string> order = null;
            foreach (var key in page.Keys)
            {
                if (key == null || !_data.Details.TryGetValue(key, out var pp) || pp.Header.Length == 0 || pp.Header[0] != "Ay") continue;
                int a = PanelStore.Column(pp, "Maç"), r = PanelStore.Column(pp, "Ayın puanı"), e = PanelStore.Column(pp, "Beklenti");
                if (a < 0 || r < 0 || e < 0) continue;
                if (order == null || pp.Rows.Count > order.Count) order = pp.Rows.Select(x => x[0]).ToList();
                foreach (var row in pp.Rows)
                {
                    int n = LeadingInt(PanelStore.Cell(row, a));
                    double? rat = PanelStore.Number(PanelStore.Cell(row, r)), exp = PanelStore.Number(PanelStore.Cell(row, e));
                    if (n <= 0 || rat == null || exp == null) continue;
                    sums.TryGetValue(row[0], out var s);
                    sums[row[0]] = (s.diff + (rat.Value - exp.Value) * n, s.apps + n);
                }
            }
            if (order == null) return null;
            var pts = order.Where(l => sums.TryGetValue(l, out var s) && s.apps >= 11).Take(6).Reverse().Select(l => (label: l, v: sums[l].diff / sums[l].apps)).ToList();
            if (pts.Count < 2) return null;
            var card = new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(16, 10, 16, 8), Margin = new Thickness(0, 0, 0, 6) };
            var sp = new StackPanel();
            sp.Children.Add(new TextBlock { Text = "Team performance by period", FontSize = 14, FontWeight = FontWeights.SemiBold });
            sp.Children.Add(new TextBlock { Text = "Squad players' ratings in each period against their expectation (green: above, red: below).", Foreground = Dim, FontSize = 12, Margin = new Thickness(0, 2, 0, 6) });
            var canvas = new Canvas { Height = 110 };
            canvas.SizeChanged += (s, e) =>
            {
                canvas.Children.Clear();
                double w = canvas.ActualWidth, h = canvas.ActualHeight, mid = (h - 18) / 2, max = Math.Max(0.10, pts.Max(p => Math.Abs(p.v)));
                if (w < 80) return;
                canvas.Children.Add(new Line { X1 = 0, X2 = w, Y1 = mid, Y2 = mid, Stroke = Brush("#373B48"), StrokeThickness = 1 });
                double slot = w / pts.Count, bar = Math.Min(46, slot * 0.5);
                for (int i = 0; i < pts.Count; i++)
                {
                    double bh = Math.Max(2, Math.Abs(pts[i].v) / max * (mid - 14)), x = slot * i + (slot - bar) / 2;
                    var rect = new Rectangle { Width = bar, Height = bh, Fill = pts[i].v >= 0 ? Up : Down, RadiusX = 3, RadiusY = 3, ToolTip = $"{En.T(pts[i].label)}: {(pts[i].v >= 0 ? "+" : "−")}{F2(Math.Abs(pts[i].v))}" };
                    Canvas.SetLeft(rect, x); Canvas.SetTop(rect, pts[i].v >= 0 ? mid - bh : mid); canvas.Children.Add(rect);
                    var val = new TextBlock { Text = (pts[i].v >= 0 ? "+" : "−") + F2(Math.Abs(pts[i].v)), FontSize = 11, Foreground = pts[i].v >= 0 ? Up : Down };
                    val.Measure(new Size(double.PositiveInfinity, double.PositiveInfinity));
                    Canvas.SetLeft(val, x + bar / 2 - val.DesiredSize.Width / 2); Canvas.SetTop(val, pts[i].v >= 0 ? mid - bh - 15 : mid + bh + 1); canvas.Children.Add(val);
                    var lbl = new TextBlock { Text = En.T(pts[i].label), FontSize = 11, Foreground = Dim };
                    lbl.Measure(new Size(double.PositiveInfinity, double.PositiveInfinity));
                    Canvas.SetLeft(lbl, x + bar / 2 - lbl.DesiredSize.Width / 2); Canvas.SetTop(lbl, h - 15); canvas.Children.Add(lbl);
                }
            };
            sp.Children.Add(canvas);
            card.Child = sp;
            return card;
        }

        // ── Karşılaştırma ────────────────────────────────────────────────

        private sealed class Facts
        {
            public string Head; public List<(string label, string value)> Pairs = new();
            public string Get(Func<string, bool> pick) => Pairs.FirstOrDefault(p => pick(p.label)).value;
        }

        private static Facts FactsOf(TableDto page)
        {
            var f = new Facts();
            var lines = (page.Note ?? "").Split('\n').Select(l => l.TrimEnd()).Where(l => l.Trim().Length > 0 && !l.StartsWith("Aylık form")).ToList();
            if (lines.Count > 0) f.Head = lines[0];
            foreach (var line in lines.Skip(1))
                foreach (var seg in line.Split(new[] { "   ·   " }, StringSplitOptions.RemoveEmptyEntries))
                {
                    string s = seg.Trim();
                    int c = s.IndexOf(": ", StringComparison.Ordinal);
                    f.Pairs.Add(c > 0 && c < 40 ? (s.Substring(0, c), s.Substring(c + 2).Trim()) : ("", s));
                }
            return f;
        }

        private static string ShortStat(string v)
        {
            var m = Regex.Match(v ?? "", @"(\d+) maç.*?ortalama puan (\d+[.,]\d+) \(beklenti (\d+[.,]\d+)\)");
            return m.Success ? $"{m.Groups[1].Value} apps · {m.Groups[2].Value.Replace(',', '.')} (exp. {m.Groups[3].Value.Replace(',', '.')})" : string.IsNullOrEmpty(v) ? "-" : v;
        }

        private static Brush StatColor(string v)
        {
            var m = Regex.Match(v ?? "", @"ortalama puan (\d+[.,]\d+) \(beklenti (\d+[.,]\d+)\)");
            if (!m.Success) return Normal;
            double d = (PanelStore.Number(m.Groups[1].Value) ?? 0) - (PanelStore.Number(m.Groups[2].Value) ?? 0);
            return d > 0.08 ? Up : d < -0.08 ? Down : Normal;
        }

        private static SortedDictionary<int, (int apps, double sum, int net)> SeasonTotals(TableDto page)
        {
            var seasons = new SortedDictionary<int, (int apps, double sum, int net)>();
            int a = PanelStore.Column(page, "Maç"), r = PanelStore.Column(page, "Ayın puanı"), k = PanelStore.Column(page, "Karar");
            if (a < 0 || r < 0 || k < 0) return seasons;
            foreach (var row in page.Rows)
            {
                if (PanelStore.SeasonStart(row[0]) is not int y) continue;
                seasons.TryGetValue(y, out var s);
                int n = LeadingInt(PanelStore.Cell(row, a));
                double? rat = PanelStore.Number(PanelStore.Cell(row, r));
                if (n > 0 && rat != null && rat >= 3) { s.apps += n; s.sum += rat.Value * n; }
                s.net += PanelStore.Decision(PanelStore.Cell(row, k));
                seasons[y] = s;
            }
            return seasons;
        }

        /// <summary>Dönem etiketinin sırası (yıl × 12 + ay; "Ağu–Eki 2026" için son ay).</summary>
        private static int PeriodKey(string label)
        {
            var m = Regex.Match(label ?? "", @"^(?:\S+–)?(\S+)\s+(\d{4})$");
            if (!m.Success) return 0;
            int month = Array.FindIndex(MonthPrefix, p => m.Groups[1].Value.StartsWith(p, StringComparison.Ordinal)) + 1;
            return int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture) * 12 + month;
        }

        private static readonly Brush LineA = Brush("#6FB3E8"), LineB = Brush("#F0C060");

        /// <summary>İki oyuncu yan yana: özet satırları, sezon sezon, ve dönem dönem "puan − beklenti" grafiği.</summary>
        private FrameworkElement ComparePage(TableDto a, TableDto b)
        {
            var scroll = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
            var content = new StackPanel { Margin = new Thickness(0, 0, 8, 0) };
            scroll.Content = content;
            Facts fa = FactsOf(a), fb = FactsOf(b);

            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(190) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            int row = 0;
            void Row(string label, FrameworkElement left, FrameworkElement right, bool line = true)
            {
                grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
                if (line && row > 0)
                {
                    var sep = new Border { Height = 1, Background = Ui.Line, VerticalAlignment = VerticalAlignment.Top };
                    System.Windows.Controls.Grid.SetRow(sep, row); System.Windows.Controls.Grid.SetColumnSpan(sep, 3); grid.Children.Add(sep);
                }
                var l = new TextBlock { Text = label, Foreground = Dim, FontSize = 13.5, Margin = new Thickness(0, 9, 12, 9), TextWrapping = TextWrapping.Wrap };
                System.Windows.Controls.Grid.SetRow(l, row); grid.Children.Add(l);
                System.Windows.Controls.Grid.SetRow(left, row); System.Windows.Controls.Grid.SetColumn(left, 1); grid.Children.Add(left);
                System.Windows.Controls.Grid.SetRow(right, row); System.Windows.Controls.Grid.SetColumn(right, 2); grid.Children.Add(right);
                row++;
            }
            // Metin gösterimde çevrilir; renk ham (Türkçe) değerden.
            TextBlock Val(string text, Brush color = null) => new TextBlock
            {
                Text = string.IsNullOrEmpty(text) ? "-" : En.T(text), Foreground = color ?? Ui.CellColor(text), FontSize = 14, Margin = new Thickness(0, 9, 14, 9), TextWrapping = TextWrapping.Wrap,
                FontFamily = new FontFamily("Segoe UI, Segoe UI Symbol"),
            };
            FrameworkElement Name(TableDto p, Brush color)
            {
                var sp = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 6, 14, 8) };
                sp.Children.Add(new Rectangle { Width = 14, Height = 4, Fill = color, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 8, 0), RadiusX = 2, RadiusY = 2 });
                var link = new Button { Style = (Style)Application.Current.FindResource("Link"), Content = p.Label, FontSize = 16, FontWeight = FontWeights.SemiBold, ToolTip = "Open the player's page" };
                link.Click += (s, e) => OpenDetail(p);
                sp.Children.Add(link);
                return sp;
            }
            string Strip(string v) => string.IsNullOrEmpty(v) ? v : Regex.Replace(v, @"\s*\(son .*?\)\s*$", "");
            Row("", Name(a, LineA), Name(b, LineB), false);
            Row("Team · age · position", Val(fa.Head, Normal), Val(fb.Head, Normal));
            string la = fa.Get(l => l.StartsWith("Lig (")), lb = fb.Get(l => l.StartsWith("Lig ("));
            Row("League (this season)", Val(ShortStat(la), StatColor(la)), Val(ShortStat(lb), StatColor(lb)));
            var ea = fa.Pairs.FirstOrDefault(p => p.label.StartsWith("Avrupa")); var eb = fb.Pairs.FirstOrDefault(p => p.label.StartsWith("Avrupa"));
            if (ea.label != null || eb.label != null)
            {
                string Cup((string label, string value) e) => e.label == null ? "-" : (Regex.Match(e.label, @"\(([^)]+)\)") is { Success: true } m ? CupEn(m.Groups[1].Value) + ": " : "") + ShortStat(Regex.Replace(e.value, @" · [■□].*$", ""));
                Row("Europe", Val(Cup(ea), ea.label == null ? Dim : StatColor(ea.value)), Val(Cup(eb), eb.label == null ? Dim : StatColor(eb.value)));
            }
            Row("Recent form", Val(Strip(fa.Get(l => l == "Son form"))), Val(Strip(fb.Get(l => l == "Son form"))));
            Row("Season growth", Val(fa.Get(l => l == "Sezon gelişimi")), Val(fb.Get(l => l == "Sezon gelişimi")));
            Row("This period", Val(fa.Get(l => l == "Bu ay")), Val(fb.Get(l => l == "Bu ay")));
            Row("Outlook", Val(fa.Get(l => l == "Gidişat")), Val(fb.Get(l => l == "Gidişat")));
            var sa = SeasonTotals(a); var sb = SeasonTotals(b);
            foreach (int y in sa.Keys.Union(sb.Keys).OrderByDescending(y => y).Take(3))
            {
                string S(SortedDictionary<int, (int apps, double sum, int net)> d) => !d.TryGetValue(y, out var s) ? "-"
                    : (s.apps > 0 ? $"{s.apps} apps · {F2(s.sum / s.apps)} · " : "") + GrowthWord(s.net);
                Row($"{y}/{(y + 1) % 100:00} season", Val(S(sa)), Val(S(sb)));
            }
            content.Children.Add(new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(20, 8, 20, 8), Margin = new Thickness(0, 0, 0, 14), Child = grid });

            // Grafik: dönem dönem puan − beklenti
            List<(int key, string label, double v)> Series(TableDto p)
            {
                int r = PanelStore.Column(p, "Ayın puanı"), e = PanelStore.Column(p, "Beklenti");
                var list = new List<(int, string, double)>();
                if (r < 0 || e < 0) return list;
                foreach (var hr in p.Rows)
                {
                    double? rat = PanelStore.Number(PanelStore.Cell(hr, r)), exp = PanelStore.Number(PanelStore.Cell(hr, e));
                    int key = PeriodKey(hr[0]);
                    if (key > 0 && rat != null && rat >= 3 && exp != null) list.Add((key, hr[0], rat.Value - exp.Value));
                }
                return list;
            }
            var pa = Series(a); var pb = Series(b);
            var keys = pa.Select(x => (x.key, x.label)).Union(pb.Select(x => (x.key, x.label))).GroupBy(x => x.key).Select(g => g.First()).OrderBy(x => x.key).ToList();
            if (keys.Count > 14) keys = keys.Skip(keys.Count - 14).ToList();
            if (keys.Count >= 2)
            {
                content.Children.Add(new TextBlock { Text = "Performance by period (rating − expectation)", FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 0, 2) });
                content.Children.Add(new TextBlock { Text = "Above the zero line: played better than expected in that period. Each player is compared against their own expectation.", Foreground = Dim, FontSize = 12.5, Margin = new Thickness(0, 0, 0, 8), TextWrapping = TextWrapping.Wrap });
                var card = new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(14, 12, 18, 10), Height = 250 };
                var canvas = new Canvas();
                card.Child = canvas;
                canvas.SizeChanged += (s, e2) =>
                {
                    canvas.Children.Clear();
                    double w = canvas.ActualWidth, h = canvas.ActualHeight;
                    if (w < 80 || h < 60) return;
                    double max = Math.Max(0.30, pa.Concat(pb).Where(x => keys.Any(k => k.key == x.key)).Select(x => Math.Abs(x.v)).DefaultIfEmpty(0.3).Max() + 0.05);
                    double left = 44, right = 20, top = 22, bottom = 24, plotW = w - left - right, plotH = h - top - bottom;
                    double X(int i) => left + plotW * i / (keys.Count - 1);
                    double Y(double v) => top + plotH * (1 - (v + max) / (2 * max));
                    foreach (double gv in new[] { max, max / 2, 0, -max / 2, -max })
                    {
                        canvas.Children.Add(new Line { X1 = left, X2 = w - right + 8, Y1 = Y(gv), Y2 = Y(gv), Stroke = Brush(gv == 0 ? "#585D6E" : "#262A35"), StrokeThickness = 1 });
                        var tb = new TextBlock { Text = (gv > 0 ? "+" : gv < 0 ? "−" : "") + F2(Math.Abs(gv)), FontSize = 11, Foreground = Dim };
                        Canvas.SetLeft(tb, 0); Canvas.SetTop(tb, Y(gv) - 8); canvas.Children.Add(tb);
                    }
                    void Draw(List<(int key, string label, double v)> pts, Brush color, string name)
                    {
                        var line = new Polyline { Stroke = color, StrokeThickness = 2.5, StrokeLineJoin = PenLineJoin.Round };
                        for (int i = 0; i < keys.Count; i++)
                        {
                            var hit = pts.Where(x => x.key == keys[i].key).ToList();
                            if (hit.Count == 0) continue;
                            double v = hit[0].v;
                            line.Points.Add(new Point(X(i), Y(v)));
                            var dot = new Ellipse { Width = 8, Height = 8, Fill = color, Stroke = Brush("#1A1D26"), StrokeThickness = 1.5, ToolTip = $"{name} · {En.T(keys[i].label)}: {(v >= 0 ? "+" : "−")}{F2(Math.Abs(v))}" };
                            Canvas.SetLeft(dot, X(i) - 4); Canvas.SetTop(dot, Y(v) - 4); canvas.Children.Add(dot);
                        }
                        canvas.Children.Insert(0, line);
                    }
                    Draw(pa, LineA, a.Label); Draw(pb, LineB, b.Label);
                    double spacing = plotW / (keys.Count - 1);
                    int step = Math.Max(1, (int)Math.Ceiling(70 / Math.Max(1, spacing)));
                    for (int i = 0; i < keys.Count; i++)
                    {
                        if (i % step != 0 && i != keys.Count - 1) continue;
                        var lbl = new TextBlock { Text = ShortPeriod(keys[i].label), FontSize = 11, Foreground = Dim };
                        lbl.Measure(new Size(double.PositiveInfinity, double.PositiveInfinity));
                        Canvas.SetLeft(lbl, Math.Max(left - 6, Math.Min(X(i) - lbl.DesiredSize.Width / 2, w - lbl.DesiredSize.Width))); Canvas.SetTop(lbl, h - bottom + 6); canvas.Children.Add(lbl);
                    }
                    var legend = new StackPanel { Orientation = Orientation.Horizontal };
                    foreach (var (name, color) in new[] { (a.Label, LineA), (b.Label, LineB) })
                    {
                        legend.Children.Add(new Rectangle { Width = 16, Height = 3, Fill = color, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 6, 0) });
                        legend.Children.Add(new TextBlock { Text = name, FontSize = 11.5, Foreground = Dim, Margin = new Thickness(0, 0, 16, 0) });
                    }
                    Canvas.SetLeft(legend, left); Canvas.SetTop(legend, -4); canvas.Children.Add(legend);
                };
                content.Children.Add(card);
            }
            return scroll;
        }

        // ── Oyuncu sayfası ───────────────────────────────────────────────

        private static string Level(double d, bool europe) =>
            europe ? (d > 0.30 ? "very well" : d > 0.08 ? "well" : d >= -0.08 ? "as expected" : d >= -0.30 ? "poorly" : "very poorly")
                   : (d > 0.30 ? "far above expectation" : d > 0.15 ? "clearly above expectation" : d > 0.08 ? "slightly above expectation"
                      : d >= -0.08 ? "as expected" : d >= -0.15 ? "slightly below expectation" : d >= -0.30 ? "clearly below expectation" : "far below expectation");

        /// <summary>Oyuncu sayfasının üstü: tek cümlelik özet, kutular (lig, Avrupa, son form, sezon gelişimi, bu dönem, gidişat), kalan satırlar.</summary>
        private static FrameworkElement PlayerTop(List<string> lines)
        {
            var pairs = new List<(string label, string value)>();
            foreach (var line in lines)
                foreach (var seg in line.Split(new[] { "   ·   " }, StringSplitOptions.RemoveEmptyEntries))
                {
                    string s = seg.Trim();
                    int c = s.IndexOf(": ", StringComparison.Ordinal);
                    pairs.Add(c > 0 && c < 40 ? (s.Substring(0, c), s.Substring(c + 2).Trim()) : ("", s));
                }
            string Val(Func<string, bool> pick) => pairs.FirstOrDefault(p => pick(p.label)).value;
            string lig = Val(l => l.StartsWith("Lig (")), formV = Val(l => l == "Son form"), growthV = Val(l => l == "Sezon gelişimi"),
                   monthV = Val(l => l == "Bu ay"), trendV = Val(l => l == "Gidişat");
            var eu = pairs.FirstOrDefault(p => p.label.StartsWith("Avrupa"));
            static (int apps, double rating, double exp)? Parse(string v)
            {
                var m = Regex.Match(v ?? "", @"(\d+) maç.*?ortalama puan (\d+[.,]\d+) \(beklenti (\d+[.,]\d+)\)");
                if (!m.Success) return null;
                double? r = PanelStore.Number(m.Groups[2].Value), e = PanelStore.Number(m.Groups[3].Value);
                return r != null && e != null ? (int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture), r.Value, e.Value) : null;
            }
            var L = Parse(lig); var E = eu.label != null ? Parse(eu.value) : null;
            string cup = eu.label != null && Regex.Match(eu.label, @"\(([^)]+)\)") is { Success: true } cm ? cm.Groups[1].Value : null;
            int ups = (growthV ?? "").Count(ch => ch == '▲'), downs = (growthV ?? "").Count(ch => ch == '▼');

            var content = new StackPanel();
            // Tek cümle
            var parts = new List<string>();
            if (L != null) parts.Add(Level(L.Value.rating - L.Value.exp, false) + " in the league");
            if (E != null && E.Value.apps >= 3) parts.Add(Level(E.Value.rating - E.Value.exp, true) + (cup != null ? " in the " + CupEn(cup) : " in Europe"));
            string growthSentence = ups >= 4 ? "Made a big leap." : ups == 3 ? "Showed strong growth." : ups == 2 ? "Improved." : ups == 1 ? "Improved slightly."
                : downs >= 4 ? "Declined sharply." : downs == 3 ? "Declined clearly." : downs == 2 ? "Declined." : downs == 1 ? "Declined slightly." : "No change this season.";
            string sentence = parts.Count > 0 ? $"This season: playing {string.Join(" and ", parts)}. {growthSentence}" : "Not enough league matches yet this season to judge.";
            content.Children.Add(new Border
            {
                Background = ups > 0 ? UpTint : downs > 0 ? DownTint : Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(16, 10, 16, 11), Margin = new Thickness(0, 0, 0, 10),
                Child = new TextBlock { Text = sentence, FontSize = 14.5, Foreground = ups > 0 ? Up : downs > 0 ? Down : Normal, TextWrapping = TextWrapping.Wrap },
            });

            // Kutular
            var tiles = new WrapPanel();
            if (L != null)
            {
                double d = L.Value.rating - L.Value.exp;
                tiles.Children.Add(Tile("League", $"{L.Value.apps} apps · {F2(L.Value.rating)}", $"expected {F2(L.Value.exp)}", d > 0.08 ? Up : d < -0.08 ? Down : Normal,
                    "This season's league matches and average rating; below it, the expected rating for the player's level"));
            }
            else tiles.Children.Add(Tile("League", "-", "no league matches this season"));
            if (E != null)
            {
                double d = E.Value.rating - E.Value.exp;
                tiles.Children.Add(Tile(cup != null ? CupEn(cup) : "Europe", $"{E.Value.apps} apps · {F2(E.Value.rating)}", $"expected {F2(E.Value.exp)}", d > 0.08 ? Up : d < -0.08 ? Down : Normal,
                    "This season's European matches and average rating"));
            }
            if (!string.IsNullOrEmpty(formV))
            {
                // Metin çevrildikten sonra bölünür (alt satır: "son 5 maç ..." → "last 5 apps ..."); renk ham değerden.
                string formEn = En.T(formV);
                var fm = Regex.Match(formEn, @"^([■□]+)\s*([^(]*)(\((.*)\))?");
                string big = fm.Success ? $"{fm.Groups[1].Value} {fm.Groups[2].Value.Trim()}" : formEn, sub = fm.Success && fm.Groups[4].Success ? fm.Groups[4].Value : null;
                tiles.Children.Add(Tile("Recent form", big, sub, Ui.CellColor(formV), "Recent matches against expectation: the more ■, the better"));
            }
            if (!string.IsNullOrEmpty(growthV))
            {
                var gm = Regex.Match(En.T(growthV), @"^([^(]*)(\((.*)\))?");
                tiles.Children.Add(Tile("Season growth", gm.Groups[1].Value.Trim(), gm.Groups[3].Success ? gm.Groups[3].Value : null, Ui.CellColor(growthV),
                    "FMDY's total change this season (the game's own development not included)"));
            }
            if (!string.IsNullOrEmpty(monthV)) tiles.Children.Add(Tile("This period", En.T(monthV), null, Ui.CellColor(monthV), "The decision in the last update"));
            if (!string.IsNullOrEmpty(trendV)) tiles.Children.Add(Tile("Outlook", En.T(trendV), null, Ui.CellColor(trendV), "How close the player is to a rise or a drop in the next update"));
            content.Children.Add(tiles);

            // Kalan satırlar (sakatlık, milli turnuvalar, uyarılar)
            var rest = pairs.Where(p => !(p.label.StartsWith("Lig (") || p.label == "Son form" || p.label == "Sezon gelişimi" || p.label == "Bu ay" || p.label == "Gidişat" || p.label.StartsWith("Avrupa")))
                            .Select(p => p.label.Length > 0 ? $"{p.label}: {p.value}" : p.value).ToList();
            if (rest.Count > 0) content.Children.Add(Summary(rest));
            else content.Children.Add(new Border { Height = 6 });
            return content;
        }

        private static readonly string[] MonthPrefix = { "Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara" };

        /// <summary>Dönem etiketinden ("Eylül 2026", "Ağu–Eki 2026") sezon başlangıç yılı.</summary>
        private static int? SeasonOf(string label)
        {
            var m = Regex.Match(label ?? "", @"^(?:\S+–)?(\S+)\s+(\d{4})$");
            if (!m.Success) return null;
            int month = Array.FindIndex(MonthPrefix, p => m.Groups[1].Value.StartsWith(p, StringComparison.Ordinal)) + 1;
            if (month == 0) return null;
            int year = int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture);
            return month >= 7 ? year : year - 1;
        }

        /// <summary>Kayıtlı dönemlerden sezon sezon özet (maç, puan, gelişim); en az iki sezon varsa.</summary>
        private FrameworkElement PastSeasons(TableDto page, ScrollViewer scroll)
        {
            int a = PanelStore.Column(page, "Maç"), r = PanelStore.Column(page, "Ayın puanı"), k = PanelStore.Column(page, "Karar");
            if (a < 0 || r < 0 || k < 0) return null;
            var seasons = new SortedDictionary<int, (int apps, double sum, int net)>();
            foreach (var row in page.Rows)
            {
                if (SeasonOf(row[0]) is not int y) continue;
                seasons.TryGetValue(y, out var s);
                int n = LeadingInt(PanelStore.Cell(row, a));
                double? rat = PanelStore.Number(PanelStore.Cell(row, r));
                if (n > 0 && rat != null) { s.apps += n; s.sum += rat.Value * n; }
                string dec = PanelStore.Cell(row, k) ?? "";
                s.net += PanelStore.Decision(dec);
                seasons[y] = s;
            }
            if (seasons.Count < 2) return null;
            var t = new TableDto { Label = "Sezonlar", Header = new[] { "Sezon", "Maç", "Puan", "Gelişim" }, Widths = new[] { 12f, 8f, 8f, 30f }, Sortable = false };
            foreach (var kv in seasons.Reverse())
                t.Rows.Add(new[] { $"{kv.Key}/{(kv.Key + 1) % 100:00}", kv.Value.apps > 0 ? kv.Value.apps.ToString(CultureInfo.InvariantCulture) : "-",
                                   kv.Value.apps > 0 ? F2(kv.Value.sum / kv.Value.apps) : "-", GrowthWord(kv.Value.net) });
            var sp = new StackPanel();
            sp.Children.Add(new TextBlock { Text = "Season by season", FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 18, 0, 2) });
            sp.Children.Add(new TextBlock { Text = "Recorded periods totalled by season (the earliest season may be incomplete).", Foreground = Dim, FontSize = 12.5, Margin = new Thickness(0, 0, 0, 8) });
            var g = Grid(t, false);
            g.VerticalScrollBarVisibility = ScrollBarVisibility.Disabled;
            g.MaxWidth = 620; g.HorizontalAlignment = HorizontalAlignment.Left;
            g.PreviewMouseWheel += (s, e) => { e.Handled = true; scroll.ScrollToVerticalOffset(scroll.VerticalOffset - e.Delta); };
            sp.Children.Add(g);
            return sp;
        }
    }
}
