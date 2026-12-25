using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;

namespace DynamicAbility.App
{
    /// <summary>
    /// Ligler ekranı (kullanıcı, Haziran 2027: "exe'yi veriyle dolduralım, Ctrl+F9'daki şeyler burada olsun, daha ayrıntılı";
    /// "daha profesyonel, anlaşılır olsun"): kariyer ve lig seçimi, eklentinin panel sekmeleri (tablo), arama (bu lig / bütün ligler),
    /// "Nasıl okunur?" açıklaması, satıra tıklayınca takım/oyuncu sayfası, oyuncu sayfasında aylık puan/beklenti grafiği.
    /// Oyun kapalıyken de çalışır (panel-*.json dosyalarını okur).
    /// </summary>
    internal sealed partial class LeaguesView : UserControl
    {
        private sealed class CareerItem
        {
            public string Key, Display;
            public override string ToString() => Display;
        }

        private readonly ComboBox _career = new() { Width = 190 };
        private readonly ComboBox _league = new() { Width = 290 };
        private readonly TextBox _search = new() { Width = 280, Padding = new Thickness(26, 6, 8, 6), ToolTip = "Filters this list as you type; press Enter to search all leagues (Ctrl+F)" };
        private readonly TextBlock _searchPlaceholder = new() { Text = "Search player or team…", Foreground = Brush("#6F7486"), IsHitTestVisible = false, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(34, 0, 0, 0) };
        private readonly Border _legend = new() { Visibility = Visibility.Collapsed, Background = Brush("#15181F"), CornerRadius = new CornerRadius(10), Padding = new Thickness(20, 16, 20, 10), Margin = new Thickness(0, 0, 0, 12) };
        private readonly TextBlock _subtitle = new() { FontSize = 15, VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap };
        private readonly Border _notice = new() { CornerRadius = new CornerRadius(10), Padding = new Thickness(10, 2, 10, 3), Background = Brush("#3A3322"), Margin = new Thickness(12, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center, Visibility = Visibility.Collapsed };
        private readonly WrapPanel _tiles = new() { Margin = new Thickness(0, 10, 0, 4) };
        private readonly Border _searchBar = new() { Visibility = Visibility.Collapsed, Background = Brush("#2A2340"), CornerRadius = new CornerRadius(8), Padding = new Thickness(14, 8, 14, 8), Margin = new Thickness(0, 4, 0, 8) };
        private readonly TextBlock _searchInfo = new() { VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap };
        private readonly TabControl _tabs = new() { Background = Brushes.Transparent, BorderThickness = new Thickness(0), Padding = new Thickness(0) };
        private readonly DockPanel _detail = new() { Visibility = Visibility.Collapsed };
        private readonly StackPanel _empty = new() { Margin = new Thickness(0, 40, 0, 0), HorizontalAlignment = HorizontalAlignment.Center, Visibility = Visibility.Collapsed };
        private readonly TextBlock _emptyText = new() { Foreground = Brush("#A3A8B8"), FontSize = 15, TextWrapping = TextWrapping.Wrap, TextAlignment = TextAlignment.Center, MaxWidth = 520 };
        private readonly Stack<TableDto> _stack = new();
        private PanelDto _data;
        private PanelFile _file;
        private DateTime _loadedStamp;
        private bool _suppress;
        private TableDto _shown;

        private static readonly Brush Up = Ui.Up, Down = Ui.Down, Normal = Ui.Normal, Dim = Ui.Dim;
        private static readonly CompareInfo Cmp = CultureInfo.InvariantCulture.CompareInfo;

        private static readonly Dictionary<string, string> TileHelp = new()
        {
            ["Bu ay güçlenen"] = "Players who improved in the last update",
            ["Bu ay gerileyen"] = "Players who declined in the last update",
            ["Bu dönem güçlenen"] = "Players who improved in the last update",
            ["Bu dönem gerileyen"] = "Players who declined in the last update",
            ["Sezonda gelişen"] = "Players with a net gain from FMDY this season",
            ["Sezonda gerileyen"] = "Players with a net loss from FMDY this season",
            ["Oyuncu"] = "Number of players tracked",
        };

        private static readonly Dictionary<string, string> HeaderHelp = new()
        {
            ["Puan / beklenti"] = "Average league match rating / expected rating for the player's level and position",
            ["Son form"] = "Recent matches against expectation: the more ■, the better",
            ["Sezon gelişimi"] = "FMDY's total change this season (the game's own development not included)",
            ["Bu ay"] = "Last update: ▲ improved / ▼ declined",
            ["Lig"] = "The player's or club's league",
            ["Form"] = "That period's matches, against expectation",
            ["Değişim"] = "That period's update: ▲ improved / ▼ declined",
            ["Beklenti"] = "Expected rating for the player's level and position",
            ["Ayın puanı"] = "Average rating of that period's league matches only",
            ["Ayın formu"] = "That period's matches only, against expectation",
            ["Son maçlar (karar)"] = "The form behind the decision: the last ~10 matches up to then (recent matches weigh more).\nA single poor or good period changes it only a little.",
            ["Karar"] = "FMDY's decision in the update at the end of that period",
            ["Neden"] = "Short reason for the decision",
        };

        // Süzgeçler (yalnızca Ligler sayfasında, listelerde): mevki, yaş, yalnızca değişenler.
        // Görünen adlar İngilizce; eşleştirme PositionGroup'un Türkçe grup adlarıyla (sıra numarasına göre).
        private static readonly string[] PosGroups = { null, "Kaleciler", "Defans", "Orta saha", "Hücum" };
        private readonly ComboBox _fPos = new() { Width = 120, ItemsSource = new[] { "All", "Goalkeepers", "Defenders", "Midfielders", "Attackers" }, SelectedIndex = 0 };
        private readonly ComboBox _fAge = new() { Width = 120, ItemsSource = new[] { "All", "21 and under", "22–25", "26–29", "30 and over" }, SelectedIndex = 0 };
        private readonly CheckBox _fChanged = new() { Content = "Changed only", Margin = new Thickness(0, 4, 0, 0), ToolTip = "Players who improved or declined this season" };
        private readonly Button _fClear = new() { Content = "Clear filters", Visibility = Visibility.Collapsed, VerticalAlignment = VerticalAlignment.Bottom, Margin = new Thickness(0, 0, 0, 6) };
        private readonly System.Runtime.CompilerServices.ConditionalWeakTable<DataGrid, TableDto> _tableOf = new();
        private bool FiltersOn => !_report && (_fPos.SelectedIndex > 0 || _fAge.SelectedIndex > 0 || _fChanged.IsChecked == true);

        private TableDto _compareA; // karşılaştırma için seçilen oyuncunun sayfası
        private readonly Dictionary<TableDto, (TableDto a, TableDto b)> _compares = new();

        private readonly bool _report; // "Sezon raporu" sayfası: lig yerine sezon seçilir, veri PanelStore.BuildReport

        public LeaguesView(bool report = false)
        {
            _report = report;
            // Araç çubuğu: kariyer, lig, arama, "Nasıl okunur?"
            var bar = new DockPanel();
            var legendBtn = new Button { Style = (Style)Application.Current.FindResource("Ghost"), Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0), VerticalAlignment = VerticalAlignment.Bottom };
            legendBtn.Content = IconText("", "How to read this?");
            System.Windows.Automation.AutomationProperties.SetName(legendBtn, "How to read this?");
            legendBtn.ToolTip = "What the form and growth marks mean";
            legendBtn.Click += (s, e) => _legend.Visibility = _legend.Visibility == Visibility.Visible ? Visibility.Collapsed : Visibility.Visible;
            DockPanel.SetDock(legendBtn, Dock.Right);
            bar.Children.Add(legendBtn);
            var left = new WrapPanel();
            left.Children.Add(Field("Career", _career));
            left.Children.Add(Field(_report ? "Season" : "League", _league));
            // Lig/sezon adları ("Tüm ligler", "Milli turnuvalar", "2026/27 (bu sezon)") gösterimde çevrilir; seçim nesnesi değişmez.
            var leagueItem = new DataTemplate();
            var leagueText = new FrameworkElementFactory(typeof(TextBlock));
            leagueText.SetBinding(TextBlock.TextProperty, new Binding(".") { Converter = EnTextConverter.Instance });
            leagueItem.VisualTree = leagueText;
            _league.ItemTemplate = leagueItem;
            var searchBox = new Grid();
            searchBox.Children.Add(_search);
            searchBox.Children.Add(new TextBlock { Text = "", FontFamily = (FontFamily)Application.Current.FindResource("Icons"), Foreground = Dim, FontSize = 14, IsHitTestVisible = false, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(11, 0, 0, 0) });
            searchBox.Children.Add(_searchPlaceholder);
            left.Children.Add(Field("Search", searchBox));
            if (!_report)
            {
                left.Children.Add(Field("Position", _fPos));
                left.Children.Add(Field("Age", _fAge));
                left.Children.Add(Field(" ", _fChanged));
                _fClear.Style = (Style)Application.Current.FindResource("Link");
                left.Children.Add(_fClear);
                _fPos.SelectionChanged += (s, e) => ApplySearch();
                _fAge.SelectionChanged += (s, e) => ApplySearch();
                _fChanged.Click += (s, e) => ApplySearch();
                _fClear.Click += (s, e) => { _fPos.SelectedIndex = 0; _fAge.SelectedIndex = 0; _fChanged.IsChecked = false; ApplySearch(); };
            }
            bar.Children.Add(left);
            var toolbar = new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(18, 12, 18, 14), Margin = new Thickness(0, 0, 0, 12), Child = bar };

