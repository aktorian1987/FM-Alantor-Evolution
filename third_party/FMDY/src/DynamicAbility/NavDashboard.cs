using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEngine;
using UnityEngine.UIElements;

namespace DynamicAbility
{
    /// <summary>
    /// FMDY sayfasının ana ekranı ve sağdaki lig listesi (kullanıcı, 07.12.2026: "oyundaki arayüze de bir dashboard yap, biraz
    /// görsellik koy; ligleri sadece dizmişsin. Grafikler, en çok gelişenler; liglere göre liste düzeninde kutucuklar sağda; oyunun
    /// kendi arayüzüne yakın"). Veri: bellekteki lig panelleri (PanelData); CA/PA ya da sayısal değişim yok, yalnızca sayılar
    /// (kaç oyuncu gelişti) ve işaretli değerlendirmeler. Önizleme (oyuna yazılmamış) okumalar "bu dönem" sayılarına girmez.
    /// </summary>
    internal sealed partial class Controller
    {
        private const string HomeKey = "__fmdy_home__";
        private static readonly Color DashCard = new Color(1f, 1f, 1f, 0.045f), DashCardOn = new Color(1f, 1f, 1f, 0.10f),
                                      DashTrack = new Color(1f, 1f, 1f, 0.10f), DashAccent = new Color(0.62f, 0.48f, 1f, 1f);

        private sealed class DashPlayer
        {
            public string League, Key, Name, Team, Growth, Form;
            public string[] Header, Row;
            public double Score;
        }

        private sealed class DashStats
        {
            public int Version = -1, Leagues, Players, SeasonUp, SeasonDown, PeriodUp, PeriodDown, Unchanged;
            public string Season, LastUpdate, OwnTeam;
            public int[] Form = new int[7], Growth = new int[8];
            public List<DashPlayer> Risers = new List<DashPlayer>(), Fallers = new List<DashPlayer>(), InForm = new List<DashPlayer>(), Own = new List<DashPlayer>();
        }

        private DashStats _dash = new DashStats();

        private static int TileValue(PanelData d, string label)
        {
            foreach (var (l, v) in d.Tiles) if (l == label && int.TryParse(v, out int n)) return n;
            return 0;
        }

        // Kayıtlı panel yüklenince Notice başına "Son güncelleme (kayıtlı): " eklenir (LoadSavedPanel) -> Contains.
        private static bool IsPreviewPanel(PanelData d) => d.Notice != null && d.Notice.Contains("Önizleme");

        private static int Marks(string s, char c) => s == null ? 0 : s.Count(ch => ch == c);

        /// <summary>"7,03 / 6,70" -> puan − beklenti (yoksa 0).</summary>
        private static double RatingGap(string s)
        {
            if (string.IsNullOrEmpty(s)) return 0;
            var m = Regex.Match(s, @"(\d+[.,]\d+)\s*/\s*(\d+[.,]\d+)");
            if (!m.Success) return 0;
            double a = double.Parse(m.Groups[1].Value.Replace(',', '.'), CultureInfo.InvariantCulture);
            double b = double.Parse(m.Groups[2].Value.Replace(',', '.'), CultureInfo.InvariantCulture);
            return a - b;
        }

