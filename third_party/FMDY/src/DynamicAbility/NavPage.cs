using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using Il2CppInterop.Runtime;
using UnityEngine;
using UnityEngine.UIElements;

namespace DynamicAbility
{
    /// <summary>
    /// Portalda "FMDY" sekmesi (kullanıcı, 04.12.2026: "uygulamayı oyunun içine ayrı ekran olarak vereceğiz; portal sayfasında yeni
    /// sekmeye tıklayınca arayüzümüz açılsın; Ctrl+F9 yalnızca açma/kapama ve bazı ayarlar"). Deneme sürümü: sekme düğmesi + boş sayfa.
    ///
    /// Oyunun sekme listesine (veriyle kurulan StreamedObjectList) dokunulmaz: kendi düğmemiz listenin hemen sağına, aynı satıra
    /// (#SecondaryNavigationTabs) eklenir; yazı stili oyunun sekme yazılarından. Sayfa #MenuBody'nin (portal ekranının kabı) son çocuğu,
    /// mutlak konumla tamamını kaplar — kök düzeyindeki #Overlay / #Tooltip / #ModalDialog / #LoadingScreen onun üstünde kalır.
    /// Sayfa kapanır: düğmeye yeniden basınca, sayfanın ve düğmenin dışına tıklanınca (oyunun sekmeleri, Devam...), portal ekranı
    /// değişince. Oyunun öğeleri değiştirilmez; yeniden yüklemede kendi öğelerimiz kaldırılır.
    /// </summary>
    internal sealed partial class Controller
    {
        private const string NavTabName = "FMDY-Sekme", NavPageName = "FMDY-Sayfa";
        private static readonly string[] ScreenHolders = { "MenuBody", "Menu", "ReportBody", "Report", "CardBody", "Card" }; // kökte çizim sırasıyla

        private readonly System.Diagnostics.Stopwatch _navClock = System.Diagnostics.Stopwatch.StartNew();
        private double _navTickAt;
        private VisualElement _navBase, _navRow, _navTab, _navUnderline, _navPage, _navBody;
        private Label _navLabel;
        private bool _navOpen, _navMouseDown, _navFailed;
        private int _navErrors;
        private Color _navTextOff = new Color(0.75f, 0.75f, 0.8f, 1f), _navTextOn = Color.white;

        /// <summary>Her karede: tıklama denetimi her karede, ağaç işleri saniyede dört kez.</summary>
        private void TickNav()
        {
            if (_navFailed) return;
            if (!Plugin.InGameDisplay.Value || SafeMode()) { if (_navTab != null || _navPage != null) RemoveNavElements(); return; } // kapalı / tanınmayan sürüm
            try
            {
                if (_navTab != null) WatchClicks();
                double now = _navClock.Elapsed.TotalSeconds;
                if (now - _navTickAt < 0.25) return;
                _navTickAt = now;
                UpdateNav();
                _navErrors = 0; // üst üste hata sayılır; arada başarılı tur sıfırlar
            }
            catch (Exception e)
            {
                if (++_navErrors >= 5) { _navFailed = true; RemoveNavElements(); }
                Plugin.L.LogWarning($"FMDY sekmesi: {e.Message}" + (_navFailed ? " (bu oturumda kapatıldı)" : ""));
            }
        }

        private void RemoveNavElements()
        {
            HideGameUnderlines(false);
            try { _navPage?.RemoveFromHierarchy(); } catch (Exception) { }
            try { _navTab?.RemoveFromHierarchy(); } catch (Exception) { }
            _navPage = null; _navTab = null; _navRow = null; _navBody = null; _navOpen = false;
        }