            _legend.Child = Ui.Legend();

            _career.SelectionChanged += (s, e) => { if (!_suppress) FillLeagues(null); };
            // Kullanıcı (02.12.2026): "burda yeni kariyer görünmüyor" — liste yalnızca ilk açılışta kuruluyordu; uygulama açıkken
            // başlayan kariyer ("bos test") listeye girmiyordu. Liste açılırken ve periyodik yenilemede yeniden kurulur.
            _career.DropDownOpened += (s, e) => RefreshCareers();
            _league.DropDownOpened += (s, e) => RefreshLeagues();
            _league.SelectionChanged += (s, e) => { if (!_suppress) Reload(false); };
            _search.TextChanged += (s, e) =>
            {
                _searchPlaceholder.Visibility = _search.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
                // Sayfa açıkken yazmaya başlanırsa listeye dön (arama listelerde yapılır; sayfalar süzülmez).
                if (_search.IsKeyboardFocused && _search.Text.Trim().Length > 0 && _detail.Visibility == Visibility.Visible)
                {
                    _stack.Clear(); _shown = null;
                    _detail.Visibility = Visibility.Collapsed; _tabs.Visibility = Visibility.Visible; _tiles.Visibility = Visibility.Visible;
                }
                ApplySearch();
            };
            _search.KeyDown += (s, e) =>
            {
                if (e.Key == Key.Enter) { SearchAll(); e.Handled = true; }
                else if (e.Key == Key.Escape) { _search.Text = ""; e.Handled = true; }
            };

            var all = new Button { Style = (Style)Application.Current.FindResource("Link"), Content = "Search all leagues ›", Margin = new Thickness(14, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
            all.Click += (s, e) => SearchAll();
            var sb = new DockPanel();
            DockPanel.SetDock(all, Dock.Right);
            sb.Children.Add(all);
            sb.Children.Add(_searchInfo);
            _searchBar.Child = sb;

            var info = new StackPanel { Orientation = Orientation.Horizontal };
            info.Children.Add(_subtitle);
            _notice.Child = new TextBlock { Text = "Preview", FontSize = 12, Foreground = Ui.Warn };
            info.Children.Add(_notice);

            _tabs.SelectionChanged += (s, e) => { if (e.Source == _tabs) { PaintTabHeaders(); UpdateSearchInfo(); } };
            // İzleme listesi değişince "Tüm ligler"deki "İzlediklerim" sekmesi bir sonraki yenilemede yeniden kurulur.
            WatchList.Changed += () => { if (_file != null && _file.All) _loadedStamp = DateTime.MinValue; };

            _empty.Children.Add(new TextBlock { Text = "", FontFamily = (FontFamily)Application.Current.FindResource("Icons"), FontSize = 40, Foreground = Brush("#4A4E5E"), HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 0, 0, 12) });
            _empty.Children.Add(_emptyText);

            var root = new DockPanel();
            var head = new StackPanel();
            head.Children.Add(toolbar);
            head.Children.Add(_legend);
            head.Children.Add(info);
            head.Children.Add(_tiles);
            head.Children.Add(_searchBar);
            DockPanel.SetDock(head, Dock.Top);
            root.Children.Add(head);
            var body = new Grid();
            body.Children.Add(_tabs);
            body.Children.Add(_detail);
            body.Children.Add(_empty);
            root.Children.Add(body);
            Content = root;
        }

        private static FrameworkElement Field(string label, FrameworkElement control)
        {
            var sp = new StackPanel { Margin = new Thickness(0, 0, 14, 0) };
            sp.Children.Add(new TextBlock { Text = label, Foreground = Dim, FontSize = 12, Margin = new Thickness(2, 0, 0, 4) });
            sp.Children.Add(control);
            return sp;
        }

        private static StackPanel IconText(string glyph, string text, Brush color = null)
        {
            var sp = new StackPanel { Orientation = Orientation.Horizontal };
            sp.Children.Add(new TextBlock { Text = glyph, FontFamily = (FontFamily)Application.Current.FindResource("Icons"), FontSize = 13, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 7, 0), Foreground = color ?? Normal });
            sp.Children.Add(new TextBlock { Text = text, Foreground = color ?? Normal });
            return sp;
        }

        private static SolidColorBrush Brush(string hex) => Ui.Brush(hex);

        /// <summary>İlk gösterim ya da kariyer değişimi: kariyer listesi (istenen ya da canlı durumdaki kariyer önce seçili).</summary>
        public void Init(string preferCareer, string preferPath = null)
        {
            var careers = PanelStore.Careers().Select(c => new CareerItem { Key = c.career, Display = PanelStore.CareerName(c.career) }).ToList();
            _suppress = true;
            string keep = preferCareer ?? (_career.SelectedItem as CareerItem)?.Key;
            _career.ItemsSource = careers;
            _career.SelectedItem = careers.FirstOrDefault(c => c.Key == keep) ?? careers.FirstOrDefault();
            _suppress = false;
            if (careers.Count == 0)
            {
                ShowEmpty("No player data yet.\nStart FMDY in your career (Overview page or Ctrl+F9 in the game); FMDY then reads the leagues and the lists appear here.");
                return;
            }
            FillLeagues(preferPath ?? _file?.Path);
        }

        /// <summary>Kariyer listesini diskten yeniden kurar (yeni kariyer eklendiyse); seçili kariyer ve açık sayfa değişmez.</summary>
        private void RefreshCareers()
        {
            var careers = PanelStore.Careers().Select(c => new CareerItem { Key = c.career, Display = PanelStore.CareerName(c.career) }).ToList();
            var current = (_career.ItemsSource as IEnumerable<CareerItem>)?.ToList() ?? new List<CareerItem>();
            if (careers.Select(c => c.Key + "|" + c.Display).SequenceEqual(current.Select(c => c.Key + "|" + c.Display))) return;
            if (current.Count == 0) { Init(null); return; }
            string keep = (_career.SelectedItem as CareerItem)?.Key;
            _suppress = true;
            _career.ItemsSource = careers;
            _career.SelectedItem = careers.FirstOrDefault(c => c.Key == keep) ?? careers.FirstOrDefault();
            _suppress = false;
            if ((_career.SelectedItem as CareerItem)?.Key != keep) FillLeagues(null);
        }

        /// <summary>Seçili kariyerin lig listesini yeniden kurar (yeni lig dosyası eklendiyse); seçili lig değişmez.</summary>
        private void RefreshLeagues()
        {
            string careerKey = (_career.SelectedItem as CareerItem)?.Key;
            var files = _report ? PanelStore.ReportItems(careerKey) : PanelStore.WithAll(careerKey, PanelStore.Files(careerKey));
            var current = (_league.ItemsSource as IEnumerable<PanelFile>)?.ToList() ?? new List<PanelFile>();
            if (files.Select(f => f.Path).SequenceEqual(current.Select(f => f.Path), StringComparer.OrdinalIgnoreCase)) return;
            string keep = (_league.SelectedItem as PanelFile)?.Path;
            _suppress = true;
            _league.ItemsSource = files;
            _league.SelectedItem = files.FirstOrDefault(f => string.Equals(f.Path, keep, StringComparison.OrdinalIgnoreCase)) ?? files.FirstOrDefault(f => !f.National) ?? files.FirstOrDefault();
            _suppress = false;
            if (!string.Equals((_league.SelectedItem as PanelFile)?.Path, keep, StringComparison.OrdinalIgnoreCase)) Reload(false);
        }