        private DashStats Dashboard(List<PanelData> leagues)
        {
            if (_dash.Version == _panel.DataVersion) return _dash;
            var s = new DashStats { Version = _panel.DataVersion };
            DateTime? PanelDate(PanelData d)
            {
                var dm = Regex.Match(d.Title ?? "", @"(\d{2}\.\d{2}\.\d{4})");
                return dm.Success && DateTime.TryParseExact(dm.Value, "dd.MM.yyyy", CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt) ? dt : (DateTime?)null;
            }
            var real = leagues.Where(x => x.League != PanelDataBuilder.NationalKey).ToList();
            DateTime last = real.Select(d => PanelDate(d) ?? DateTime.MinValue).DefaultIfEmpty(DateTime.MinValue).Max();
            foreach (var d in real)
            {
                s.Leagues++;
                s.Players += TileValue(d, "Oyuncu");
                s.SeasonUp += TileValue(d, "Sezonda gelişen");
                s.SeasonDown += TileValue(d, "Sezonda gerileyen");
                // "Son güncelleme" sayıları: önizleme ve son güncellemeden eski paneller (o lig son durakta okunamadı) girmez.
                bool stale = PanelDate(d) is DateTime pd && last > DateTime.MinValue && pd < last.AddDays(-7);
                if (!IsPreviewPanel(d) && !stale) { s.PeriodUp += TileValue(d, "Bu ay güçlenen"); s.PeriodDown += TileValue(d, "Bu ay gerileyen"); }
                var sm = Regex.Match(d.Subtitle ?? "", @"\d{4}/\d{2,4}");
                if (sm.Success && (s.Season == null || string.CompareOrdinal(sm.Value, s.Season) > 0)) s.Season = sm.Value;

                foreach (var t in d.Tabs)
                {
                    if (t.Header == null) continue;
                    int name = Array.IndexOf(t.Header, "Oyuncu"), team = Array.IndexOf(t.Header, "Takım"), re = Array.IndexOf(t.Header, "Puan / beklenti"),
                        form = Array.IndexOf(t.Header, "Son form"), growth = Array.IndexOf(t.Header, "Sezon gelişimi");
                    if (name < 0 || growth < 0) continue;
                    string C(string[] r, int i) => i >= 0 && i < r.Length ? r[i] : null;
                    DashPlayer P(int i, double score) => new DashPlayer
                    {
                        League = d.League, Key = i < t.Keys.Count ? t.Keys[i] : null, Name = C(t.Rows[i], name), Team = C(t.Rows[i], team),
                        Growth = C(t.Rows[i], growth), Form = C(t.Rows[i], form), Header = t.Header, Row = t.Rows[i], Score = score,
                    };
                    switch (t.Label)
                    {
                        case "Oyuncular":
                            for (int i = 0; i < t.Rows.Count; i++)
                            {
                                var r = t.Rows[i];
                                string f = C(r, form)?.TrimStart();
                                if (!string.IsNullOrEmpty(f) && (f[0] == '■' || f[0] == '□')) s.Form[Math.Min(6, Marks(f.Split(' ')[0], '■'))]++;
                                string g = C(r, growth) ?? "";
                                int up = Marks(g, '▲'), down = Marks(g, '▼');
                                if (up > 0) s.Growth[3 + Math.Min(4, up)]++;
                                else if (down > 0) s.Growth[4 - Math.Min(4, down)]++;
                                else s.Unchanged++;
                                if (d.OwnLeague && i < t.Highlight.Count && t.Highlight[i] && (up > 0 || down > 0))
                                {
                                    var p = P(i, up * 10 - down * 10 + RatingGap(C(r, re)));
                                    s.Own.Add(p); s.OwnTeam ??= p.Team;
                                }
                                else if (d.OwnLeague && i < t.Highlight.Count && t.Highlight[i]) s.OwnTeam ??= C(r, team);
                            }
                            break;
                        case "Yükselenler":
                            for (int i = 0; i < t.Rows.Count; i++) s.Risers.Add(P(i, Marks(C(t.Rows[i], growth), '▲') * 10 + RatingGap(C(t.Rows[i], re))));
                            break;
                        case "Düşenler":
                            for (int i = 0; i < t.Rows.Count; i++) s.Fallers.Add(P(i, Marks(C(t.Rows[i], growth), '▼') * 10 - RatingGap(C(t.Rows[i], re))));
                            break;
                        case "Formdakiler":
                            for (int i = 0; i < t.Rows.Count; i++) s.InForm.Add(P(i, Marks((C(t.Rows[i], form) ?? "").Split(' ')[0], '■') * 1000 - i));
                            break;
                    }
                }
            }
            s.Risers = s.Risers.OrderByDescending(p => p.Score).Take(6).ToList();
            s.Fallers = s.Fallers.OrderByDescending(p => p.Score).Take(6).ToList();
            s.InForm = s.InForm.OrderByDescending(p => p.Score).Take(6).ToList();
            // Kendi kulübün: en büyük değişimler (yükselen ve düşen birlikte), sonra yükselenler üstte.
            s.Own = s.Own.OrderByDescending(p => Math.Abs(p.Score)).Take(6).OrderByDescending(p => p.Score).ToList();
            s.LastUpdate = last == DateTime.MinValue ? null : last.ToString("d MMM yyyy", CultureInfo.InvariantCulture);
            _dash = s;
            return s;
        }

