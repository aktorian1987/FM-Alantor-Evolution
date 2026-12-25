using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;
using Il2CppInterop.Runtime;
using UnityEngine;
using UnityEngine.UIElements;

namespace DynamicAbility
{
    /// <summary>
    /// Portaldaki FMDY sayfasının içeriği (kullanıcı, 04.12.2026: "Ligler ve Oyuncular sayfalarını taşı", uygulama İngilizce, oyunun
    /// görünümünde). Veri: eklentinin bellekteki lig panelleri (GamePanel.LeaguePanels; Ctrl+F9 paneli ve FMDY.exe ile aynı içerik).
    /// Panel metinleri Türkçe üretiliyor (FMDY.exe onları okuyor); burada gösterilirken sözlükle İngilizceye çevrilir: sekme/başlık
    /// adları, işaretli değerlendirmeler, aylar, ondalık virgül. Serbest Türkçe açıklamalar (tablo notları, oyuncu sayfasının özet ve
    /// "Neden" sütunu) gösterilmez; yerine kısa İngilizce metinler. CA/PA yok (paneller zaten içermiyor).
    /// Düzen: başlık + durum, lig sekmeleri, alt sekmeler, sayaçlar, tablo (başlığa tıklayınca sıralanır, "View" ile takım/oyuncu).
    /// Düğmeler UI Toolkit Button (oyunun panelinde tıklama çalışıyor; sürüm 30); yeniden kurma bir sonraki karede (tıklama içinde değil).
    /// </summary>
    internal sealed partial class Controller
    {
        private string _pgLeague;              // seçili lig (PanelData.League)
        private int _pgTab;                    // seçili alt sekme
        private readonly List<PgDetail> _pgStack = new List<PgDetail>(); // açık ayrıntılar (takım -> oyuncu)
        private bool _pgDirty = true;
        private int _pgVersion = -1;
        private Label _pgStatus;
        private readonly List<Il2CppSystem.Action> _pgHandlers = new List<Il2CppSystem.Action>();
        private const int PgMaxRows = 100;
        private ScrollView _pgScroll, _pgSideScroll;
        private float _pgPendingScroll, _pgPendingSide;

        private sealed class PgDetail
        {
            public string Key;          // Details anahtarı ("t:Takım" / "p:...")
            public string[] Header;     // tıklanan satırın başlığı ve hücreleri (oyuncu özeti için)
            public string[] Row;
            public string Team;         // takım sayfasından açıldıysa
            public bool Home;           // ana ekrandan açıldı ("‹ Overview" ile geri)
        }

        private static readonly Color PgRowA = new Color(1f, 1f, 1f, 0.035f), PgRowB = new Color(1f, 1f, 1f, 0.065f),
                                      PgOwn = new Color(0.55f, 0.42f, 0.95f, 0.20f), PgLine = new Color(1f, 1f, 1f, 0.12f);