        private void FillLeagues(string keepPath)
        {
            string careerKey = (_career.SelectedItem as CareerItem)?.Key;
            var files = _report ? PanelStore.ReportItems(careerKey) : PanelStore.WithAll(careerKey, PanelStore.Files(careerKey));
            _suppress = true;
            _league.ItemsSource = files;
            string keepSlug = _file?.Slug;
            // Varsayılan: "Tüm ligler" (kullanıcı, 03.12.2026: hepsini toplu gördüğümüz ekran).
            _league.SelectedItem = files.FirstOrDefault(f => keepPath != null && string.Equals(f.Path, keepPath, StringComparison.OrdinalIgnoreCase))
                                   ?? files.FirstOrDefault(f => f.Slug == keepSlug) ?? files.FirstOrDefault(f => f.All) ?? files.FirstOrDefault(f => !f.National) ?? files.FirstOrDefault();
            _suppress = false;
            Reload(false);
        }

        /// <summary>Ana sayfadan: "Tüm ligler" ekranı.</summary>
        public void OpenAll(string career)
        {
            string c = career ?? (_career.SelectedItem as CareerItem)?.Key;
            Init(c, c == null ? null : PanelStore.AllPrefix + c);
        }

        /// <summary>Genel bakıştan: kariyer + lig dosyası + oyuncu anahtarı ile doğrudan oyuncu sayfası.</summary>
        public void OpenPlayer(string career, string path, string key)
        {
            Init(career, path);
            if (_data != null && key != null && _data.Details.TryGetValue(key, out var page)) { _stack.Clear(); _shown = null; ShowDetail(page); }
        }

        /// <summary>Seçili lig dosyası değiştiyse (yeni güncelleme) yeniden yükler; sayfa açıksa beklemez, sekmeyi korur.</summary>
        public void RefreshIfChanged()
        {
            if (!_career.IsDropDownOpen && !_league.IsDropDownOpen) RefreshCareers();
            if (_file == null || _detail.Visibility == Visibility.Visible) return;
            if (_file.Report)
            {
                if (_file.Current && PanelStore.AllStamp(PanelStore.Files(_file.Career)) != _loadedStamp) Reload(true);
                return;
            }
            if (_file.All)
            {
                if (PanelStore.AllStamp((_league.ItemsSource as IEnumerable<PanelFile>) ?? Array.Empty<PanelFile>()) != _loadedStamp) Reload(true);
                return;
            }
            if (!File.Exists(_file.Path)) return;
            if (File.GetLastWriteTime(_file.Path) != _loadedStamp) Reload(true);
        }