        // ── Ana ekran ────────────────────────────────────────────────────

        private void BuildHome(VisualElement main, List<PanelData> leagues)
        {
            var like = _navLabel;
            var s = Dashboard(leagues);
            var scroll = new ScrollView(ScrollViewMode.Vertical);
            _pgScroll = scroll;
            scroll.style.flexGrow = new StyleFloat(1f);
            scroll.style.flexShrink = new StyleFloat(1f);
            main.Add(scroll);

            var title = GameLabel("Overview", like, _navTextOn);
            title.style.fontSize = new StyleLength(20f);
            scroll.Add(title);
            var sub = new List<string> { $"{s.Leagues} leagues", s.Players.ToString("N0", CultureInfo.InvariantCulture) + " players" };
            if (s.Season != null) sub.Insert(0, s.Season + " season");
            if (s.LastUpdate != null) sub.Add("last update " + s.LastUpdate);
            scroll.Add(Note(string.Join("   ·   ", sub)));

            // Sayaç kartları.
            var kpis = Row();
            try { kpis.style.alignItems = new StyleEnum<Align>(Align.Stretch); } catch (Exception) { }
            kpis.style.marginTop = new StyleLength(12f);
            kpis.Add(Kpi("Improved this season", s.SeasonUp, LevelColor[7], s.Players));
            kpis.Add(Kpi("Declined this season", s.SeasonDown, LevelColor[1], s.Players));
            kpis.Add(Kpi("Up in the last update", s.PeriodUp, LevelColor[6], 0));
            kpis.Add(Kpi("Down in the last update", s.PeriodDown, LevelColor[2], 0));
            kpis.Add(Kpi("Players followed", s.Players, _navTextOn, 0, last: true));
            scroll.Add(kpis);

            // Grafikler.
            var charts = Pair();
            var growthCard = Card("Season growth", $"Players who rose or fell this season, by size. {s.Unchanged.ToString("N0", CultureInfo.InvariantCulture)} players unchanged.");
            string[] gl = { "▼▼▼▼", "▼▼▼", "▼▼", "▼", "▲", "▲▲", "▲▲▲", "▲▲▲▲" };
            Color[] gc = { LevelColor[0], LevelColor[1], LevelColor[2], LevelColor[3], LevelColor[5], LevelColor[6], LevelColor[7], LevelColor[8] };
            growthCard.body.Add(Histogram(s.Growth, gl, gc, true));
            charts.Add(Half(growthCard.card, false));
            var formCard = Card("Form right now", "Every player's recent form against his own level.");
            string[] fl = { "Very poor", "Poor", "Low", "As expected", "Good", "Very good", "Outstanding" };
            Color[] fc = { LevelColor[0], LevelColor[1], LevelColor[3], Flat, LevelColor[5], LevelColor[6], LevelColor[8] };
            formCard.body.Add(Histogram(s.Form, fl, fc, false));
            charts.Add(Half(formCard.card, true));
            scroll.Add(charts);

            // Listeler.
            var lists = Pair();
            lists.Add(Half(PlayerCard("Biggest risers", "Improved most this season, all leagues.", s.Risers, "No player has improved yet this season."), false));
            lists.Add(Half(PlayerCard("Biggest fallers", "Declined most this season, all leagues.", s.Fallers, "No player has declined yet this season."), true));
            scroll.Add(lists);
            var more = Pair();
            more.Add(Half(PlayerCard("Hottest form", "Playing furthest above their own level lately.", s.InForm, "Nobody is in clear form right now.", form: true), false));
            more.Add(Half(PlayerCard(s.OwnTeam != null ? "Your club · " + s.OwnTeam : "Your club", "Your players who rose or fell this season.", s.Own,
                                     s.OwnTeam != null ? "No change in your squad yet this season." : "Your league is not followed."), true));
            scroll.Add(more);
            var foot = Note("Click a player to open his page, or a league on the right for its tables.");
            foot.style.marginTop = new StyleLength(10f);
            scroll.Add(foot);
        }

