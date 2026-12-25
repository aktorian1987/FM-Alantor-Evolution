using System;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace DynamicAbility.App
{
    public partial class App : Application
    {
        /// <summary>
        /// Geliştirme testi: "FMDY.exe --render &lt;kariyer öneki&gt; &lt;takım ya da oyuncu adı | -&gt; &lt;çıktı.png&gt;" Ligler sayfasını ekran dışı
        /// bir pencerede açar, istenen sayfayı görüntü dosyasına çizer ve kapanır (kullanıcının ekranına ve farelerine dokunmadan
        /// arayüzü doğrulamak için). Normal açılışta etkisi yoktur.
        /// </summary>
        protected override void OnStartup(StartupEventArgs e)
        {
            if (e.Args.Length >= 4 && e.Args[0] == "--render")
            {
                ShutdownMode = ShutdownMode.OnExplicitShutdown;
                base.OnStartup(e);
                try { Render(e.Args[1], e.Args[2], e.Args[3]); }
                catch (Exception ex) { File.WriteAllText(e.Args[3] + ".error.txt", ex.ToString()); }
                Shutdown();
                return;
            }
            base.OnStartup(e);
            // Denetim (04.12.2026): beklenmeyen hata uygulamayı kapatıyordu (ör. oyun ayar dosyasını yazarken okuma) -> yakalanır,
            // dosyaya yazılır, kullanıcıya kısa bir uyarı; uygulama açık kalır.
            DispatcherUnhandledException += (s, ex) =>
            {
                ex.Handled = true;
                try
                {
                    string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FMDY");
                    Directory.CreateDirectory(dir);
                    File.AppendAllText(Path.Combine(dir, DataNames.AppErrorsFile), $"{DateTime.Now.IsoTime()} {ex.Exception}\n\n");
                }
                catch (Exception) { }
                if ((DateTime.Now - _lastErrorShown).TotalSeconds < 10) return;
                _lastErrorShown = DateTime.Now;
                MessageBox.Show("Something unexpected went wrong; the app keeps running. If it happens again, close the app and open it again.\n\n" + ex.Exception.Message,
                                "FMDY", MessageBoxButton.OK, MessageBoxImage.Warning);
            };
            // 08.12.2026: dosya adları İngilizce. Uygulama yalnızca kendi ayar klasörünü taşır. Veri klasörünü eklenti taşır (10.12.2026
            // denetim: yeni uygulama eski eklentiyle çalışırsa adları değiştirip eski eklentiyi kör bırakıyordu).
            DataNames.MigrateAppFolder(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData));
            new MainWindow().Show(); // App.xaml'da StartupUri yok: --render sırasında ana pencere açılmasın
        }

        private static DateTime _lastErrorShown = DateTime.MinValue;

        private void Render(string career, string name, string output)
        {
            GameFolder.Detect();
            if (name == "ana" || name == "ayarlar" || name.StartsWith("rapor") || name.StartsWith("sayfa:"))
            {
                // Ana pencere ekran dışında: ana sayfa (ya da Ayarlar) görüntüsü.
                if (career != "-") DynamicAbility.App.MainWindow.DebugCareer = career;
                var main = new DynamicAbility.App.MainWindow { Left = -6000, Top = -6000, Width = 1360, Height = name == "ana" ? 1250 : 1700, WindowStartupLocation = WindowStartupLocation.Manual, ShowActivated = false, ShowInTaskbar = false };
                main.Show();
                if (name == "ayarlar") main.DebugPage(4);
                if (name.StartsWith("sayfa:") && int.TryParse(name.Substring(6), out int page)) main.DebugPage(page); // --render: herhangi bir sayfa
                if (name.StartsWith("rapor"))
                {
                    main.DebugPage(2);
                    var ps = name.Split(':'); // rapor[:sezon[:sekme]]
                    if (ps.Length > 1) { Dispatcher.Invoke(() => { }, DispatcherPriority.ApplicationIdle); main.DebugReport(ps[1], ps.Length > 2 ? ps[2] : null); }
                }
                var until = DateTime.Now.AddSeconds(8);
                while (DateTime.Now < until) { Dispatcher.Invoke(() => { }, DispatcherPriority.ApplicationIdle); System.Threading.Thread.Sleep(100); }
                var root = (FrameworkElement)main.Content;
                var shot = new RenderTargetBitmap((int)root.ActualWidth, (int)root.ActualHeight, 96, 96, PixelFormats.Pbgra32);
                var v = new DrawingVisual();
                using (var dc = v.RenderOpen())
                {
                    dc.DrawRectangle(main.Background, null, new Rect(0, 0, root.ActualWidth, root.ActualHeight));
                    dc.DrawRectangle(new VisualBrush(root), null, new Rect(0, 0, root.ActualWidth, root.ActualHeight));
                }
                shot.Render(v);
                var png = new PngBitmapEncoder();
                png.Frames.Add(BitmapFrame.Create(shot));
                using (var fs = File.Create(output)) png.Save(fs);
                main.Close();
                return;
            }
            var view = new LeaguesView { Margin = new Thickness(32, 26, 32, 20) };
            var win = new Window
            {
                Width = 1360, Height = 1500, Left = -6000, Top = -6000, WindowStyle = WindowStyle.None, ShowInTaskbar = false, ShowActivated = false,
                Background = (Brush)FindResource("Bg"), Foreground = Ui.Normal, Content = view, FontFamily = new FontFamily("Segoe UI"), FontSize = 14,
            };
            win.Show();
            view.Init(career);
            if (name != "-") view.DebugOpen(name);
            for (int i = 0; i < 3; i++) Dispatcher.Invoke(() => { }, DispatcherPriority.ApplicationIdle);
            win.UpdateLayout();
            Dispatcher.Invoke(() => { }, DispatcherPriority.ApplicationIdle);
            var bmp = new RenderTargetBitmap((int)win.ActualWidth, (int)win.ActualHeight, 96, 96, PixelFormats.Pbgra32);
            var dv = new DrawingVisual();
            using (var dc = dv.RenderOpen())
            {
                dc.DrawRectangle(win.Background, null, new Rect(0, 0, win.ActualWidth, win.ActualHeight));
                dc.DrawRectangle(new VisualBrush(view), null, new Rect(view.Margin.Left, view.Margin.Top, view.ActualWidth, view.ActualHeight));
            }
            bmp.Render(dv);
            var enc = new PngBitmapEncoder();
            enc.Frames.Add(BitmapFrame.Create(bmp));
            using (var fs = File.Create(output)) enc.Save(fs);
            win.Close();
        }
    }
}
