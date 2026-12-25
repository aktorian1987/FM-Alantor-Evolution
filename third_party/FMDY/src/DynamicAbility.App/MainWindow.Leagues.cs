using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;

namespace DynamicAbility.App
{
    /// <summary>
    /// Kariyer başına lig seçimi (kullanıcı, 07.12.2026: "ilk 20 lig; varsayılan ilk 8 açık, kullanıcı FMDY'yi açarken kendisi açıp
    /// kapatsın, diğerleri de ekranda görünsün"). Liste ve varsayılan seçim eklentiden (canli-durum.json "Ligler"); seçim
    /// ligler-&lt;önek&gt;.txt'ye yazılıp "ayarlar" komutu gönderilir. Başlatma kutusunda ve Ayarlar > Leagues'te.
    /// </summary>
    public partial class MainWindow
    {
        private sealed class PickerState { public string Keys, Full; public bool Dirty; }
        private readonly PickerState _startPicker = new PickerState(), _settingsPicker = new PickerState();

        private void UpdateLeaguePickers(LiveStatus st, bool known)
        {
            var list = known && st?.Ligler != null && st.Ligler.Count > 0 ? st.Ligler : null;
            FillPicker(StartLeagues, list, st?.KariyerOnek, _startPicker);
            FillPicker(SetLeagueChecks, list, st?.KariyerOnek, _settingsPicker);
            var vis = list != null ? Visibility.Visible : Visibility.Collapsed;
            StartLeaguesTitle.Visibility = vis; StartLeaguesHint.Visibility = vis; StartLeagues.Visibility = vis;
            BtnSaveLeagues.IsEnabled = list != null;
            StartLeaguesWarn.Text = LeagueChoiceWarn.Text = WarnText(list);
            StartLeaguesWarn.Visibility = LeagueChoiceWarn.Visibility = StartLeaguesWarn.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
            if (list == null && string.IsNullOrEmpty(LeagueChoiceResult.Text))
                LeagueChoiceResult.Text = "Load your career in FM to choose its leagues.";
            else if (list != null && LeagueChoiceResult.Text == "Load your career in FM to choose its leagues.")
                LeagueChoiceResult.Text = "";
        }

        /// <summary>
        /// Lig listesi: hızlı seçim düğmeleri (Top 8 / All / None) + "Top divisions" ve "Second divisions" grupları, her biri 3 sütun
        /// (21 lig; 07.12.2026 kullanıcı: "daha kolay erişilebilir ve anlaşılır"). Liste eklentiden itibar sırasıyla gelir; ülkesi
        /// daha önce geçen lig ikinci lig sayılır.
        /// </summary>
        private static void FillPicker(Panel panel, List<LiveStatus.LeagueEntry> list, string career, PickerState state)
        {
            string keys = list == null ? "" : career + "|" + string.Join(";", list.Select(l => l.Anahtar + (l.Kendi ? "*" : "") + (l.Oynanmiyor ? "!" : "")));
            string full = list == null ? "" : keys + "|" + string.Join("", list.Select(l => l.Acik ? '1' : '0'));
            if (keys == state.Keys && (full == state.Full || state.Dirty)) return; // kullanıcının işaretleri korunur
            state.Keys = keys; state.Full = full; state.Dirty = false;
            panel.Children.Clear();
            if (list == null) return;

            var boxes = new List<CheckBox>();
            var count = new TextBlock { Foreground = Ui.Dim, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(4, 0, 0, 4) };
            void UpdateCount()
            {
                int n = boxes.Count(b => b.IsChecked == true);
                count.Text = $"{n}/{MaxLeaguesOn} on";
                count.Foreground = n > MaxLeaguesOn ? Ui.Down : Ui.Dim;
            }
            var quick = new WrapPanel { Margin = new Thickness(0, 0, 0, 4) };
            void Quick(string text, Func<int, CheckBox, bool> on)
            {
                var b = new Button { Content = text, Padding = new Thickness(12, 4, 12, 4), Margin = new Thickness(0, 0, 8, 4) };
                if (panel.TryFindResource("Ghost") is Style ghost) b.Style = ghost;
                b.Click += (s, e) =>
                {
                    for (int i = 0; i < boxes.Count; i++) if (boxes[i].IsEnabled) boxes[i].IsChecked = on(i, boxes[i]);
                    // Kendi ligi (kilitli, işaretli) sıradakilerden birinin yerini alır: toplam 15'i geçmesin.
                    for (int i = boxes.Count - 1; i >= 0 && boxes.Count(x => x.IsChecked == true) > MaxLeaguesOn; i--)
                        if (boxes[i].IsEnabled && boxes[i].IsChecked == true) boxes[i].IsChecked = false;
                    state.Dirty = true; UpdateCount();
                };
                quick.Children.Add(b);
            }
            Quick("Top 8 only", (i, b) => i < 8);
            Quick($"Top {MaxLeaguesOn}", (i, b) => i < MaxLeaguesOn);
            Quick("None", (i, b) => false);
            quick.Children.Add(count);
            panel.Children.Add(quick);

            var seen = new HashSet<string>();
            var tops = new List<LiveStatus.LeagueEntry>();
            var seconds = new List<LiveStatus.LeagueEntry>();
            foreach (var l in list) (seen.Add(l.Ulke ?? "") ? tops : seconds).Add(l);
            void Group(string title, List<LiveStatus.LeagueEntry> items)
            {
                if (items.Count == 0) return;
                panel.Children.Add(new TextBlock { Text = title, FontWeight = FontWeights.SemiBold, Foreground = Ui.Dim, Margin = new Thickness(0, 8, 0, 2) });
                var grid = new UniformGrid { Columns = 3 };
                foreach (var l in items) grid.Children.Add(MakeBox(l));
                panel.Children.Add(grid);
            }
            CheckBox MakeBox(LiveStatus.LeagueEntry l)
            {
                bool warn = l.Oynanmiyor && !l.Kendi;
                var text = new TextBlock { TextWrapping = TextWrapping.Wrap };
                text.Inlines.Add(new System.Windows.Documents.Run(l.Ulke) { FontWeight = FontWeights.SemiBold });
                text.Inlines.Add(new System.Windows.Documents.Run(" · " + l.Ad) { Foreground = warn ? Ui.Down : Ui.Dim });
                if (l.Kendi) text.Inlines.Add(new System.Windows.Documents.Run("  ★ your league") { Foreground = Ui.Dim });
                if (warn) text.Inlines.Add(new System.Windows.Documents.Run("\nNOT PLAYABLE in your save") { Foreground = Ui.Down, FontWeight = FontWeights.SemiBold, FontSize = 12 });
                if (warn) text.Foreground = Ui.Down;
                var box = new CheckBox
                {
                    Content = text, Tag = l.Anahtar, IsChecked = l.Acik || l.Kendi, IsEnabled = !l.Kendi,
                    Margin = new Thickness(0, 3, 14, 3), VerticalContentAlignment = VerticalAlignment.Top,
                };
                if (warn)
                    box.ToolTip = "FMDY saw that this league is not played in full detail in your save (it was not added as a playable league), "
                                  + "so it is skipped. Add it as a playable league in FM, or turn it off. FMDY checks it again every new season.";
                box.Click += (s, e) =>
                {
                    state.Dirty = true;
                    if (box.IsChecked == true && boxes.Count(b => b.IsChecked == true) > MaxLeaguesOn)
                    {
                        box.IsChecked = false;
                        UpdateCount();
                        MessageBox.Show(Window.GetWindow(box), $"You can follow up to {MaxLeaguesOn} leagues in a career. Turn one off first.",
                                        "FMDY — League limit", MessageBoxButton.OK, MessageBoxImage.Information);
                        return;
                    }
                    UpdateCount();
                    if (warn && box.IsChecked == true)
                        MessageBox.Show(Window.GetWindow(box), $"{l.Ad} ({l.Ulke}) is not a playable league in your save, so FMDY will skip it.\n\n"
                                        + "Add it as a playable league in FM first. FMDY checks it again at the start of every new season.",
                                        "FMDY — League not playable", MessageBoxButton.OK, MessageBoxImage.Warning);
                };
                boxes.Add(box);
                return box;
            }
            Group($"Top divisions ({tops.Count})", tops);
            Group($"Second divisions ({seconds.Count})", seconds);
            UpdateCount();
        }