        private void RefreshContent(VisualElement content)
        {
            string status = PageStatus();
            if (!_pgDirty && _pgVersion == _panel.DataVersion && content.hierarchy.childCount > 0)
            {
                if (_pgStatus != null && _pgStatus.text != status) _pgStatus.text = status;
                // Yeniden kurulumdan sonraki turda (yerleşim hesaplanmış olur) eski kaydırma konumu geri verilir.
                if (_pgPendingScroll > 0 && _pgScroll != null)
                {
                    try { _pgScroll.scrollOffset = new Vector2(0f, _pgPendingScroll); } catch (Exception) { }
                    _pgPendingScroll = 0;
                }
                if (_pgPendingSide > 0 && _pgSideScroll != null)
                {
                    try { _pgSideScroll.scrollOffset = new Vector2(0f, _pgPendingSide); } catch (Exception) { }
                    _pgPendingSide = 0;
                }
                return;
            }
            // Sağdaki lig listesinin kaydırması her yeniden kurulumda korunur (lig seçince liste başa dönmesin).
            _pgPendingSide = 0;
            if (_pgSideScroll != null) { try { _pgPendingSide = _pgSideScroll.scrollOffset.y; } catch (Exception) { } }
            _pgSideScroll = null;
            // Denetim #27 (04.12.2026): yalnızca veri değiştiyse (parçalı güncellemede her lig bitince) kaydırma konumu korunur;
            // kullanıcı sekme/lig değiştirdiyse (_pgDirty) baştan.
            _pgPendingScroll = 0;
            if (!_pgDirty && _pgScroll != null) { try { _pgPendingScroll = _pgScroll.scrollOffset.y; } catch (Exception) { } }
            _pgScroll = null;
            _pgDirty = false;
            _pgVersion = _panel.DataVersion;
            _pgHandlers.Clear();
            content.Clear();
            try { content.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            content.style.paddingTop = new StyleLength(16f);
            content.style.paddingBottom = new StyleLength(14f);
            BuildContent(content, status);
        }

        private string PageStatus()
        {
            string career = CurrentCareerName ?? "-";
            string date = _lastSeenDate?.ToString("d MMM yyyy", CultureInfo.InvariantCulture) ?? "-";
            bool notStarted = CareerActive == false;
            string next = notStarted ? "-" : _nextAutoCheck?.ToString("d MMM yyyy", CultureInfo.InvariantCulture) ?? "-";
            string state = !Plugin.Enabled.Value ? "Off" : _reader.Busy || _cycle != null ? "Updating…" : notStarted ? "Not started" : "Ready";
            return $"{career}   ·   {date}   ·   Next update {next}   ·   {state}";
        }

        private void BuildContent(VisualElement content, string status)
        {
            var like = _navLabel;
            // Başlık satırı: "Dynamic Ability" + sağda durum.
            var head = Row();
            head.style.height = new StyleLength(34f);
            var title = GameLabel("Dynamic Ability", like, _navTextOn);
            title.style.fontSize = new StyleLength(22f);
            head.Add(title);
            var spacer = new VisualElement(); spacer.style.flexGrow = new StyleFloat(1f); spacer.pickingMode = PickingMode.Ignore;
            head.Add(spacer);
            _pgStatus = GameLabel(status, like, _navTextOff);
            head.Add(_pgStatus);
            content.Add(head);

            var leagues = _panel.LeaguePanels().Where(d => d.League != null).ToList();
            if (leagues.Count == 0)
            {
                // Denetim (04.12.2026): gün ayardan; FMDY kapalı / kariyerde başlatılmamışken ayrı metin.
                int day = Plugin.UpdateDayOfMonth.Value;
                string when = day <= 0 ? "about every 18 days" : $"on day {day} of every second month";
                string why = !Plugin.Enabled.Value ? "FMDY is turned off. Turn it on with Ctrl+F9 or in the FMDY app."
                    : CareerActive == false ? "FMDY is not started in this career. Press Ctrl+F9 and choose \"Start FMDY in this career\" (or use the FMDY app)."
                    : $"No data yet for this career. FMDY reads the leagues on its next update ({when}); you can also press \"Update now\" in Ctrl+F9.";
                var none = GameLabel(why, like, _navTextOff);
                none.style.marginTop = new StyleLength(20f);
                try { none.style.whiteSpace = new StyleEnum<WhiteSpace>(WhiteSpace.Normal); } catch (Exception) { }
                content.Add(none);
                return;
            }
            // Ana ekran + sağda lig kutuları (07.12.2026, kullanıcı: "dashboard, görsellik; ligler sağda kutucuklarla"). Önceki
            // 21 lig sekmesi satırının yerine sağdaki liste; ilk açılışta ana ekran.
            if (_pgLeague == null || (_pgLeague != HomeKey && !leagues.Any(d => d.League == _pgLeague)))
            {
                _pgLeague = HomeKey;
                _pgTab = 0; _pgStack.Clear();
            }
            var body = Row();
            try { body.style.alignItems = new StyleEnum<Align>(Align.Stretch); } catch (Exception) { }
            body.style.flexGrow = new StyleFloat(1f);
            body.style.flexShrink = new StyleFloat(1f);
            body.style.marginTop = new StyleLength(10f);
            var main = new VisualElement();
            main.pickingMode = PickingMode.Ignore;
            main.style.flexGrow = new StyleFloat(1f); main.style.flexShrink = new StyleFloat(1f); main.style.flexBasis = new StyleLength(0f);
            try { main.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            try { main.style.overflow = new StyleEnum<Overflow>(Overflow.Hidden); } catch (Exception) { }
            body.Add(main);
            body.Add(BuildLeagueList(leagues));
            content.Add(body);
            if (_pgLeague == HomeKey) { BuildHome(main, leagues); return; }
            content = main;
            var data = leagues.First(d => d.League == _pgLeague);

            var full = GameLabel(_pgLeague == PanelDataBuilder.NationalKey ? "International tournaments" : FullLeagueName(_pgLeague), like, _navTextOn);
            full.style.fontSize = new StyleLength(20f);
            content.Add(full);
            content.Add(Divider(4f));

            if (_pgStack.Count > 0 && data.Details.TryGetValue(_pgStack[_pgStack.Count - 1].Key, out var detail))
            {
                BuildDetail(content, data, detail, _pgStack[_pgStack.Count - 1]);
                return;
            }
            _pgStack.Clear();

            // Alt sekmeler.
            if (data.Tabs.Count > 0)
            {
                if (_pgTab >= data.Tabs.Count) _pgTab = 0;
                var tabRow = Row();
                tabRow.style.marginTop = new StyleLength(6f);
                for (int i = 0; i < data.Tabs.Count; i++)
                {
                    int index = i;
                    tabRow.Add(TabButton(Tr(data.Tabs[i].Label), i == _pgTab, () => { _pgTab = index; }, 0.92f));
                }
                content.Add(tabRow);
            }

            // Sayaçlar (oyunun başlık sütunları gibi: soluk etiket, altında değer).
            if (data.Tiles.Count > 0)
            {
                var tiles = Row();
                tiles.style.marginTop = new StyleLength(12f);
                tiles.style.marginBottom = new StyleLength(10f);
                foreach (var (label, value) in data.Tiles)
                {
                    var tile = new VisualElement();
                    tile.pickingMode = PickingMode.Ignore;
                    tile.style.marginRight = new StyleLength(34f);
                    tile.Add(GameLabel(label == "Oyuncu" ? "Players" : Tr(label), like, _navTextOff));
                    var v = GameLabel(value, like, _navTextOn);
                    v.style.fontSize = new StyleLength(20f);
                    tile.Add(v);
                    tiles.Add(tile);
                }
                content.Add(tiles);
            }

            if (data.Tabs.Count == 0)
            {
                content.Add(Note(Tr(data.Notice ?? "Nothing to show yet.")));
                return;
            }
            var table = data.Tabs[_pgTab];
            content.Add(Note(TabNote(table.Label)));
            BuildTable(content, data, table, null);
        }

        // ── Ayrıntı (takım / oyuncu) ─────────────────────────────────────

        private void BuildDetail(VisualElement content, PanelData data, PanelTable detail, PgDetail d)
        {
            var like = _navLabel;
            var top = Row();
            top.style.marginTop = new StyleLength(8f);
            string back = _pgStack.Count > 1 ? _pgStack[_pgStack.Count - 2].Team ?? "Back"
                        : _pgStack.Count == 1 && _pgStack[0].Home ? "Overview"
                        : data.Tabs.Count > _pgTab ? Tr(data.Tabs[_pgTab].Label) : "Back";
            top.Add(TabButton("‹  " + back, false, () =>
            {
                if (_pgStack.Count == 0) return;
                bool home = _pgStack.Count == 1 && _pgStack[0].Home; // ana ekrandan açıldıysa ana ekrana dön
                _pgStack.RemoveAt(_pgStack.Count - 1);
                if (home) _pgLeague = HomeKey;
            }, 0.95f));
            content.Add(top);

            bool isPlayer = d.Key.StartsWith("p:", StringComparison.Ordinal);
            var name = GameLabel(isPlayer ? detail.Label : d.Team ?? detail.Label, like, _navTextOn);
            name.style.fontSize = new StyleLength(20f);
            name.style.marginTop = new StyleLength(8f);
            content.Add(name);

            if (isPlayer)
            {
                // Özet: tıklanan satırdan (takım, yaş, mevki, maç, puan/beklenti) + form ve gelişim.
                string Cell(string header)
                {
                    int i = d.Header == null ? -1 : Array.IndexOf(d.Header, header);
                    return i >= 0 && d.Row != null && i < d.Row.Length ? d.Row[i] : null;
                }
                var parts = new List<string>();
                string team = Cell("Takım") ?? d.Team;
                if (!string.IsNullOrEmpty(team) && team != "-") parts.Add(team);
                if (Cell("Yaş") is string age && age != "-") parts.Add("Age " + age);
                if (Cell("Mevki") is string pos && pos != "-") parts.Add(pos);
                if (Cell("Maç") is string apps && apps != "-") parts.Add(apps + " league apps");
                if (Cell("Puan / beklenti") is string re && re != "-")
                {
                    var bits = Tr(re).Split('/');
                    parts.Add(bits.Length == 2 ? $"Rating {bits[0].Trim()} (exp. {bits[1].Trim()})" : "Rating " + Tr(re));
                }
                content.Add(Note(string.Join("   ·   ", parts)));
                var facts = Row();
                facts.style.marginTop = new StyleLength(6f);
                facts.style.marginBottom = new StyleLength(8f);
                foreach (var (label, h) in new[] { ("Recent form", "Son form"), ("Season growth", "Sezon gelişimi"), ("This period", "Bu ay") })
                {
                    string v = Cell(h);
                    if (v == null) continue;
                    var box = new VisualElement();
                    box.pickingMode = PickingMode.Ignore;
                    box.style.marginRight = new StyleLength(34f);
                    box.Add(GameLabel(label, like, _navTextOff));
                    box.Add(CellView(v, like, 16f));
                    facts.Add(box);
                }
                content.Add(facts);
                content.Add(Note("Every update, newest first. A decision looks at the last ~10 matches, not only the matches of that period."));
                // "Neden" (serbest Türkçe) sütunu gösterilmez.
                BuildTable(content, data, detail, new[] { "Neden" });
            }
            else
            {
                content.Add(Note("The team's players this season. Click a header to sort; \"View\" opens a player."));
                BuildTable(content, data, detail, null);
            }
        }

        // ── Tablo ────────────────────────────────────────────────────────

        private void BuildTable(VisualElement content, PanelData data, PanelTable table, string[] hide)
        {
            var like = _navLabel;
            var columns = new List<int>();
            for (int i = 0; i < table.Header.Length; i++)
                if (hide == null || !hide.Contains(table.Header[i])) columns.Add(i);
            float total = columns.Sum(i => table.Widths != null && i < table.Widths.Length ? table.Widths[i] : 10f);
            float W(int i) => (table.Widths != null && i < table.Widths.Length ? table.Widths[i] : 10f) * 100f / Math.Max(1f, total);

            var header = Row();
            header.style.height = new StyleLength(26f);
            header.style.marginTop = new StyleLength(6f);
            header.style.paddingLeft = new StyleLength(10f); header.style.paddingRight = new StyleLength(10f);
            foreach (int i in columns)
            {
                string text = Tr(table.Header[i]);
                if (table.SortColumn == i) text += table.SortDescending ? "  ↓" : "  ↑";
                VisualElement cell;
                if (table.Sortable && !string.IsNullOrEmpty(table.Header[i]))
                {
                    int column = i;
                    cell = PlainButton(text, like, _navTextOff, () =>
                    {
                        bool desc = table.SortColumn == column ? !table.SortDescending : true;
                        table.Sort(column, desc);
                    });
                }
                else cell = GameLabel(text, like, _navTextOff);
                cell.style.width = new StyleLength(Length.Percent(W(i)));
                cell.style.flexShrink = new StyleFloat(0f);
                header.Add(cell);
            }
            content.Add(header);
            content.Add(Divider(0f));

            if (table.Rows.Count == 0)
            {
                content.Add(Note(table.Empty != null && table.Empty.Contains("kimse") ? "Nobody in this list." : "Nothing here yet."));
                return;
            }

            var scroll = new ScrollView(ScrollViewMode.Vertical);
            _pgScroll = scroll;
            scroll.style.flexGrow = new StyleFloat(1f);
            scroll.style.flexShrink = new StyleFloat(1f);
            int shown = Math.Min(table.Rows.Count, Math.Min(table.MaxRows, PgMaxRows));
            for (int r = 0; r < shown; r++)
            {
                var cells = table.Rows[r];
                bool own = r < table.Highlight.Count && table.Highlight[r];
                string key = r < table.Keys.Count ? table.Keys[r] : null;
                var row = Row();
                row.style.height = new StyleLength(30f);
                row.style.paddingLeft = new StyleLength(10f); row.style.paddingRight = new StyleLength(10f);
                row.style.marginBottom = new StyleLength(2f);
                row.style.backgroundColor = new StyleColor(own ? PgOwn : r % 2 == 0 ? PgRowA : PgRowB);
                foreach (int i in columns)
                {
                    string raw = i < cells.Length ? cells[i] : "";
                    VisualElement cell;
                    if (raw == "Gör" && key != null && data.Details.ContainsKey(key))
                    {
                        var h = table.Header; var rowCells = cells; string k = key;
                        string team = table.Header.Length > 0 && table.Header[0] == "Takım" ? cells[0] : _pgStack.Count > 0 ? _pgStack[_pgStack.Count - 1].Team : null;
                        cell = PlainButton("View", like, _navTextOn, () =>
                            _pgStack.Add(new PgDetail { Key = k, Header = h, Row = rowCells, Team = k.StartsWith("t:", StringComparison.Ordinal) ? k.Substring(2) : team }));
                    }
                    else cell = CellView(raw, like, 0f);
                    cell.style.width = new StyleLength(Length.Percent(W(i)));
                    cell.style.flexShrink = new StyleFloat(0f);
                    row.Add(cell);
                }
                scroll.Add(row);
            }
            content.Add(scroll);
            if (table.Rows.Count > shown)
                content.Add(Note($"Showing the first {shown} of {table.Rows.Count}. Sort by a column to see others."));
        }

        /// <summary>
        /// Hücre: form işaretleri (■■■□□□ İyi) oyunun basamak çubuğu gibi 6 basamak + kelime; ▲/▼ yeşil/kırmızı; kalanı düz yazı.
        /// </summary>
        private VisualElement CellView(string raw, TextElement like, float size)
        {
            string text = Tr(raw ?? "");
            var trimmed = text.TrimStart();
            if (trimmed.Length > 0 && (trimmed[0] == '■' || trimmed[0] == '□'))
            {
                int filled = trimmed.TakeWhile(ch => ch == '■' || ch == '□').Count(ch => ch == '■');
                int steps = trimmed.TakeWhile(ch => ch == '■' || ch == '□').Count();
                string word = trimmed.Substring(steps).Trim();
                int level = filled - 3; // 3 = beklendiği gibi
                Color fill = level <= -3 ? LevelColor[0] : level == -2 ? LevelColor[1] : level == -1 ? LevelColor[3]
                           : level == 0 ? Flat : level == 1 ? LevelColor[5] : level == 2 ? LevelColor[6] : LevelColor[8];
                var box = Row();
                try { box.style.overflow = new StyleEnum<Overflow>(Overflow.Hidden); } catch (Exception) { }
                var bar = Row();
                bar.style.marginRight = new StyleLength(8f);
                for (int i = 0; i < steps; i++)
                {
                    var seg = new VisualElement();
                    seg.pickingMode = PickingMode.Ignore;
                    seg.style.width = new StyleLength(8f); seg.style.height = new StyleLength(4f);
                    seg.style.marginRight = new StyleLength(2f);
                    seg.style.backgroundColor = new StyleColor(i < filled ? fill : new Color(1f, 1f, 1f, 0.16f));
                    bar.Add(seg);
                }
                box.Add(bar);
                var l = GameLabel(word, like, _navTextOn);
                if (size > 0) l.style.fontSize = new StyleLength(size);
                Ellipsis(l);
                box.Add(l);
                return box;
            }
            Color color = _navTextOn;
            if (trimmed.StartsWith("▲", StringComparison.Ordinal)) color = LevelColor[6];
            else if (trimmed.StartsWith("▼", StringComparison.Ordinal)) color = LevelColor[1];
            else if (trimmed == "-" || trimmed == "—" || trimmed.StartsWith("— ", StringComparison.Ordinal)) color = _navTextOff;
            var label = GameLabel(text, like, color);
            if (size > 0) label.style.fontSize = new StyleLength(size);
            Ellipsis(label);
            return label;
        }

        // ── Öğeler ───────────────────────────────────────────────────────

        private Label Note(string text)
        {
            var n = GameLabel(text, _navLabel, _navTextOff);
            n.style.marginTop = new StyleLength(6f);
            try { n.style.whiteSpace = new StyleEnum<WhiteSpace>(WhiteSpace.Normal); } catch (Exception) { }
            return n;
        }

        private static VisualElement Divider(float top)
        {
            var d = new VisualElement();
            d.pickingMode = PickingMode.Ignore;
            d.style.height = new StyleLength(1f);
            d.style.marginTop = new StyleLength(top);
            d.style.backgroundColor = new StyleColor(PgLine);
            d.style.flexShrink = new StyleFloat(0f);
            return d;
        }

        private static void Ellipsis(Label l)
        {
            try { l.style.overflow = new StyleEnum<Overflow>(Overflow.Hidden); } catch (Exception) { }
            try { l.style.whiteSpace = new StyleEnum<WhiteSpace>(WhiteSpace.NoWrap); } catch (Exception) { }
            try { l.style.textOverflow = new StyleEnum<TextOverflow>(TextOverflow.Ellipsis); } catch (Exception) { }
        }

        /// <summary>Oyunun sekmeleri gibi: yazı + seçiliyken 2 px alt çizgi; seçili değilse soluk.</summary>
        private Button TabButton(string text, bool active, Action onClick, float scale)
        {
            var b = PlainButton(text, _navLabel, active ? _navTextOn : _navTextOff, onClick);
            try { b.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            b.style.marginRight = new StyleLength(18f);
            b.style.paddingBottom = new StyleLength(4f);
            b.style.borderBottomWidth = new StyleFloat(2f);
            b.style.borderBottomColor = new StyleColor(active ? _navTextOn : new Color(0, 0, 0, 0));
            float size = 15f;
            try { var s = _navLabel?.resolvedStyle.fontSize ?? 0f; if (s >= 9 && s <= 24) size = s; } catch (Exception) { }
            b.style.fontSize = new StyleLength(size * scale);
            return b;
        }

        /// <summary>Arka plansız, çerçevesiz düğme; yazı oyunun yazı tipinde. Tıklama işi bir sonraki karede yeniden kurar.</summary>
        private Button PlainButton(string text, TextElement like, Color color, Action onClick)
        {
            var handler = DelegateSupport.ConvertDelegate<Il2CppSystem.Action>(new Action(() =>
            {
                try { onClick(); }
                catch (Exception e) { Plugin.L.LogWarning("FMDY sayfası: " + e.Message); }
                _pgDirty = true; _navTickAt = -1;
            }));
            _pgHandlers.Add(handler);
            var b = new Button();
            b.text = text;
            b.add_clicked(handler);
            b.style.backgroundColor = new StyleColor(new Color(0, 0, 0, 0));
            b.style.borderLeftWidth = new StyleFloat(0f); b.style.borderRightWidth = new StyleFloat(0f);
            b.style.borderTopWidth = new StyleFloat(0f); b.style.borderBottomWidth = new StyleFloat(0f);
            b.style.marginLeft = new StyleLength(0f); b.style.marginRight = new StyleLength(0f);
            b.style.marginTop = new StyleLength(0f); b.style.marginBottom = new StyleLength(0f);
            b.style.paddingLeft = new StyleLength(0f); b.style.paddingRight = new StyleLength(0f);
            b.style.paddingTop = new StyleLength(2f); b.style.paddingBottom = new StyleLength(2f);
            b.style.color = new StyleColor(color);
            try { b.style.unityTextAlign = new StyleEnum<TextAnchor>(TextAnchor.MiddleLeft); } catch (Exception) { }
            b.style.flexShrink = new StyleFloat(0f);
            if (like != null)
            {
                try { var s = like.resolvedStyle.fontSize; if (s >= 9 && s <= 24) b.style.fontSize = new StyleLength(s); } catch (Exception) { }
                try
                {
                    var font = like.resolvedStyle.unityFontDefinition;
                    if (font.fontAsset != null || font.font != null) b.style.unityFontDefinition = new StyleFontDefinition(font);
                }
                catch (Exception) { }
            }
            return b;
        }

        // ── İngilizce ────────────────────────────────────────────────────

        private static string TabNote(string label)
        {
            switch (label)
            {
                case "Sezon": return "The players who gained or lost the most this season through performance (the game's own development not included). Your club is highlighted.";
                case "Yükselenler": return "Biggest risers this season, by performance against expectation. \"View\" opens a player.";
                case "Düşenler": return "Biggest fallers this season, by performance against expectation.";
                case "Bu ay": return "Players who rose or fell in the latest update. Your club first.";
                case "Formdakiler": return "Playing well above their own level over recent weeks.";
                case "Takımlar": return "Clubs of the league by season average rating. \"View\" opens the squad, and from there a player.";
                case "Oyuncular": return "Every player of the league (by season growth). Click a header to sort.";
                default: return "Click a header to sort.";
            }
        }

        private static readonly Dictionary<string, string> TrExact = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["Sezon"] = "Season", ["Yükselenler"] = "Risers", ["Düşenler"] = "Fallers", ["Bu ay"] = "This period",
            ["Formdakiler"] = "In form", ["Takımlar"] = "Teams", ["Oyuncular"] = "Players",
            ["Oyuncu"] = "Player", ["Takım"] = "Team", ["Yaş"] = "Age", ["Mevki"] = "Position", ["Maç"] = "Apps",
            ["Puan / beklenti"] = "Rating / exp.", ["Son form"] = "Recent form", ["Sezon gelişimi"] = "Season growth",
            ["Dakika"] = "Minutes", ["Sezon puanı"] = "Season rating", ["Gelişen"] = "Improved", ["Gerileyen"] = "Declined",
            ["Formdaki"] = "In form", ["Ay"] = "Period", ["Ayın puanı"] = "Rating", ["Ayın formu"] = "Form",
            ["Son maçlar (karar)"] = "Recent matches", ["Beklenti"] = "Expected", ["Karar"] = "Decision", ["Neden"] = "Why",
            ["Lig"] = "League", ["Puan"] = "Rating", ["Turnuva formu"] = "Tournament form", ["Sonuç"] = "Result",
            ["Bu ay güçlenen"] = "Up this period", ["Bu ay gerileyen"] = "Down this period", ["Sezonda gelişen"] = "Improved this season",
            ["Sezonda gerileyen"] = "Declined this season", ["Turnuva"] = "Tournaments", ["Gör"] = "View",
        };

        // Uzun olan önce (ör. "Biraz gelişim" "Gelişim"den önce).
        private static readonly (string tr, string en)[] TrWords =
        {
            ("Beklendiği gibi", "As expected"), ("Olağanüstü", "Outstanding"), ("Çok kötü", "Very poor"), ("Çok iyi", "Very good"),
            ("Kötü", "Poor"), ("Düşük", "Low"), ("İyi", "Good"),
            ("Büyük sıçrama", "Big leap"), ("Güçlü gelişim", "Strong growth"), ("Biraz gelişim", "Slight growth"), ("Gelişim", "Growth"),
            ("Değişmedi", "No change"), ("Biraz gerileme", "Slight decline"), ("Belirgin düşüş", "Clear decline"), ("Sert düşüş", "Big decline"),
            ("Gerileme", "Decline"), ("Belirgin güçlendi", "Clearly improved"), ("Belirgin geriledi", "Clearly declined"), ("Güçlendi", "Improved"), ("Geriledi", "Declined"), ("Kısa süreler", "Few minutes"),
            (" (çoğunlukla yedek)", " (mostly sub)"), (" (sakatlık)", " (injured)"), (" Avrupa", " Europe"), (" kupa", " cup"),
            (" · ŞL", " · CL"), (" · AL", " · EL"), (" · KL", " · ECL"),
            ("Ocak", "Jan"), ("Şubat", "Feb"), ("Mart", "Mar"), ("Nisan", "Apr"), ("Mayıs", "May"), ("Haziran", "Jun"),
            ("Temmuz", "Jul"), ("Ağustos", "Aug"), ("Eylül", "Sep"), ("Ekim", "Oct"), ("Kasım", "Nov"), ("Aralık", "Dec"),
            ("Oca", "Jan"), ("Şub", "Feb"), ("Nis", "Apr"), ("May", "May"), ("Haz", "Jun"), ("Tem", "Jul"), ("Ağu", "Aug"),
            ("Eyl", "Sep"), ("Eki", "Oct"), ("Kas", "Nov"), ("Ara", "Dec"),
        };

        private static readonly Regex DecimalComma = new Regex(@"(\d),(\d)", RegexOptions.Compiled);

        /// <summary>Panelin Türkçe metnini gösterim için İngilizceye çevirir (bilinmeyen metin olduğu gibi kalır: kulüp/lig adları).</summary>
        private static string Tr(string s)
        {
            if (string.IsNullOrEmpty(s)) return s;
            if (TrExact.TryGetValue(s, out var exact)) return exact;
            // Milli turnuva kutucukları: "2028 oyuncu / güçlenen / gerileyen" (denetim 05.12.2026: Türkçe kalıyordu).
            var tile = Regex.Match(s, @"^(\d{4}) (oyuncu|güçlenen|gerileyen)$");
            if (tile.Success) return tile.Groups[1].Value + " " + (tile.Groups[2].Value == "oyuncu" ? "players" : tile.Groups[2].Value == "güçlenen" ? "improved" : "declined");
            // Eski panellerde "▲ Güçlendi (+2)": değişim miktarı gösterilmez (CA ipucu; denetim 04.12.2026).
            if (s.StartsWith("▲ Güçlendi (", StringComparison.Ordinal)) s = "▲ Belirgin güçlendi";
            else if (s.StartsWith("▼ Geriledi (", StringComparison.Ordinal)) s = "▼ Belirgin geriledi";
            string r = s;
            bool marked = r.IndexOfAny(new[] { '■', '□', '▲', '▼', '—' }) >= 0;
            bool monthish = Regex.IsMatch(r, @"^\p{L}+(–\p{L}+)? \d{4}$");
            if (marked || monthish || r.Contains(" (") || r.Contains(" +"))
                foreach (var (tr, en) in TrWords) r = r.Replace(tr, en);
            return DecimalComma.Replace(r, "$1.$2");
        }
    }
}