        private void UpdateNav()
        {
            // Kullanıcı (sürüm 32): "yalnızca Genel Bakış'tayken gidebiliyorum, diğer sayfalardan gidilmiyor" -> portalın her sayfasında.
            // Portal = üst çubukta varlık (kulüp/oyuncu) değil temel katman görünüyor (#ViewedEntityTypeSwitch > #BaseLayer).
            // Sayfa, #MenuBody'de o an görünen ekran panelinin (Genel Bakış'ta Panel #PortalScreen, diğerlerinde kendi paneli) içine.
            // Mesajlar gibi sayfalar Genel Bakış'ı kapatmadan üstüne ikinci katmanda açılıyor (#MenuBody > PortalScreen görünür kalır,
            // #ReportBody > Panel #PortalMessagesTool üstte). Sayfa, kök düzeyindeki ekran kaplarından (MenuBody, ReportBody, CardBody...)
            // görünen ve ekranı kaplayan en üsttekinin panelinin içine.
            var root = MainRoot();
            if (_navBase == null || !IsInside(_navBase, root)) _navBase = root == null ? null : FindDeep(root, "BaseLayer", 3000);
            VisualElement body = null, portal = null;
            if (root != null)
            {
                var rb = root.worldBound;
                for (int i = 0; i < root.hierarchy.childCount; i++)
                {
                    var holder = root.hierarchy.ElementAt(i);
                    if (holder == null || Array.IndexOf(ScreenHolders, holder.name) < 0 || !Shown(holder)) continue;
                    var hb = holder.worldBound;
                    if (hb.width < rb.width * 0.9f || hb.height < rb.height * 0.6f) continue; // kart/açılır pencere değil, tam ekran
                    for (int k = 0; k < holder.hierarchy.childCount; k++)
                    {
                        var c = holder.hierarchy.ElementAt(k);
                        if (c != null && c.name != NavPageName && Shown(c)) { body = holder; portal = c; break; }
                    }
                }
            }
            bool onPortal = portal != null && _navBase != null && Shown(_navBase);
            if (!onPortal) { if (_navTab != null || _navPage != null) RemoveNavElements(); return; }
            // Açıkken ekran değiştiyse (oyunun başka sayfası açıldı) sayfa kapanır.
            if (_navOpen && _navPage != null && !Same(_navPage.parent, portal))
            {
                _navOpen = false;
                Plugin.L.LogInfo("FMDY sayfası kapandı (ekran değişti).");
            }

            // Sekme satırı (önbellekte; ekran yeniden kurulunca yeniden bulunur).
            if (_navRow == null || !IsInside(_navRow, root)) _navRow = FindDeep(root, "SecondaryNavigationTabs", 4000);
            if (_navRow == null) { RemoveNavElements(); return; }
            if (_navTab == null || !Same(_navTab.parent, _navRow))
            {
                for (int i = _navRow.hierarchy.childCount - 1; i >= 0; i--)
                {
                    var c = _navRow.hierarchy.ElementAt(i);
                    if (c != null && c.name == NavTabName) c.RemoveFromHierarchy();
                }
                try { _navTab?.RemoveFromHierarchy(); } catch (Exception) { }
                _navTab = MakeNavTab(_navRow);
                int at = -1;
                for (int i = 0; i < _navRow.hierarchy.childCount; i++)
                    if (_navRow.hierarchy.ElementAt(i)?.name == "SecondaryTabsList") { at = i + 1; break; }
                if (at < 0) at = _navRow.hierarchy.childCount;
                _navRow.hierarchy.Insert(at, _navTab);
                Plugin.L.LogInfo("FMDY sekmesi portala eklendi.");
            }

            if (_navOpen)
            {
                // Sürüm 30–31: #MenuBody'ye eklenen sayfa ağaçta doğru yer/boyuttaydı ama ekrana çizilmedi (oyun yalnızca kendi
                // Panel öğelerinin içini çiziyor gibi; profildeki bölüm Panel #PlayerReport içinde görünüyor). Sayfa Panel #PortalScreen'in
                // son çocuğu.
                if (_navPage == null || !Same(_navPage.parent, portal))
                {
                    try { _navPage?.RemoveFromHierarchy(); } catch (Exception) { }
                    foreach (var holder in new[] { body, portal })
                        for (int i = holder.hierarchy.childCount - 1; i >= 0; i--)
                        {
                            var c = holder.hierarchy.ElementAt(i);
                            if (c != null && c.name == NavPageName) c.RemoveFromHierarchy();
                        }
                    _navPage = MakeNavPage(root);
                    portal.hierarchy.Add(_navPage);
                    _navBody = portal;
                }
                FillNavPage();
            }
            else if (_navPage != null) { try { _navPage.RemoveFromHierarchy(); } catch (Exception) { } _navPage = null; }
            ShowNavState();
        }

        private void ToggleNav()
        {
            _navOpen = !_navOpen;
            Plugin.L.LogInfo("FMDY sayfası " + (_navOpen ? "açıldı." : "kapandı."));
            _navTickAt = -1; // hemen kur / kaldır
            UpdateNav();
        }