        private VisualElement Kpi(string label, int value, Color color, int of, bool last = false)
        {
            var box = Box(DashCard);
            box.style.flexGrow = new StyleFloat(1f); box.style.flexBasis = new StyleLength(0f);
            if (!last) box.style.marginRight = new StyleLength(10f);
            box.style.paddingLeft = new StyleLength(14f); box.style.paddingRight = new StyleLength(14f);
            box.style.paddingTop = new StyleLength(10f); box.style.paddingBottom = new StyleLength(10f);
            var v = GameLabel(value.ToString("N0", CultureInfo.InvariantCulture), _navLabel, color);
            v.style.fontSize = new StyleLength(26f);
            box.Add(v);
            var l = GameLabel(label, _navLabel, _navTextOff);
            l.style.fontSize = new StyleLength(13f);
            Ellipsis(l);
            box.Add(l);
            if (of > 0)
            {
                // Oyuncuların ne kadarı: ince çubuk.
                var track = Box(DashTrack); track.style.height = new StyleLength(4f); track.style.marginTop = new StyleLength(8f);
                try { track.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Row); } catch (Exception) { }
                track.Add(Fill(Math.Min(100f, value * 100f / of), color, 4f));
                box.Add(track);
            }
            return box;
        }

        private VisualElement Histogram(int[] values, string[] labels, Color[] colors, bool symbols)
        {
            int max = Math.Max(1, values.Max());
            var chart = Row();
            try { chart.style.alignItems = new StyleEnum<Align>(Align.FlexEnd); } catch (Exception) { }
            chart.style.height = new StyleLength(170f);
            chart.style.marginTop = new StyleLength(10f);
            for (int i = 0; i < values.Length; i++)
            {
                var col = new VisualElement();
                col.pickingMode = PickingMode.Ignore;
                col.style.flexGrow = new StyleFloat(1f); col.style.flexBasis = new StyleLength(0f);
                col.style.marginRight = new StyleLength(i < values.Length - 1 ? 6f : 0f);
                try { col.style.alignItems = new StyleEnum<Align>(Align.Center); } catch (Exception) { }
                try { col.style.justifyContent = new StyleEnum<Justify>(Justify.FlexEnd); } catch (Exception) { }
                col.style.height = new StyleLength(Length.Percent(100f));
                var n = GameLabel(values[i].ToString("N0", CultureInfo.InvariantCulture), _navLabel, values[i] > 0 ? _navTextOn : _navTextOff);
                n.style.fontSize = new StyleLength(12f);
                n.style.marginBottom = new StyleLength(3f);
                col.Add(n);
                var bar = Box(colors[i]);
                bar.style.width = new StyleLength(Length.Percent(72f));
                bar.style.height = new StyleLength(Math.Max(values[i] > 0 ? 3f : 1f, 118f * values[i] / max));
                if (values[i] == 0) bar.style.backgroundColor = new StyleColor(DashTrack);
                col.Add(bar);
                var l = GameLabel(labels[i], _navLabel, symbols ? colors[i] : _navTextOff);
                l.style.fontSize = new StyleLength(symbols ? 12f : 11f);
                l.style.marginTop = new StyleLength(5f);
                Ellipsis(l);
                col.Add(l);
                chart.Add(col);
            }
            return chart;
        }

