using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using Il2CppInterop.Runtime;
using SI.Bindable;
using UnityEngine;
using UnityEngine.UIElements;
using Il2CppCollections = Il2CppSystem.Collections;

namespace DynamicAbility
{
    /// <summary>
    /// Keşif tur 9 (04.12.2026; kullanıcı: "uygulamayı oyuna gömeceğiz, oyuncu profillerinde form durumu görünsün"): o an ekranda
    /// açık olan oyun arayüzünün iki ağacını dosyaya döker — (1) UI Toolkit görsel ağacı (öğe türü, adı, sınıfları, yazısı, görünürlüğü),
    /// (2) bağlama (binding) ağacı (düğüm adı, değer türü, kısa değer). Amaç: oyuncu profil ekranında FMDY bilgisini koyacak sağlam bir
    /// yer ve ekrandaki oyuncunun kim olduğunu (PersonReference düğümü) bulmak. Yalnızca okur; hiçbir öğeyi değiştirmez.
    /// Komut: komut.json {"Komut":"arayuz"}. Çıktı: BepInEx/DynamicAbility/arayuz-dokum-&lt;zaman&gt;.txt.
    /// </summary>
    internal static class UiDump
    {
        private const int MaxElements = 40000, MaxNodes = 40000, MaxDepth = 60, MaxNodeDepth = 8;

        public static string Write(string ownPanelPrefix, string privateRoot)
        {
            string folder = Plugin.OutputFolder();
            Directory.CreateDirectory(folder);
            string path = Path.Combine(folder, $"{DataNames.UiDump}-{DateTime.Now.Stamp()}.txt");
            var sb = new StringBuilder();
            int elements = 0, nodes = 0;
            try { elements = DumpVisual(sb, ownPanelPrefix); }
            catch (Exception e) { sb.AppendLine("!! görsel ağaç okunamadı: " + e); }
            try { nodes = DumpBindings(sb, privateRoot); }
            catch (Exception e) { sb.AppendLine("!! bağlama ağacı okunamadı: " + e); }
            File.WriteAllText(path, sb.ToString(), new UTF8Encoding(true));
            // 10.12.2026 denetim (disk): dökümler hiç silinmiyordu (44 dosya, 26 MB). En yeni 5 kalır.
            try
            {
                foreach (var old in Directory.GetFiles(folder, $"{DataNames.UiDump}-*.txt").OrderByDescending(f => Path.GetFileName(f), StringComparer.Ordinal).Skip(5))
                    File.Delete(old);
            }
            catch (Exception) { }
            Plugin.L.LogInfo($"Arayüz dökümü: {elements} görsel öğe, {nodes} bağlama düğümü. {path}");
            return path;
        }