        private void ShowNavState()
        {
            if (_navLabel != null) _navLabel.style.color = new StyleColor(_navOpen || _navHover ? _navTextOn : _navTextOff);
            if (_navUnderline != null) _navUnderline.style.backgroundColor = new StyleColor(_navOpen ? _navTextOn : new Color(0, 0, 0, 0));
            HideGameUnderlines(_navOpen && _navPage != null);
        }

        // Denetim #20 (04.12.2026): FMDY sayfası açıkken oyunun seçili sekmesinin ("Genel Bakış") alt çizgisi de görünüyordu.
        // Oyunun sekme düğmelerindeki alt çizgiler (SIButton > SIStyleSetter > SIGradient, 2 px) sayfa açıkken saydam yapılır;
        // kapanınca oyunun kendi stiline bırakılır.
        private readonly List<VisualElement> _hiddenUnderlines = new List<VisualElement>();

        private void HideGameUnderlines(bool hide)
        {
            try
            {
                if (!hide)
                {
                    foreach (var e in _hiddenUnderlines) { try { e.style.opacity = new StyleFloat(StyleKeyword.Null); } catch (Exception) { } }
                    _hiddenUnderlines.Clear();
                    return;
                }
                VisualElement list = null;
                if (_navRow != null)
                    for (int i = 0; i < _navRow.hierarchy.childCount; i++)
                        if (_navRow.hierarchy.ElementAt(i)?.name == "SecondaryTabsList") { list = _navRow.hierarchy.ElementAt(i); break; }
                if (list == null) return;
                var found = new List<VisualElement>();
                CollectUnderlines(list, found, 0);
                foreach (var e in found)
                {
                    if (!_hiddenUnderlines.Exists(h => Same(h, e))) _hiddenUnderlines.Add(e);
                    if (e.resolvedStyle.opacity > 0f) e.style.opacity = new StyleFloat(0f);
                }
            }
            catch (Exception) { }
        }

        private static void CollectUnderlines(VisualElement e, List<VisualElement> found, int depth)
        {
            if (e == null || depth > 16) return;
            if (TypeName(e) == "SIGradient" && e.layout.height <= 4f) { found.Add(e); return; }
            for (int i = 0; i < e.hierarchy.childCount; i++) CollectUnderlines(e.hierarchy.ElementAt(i), found, depth + 1);
        }

        // ── Dışarı tıklama ───────────────────────────────────────────────

        private bool _navHover;

        /// <summary>
        /// Tıklamalar oyunun olay sistemine bağlanmadan (sürüm 30'da düğmenin "clicked" olayı hiç gelmedi: oyunun sekme satırı
        /// tıklamayı kendisi yakalıyor): her karede sol tuşun basıldığı an ve Windows imleç konumu (panel ölçeğine çevrilir).
        /// Düğmenin üstündeyse sayfa açılır/kapanır; sayfa açıkken sayfanın ve düğmenin dışına basılırsa (oyunun sekmesi, Devam...)
        /// sayfa kapanır — oyunun tıklaması olduğu gibi işler. Fare düğmenin üstündeyken yazı parlar (oyunun sekmeleri gibi).
        /// </summary>
        private void WatchClicks()
        {
            // Denetim #22 (04.12.2026): GetAsyncKeyState fiziksel tuşa bakar -> fare tuşları değiştirilmişse (sol el) birincil tuş sağdaki.
            // Düşük FPS'te iki kare arasında bitip giden tık, "son çağrıdan beri basıldı" bitiyle yakalanır.
            short state = GetAsyncKeyState(GetSystemMetrics(23) != 0 ? 0x02 : 0x01); // SM_SWAPBUTTON
            bool down = (state & 0x8000) != 0;
            bool pressed = (down && !_navMouseDown) || (!down && !_navMouseDown && (state & 0x0001) != 0);
            _navMouseDown = down;
            var point = CursorInPanel(_navTab);
            bool overTab = point != null && _navTab.worldBound.Contains(point.Value);
            if (overTab != _navHover) { _navHover = overTab; ShowNavState(); }
            // Denetim (04.12.2026): Esc de sayfayı kapatır (oyun penceresi öndeyken, Ctrl+F9 kutusu açık değilken).
            bool esc = (GetAsyncKeyState(0x1B) & 0x8000) != 0;
            bool escPressed = esc && !_navEscDown;
            _navEscDown = esc;
            if (escPressed && point != null && _navOpen && _navPage != null && !_panel.IsOpen)
            {
                CloseNavPage("Esc");
                return;
            }
            if (!pressed || point == null) return;
            if (overTab) { ToggleNav(); return; }
            if (!_navOpen || _navPage == null || _navPage.worldBound.Contains(point.Value)) return;
            CloseNavPage("dışarı tıklandı");
        }