        private VisualElement PlayerCard(string title, string note, List<DashPlayer> players, string empty, bool form = false)
        {
            var (card, body) = Card(title, note);
            if (players.Count == 0) { body.Add(Note(empty)); return card; }
            var labels = ShortLeagueLabels(players.Select(p => p.League).Distinct());
            foreach (var p in players)
            {
                var pl = p;
                bool open = pl.Key != null && _panel.LeaguePanels().Any(d => d.League == pl.League && d.Details.ContainsKey(pl.Key));
                VisualElement row = open
                    ? ClickBox(() =>
                    {
                        _pgLeague = pl.League; _pgTab = 0; _pgStack.Clear();
                        _pgStack.Add(new PgDetail { Key = pl.Key, Header = pl.Header, Row = pl.Row, Team = pl.Team, Home = true });
                    })
                    : Row();
                try { row.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Row); } catch (Exception) { }
                try { row.style.alignItems = new StyleEnum<Align>(Align.Center); } catch (Exception) { }
                row.style.paddingTop = new StyleLength(5f); row.style.paddingBottom = new StyleLength(5f);
                row.style.borderBottomWidth = new StyleFloat(1f);
                row.style.borderBottomColor = new StyleColor(new Color(1f, 1f, 1f, 0.06f));
                var left = new VisualElement();
                left.pickingMode = PickingMode.Ignore;
                left.style.flexGrow = new StyleFloat(1f); left.style.flexShrink = new StyleFloat(1f); left.style.flexBasis = new StyleLength(0f);
                var n = GameLabel(pl.Name ?? "-", _navLabel, _navTextOn);
                n.style.fontSize = new StyleLength(15f);
                Ellipsis(n);
                left.Add(n);
                string where = (pl.Team ?? "-") + "  ·  " + (labels.TryGetValue(pl.League, out var lg) ? lg : pl.League);
                var w = GameLabel(where, _navLabel, _navTextOff);
                w.style.fontSize = new StyleLength(12f);
                Ellipsis(w);
                left.Add(w);
                row.Add(left);
                var right = CellView(form ? pl.Form : pl.Growth, _navLabel, 13f);
                right.style.width = new StyleLength(Length.Percent(42f));
                right.style.flexShrink = new StyleFloat(0f);
                try { right.style.justifyContent = new StyleEnum<Justify>(Justify.FlexEnd); } catch (Exception) { }
                if (right is Label rl) try { rl.style.unityTextAlign = new StyleEnum<TextAnchor>(TextAnchor.MiddleRight); } catch (Exception) { }
                row.Add(right);
                body.Add(row);
            }
            return card;
        }

        // ── Sağdaki lig listesi ──────────────────────────────────────────

        private VisualElement BuildLeagueList(List<PanelData> leagues)
        {
            var side = new VisualElement();
            side.pickingMode = PickingMode.Ignore;
            side.style.width = new StyleLength(290f);
            side.style.flexShrink = new StyleFloat(0f);
            side.style.marginLeft = new StyleLength(22f);
            try { side.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }

            // Ana ekran kutusu.
            var s = Dashboard(leagues);
            side.Add(LeagueBox("Overview", "All leagues", HomeKey, s.SeasonUp, s.SeasonDown, s.Players, null, null));
            var head = GameLabel("LEAGUES", _navLabel, _navTextOff);
            head.style.fontSize = new StyleLength(12f);
            head.style.marginTop = new StyleLength(10f); head.style.marginBottom = new StyleLength(6f);
            side.Add(head);

            var scroll = new ScrollView(ScrollViewMode.Vertical);
            scroll.style.flexGrow = new StyleFloat(1f);
            scroll.style.flexShrink = new StyleFloat(1f);
            _pgSideScroll = scroll; // kaydırma konumu yeniden kurulunca korunur (RefreshContent)
            // Başka kariyerin seçenekleri gösterilmesin (CompactPanel/LiveLink ile aynı denetim).
            var options = (CurrentCareer != null && _optionsSave == CurrentCareer ? LeagueOptions : null) ?? new List<LeagueOption>();
            var keys = options.Where(o => o.On || o.Own).Select(o => o.Key).ToList();
            foreach (var d in leagues) if (d.League != PanelDataBuilder.NationalKey && !keys.Contains(d.League)) keys.Add(d.League);
            var labels = ShortLeagueLabels(keys);
            foreach (var key in keys)
            {
                var d = leagues.FirstOrDefault(x => x.League == key);
                var o = options.FirstOrDefault(x => x.Key == key);
                SplitKey(key, out var name, out _);
                string label = (o?.Own == true || d?.OwnLeague == true ? "★ " : "") + (labels.TryGetValue(key, out var l) ? l : key);
                if (d != null)
                    scroll.Add(LeagueBox(label, name, key, TileValue(d, "Sezonda gelişen"), TileValue(d, "Sezonda gerileyen"), TileValue(d, "Oyuncu"),
                                         IsPreviewPanel(d) ? "First read · nothing changed yet" : null, null));
                else
                    scroll.Add(LeagueBox(label, name, null, 0, 0, 0, null,
                                         o?.NotPlayed == true ? "NOT PLAYABLE in your save" : "Waiting for its first read"));
            }
            var national = leagues.FirstOrDefault(x => x.League == PanelDataBuilder.NationalKey);
            if (national != null)
                scroll.Add(LeagueBox("International", "National team tournaments", national.League, 0, 0, 0, null, null));
            side.Add(scroll);
            return side;
        }

        /// <summary>Lig kutusu: kısa ad + oyuncu sayısı, liginin tam adı, gelişen (yeşil, soldan) / gerileyen (kırmızı, sağdan) çubuğu.</summary>
        private VisualElement LeagueBox(string label, string name, string key, int up, int down, int players, string note, string problem)
        {
            bool selected = key != null && key == _pgLeague;
            VisualElement box = key != null ? ClickBox(() => { _pgLeague = key; _pgTab = 0; _pgStack.Clear(); }) : Box(DashCard);
            Round(box, 4f);
            box.style.backgroundColor = new StyleColor(selected ? DashCardOn : DashCard);
            box.style.marginBottom = new StyleLength(6f);
            box.style.paddingLeft = new StyleLength(12f); box.style.paddingRight = new StyleLength(12f);
            box.style.paddingTop = new StyleLength(7f); box.style.paddingBottom = new StyleLength(8f);
            box.style.borderLeftWidth = new StyleFloat(3f);
            box.style.borderLeftColor = new StyleColor(selected ? DashAccent : problem != null && problem.StartsWith("NOT", StringComparison.Ordinal) ? LevelColor[0] : new Color(0, 0, 0, 0));
            try { box.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }

            var top = Row();
            var t = GameLabel(label, _navLabel, key != null ? _navTextOn : _navTextOff);
            t.style.fontSize = new StyleLength(15f);
            Ellipsis(t);
            top.Add(t);
            var gap = new VisualElement(); gap.pickingMode = PickingMode.Ignore; gap.style.flexGrow = new StyleFloat(1f);
            top.Add(gap);
            if (players > 0)
            {
                var u = GameLabel("▲ " + up.ToString("N0", CultureInfo.InvariantCulture), _navLabel, LevelColor[7]);
                u.style.fontSize = new StyleLength(12f); u.style.marginRight = new StyleLength(8f);
                top.Add(u);
                var dn = GameLabel("▼ " + down.ToString("N0", CultureInfo.InvariantCulture), _navLabel, LevelColor[1]);
                dn.style.fontSize = new StyleLength(12f);
                top.Add(dn);
            }
            box.Add(top);
            var sub = GameLabel(problem ?? note ?? name ?? "", _navLabel, problem != null && problem.StartsWith("NOT", StringComparison.Ordinal) ? LevelColor[0] : _navTextOff);
            sub.style.fontSize = new StyleLength(12f);
            Ellipsis(sub);
            box.Add(sub);
            if (players > 0)
            {
                var track = Box(DashTrack);
                track.style.height = new StyleLength(4f);
                track.style.marginTop = new StyleLength(6f);
                try { track.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Row); } catch (Exception) { }
                track.Add(Fill(up * 100f / players, LevelColor[7], 4f));
                var mid = new VisualElement(); mid.pickingMode = PickingMode.Ignore; mid.style.flexGrow = new StyleFloat(1f);
                track.Add(mid);
                track.Add(Fill(down * 100f / players, LevelColor[1], 4f));
                box.Add(track);
            }
            return box;
        }

        // ── Öğeler ───────────────────────────────────────────────────────

        private static VisualElement Box(Color background)
        {
            var b = new VisualElement();
            b.pickingMode = PickingMode.Ignore;
            b.style.backgroundColor = new StyleColor(background);
            b.style.flexShrink = new StyleFloat(0f);
            Round(b, 3f);
            try { b.style.overflow = new StyleEnum<Overflow>(Overflow.Hidden); } catch (Exception) { }
            return b;
        }

        private static VisualElement Fill(float percent, Color color, float height)
        {
            var f = new VisualElement();
            f.pickingMode = PickingMode.Ignore;
            f.style.width = new StyleLength(Length.Percent(Math.Max(0f, Math.Min(100f, percent))));
            f.style.height = new StyleLength(height);
            f.style.backgroundColor = new StyleColor(color);
            f.style.flexShrink = new StyleFloat(0f);
            return f;
        }

        private static void Round(VisualElement e, float r)
        {
            var l = new StyleLength(r);
            e.style.borderTopLeftRadius = l; e.style.borderTopRightRadius = l;
            e.style.borderBottomLeftRadius = l; e.style.borderBottomRightRadius = l;
        }

        /// <summary>Başlıklı kart: (kart, içerik).</summary>
        private (VisualElement card, VisualElement body) Card(string title, string note)
        {
            var card = Box(DashCard);
            Round(card, 4f);
            card.style.paddingLeft = new StyleLength(16f); card.style.paddingRight = new StyleLength(16f);
            card.style.paddingTop = new StyleLength(12f); card.style.paddingBottom = new StyleLength(12f);
            try { card.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            var t = GameLabel(title, _navLabel, _navTextOn);
            t.style.fontSize = new StyleLength(16f);
            Ellipsis(t);
            card.Add(t);
            if (!string.IsNullOrEmpty(note))
            {
                var n = GameLabel(note, _navLabel, _navTextOff);
                n.style.fontSize = new StyleLength(12f);
                n.style.marginTop = new StyleLength(2f);
                try { n.style.whiteSpace = new StyleEnum<WhiteSpace>(WhiteSpace.Normal); } catch (Exception) { }
                card.Add(n);
            }
            var body = new VisualElement();
            body.pickingMode = PickingMode.Ignore;
            body.style.marginTop = new StyleLength(6f);
            card.Add(body);
            return (card, body);
        }

        private static VisualElement Pair()
        {
            var row = Row();
            try { row.style.alignItems = new StyleEnum<Align>(Align.Stretch); } catch (Exception) { }
            row.style.marginTop = new StyleLength(12f);
            return row;
        }

        private static VisualElement Half(VisualElement card, bool right)
        {
            card.style.flexGrow = new StyleFloat(1f);
            card.style.flexBasis = new StyleLength(0f);
            card.style.flexShrink = new StyleFloat(1f);
            if (right) card.style.marginLeft = new StyleLength(12f);
            return card;
        }

        /// <summary>İçine öğe konan tıklanabilir kutu (arka plansız düğme; çocuklar tıklamayı düğmeye bırakır).</summary>
        private Button ClickBox(Action onClick)
        {
            var b = PlainButton("", null, _navTextOn, onClick);
            try { b.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            try { b.style.alignItems = new StyleEnum<Align>(Align.Stretch); } catch (Exception) { }
            b.style.paddingTop = new StyleLength(0f); b.style.paddingBottom = new StyleLength(0f);
            return b;
        }
    }
}