        private static int DumpVisual(StringBuilder sb, string ownPrefix)
        {
            int total = 0;
            sb.AppendLine("##### GÖRSEL AĞAÇ (UIDocument'ler)");
            foreach (var o in UnityEngine.Object.FindObjectsOfType(Il2CppType.Of<UIDocument>()))
            {
                var doc = o.TryCast<UIDocument>();
                if (doc == null || doc.gameObject == null || doc.gameObject.name.StartsWith(ownPrefix, StringComparison.Ordinal)) continue;
                var root = doc.rootVisualElement;
                string settings = doc.panelSettings != null ? doc.panelSettings.name : "-";
                sb.AppendLine();
                sb.AppendLine($"=== UIDocument '{doc.gameObject.name}' etkin={doc.isActiveAndEnabled} panel='{settings}' sıra={doc.sortingOrder}");
                if (root == null) continue;
                var stack = new Stack<(VisualElement e, int depth)>();
                stack.Push((root, 0));
                while (stack.Count > 0 && total < MaxElements)
                {
                    var (e, depth) = stack.Pop();
                    total++;
                    sb.Append(' ', Math.Min(depth, MaxDepth) * 2);
                    sb.Append(TypeName(e));
                    if (!string.IsNullOrEmpty(e.name)) sb.Append(" #").Append(e.name);
                    string classes = Classes(e);
                    if (classes.Length > 0) sb.Append(" .").Append(classes);
                    bool shown = Safe(() => e.resolvedStyle.display == DisplayStyle.Flex && e.resolvedStyle.visibility == Visibility.Visible, true);
                    if (!shown) sb.Append(" [gizli]");
                    else
                    {
                        // Konum (04.12.2026: profil kutucuğunun yerleşimi için): ekran koordinatı, boyut, mutlak konumlu mu, yön.
                        var r = Safe(() => e.worldBound, default(Rect));
                        sb.Append($" @{r.x:0},{r.y:0} {r.width:0}x{r.height:0}");
                        if (Safe(() => e.resolvedStyle.position == Position.Absolute, false)) sb.Append(" abs");
                        if (Safe(() => e.resolvedStyle.flexDirection == FlexDirection.Row, false)) sb.Append(" yatay");
                    }
                    var text = e.TryCast<TextElement>();
                    if (text != null && !string.IsNullOrWhiteSpace(text.text)) sb.Append("  \"").Append(Short(text.text, 60)).Append('"');
                    // 04.12.2026: childCount/ElementAt içerik kabının (contentContainer) çocuklarıdır; şablonların "çerçevesindeki" öğeler
                    // (oyuncu profilinin başlığı) yalnızca hierarchy üzerinden görünür.
                    int count = Safe(() => e.hierarchy.childCount, Safe(() => e.childCount, 0));
                    if (count > 0) sb.Append("  (").Append(count).Append(')');
                    sb.AppendLine();
                    // Gizli dalların içi dökülmez (dosya küçük kalsın). 04.12.2026: yalnızca "display:none" olanlar; "visibility:hidden" bir kabın
                    // çocukları görünür olabiliyor (oyuncu profilinin başlığı dökümde hiç çıkmamıştı).
                    bool none = Safe(() => e.resolvedStyle.display == DisplayStyle.None, false);
                    if (depth >= MaxDepth || none) continue;
                    for (int i = count - 1; i >= 0; i--)
                    {
                        int k = i;
                        var child = Safe(() => e.hierarchy.ElementAt(k), null) ?? Safe(() => e.ElementAt(k), null);
                        if (child != null) stack.Push((child, depth + 1));
                    }
                }
            }
            if (total >= MaxElements) sb.AppendLine($"!! {MaxElements} öğe sınırında kesildi");
            return total;
        }

        private static int DumpBindings(StringBuilder sb, string privateRoot)
        {
            sb.AppendLine();
            sb.AppendLine("##### BAĞLAMA AĞACI (düğüm, değer türü, değer)");
            var bindings = GameReader.TryGetBindings();
            if (bindings?.m_root == null) { sb.AppendLine("(yok)"); return 0; }
            int total = 0;
            var stack = new Stack<(Bindings.Node n, int depth)>();
            stack.Push((bindings.m_root, 0));
            while (stack.Count > 0 && total < MaxNodes)
            {
                var (n, depth) = stack.Pop();
                total++;
                string name = Safe(() => n.Name, "?");
                sb.Append(' ', depth * 2).Append(name);
                var value = Safe(() => n.Value, null);
                if (value != null)
                {
                    string type = Safe(() => value.Get()?.GetIl2CppType().Name, null);
                    if (type != null) sb.Append("  [").Append(type).Append(']');
                    string text = Safe(() => value.AsString(), null);
                    if (!string.IsNullOrEmpty(text)) sb.Append("  = ").Append(Short(text, 50));
                }
                sb.AppendLine();
                if (depth >= MaxNodeDepth || name == privateRoot) continue;
                var children = new List<Bindings.Node>();
                for (var c = Safe(() => n.FirstChild, null); c != null && children.Count < 2000; c = Safe(() => c.NextSibling, null)) children.Add(c);
                for (int i = children.Count - 1; i >= 0; i--) stack.Push((children[i], depth + 1));
            }
            if (total >= MaxNodes) sb.AppendLine($"!! {MaxNodes} düğüm sınırında kesildi");
            return total;
        }

        private static string TypeName(VisualElement e) => Safe(() => e.GetIl2CppType().Name, "VisualElement");

        private static string Classes(VisualElement e)
        {
            try
            {
                var list = e.GetClasses();
                var en = list?.TryCast<Il2CppCollections.IEnumerable>()?.GetEnumerator();
                if (en == null) return "";
                var names = new List<string>();
                while (en.MoveNext() && names.Count < 12) { var s = en.Current?.ToString(); if (!string.IsNullOrEmpty(s)) names.Add(s); }
                return string.Join(".", names);
            }
            catch (Exception) { return ""; }
        }

        private static string Short(string s, int max)
        {
            s = s.Replace('\n', ' ').Replace('\r', ' ');
            return s.Length <= max ? s : s.Substring(0, max) + "…";
        }

        private static T Safe<T>(Func<T> f, T fallback)
        {
            try { return f(); } catch (Exception) { return fallback; }
        }
    }
}