        private bool _navEscDown;

        private void CloseNavPage(string why)
        {
            _navOpen = false;
            Plugin.L.LogInfo($"FMDY sayfası kapandı ({why}).");
            try { _navPage.RemoveFromHierarchy(); } catch (Exception) { }
            _navPage = null;
            ShowNavState();
        }

        /// <summary>İmlecin panel koordinatı (oyun penceresi önde değilse null).</summary>
        private static Vector2? CursorInPanel(VisualElement any)
        {
            var root = any?.panel?.visualTree;
            if (root == null) return null;
            var window = GetForegroundWindow();
            if (window == IntPtr.Zero) return null;
            GetWindowThreadProcessId(window, out var pid);
            if (pid != (uint)Environment.ProcessId) return null;
            if (!GetCursorPos(out var p) || !ScreenToClient(window, ref p) || !GetClientRect(window, out var rc)) return null;
            float cw = rc.Right - rc.Left, ch = rc.Bottom - rc.Top;
            var rb = root.worldBound;
            if (cw <= 0 || ch <= 0 || rb.width <= 0) return null;
            // Pencere modunda başlık çubuğu / kenarlar istemci alanının dışında: oyunun içine tıklama sayılmaz (denetim #22).
            if (p.X < 0 || p.Y < 0 || p.X >= cw || p.Y >= ch) return null;
            return new Vector2(p.X * rb.width / cw, p.Y * rb.height / ch);
        }