        /// <summary>Kariyer başına en fazla lig (eklentideki Controller.MaxLeaguesOn ile aynı; kullanıcı 07.12.2026).</summary>
        private const int MaxLeaguesOn = 15;

        private static string WarnText(List<LiveStatus.LeagueEntry> list)
        {
            int warned = list?.Count(l => l.Oynanmiyor && !l.Kendi) ?? 0;
            return warned == 0 ? "" : $"{warned} league{(warned == 1 ? " is" : "s are")} not playable in your save (red): FMDY skips {(warned == 1 ? "it" : "them")}. "
                                      + "Add them as playable leagues in FM, or turn them off.";
        }

        /// <summary>
        /// İşaretli ligler; kendi ligi de (her zaman işaretli) dosyaya yazılır: menajer kulüp değiştirince eski ligi sessizce
        /// düşmesin (denetim 07.12.2026). Liste yoksa null.
        /// </summary>
        private static List<string> CheckedLeagues(Panel panel, out int onCount)
        {
            var boxes = panel.Children.OfType<UniformGrid>().SelectMany(g => g.Children.OfType<CheckBox>()).ToList();
            onCount = boxes.Count(b => b.IsChecked == true);
            if (boxes.Count == 0) return null;
            return boxes.Where(b => b.IsChecked == true).Select(b => (string)b.Tag).ToList();
        }

        private void BtnSaveLeagues_Click(object sender, RoutedEventArgs e)
        {
            var st = LiveStatus.Read();
            string career = st?.KariyerOnek;
            var keys = CheckedLeagues(SetLeagueChecks, out int on);
            if (string.IsNullOrEmpty(career) || keys == null) { LeagueChoiceResult.Text = "Load your career in FM to choose its leagues."; return; }
            if (on == 0) { LeagueChoiceResult.Text = "Turn on at least one league."; return; }
            if (on > MaxLeaguesOn) { LeagueChoiceResult.Text = $"You can follow up to {MaxLeaguesOn} leagues. Turn {on - MaxLeaguesOn} off."; return; }
            try
            {
                LiveStatus.WriteLeagueChoice(career, keys);
                _settingsPicker.Dirty = false;
                _startPicker.Keys = null; // başlatma kutusu da yeni seçimi göstersin
                Send("ayarlar", "Leagues");
                LeagueChoiceResult.Text = $"✓ Saved: {on} leagues. They apply from the next update.";
            }
            catch (Exception ex) { LeagueChoiceResult.Text = "Could not save: " + ex.Message; }
        }
    }
}
