using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace DynamicAbility.App
{
    /// <summary>Ortak renkler, hücre renklendirme ve "işaretler ne anlama geliyor" açıklaması.</summary>
    internal static class Ui
    {
        public static readonly Brush Up = Brush("#63DD4A"), Down = Brush("#F0603A"), Normal = Brush("#F2F3F6"), Dim = Brush("#A3A8B8"),
                                     Warn = Brush("#F0C060"), Panel = Brush("#1A1D26"), Line = Brush("#2B2F3B");

        public static SolidColorBrush Brush(string hex)
        {
            var b = (SolidColorBrush)new BrushConverter().ConvertFromString(hex);
            b.Freeze();
            return b;
        }

        /// <summary>Hücre rengi: ▲ / iyi form yeşil, ▼ / kötü form kırmızı.</summary>
        public static Brush CellColor(string s)
        {
            if (string.IsNullOrEmpty(s)) return Normal;
            s = s.TrimStart();
            if (s.Length == 0) return Normal;
            if (s[0] == '▲') return Up;
            if (s[0] == '▼') return Down;
            if (s[0] == '■' || s[0] == '□') { int n = s.Count(ch => ch == '■'); return n >= 4 ? Up : n <= 2 ? Down : Normal; }
            if (s.StartsWith("Yükselişe")) return Up;
            if (s.StartsWith("Düşüşe")) return Down;
            // Gösterimde çevrilmiş hücre gelirse (En.T: "Yükselişe yakın" -> "Close to a rise").
            if (s.StartsWith("Close to a rise")) return Up;
            if (s.StartsWith("Close to a drop")) return Down;
            return Normal;
        }

        public static TextBlock Text(string text, double size = 14, Brush color = null, bool bold = false, bool wrap = true) => new()
        {
            Text = text, FontSize = size, Foreground = color ?? Normal, FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
            TextWrapping = wrap ? TextWrapping.Wrap : TextWrapping.NoWrap,
        };

        // word: eklentinin hücre sözcüğü (Türkçe veri; başka dosyalar hücre kurarken kullanır, gösterimde En.T çevirir); help: İngilizce açıklama.
        public static readonly (string sign, string word, string help)[] FormLevels =
        {
            ("■■■■■■", "Olağanüstü", "far above expectation"),
            ("■■■■■□", "Çok iyi", "clearly above expectation"),
            ("■■■■□□", "İyi", "slightly above expectation"),
            ("■■■□□□", "Beklendiği gibi", "playing at their level"),
            ("■■□□□□", "Düşük", "slightly below expectation"),
            ("■□□□□□", "Kötü", "clearly below expectation"),
            ("□□□□□□", "Çok kötü", "far below expectation"),
        };

        public static readonly (string sign, string word)[] GrowthLevels =
        {
            ("▲▲▲▲", "Büyük sıçrama"), ("▲▲▲", "Güçlü gelişim"), ("▲▲", "Gelişim"), ("▲", "Biraz gelişim"),
            ("—", "Değişmedi"),
            ("▼", "Biraz gerileme"), ("▼▼", "Gerileme"), ("▼▼▼", "Belirgin düşüş"), ("▼▼▼▼", "Sert düşüş"),
        };

        /// <summary>Form, sezon gelişimi ve diğer sütunların açıklaması (Yardım sayfası ve lig ekranındaki "Nasıl okunur?").</summary>
        public static FrameworkElement Legend()
        {
            var grid = new Grid();
            for (int i = 0; i < 3; i++) grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var form = Column("Recent form", "The player's rating in recent matches, compared with the rating expected for the player's own level.");
            foreach (var l in FormLevels) form.Children.Add(Row(l.sign, En.T(l.word), CellColor(l.sign), l.help));
            Grid.SetColumn(form, 0); grid.Children.Add(form);

            var growth = Column("Season growth", "The total change FMDY has given the player this season (the game's own development not included).");
            foreach (var l in GrowthLevels) growth.Children.Add(Row(l.sign, En.T(l.word), CellColor(l.sign), null));
            Grid.SetColumn(growth, 1); grid.Children.Add(growth);

            var other = Column("Other columns", null);
            other.Children.Add(Pair("Rating / exp.", "Average match rating in the league / the rating expected for the player's level and position. If the rating is above the expectation, the player is doing well."));
            other.Children.Add(Pair("This period", "In the last update: ▲ improved, ▼ declined or — no change."));
            other.Children.Add(Pair("Outlook", "On the player's page: how close the player is to a rise or a drop at the next update."));
            other.Children.Add(Pair("Highlighted row", "Players of your club."));
            Grid.SetColumn(other, 2); grid.Children.Add(other);
            return grid;
        }

        private static StackPanel Column(string title, string help)
        {
            var sp = new StackPanel { Margin = new Thickness(0, 0, 24, 0) };
            sp.Children.Add(Text(title, 14.5, null, true));
            if (help != null) { var h = Text(help, 12.5, Dim); h.Margin = new Thickness(0, 2, 0, 8); sp.Children.Add(h); }
            else sp.Children.Add(new Border { Height = 8 });
            return sp;
        }

        private static FrameworkElement Row(string sign, string word, Brush color, string help)
        {
            var dp = new DockPanel { Margin = new Thickness(0, 2, 0, 2) };
            var s = Text(sign, 13, color, false, false); s.Width = 74; s.FontFamily = new FontFamily("Segoe UI Symbol");
            dp.Children.Add(s);
            var w = Text(word, 13.5, color); w.ToolTip = help;
            dp.Children.Add(w);
            return dp;
        }

        private static FrameworkElement Pair(string label, string text)
        {
            var sp = new StackPanel { Margin = new Thickness(0, 0, 0, 8) };
            sp.Children.Add(Text(label, 13.5, null, true));
            sp.Children.Add(Text(text, 12.5, Dim));
            return sp;
        }
    }
}