        [StructLayout(LayoutKind.Sequential)] private struct NavPoint { public int X, Y; }
        [StructLayout(LayoutKind.Sequential)] private struct NavRect { public int Left, Top, Right, Bottom; }
        [DllImport("user32.dll")] private static extern short GetAsyncKeyState(int vKey);
        [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
        [DllImport("user32.dll")] private static extern bool GetCursorPos(out NavPoint point);
        [DllImport("user32.dll")] private static extern bool ScreenToClient(IntPtr hWnd, ref NavPoint point);
        [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr hWnd, out NavRect rect);
        [DllImport("user32.dll")] private static extern int GetSystemMetrics(int index);

        // ── Öğeler ───────────────────────────────────────────────────────

        /// <summary>Oyunun sekmeleri gibi: 26 px yükseklik, yazı + 2 px alt çizgi (açıkken). Renkler oyunun sekme yazılarından.</summary>
        private VisualElement MakeNavTab(VisualElement row)
        {
            TextElement dim = null, bright = null;
            float dimL = 9f, brightL = -1f;
            var list = ChildNamed(row, "SecondaryTabsList") ?? row;
            foreach (var e in Descendants(list, 600))
            {
                var t = e.TryCast<TextElement>();
                if (t == null || !Shown(e) || string.IsNullOrWhiteSpace(t.text)) continue;
                Color c;
                try { c = e.resolvedStyle.color; } catch (Exception) { continue; }
                float l = c.r + c.g + c.b;
                if (l < dimL) { dimL = l; dim = t; }
                if (l > brightL) { brightL = l; bright = t; }
            }
            if (dim != null) try { _navTextOff = dim.resolvedStyle.color; } catch (Exception) { }
            if (bright != null) try { _navTextOn = bright.resolvedStyle.color; } catch (Exception) { }

            var tab = new VisualElement { name = NavTabName }; // tıklama WatchClicks'te (imleç konumu)
            tab.style.backgroundColor = new StyleColor(new Color(0, 0, 0, 0));
            tab.style.borderLeftWidth = new StyleFloat(0f); tab.style.borderRightWidth = new StyleFloat(0f);
            tab.style.borderTopWidth = new StyleFloat(0f); tab.style.borderBottomWidth = new StyleFloat(0f);
            tab.style.marginLeft = new StyleLength(0f); tab.style.marginRight = new StyleLength(0f);
            tab.style.marginTop = new StyleLength(0f); tab.style.marginBottom = new StyleLength(0f);
            tab.style.paddingLeft = new StyleLength(7f); tab.style.paddingRight = new StyleLength(6f);
            tab.style.paddingTop = new StyleLength(0f); tab.style.paddingBottom = new StyleLength(0f);
            tab.style.height = new StyleLength(24f);
            tab.style.flexShrink = new StyleFloat(0f);
            try { tab.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            try { tab.style.alignSelf = new StyleEnum<Align>(Align.FlexStart); } catch (Exception) { }

            _navLabel = GameLabel("FMDY", dim ?? bright, _navTextOff);
            _navLabel.style.height = new StyleLength(20f);
            try { _navLabel.style.unityTextAlign = new StyleEnum<TextAnchor>(TextAnchor.MiddleLeft); } catch (Exception) { }
            tab.Add(_navLabel);
            _navUnderline = new VisualElement();
            _navUnderline.pickingMode = PickingMode.Ignore;
            _navUnderline.style.height = new StyleLength(2f);
            _navUnderline.style.marginTop = new StyleLength(2f);
            tab.Add(_navUnderline);
            ShowNavState();
            return tab;
        }

        /// <summary>Portal ekranının tamamını kaplayan sayfa; arka plan oyunun kendi arka plan görüntüsü (tam ekran hizasında).</summary>
        private VisualElement MakeNavPage(VisualElement root)
        {
            var page = new VisualElement { name = NavPageName };
            try { page.style.position = new StyleEnum<Position>(Position.Absolute); } catch (Exception) { }
            page.style.left = new StyleLength(0f); page.style.top = new StyleLength(0f);
            page.style.right = new StyleLength(0f); page.style.bottom = new StyleLength(0f);
            try { page.style.overflow = new StyleEnum<Overflow>(Overflow.Hidden); } catch (Exception) { }
            page.style.backgroundColor = new StyleColor(new Color(0.07f, 0.08f, 0.11f, 1f));

            // Oyunun arka planı (#background_image) tam ekran boyutunda, sayfanın üst kenarı kadar yukarı kaydırılmış: dikiş görünmesin.
            var bg = FindDeep(root, "background_image", 200);
            if (bg != null)
            {
                var image = new VisualElement();
                image.pickingMode = PickingMode.Ignore;
                try { image.style.position = new StyleEnum<Position>(Position.Absolute); } catch (Exception) { }
                var rb = root.worldBound;
                image.style.left = new StyleLength(0f);
                image.style.top = new StyleLength(-85f); // ilk karede düzeltilir (FillNavPage)
                image.style.width = new StyleLength(rb.width); image.style.height = new StyleLength(rb.height);
                try { image.style.backgroundImage = new StyleBackground(bg.resolvedStyle.backgroundImage); } catch (Exception) { }
                try { image.style.unityBackgroundImageTintColor = new StyleColor(bg.resolvedStyle.unityBackgroundImageTintColor); } catch (Exception) { }
                image.name = "FMDY-Arkaplan";
                page.Add(image);
            }

            var content = new VisualElement { name = "FMDY-Icerik" };
            content.pickingMode = PickingMode.Ignore;
            content.style.paddingLeft = new StyleLength(34f); content.style.paddingRight = new StyleLength(34f);
            content.style.paddingTop = new StyleLength(24f);
            content.style.flexGrow = new StyleFloat(1f);
            page.Add(content);
            return page;
        }

        /// <summary>Sayfanın içeriği NavContent.cs'te (lig tabloları, oyuncu/takım ayrıntısı); burada arka plan hizası ve yenileme.</summary>
        private void FillNavPage()
        {
            if (_navPage == null) return;
            // Arka planı tam ekran hizasına getir.
            var image = ChildNamed(_navPage, "FMDY-Arkaplan");
            if (image != null)
            {
                float top = _navPage.worldBound.y;
                if (!float.IsNaN(top)) image.style.top = new StyleLength(-top);
            }
            var content = ChildNamed(_navPage, "FMDY-Icerik");
            if (content != null) RefreshContent(content);
        }
        private static VisualElement ChildNamed(VisualElement parent, string name)
        {
            int count = parent.hierarchy.childCount;
            for (int i = 0; i < count; i++)
            {
                var c = parent.hierarchy.ElementAt(i);
                if (c != null && c.name == name) return c;
            }
            return null;
        }
    }
}