        private void Reload(bool keepTab)
        {
            _file = _league.SelectedItem as PanelFile;
            if (_file == null) { ShowEmpty(_report ? "No review data for this career yet." : "No league data for this career."); return; }
            int tab = keepTab ? _tabs.SelectedIndex : 0;
            try
            {
                if (_file.Report)
                {
                    _loadedStamp = _file.Current ? PanelStore.AllStamp(PanelStore.Files(_file.Career)) : DateTime.MinValue;
                    _data = PanelStore.BuildReport(_file);
                    if (_data.Tiles.Count == 0 || _data.Tiles.Last().Item2 == "0") { ShowEmpty("No review data for this season."); return; }
                }
                else if (_file.All)
                {
                    var files = ((_league.ItemsSource as IEnumerable<PanelFile>) ?? Array.Empty<PanelFile>()).ToList();
                    _loadedStamp = PanelStore.AllStamp(files);
                    _data = PanelStore.BuildAll(files, WatchList.For(_file.Career).Select(w => w.Key).ToHashSet());
                    if (_data.Tabs.All(x => x.Rows.Count == 0)) { ShowEmpty("No league data for this career."); return; }
                }
                else { _data = PanelStore.Load(_file.Path); _loadedStamp = File.GetLastWriteTime(_file.Path); }
            }
            catch (Exception e) { ShowEmpty("Could not read the league data: " + e.Message + "\nFMDY may be writing the file right now; try again in a few seconds."); return; }
            _empty.Visibility = Visibility.Collapsed;
            _stack.Clear();
            _shown = null;
            _detail.Visibility = Visibility.Collapsed;
            _tabs.Visibility = Visibility.Visible;
            _tiles.Visibility = Visibility.Visible;

            string date = Regex.Match(_data.Title ?? "", @"\d{2}\.\d{2}\.\d{4}").Value;
            _subtitle.Inlines.Clear();
            _subtitle.Inlines.Add(new Run(En.T(_data.Subtitle ?? _file.Display)) { FontWeight = FontWeights.SemiBold });
            if (date.Length > 0)
            {
                string shown = DateTime.TryParseExact(date, "dd.MM.yyyy", CultureInfo.InvariantCulture, DateTimeStyles.None, out var read) ? En.Date(read) : date;
                _subtitle.Inlines.Add(new Run($"   ·   last read {shown}") { Foreground = Dim });
            }
            _notice.Visibility = string.IsNullOrEmpty(_data.Notice) ? Visibility.Collapsed : Visibility.Visible;
            _notice.ToolTip = "Nothing was written to the game in this last read (this period's update had already been done, or only the lists were refreshed).\nSeason growth and form are still up to date.";

            _tiles.Children.Clear();
            foreach (var t in _data.Tiles)
            {
                string label = t.Item1 ?? "";
                Brush color = label.Contains("güçlenen") || label.Contains("gelişen") ? Up : label.Contains("gerileyen") ? Down : Normal;
                var card = new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(16, 10, 16, 10), Margin = new Thickness(0, 0, 10, 8), MinWidth = 130 };
                var sp = new StackPanel();
                sp.Children.Add(new TextBlock { Text = t.Item2, FontSize = 24, FontWeight = FontWeights.SemiBold, Foreground = t.Item2 == "0" ? Normal : color });
                sp.Children.Add(new TextBlock { Text = En.Tile(label), Foreground = Dim, FontSize = 12.5 });
                card.Child = sp;
                if (TileHelp.TryGetValue(label, out var help)) card.ToolTip = help;
                _tiles.Children.Add(card);
            }
            // Denetim #27 (04.12.2026): parçalı güncellemede her lig bitince tablo yeniden kurulur -> sıralama ve kaydırma korunur.
            var views = keepTab ? TabViews() : new Dictionary<string, (SortState sort, double offset)>();
            _tabs.Items.Clear();
            var restore = new List<(DataGrid grid, double offset, bool selected)>();
            foreach (var table in _data.Tabs)
            {
                var header = new TextBlock();
                string label = En.T(table.Label);
                header.Inlines.Add(new Run(label));
                if (table.Rows.Count > 0) header.Inlines.Add(new Run("  " + table.Rows.Count.ToString(CultureInfo.InvariantCulture)) { FontSize = 12, Foreground = Brush("#6F7486") });
                var content = TablePanel(table);
                _tabs.Items.Add(new TabItem { Header = header, Content = content, Style = (Style)Application.Current.FindResource("SubTab"), ToolTip = FirstSentence(NoteEn(table.Note)) });
                if (views.TryGetValue(label, out var v) && FindChild<DataGrid>(content) is DataGrid g)
                {
                    if (v.sort != null) SortGrid(g, v.sort.Column, v.sort.Direction);
                    restore.Add((g, v.offset, _tabs.Items.Count - 1 == tab));
                }
            }
            _tabs.SelectedIndex = Math.Max(0, Math.Min(tab, _tabs.Items.Count - 1));
            PaintTabHeaders();
            ApplySearch();
            foreach (var (g, offset, selected) in restore.Where(x => x.selected && x.offset > 0))
                Dispatcher.BeginInvoke(System.Windows.Threading.DispatcherPriority.Loaded, new Action(() => FindChild<ScrollViewer>(g)?.ScrollToVerticalOffset(offset)));
        }

        private static string FirstSentence(string s)
        {
            if (string.IsNullOrEmpty(s)) return null;
            int i = s.IndexOf(". ", StringComparison.Ordinal);
            return i > 0 ? s.Substring(0, i + 1) : s;
        }

        /// <summary>Tablo notu gösterimde: önce çeviri (kalıplar ham "Gör" metnini bekler), sonra uygulamaya uyarlama (150 satır sınırı yok).</summary>
        private static string NoteEn(string raw)
        {
            if (string.IsNullOrEmpty(raw)) return raw;
            string s = En.T(raw).Replace("; the first 150 rows are shown.", ".").Replace(" the first 150 rows are shown.", "");
            return PanelStore.Note(s);
        }

        private void PaintTabHeaders()
        {
            foreach (TabItem t in _tabs.Items)
                if (t.Header is TextBlock tb && tb.Inlines.FirstInline is Run r) r.Foreground = t.IsSelected ? Normal : Dim;
        }

        private void ShowEmpty(string text)
        {
            _tabs.Visibility = Visibility.Collapsed; _detail.Visibility = Visibility.Collapsed;
            _tiles.Children.Clear(); _subtitle.Inlines.Clear(); _notice.Visibility = Visibility.Collapsed;
            _emptyText.Text = text; _empty.Visibility = Visibility.Visible;
        }

        // ── Tablolar ─────────────────────────────────────────────────────

        private sealed class RowVm
        {
            public string[] Cells { get; set; }
            public bool Own { get; set; }
            public string Key { get; set; }
            public bool HasKey => Key != null;
        }

        private FrameworkElement TablePanel(TableDto t)
        {
            var dock = new DockPanel { Margin = new Thickness(0, 10, 0, 0) };
            string note = NoteEn(t.Note);
            if (!string.IsNullOrEmpty(note))
            {
                var n = new TextBlock { Text = note, Foreground = Dim, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 10), FontSize = 13 };
                DockPanel.SetDock(n, Dock.Top);
                dock.Children.Add(n);
            }
            if (t.Rows.Count == 0)
            {
                dock.Children.Add(new Border
                {
                    Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(20, 18, 20, 18), VerticalAlignment = VerticalAlignment.Top,
                    Child = new TextBlock { Text = En.T(t.Empty ?? "Bu listede kimse yok."), Foreground = Dim, FontSize = 14 },
                });
                return dock;
            }
            dock.Children.Add(Grid(t, t.Keys.Any(k => k != null)));
            return dock;
        }

        private DataGrid Grid(TableDto t, bool clickable)
        {
            var rows = t.Rows.Select((r, i) => new RowVm { Cells = r, Own = i < t.Highlight.Count && t.Highlight[i], Key = clickable && i < t.Keys.Count ? t.Keys[i] : null }).ToList();
            var grid = new DataGrid
            {
                AutoGenerateColumns = false, IsReadOnly = true, CanUserAddRows = false, CanUserResizeRows = false, SelectionMode = DataGridSelectionMode.Single,
                HeadersVisibility = DataGridHeadersVisibility.Column, GridLinesVisibility = DataGridGridLinesVisibility.None,
                Background = Brush("#15181F"), Foreground = Normal, BorderThickness = new Thickness(0), FontSize = 13.5, Tag = rows,
                CanUserSortColumns = t.Sortable, AlternationCount = 2, MinRowHeight = 32, CanUserReorderColumns = false,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            };
            ScrollViewer.SetCanContentScroll(grid, true);
            var rowStyle = new Style(typeof(DataGridRow));
            rowStyle.Setters.Add(new Setter(Control.BackgroundProperty, Brush("#15181F")));
            void When(BindingBase b, object value, Brush back)
            {
                var trig = new DataTrigger { Binding = b, Value = value };
                trig.Setters.Add(new Setter(Control.BackgroundProperty, back));
                rowStyle.Triggers.Add(trig);
            }
            When(new Binding("(ItemsControl.AlternationIndex)") { RelativeSource = RelativeSource.Self }, 1, Brush("#191C24"));
            When(new Binding(nameof(RowVm.Own)), true, Brush("#2A2340"));
            var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Control.BackgroundProperty, Brush("#232733")));
            rowStyle.Triggers.Add(hover);
            var sel = new Trigger { Property = DataGridRow.IsSelectedProperty, Value = true };
            sel.Setters.Add(new Setter(Control.BackgroundProperty, Brush("#352C4D")));
            rowStyle.Triggers.Add(sel);
            if (clickable)
            {
                var hand = new DataTrigger { Binding = new Binding(nameof(RowVm.HasKey)), Value = true };
                hand.Setters.Add(new Setter(FrameworkElement.CursorProperty, Cursors.Hand));
                hand.Setters.Add(new Setter(FrameworkElement.ToolTipProperty, "Open page"));
                rowStyle.Triggers.Add(hand);
                rowStyle.Setters.Add(new EventSetter(UIElement.MouseLeftButtonUpEvent, new MouseButtonEventHandler((s, e) =>
                {
                    if (s is DataGridRow r && r.Item is RowVm vm) OpenRow(vm);
                })));
            }
            grid.RowStyle = rowStyle;

            for (int i = 0; i < t.Header.Length; i++)
            {
                bool openColumn = t.Header[i].Length == 0 && t.Rows.All(r => i >= r.Length || r[i] == "Gör" || r[i] == "");
                if (openColumn) continue; // oyun içindeki "Gör" düğmesi yerine satıra tıklama
                float w = i < t.Widths.Length ? Math.Max(3f, t.Widths[i]) : 10f;
                string shownHeader = En.T(t.Header[i]);
                var head = new TextBlock { Text = shownHeader, Tag = shownHeader, Foreground = Brush("#B4B8C6"), FontSize = 12.5, FontWeight = FontWeights.SemiBold };
                if (HeaderHelp.TryGetValue(t.Header[i], out var help)) head.ToolTip = help + (t.Sortable ? "\n(Click to sort)" : "");
                var col = new DataGridTextColumn
                {
                    // Hücre metni gösterimde çevrilir; renk (CellColorConverter), sıralama ve arama ham Türkçe değere bakar.
                    Header = head, Binding = new Binding($"Cells[{i}]") { Converter = EnTextConverter.Instance }, Width = new DataGridLength(w, DataGridLengthUnitType.Star),
                    SortMemberPath = i.ToString(CultureInfo.InvariantCulture),
                };
                var cellStyle = new Style(typeof(TextBlock));
                cellStyle.Setters.Add(new Setter(TextBlock.ForegroundProperty, new Binding($"Cells[{i}]") { Converter = CellColorConverter.Instance }));
                cellStyle.Setters.Add(new Setter(TextBlock.TextWrappingProperty, TextWrapping.Wrap));
                cellStyle.Setters.Add(new Setter(FrameworkElement.MarginProperty, new Thickness(10, 5, 8, 5)));
                cellStyle.Setters.Add(new Setter(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center));
                if (i == 0) cellStyle.Setters.Add(new Setter(TextBlock.FontWeightProperty, FontWeights.SemiBold));
                if (t.Header[i] == "Lig" || t.Header[i] == "Mevki" || t.Header[i] == "Takım")
                {
                    // Uzun lig adları satırı ikiye bölmesin: tek satır, sığmazsa üç nokta (tam ad ipucunda).
                    // Denetim (04.12.2026): mevki ve takım da (satır yükseklikleri dalgalanıyordu).
                    cellStyle.Setters.Add(new Setter(TextBlock.TextWrappingProperty, TextWrapping.NoWrap));
                    cellStyle.Setters.Add(new Setter(TextBlock.TextTrimmingProperty, TextTrimming.CharacterEllipsis));
                    cellStyle.Setters.Add(new Setter(FrameworkElement.ToolTipProperty, new Binding($"Cells[{i}]") { Converter = EnTextConverter.Instance }));
                }
                col.ElementStyle = cellStyle;
                grid.Columns.Add(col);
            }
            grid.ItemsSource = rows;
            _tableOf.AddOrUpdate(grid, t);
            grid.Sorting += (s, e) =>
            {
                e.Handled = true;
                int idx = int.Parse(e.Column.SortMemberPath, CultureInfo.InvariantCulture);
                // Yön kendi kaydımızdan (03.12.2026: tablo yenilenince WPF sütunun yönünü sıfırlıyordu, ikinci tıklama da hep
                // "çoktan aza" oluyordu): ilk tıklama çoktan aza, aynı başlığa ikinci tıklama azdan çoğa.
                bool same = _sortOf.TryGetValue(grid, out var prev) && prev.Column == e.Column.SortMemberPath;
                var dir = same && prev.Direction == ListSortDirection.Descending ? ListSortDirection.Ascending : ListSortDirection.Descending;
                SortGrid(grid, e.Column.SortMemberPath, dir);
                ApplySearch(grid);
            };
            if (clickable)
                grid.PreviewKeyDown += (s, e) =>
                {
                    if (e.Key == Key.Enter && grid.SelectedItem is RowVm row) { OpenRow(row); e.Handled = true; }
                };
            return grid;
        }

        private void OpenRow(RowVm row)
        {
            if (row.Key == null) return;
            if (row.Key.StartsWith("@", StringComparison.Ordinal)) { OpenSearchResult(row.Key); return; }
            if (_data.Details.TryGetValue(row.Key, out var page)) OpenDetail(page);
        }

        // ── Arama ────────────────────────────────────────────────────────

        private static bool Has(string text, string q) =>
            text != null && Cmp.IndexOf(text, q, CompareOptions.IgnoreCase | CompareOptions.IgnoreNonSpace) >= 0;

        private void ApplySearch()
        {
            foreach (TabItem tab in _tabs.Items)
                foreach (var g in FindGrids(tab.Content as DependencyObject)) ApplySearch(g);
            foreach (var g in FindGrids(_detail)) ApplySearch(g);
            UpdateSearchInfo();
        }

        private void ApplySearch(DataGrid g)
        {
            var all = (List<RowVm>)g.Tag;
            bool detail = InDetail(g);
            string q = detail ? null : _search.Text?.Trim(); // takım/oyuncu/arama sayfaları süzülmez
            IEnumerable<RowVm> rows = all;
            bool filtered = false;
            if (!string.IsNullOrEmpty(q)) { rows = rows.Where(r => r.Cells.Any(c => Has(c, q))); filtered = true; }
            if (!detail && FiltersOn && _tableOf.TryGetValue(g, out var t))
            {
                int pos = PanelStore.Column(t, "Mevki"), age = PanelStore.Column(t, "Yaş"), growth = PanelStore.Column(t, "Sezon gelişimi");
                if (_fPos.SelectedIndex > 0 && pos >= 0) { string want = PosGroups[_fPos.SelectedIndex]; rows = rows.Where(r => PositionGroup(PanelStore.Cell(r.Cells, pos)) == want); filtered = true; }
                if (_fAge.SelectedIndex > 0 && age >= 0)
                {
                    int band = _fAge.SelectedIndex;
                    rows = rows.Where(r => int.TryParse(PanelStore.Cell(r.Cells, age), out int a) && (band == 1 ? a <= 21 : band == 2 ? a >= 22 && a <= 25 : band == 3 ? a >= 26 && a <= 29 : a >= 30));
                    filtered = true;
                }
                if (_fChanged.IsChecked == true && growth >= 0)
                {
                    rows = rows.Where(r => PanelStore.Cell(r.Cells, growth) is { Length: > 0 } c && (c[0] == '▲' || c[0] == '▼'));
                    filtered = true;
                }
            }
            g.ItemsSource = filtered ? rows.ToList() : all;
            // ItemsSource değişince WPF başlıktaki sıralama okunu siler: kendi tuttuğumuz yönü geri koy.
            if (_sortOf.TryGetValue(g, out var st))
                foreach (var c in g.Columns)
                {
                    bool on = c.SortMemberPath == st.Column;
                    c.SortDirection = on ? st.Direction : (ListSortDirection?)null;
                    // Başlıkta yön işareti: ↓ çoktan aza, ↑ azdan çoğa.
                    if (c.Header is TextBlock tb && tb.Tag is string name)
                        tb.Text = on ? name + (st.Direction == ListSortDirection.Descending ? " ↓" : " ↑") : name;
                }
        }

        /// <summary>Tablonun satırlarını sütuna göre sıralar ve durumu kaydeder (gösterim ApplySearch'te).</summary>
        private void SortGrid(DataGrid grid, string column, ListSortDirection dir)
        {
            int idx = int.Parse(column, CultureInfo.InvariantCulture);
            _sortOf.AddOrUpdate(grid, new SortState { Column = column, Direction = dir });
            var all = (List<RowVm>)grid.Tag;
            var sorted = all.Select((r, n) => (r, n)).ToList();
            sorted.Sort((a, b) =>
            {
                string x = idx < a.r.Cells.Length ? a.r.Cells[idx] : null, y = idx < b.r.Cells.Length ? b.r.Cells[idx] : null;
                bool ex = PanelStore.SortKey(x).empty, ey = PanelStore.SortKey(y).empty;
                if (ex != ey) return ex ? 1 : -1; // boşlar her zaman sonda
                int c = PanelStore.Compare(x, y);
                if (dir == ListSortDirection.Descending) c = -c;
                return c != 0 ? c : a.n.CompareTo(b.n);
            });
            grid.Tag = sorted.Select(p => p.r).ToList();
        }

        /// <summary>Sekmelerdeki tabloların sıralaması ve kaydırma konumu (sekme adına göre), yenilemede korunsun diye.</summary>
        private Dictionary<string, (SortState sort, double offset)> TabViews()
        {
            var map = new Dictionary<string, (SortState, double)>();
            foreach (var item in _tabs.Items.OfType<TabItem>())
            {
                var grid = FindChild<DataGrid>(item.Content as DependencyObject);
                if (grid == null || item.Header is not TextBlock h) continue;
                string key = h.Inlines.FirstInline is Run r ? r.Text : h.Text;
                _sortOf.TryGetValue(grid, out var st);
                var sv = FindChild<ScrollViewer>(grid);
                map[key] = (st, sv?.VerticalOffset ?? 0);
            }
            return map;
        }

        private static T FindChild<T>(DependencyObject d) where T : DependencyObject
        {
            if (d == null) return null;
            if (d is T t) return t;
            int n = d is Visual || d is System.Windows.Media.Media3D.Visual3D ? VisualTreeHelper.GetChildrenCount(d) : 0;
            for (int i = 0; i < n; i++) { var f = FindChild<T>(VisualTreeHelper.GetChild(d, i)); if (f != null) return f; }
            foreach (var c in LogicalTreeHelper.GetChildren(d).OfType<DependencyObject>()) { if (n > 0) break; var f = FindChild<T>(c); if (f != null) return f; }
            return null;
        }

        /// <summary>Tablonun geçerli sıralaması (sütun + yön). Başlığa ikinci tıklama yönü çevirir.</summary>
        private sealed class SortState { public string Column; public ListSortDirection Direction; }
        private readonly System.Runtime.CompilerServices.ConditionalWeakTable<DataGrid, SortState> _sortOf = new();

        /// <summary>Tablo sayfa (takım/oyuncu/arama) alanında mı? Mantıksal ağaçta yukarı bakar (görsel ağaç henüz kurulmamış olabilir).</summary>
        private bool InDetail(DependencyObject d)
        {
            for (var x = d; x != null; x = LogicalTreeHelper.GetParent(x) ?? (x is Visual or System.Windows.Media.Media3D.Visual3D ? VisualTreeHelper.GetParent(x) : null))
                if (ReferenceEquals(x, _detail)) return true;
            return false;
        }

        private void UpdateSearchInfo()
        {
            string q = _search.Text?.Trim();
            _fClear.Visibility = FiltersOn ? Visibility.Visible : Visibility.Collapsed;
            if ((string.IsNullOrEmpty(q) && !FiltersOn) || _data == null || _detail.Visibility == Visibility.Visible) { _searchBar.Visibility = Visibility.Collapsed; return; }
            _searchBar.Visibility = Visibility.Visible;
            if (string.IsNullOrEmpty(q))
            {
                var fg = FindGrids((_tabs.SelectedItem as TabItem)?.Content as DependencyObject).FirstOrDefault();
                int fn = fg?.ItemsSource is System.Collections.ICollection fc ? fc.Count : 0;
                _searchInfo.Text = $"Filter on: showing {fn} {(fn == 1 ? "row" : "rows")} in this list (by position, age and \"changed only\").";
                return;
            }
            var grid = FindGrids((_tabs.SelectedItem as TabItem)?.Content as DependencyObject).FirstOrDefault();
            int n = grid?.ItemsSource is System.Collections.ICollection c ? c.Count : 0;
            string tabName = (_tabs.SelectedItem as TabItem)?.Header is TextBlock tb && tb.Inlines.FirstInline is Run r ? r.Text : "";
            _searchInfo.Text = n > 0 ? $"\"{q}\": {n} {(n == 1 ? "row" : "rows")} in \"{tabName}\". Press Enter to search the other leagues too."
                                     : $"\"{q}\" is not in \"{tabName}\". Press Enter to search all leagues.";
        }

        /// <summary>Kariyerin bütün liglerinde (oyuncu ya da takım adına göre) arar; sonuçlar bir sayfa olarak açılır.</summary>
        private void SearchAll()
        {
            string q = _search.Text?.Trim();
            string career = (_career.SelectedItem as CareerItem)?.Key;
            if (string.IsNullOrEmpty(q) || q.Length < 2 || career == null) return;
            var res = new TableDto
            {
                Label = $"Search: \"{q}\"",
                Header = new[] { "Oyuncu", "Takım", "Lig", "Yaş", "Puan / beklenti", "Son form", "Sezon gelişimi" },
                Widths = new[] { 15f, 13f, 15f, 5f, 11f, 16f, 15f },
                Empty = $"No player or team named \"{q}\" in any league.",
            };
            foreach (var f in PanelStore.Files(career).Where(f => !f.National))
            {
                var d = PanelStore.Cached(f.Path);
                var t = d?.Tabs.FirstOrDefault(x => x.Label == "Oyuncular");
                if (t == null) continue;
                int name = PanelStore.Column(t, "Oyuncu"), team = PanelStore.Column(t, "Takım"), age = PanelStore.Column(t, "Yaş"),
                    re = PanelStore.Column(t, "Puan / beklenti"), form = PanelStore.Column(t, "Son form"), growth = PanelStore.Column(t, "Sezon gelişimi");
                for (int i = 0; i < t.Rows.Count && res.Rows.Count < 300; i++)
                {
                    var r = t.Rows[i];
                    if (!Has(PanelStore.Cell(r, name), q) && !Has(PanelStore.Cell(r, team), q)) continue;
                    res.Rows.Add(new[] { PanelStore.Cell(r, name), PanelStore.Cell(r, team), f.Short ?? f.Display, PanelStore.Cell(r, age), PanelStore.Cell(r, re), PanelStore.Cell(r, form), PanelStore.Cell(r, growth) });
                    res.Highlight.Add(i < t.Highlight.Count && t.Highlight[i]);
                    res.Keys.Add(i < t.Keys.Count && t.Keys[i] != null ? "@" + f.Path + "\n" + t.Keys[i] : null);
                }
            }
            res.Note = res.Rows.Count == 0 ? null
                : $"{res.Rows.Count}{(res.Rows.Count >= 300 ? "+" : "")} {(res.Rows.Count == 1 ? "result" : "results")} for \"{q}\" in all leagues. Click a row for the player's page.";
            _stack.Clear(); _shown = null;
            ShowDetail(res);
        }

        private void OpenSearchResult(string key)
        {
            var parts = key.Substring(1).Split('\n');
            if (parts.Length != 2) return;
            var results = _shown;
            if (_file != null && (_file.All || _file.Report) && _data != null && _data.Details.TryGetValue(parts[1], out var merged))
            {
                // "Tüm ligler" açıkken lig değiştirmeden oyuncunun sayfası (geri dönüş aynı ekrana).
                _stack.Clear();
                if (results != null) _stack.Push(results);
                _shown = null;
                ShowDetail(merged);
                return;
            }
            if (_file == null || !string.Equals(_file.Path, parts[0], StringComparison.OrdinalIgnoreCase))
            {
                var file = (_league.ItemsSource as IEnumerable<PanelFile>)?.FirstOrDefault(f => string.Equals(f.Path, parts[0], StringComparison.OrdinalIgnoreCase));
                if (file == null) return;
                _suppress = true; _league.SelectedItem = file; _suppress = false;
                Reload(false);
            }
            if (_data == null || !_data.Details.TryGetValue(parts[1], out var page)) return;
            _stack.Clear();
            if (results != null) _stack.Push(results);
            _shown = null;
            ShowDetail(page);
        }

        private static IEnumerable<DataGrid> FindGrids(DependencyObject root)
        {
            if (root == null) yield break;
            if (root is DataGrid dg) { yield return dg; yield break; }
            foreach (var child in LogicalTreeHelper.GetChildren(root))
                if (child is DependencyObject d)
                    foreach (var g in FindGrids(d)) yield return g;
        }

        // ── Sayfalar (takım / oyuncu / arama) ────────────────────────────

        private void OpenDetail(TableDto page)
        {
            if (_shown != null && _detail.Visibility == Visibility.Visible) _stack.Push(_shown);
            ShowDetail(page);
        }

        private void GoBack()
        {
            if (_stack.Count > 0) ShowDetail(_stack.Pop());
            else { _detail.Visibility = Visibility.Collapsed; _tabs.Visibility = Visibility.Visible; _tiles.Visibility = Visibility.Visible; _shown = null; ApplySearch(); }
        }

        private void ShowDetail(TableDto page)
        {
            _shown = page;
            _tiles.Visibility = Visibility.Collapsed; // sayfa açıkken lig kutuları yer kaplamasın
            _detail.Children.Clear();
            bool player = page.Header.Length > 0 && page.Header[0] == "Ay";
            string[] lines = player ? (page.Note ?? "").Split('\n').Select(l => l.TrimEnd()).Where(l => l.Trim().Length > 0 && !l.StartsWith("Aylık form")).ToArray() : Array.Empty<string>();

            // Üst çubuk: geri, başlık, (oyuncuysa) takım sayfası
            var bar = new DockPanel { Margin = new Thickness(0, 4, 0, 12) };
            string backTo = _stack.Count > 0 ? _stack.Peek().Label : ((_tabs.SelectedItem as TabItem)?.Header is TextBlock tb && tb.Inlines.FirstInline is Run r ? r.Text : "List");
            var back = new Button { Style = (Style)Application.Current.FindResource("Ghost"), Padding = new Thickness(12, 6, 14, 6), Margin = new Thickness(0, 0, 16, 0), VerticalAlignment = VerticalAlignment.Center, ToolTip = "Back (Esc)" };
            back.Content = IconText("", backTo);
            back.Click += (s, e) => GoBack();
            DockPanel.SetDock(back, Dock.Left);
            bar.Children.Add(back);
            if (player && lines.Length > 0)
            {
                string team = lines[0].Split(new[] { " · " }, StringSplitOptions.None)[0];
                int paren = team.IndexOf(" (", StringComparison.Ordinal);
                if (paren > 0) team = team.Substring(0, paren);
                if (_data.Details.TryGetValue("t:" + team, out var teamPage) && !_stack.Contains(teamPage))
                {
                    var link = new Button { Style = (Style)Application.Current.FindResource("Link"), Content = $"{team} squad ›", Margin = new Thickness(14, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
                    link.Click += (s, e) => OpenDetail(teamPage);
                    DockPanel.SetDock(link, Dock.Right);
                    bar.Children.Add(link);
                }
            }
            // İzle (yıldız): oyuncu ve takım sayfalarında; izleme listesi ana sayfada ve "Tüm ligler"de görünür.
            string pageKey = player || IsTeamPage(page) ? _data.Details.FirstOrDefault(kv => ReferenceEquals(kv.Value, page)).Key : null;
            string careerKey = (_career.SelectedItem as CareerItem)?.Key;
            if (pageKey != null && careerKey != null)
            {
                var star = new Button { Style = (Style)Application.Current.FindResource("Ghost"), Padding = new Thickness(12, 6, 14, 6), Margin = new Thickness(14, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
                void Paint(bool on)
                {
                    star.Content = new TextBlock { Text = on ? "★ Watching" : "☆ Watch", Foreground = on ? Ui.Warn : Normal, FontFamily = new FontFamily("Segoe UI, Segoe UI Symbol") };
                    star.ToolTip = on ? "Remove from watchlist" : "Add to watchlist: the latest status shows on the home page";
                }
                Paint(WatchList.Has(careerKey, pageKey));
                star.Click += (s, e) => Paint(WatchList.Toggle(careerKey, pageKey, page.Label));
                DockPanel.SetDock(star, Dock.Right);
                bar.Children.Add(star);
            }
            // Karşılaştır: bir oyuncu seçilir, sonra başka bir oyuncunun sayfasında aynı düğmeyle yan yana sayfa açılır.
            if (player)
            {
                var cmp = new Button { Style = (Style)Application.Current.FindResource("Ghost"), Padding = new Thickness(12, 6, 14, 6), Margin = new Thickness(14, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
                void PaintCmp()
                {
                    bool mine = ReferenceEquals(_compareA, page);
                    cmp.Content = new TextBlock
                    {
                        Text = _compareA == null ? "⇄ Compare" : mine ? "⇄ Selected · open another player" : $"⇄ Compare with {_compareA.Label}",
                        Foreground = mine ? Ui.Warn : Normal, FontFamily = new FontFamily("Segoe UI, Segoe UI Symbol"),
                    };
                    cmp.ToolTip = _compareA == null ? "Pick this player for comparison, then press the same button on another player's page"
                                : mine ? "Click to clear the selection" : "Show the two players side by side";
                }
                PaintCmp();
                cmp.Click += (s, e) =>
                {
                    if (_compareA == null) { _compareA = page; PaintCmp(); }
                    else if (ReferenceEquals(_compareA, page)) { _compareA = null; PaintCmp(); }
                    else
                    {
                        var c = new TableDto { Label = $"{_compareA.Label}  ×  {page.Label}", Header = new[] { "Karşılaştırma" } };
                        _compares[c] = (_compareA, page);
                        OpenDetail(c);
                    }
                };
                DockPanel.SetDock(cmp, Dock.Right);
                bar.Children.Add(cmp);
            }
            var titles = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            titles.Children.Add(new TextBlock { Text = page.Label, FontSize = 22, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
            if (player && lines.Length > 0) titles.Children.Add(new TextBlock { Text = En.T(lines[0]), Foreground = Dim, FontSize = 13.5, Margin = new Thickness(0, 2, 0, 0) });
            bar.Children.Add(titles);
            DockPanel.SetDock(bar, Dock.Top);
            _detail.Children.Add(bar);

            if (player)
            {
                // Oyuncu sayfası: özet kartı (etiket / değer) + grafik + aylık tablo.
                var scroll = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
                var content = new StackPanel { Margin = new Thickness(0, 0, 8, 0) };
                content.Children.Add(PlayerTop(lines.Skip(1).ToList()));
                if (page.Rows.Count >= 2)
                {
                    content.Children.Add(new TextBlock { Text = "Rating and expectation by period", FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 6, 0, 8) });
                    content.Children.Add(Chart(page));
                }
                content.Children.Add(new TextBlock { Text = "Form and decisions by period", FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 16, 0, 2) });
                content.Children.Add(new TextBlock
                {
                    Text = "Each row is one update (newest first). When FMDY decides, it looks not only at that period but at the player's last ~10 matches "
                         + "(the \"Recent matches\" column). So a poor period can still show ▲ thanks to good matches before it; a single poor period does not bring a drop.",
                    Foreground = Dim, FontSize = 12.5, Margin = new Thickness(0, 0, 0, 8), TextWrapping = TextWrapping.Wrap,
                });
                if (page.Rows.Count == 0) content.Children.Add(new TextBlock { Text = En.T(page.Empty ?? "Kayıt yok."), Foreground = Dim });
                else
                {
                    var g = Grid(page, false);
                    g.VerticalScrollBarVisibility = ScrollBarVisibility.Disabled;
                    g.PreviewMouseWheel += (s, e) => { e.Handled = true; scroll.ScrollToVerticalOffset(scroll.VerticalOffset - e.Delta); };
                    content.Children.Add(g);
                    var past = PastSeasons(page, scroll);
                    if (past != null) content.Children.Add(past);
                }
                scroll.Content = content;
                _detail.Children.Add(scroll);
            }
            else if (IsTeamPage(page))
                _detail.Children.Add(TeamPage(page));
            else if (_compares.TryGetValue(page, out var pair))
                _detail.Children.Add(ComparePage(pair.a, pair.b));
            else
                _detail.Children.Add(TablePanel(page));
            _tabs.Visibility = Visibility.Collapsed;
            _empty.Visibility = Visibility.Collapsed;
            _detail.Visibility = Visibility.Visible;
            ApplySearch();
        }

        protected override void OnPreviewKeyDown(KeyEventArgs e)
        {
            base.OnPreviewKeyDown(e);
            if (e.Key == Key.Escape && _detail.Visibility == Visibility.Visible && !_search.IsKeyboardFocused) { GoBack(); e.Handled = true; }
            if (e.Key == Key.F && Keyboard.Modifiers == ModifierKeys.Control) { _search.Focus(); _search.SelectAll(); e.Handled = true; }
        }

        /// <summary>Oyuncu özeti: "Etiket: değer" parçaları iki sütunlu bir kartta; ▲▼■ değerleri renkli.</summary>
        private static FrameworkElement Summary(IEnumerable<string> lines)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(150) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            int row = 0;
            void Add(string label, string value)
            {
                grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
                int mark = value.IndexOfAny(new[] { '▲', '▼', '■', '□' });
                Brush color = label.StartsWith("Uyarı") ? Ui.Warn : mark >= 0 ? Ui.CellColor(value.Substring(mark)) : Ui.CellColor(value);
                var l = new TextBlock { Text = En.T(label), Foreground = Dim, FontSize = 13.5, Margin = new Thickness(0, 4, 12, 4), TextWrapping = TextWrapping.Wrap };
                var v = new TextBlock { Text = En.T(value), Foreground = color, FontSize = 14, Margin = new Thickness(0, 4, 0, 4), TextWrapping = TextWrapping.Wrap };
                System.Windows.Controls.Grid.SetRow(l, row); System.Windows.Controls.Grid.SetRow(v, row); System.Windows.Controls.Grid.SetColumn(v, 1);
                if (label.Length == 0) { System.Windows.Controls.Grid.SetColumn(v, 0); System.Windows.Controls.Grid.SetColumnSpan(v, 2); } else grid.Children.Add(l);
                grid.Children.Add(v);
                row++;
            }
            foreach (var line in lines)
                foreach (var seg in line.Split(new[] { "   ·   " }, StringSplitOptions.RemoveEmptyEntries))
                {
                    string s = seg.Trim();
                    int c = s.IndexOf(": ", StringComparison.Ordinal);
                    if (c > 0 && c < 40) Add(s.Substring(0, c), s.Substring(c + 2).Trim());
                    else Add("", s);
                }
            return new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(20, 12, 20, 12), Margin = new Thickness(0, 0, 0, 14), Child = grid };
        }

        /// <summary>Aylık puan (yeşil) ve beklenti (kesikli gri); noktalar beklentiye göre yeşil/kırmızı.</summary>
        private static FrameworkElement Chart(TableDto page)
        {
            // Sütunlar ada göre (eski panel: Puan/Beklenti; yeni: Ayın puanı / Son maçlar (karar) / Beklenti).
            int ri = Math.Max(PanelStore.Column(page, "Ayın puanı"), PanelStore.Column(page, "Puan"));
            int ei = PanelStore.Column(page, "Beklenti"), di = PanelStore.Column(page, "Son maçlar (karar)");
            static double? LastNumber(string cell) => string.IsNullOrWhiteSpace(cell) ? null : PanelStore.Number(cell.Trim().Split(' ').Last());
            var pts = page.Rows.AsEnumerable().Reverse()
                .Select(r => (month: r[0], rating: PanelStore.Number(PanelStore.Cell(r, ri)), exp: PanelStore.Number(PanelStore.Cell(r, ei)),
                              decision: LastNumber(PanelStore.Cell(r, di)), change: PanelStore.Cell(r, PanelStore.Column(page, "Karar"))))
                .ToList();
            var card = new Border { Background = Ui.Panel, CornerRadius = new CornerRadius(10), Padding = new Thickness(14, 12, 18, 10), Height = 250 };
            var canvas = new Canvas { ClipToBounds = false };
            card.Child = canvas;
            canvas.SizeChanged += (s, e) => DrawChart(canvas, pts);
            return card;
        }

        private static readonly Brush DecisionLine = Brush("#6FB3E8");

        private static void DrawChart(Canvas c, List<(string month, double? rating, double? exp, double? decision, string change)> pts)
        {
            c.Children.Clear();
            double w = c.ActualWidth, h = c.ActualHeight;
            if (w < 80 || h < 60) return;
            var values = pts.SelectMany(p => new[] { p.rating, p.exp, p.decision }).Where(v => v != null).Select(v => v.Value).ToList();
            if (values.Count == 0)
            {
                var none = new TextBlock { Text = "No valid match ratings for the chart.", Foreground = Dim };
                Canvas.SetLeft(none, 10); Canvas.SetTop(none, h / 2 - 10); c.Children.Add(none);
                return;
            }
            double lo = Math.Floor((values.Min() - 0.1) * 10) / 10, hi = Math.Ceiling((values.Max() + 0.1) * 10) / 10;
            if (hi - lo < 0.6) { double mid = (hi + lo) / 2; lo = mid - 0.3; hi = mid + 0.3; }
            double left = 40, right = 24, bottom = 24, top = 24, plotW = w - left - right, plotH = h - bottom - top;
            double X(int i) => left + (pts.Count == 1 ? plotW / 2 : plotW * i / (pts.Count - 1));
            double Y(double v) => top + plotH * (1 - (v - lo) / (hi - lo));
            for (int g = 0; g <= 4; g++)
            {
                double v = lo + (hi - lo) * g / 4, y = Y(v);
                c.Children.Add(new Line { X1 = left, X2 = w - right + 8, Y1 = y, Y2 = y, Stroke = Brush("#262A35"), StrokeThickness = 1 });
                var tb = new TextBlock { Text = v.ToString("0.0", CultureInfo.InvariantCulture), FontSize = 11, Foreground = Dim };
                Canvas.SetLeft(tb, 2); Canvas.SetTop(tb, y - 8); c.Children.Add(tb);
            }
            var exp = new Polyline { Stroke = Brush("#8E93A4"), StrokeThickness = 1.5, StrokeDashArray = new DoubleCollection { 4, 3 } };
            var rat = new Polyline { Stroke = Brush("#5E8F73"), StrokeThickness = 1.5, StrokeLineJoin = PenLineJoin.Round };
            var dec = new Polyline { Stroke = DecisionLine, StrokeThickness = 3, StrokeLineJoin = PenLineJoin.Round };
            for (int i = 0; i < pts.Count; i++)
            {
                if (pts[i].exp != null) exp.Points.Add(new Point(X(i), Y(pts[i].exp.Value)));
                if (pts[i].rating != null) rat.Points.Add(new Point(X(i), Y(pts[i].rating.Value)));
                if (pts[i].decision != null) dec.Points.Add(new Point(X(i), Y(pts[i].decision.Value)));
            }
            c.Children.Add(exp); c.Children.Add(rat); c.Children.Add(dec);
            // Karar işaretleri: ▲ / ▼ son maçlar çizgisinin üstünde/altında.
            for (int i = 0; i < pts.Count; i++)
            {
                string ch = pts[i].change ?? "";
                if (ch.Length == 0 || (ch[0] != '▲' && ch[0] != '▼')) continue;
                double? y0 = pts[i].decision ?? pts[i].rating;
                if (y0 == null) continue;
                bool upMark = ch[0] == '▲';
                var mark = new TextBlock { Text = upMark ? "▲" : "▼", FontSize = 13, Foreground = upMark ? Up : Down, FontWeight = FontWeights.Bold, ToolTip = $"{En.T(pts[i].month)}: {En.T(ch)}" };
                Canvas.SetLeft(mark, X(i) - 6); Canvas.SetTop(mark, Y(y0.Value) + (upMark ? -24 : 6)); c.Children.Add(mark);
            }
            double spacing = pts.Count > 1 ? plotW / (pts.Count - 1) : plotW;
            int step = Math.Max(1, (int)Math.Ceiling(52 / Math.Max(1, spacing)));
            for (int i = 0; i < pts.Count; i++)
            {
                if (pts[i].rating != null)
                {
                    bool above = pts[i].exp == null || pts[i].rating >= pts[i].exp;
                    var dot = new Ellipse
                    {
                        Width = 8, Height = 8, Fill = above ? Up : Down, Stroke = Brush("#1A1D26"), StrokeThickness = 1.5, Cursor = Cursors.Hand,
                        ToolTip = En.T(pts[i].month) + "\nperiod rating " + pts[i].rating.Value.ToString("0.00", CultureInfo.InvariantCulture)
                                  + (pts[i].decision == null ? "" : " · recent matches " + pts[i].decision.Value.ToString("0.00", CultureInfo.InvariantCulture))
                                  + " · expected " + (pts[i].exp == null ? "-" : pts[i].exp.Value.ToString("0.00", CultureInfo.InvariantCulture))
                                  + (string.IsNullOrEmpty(pts[i].change) ? "" : "\ndecision: " + En.T(pts[i].change)),
                    };
                    Canvas.SetLeft(dot, X(i) - 4); Canvas.SetTop(dot, Y(pts[i].rating.Value) - 4); c.Children.Add(dot);
                }
                if (i % step != 0 && i != pts.Count - 1) continue;
                var lbl = new TextBlock { Text = ShortPeriod(pts[i].month), FontSize = 11, Foreground = Dim };
                lbl.Measure(new Size(double.PositiveInfinity, double.PositiveInfinity));
                double x = Math.Max(left - 6, Math.Min(X(i) - lbl.DesiredSize.Width / 2, w - lbl.DesiredSize.Width));
                Canvas.SetLeft(lbl, x); Canvas.SetTop(lbl, h - bottom + 6); c.Children.Add(lbl);
            }
            var legend = new StackPanel { Orientation = Orientation.Horizontal };
            if (pts.Any(p => p.decision != null))
            {
                legend.Children.Add(new Rectangle { Width = 16, Height = 3, Fill = DecisionLine, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 6, 0) });
                legend.Children.Add(new TextBlock { Text = "last ~10 matches (basis of the decision)", FontSize = 11.5, Foreground = Dim, Margin = new Thickness(0, 0, 16, 0) });
            }
            legend.Children.Add(new Rectangle { Width = 16, Height = 2, Fill = Brush("#5E8F73"), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 6, 0) });
            legend.Children.Add(new TextBlock { Text = "period rating", FontSize = 11.5, Foreground = Dim, Margin = new Thickness(0, 0, 16, 0) });
            legend.Children.Add(new Line { X1 = 0, X2 = 16, Y1 = 0, Y2 = 0, Stroke = Brush("#8E93A4"), StrokeThickness = 1.5, StrokeDashArray = new DoubleCollection { 3, 2 }, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 6, 0) });
            legend.Children.Add(new TextBlock { Text = "expectation", FontSize = 11.5, Foreground = Dim, Margin = new Thickness(0, 0, 16, 0) });
            legend.Children.Add(new Ellipse { Width = 8, Height = 8, Fill = Up, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 3, 0) });
            legend.Children.Add(new Ellipse { Width = 8, Height = 8, Fill = Down, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 6, 0) });
            legend.Children.Add(new TextBlock { Text = "period above / below expectation", FontSize = 11.5, Foreground = Dim, Margin = new Thickness(0, 0, 16, 0) });
            legend.Children.Add(new TextBlock { Text = "▲▼", FontSize = 11.5, Foreground = Up, Margin = new Thickness(0, 0, 4, 0) });
            legend.Children.Add(new TextBlock { Text = "FMDY decision", FontSize = 11.5, Foreground = Dim });
            Canvas.SetLeft(legend, left); Canvas.SetTop(legend, -4); c.Children.Add(legend);
        }

        private sealed class CellColorConverter : IValueConverter
        {
            public static readonly CellColorConverter Instance = new();
            public object Convert(object value, Type targetType, object parameter, CultureInfo culture) => Ui.CellColor(value as string);
            public object ConvertBack(object value, Type targetType, object parameter, CultureInfo culture) => throw new NotSupportedException();
        }

        /// <summary>Gösterim çevirisi (En.T): tablo hücreleri, ipuçları, lig listesi. Veri ve mantık Türkçe kalır.</summary>
        private sealed class EnTextConverter : IValueConverter
        {
            public static readonly EnTextConverter Instance = new();
            public object Convert(object value, Type targetType, object parameter, CultureInfo culture) => value == null ? null : En.T(value as string ?? value.ToString());
            public object ConvertBack(object value, Type targetType, object parameter, CultureInfo culture) => throw new NotSupportedException();
        }
    }
}
