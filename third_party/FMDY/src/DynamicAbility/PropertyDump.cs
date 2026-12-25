// Adapted from Season Review's Probe.cs (MIT, https://github.com/fk4pl/fm27-season-review). See THIRD-PARTY-SeasonReview-LICENSE.txt.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using SI.Bindable;
using SI.Bindable.Reference.Core;
using Il2CppList = Il2CppSystem.Collections.Generic;

namespace DynamicAbility
{
    /// <summary>
    /// Tanı: seçili referans türlerinin bildirdiği özellik adlarını (ad, tür, bağlam) dosyaya yazar.
    /// Yalnızca yönetilen taraftaki tanımları okur; oyuna hiçbir şey göndermez.
    /// </summary>
    internal static class PropertyDump
    {
        private static readonly string[] TypeNames = { "PersonReference", "TeamReference", "ClubReference", "CompReference", "GameReference" };
        // Çoklu lig keşfi için ek türler (ülke, kıta, turnuva aşaması, dünya menüsü öğeleri).
        public static readonly string[] DiscoveryTypeNames =
            { "NationReference", "ContinentReference", "CompetitionStageReference", "CompetitionReference", "WorldReference",
              "WorldMenuItemReference", "StageReference", "CompReference", "GameReference" };

        public static void Write(string path, string[] typeNames = null, bool once = true, Func<string, bool> match = null)
        {
            var wanted = typeNames ?? TypeNames;
            if (match != null) { typeNames = null; wanted = Array.Empty<string>(); }
            try
            {
                if (once && File.Exists(path)) return; // bir kez yeter
                var assembly = typeof(FM.UI.GameReference).Assembly;
                Type[] types;
                try { types = assembly.GetTypes(); }
                catch (ReflectionTypeLoadException e) { types = e.Types.Where(t => t != null).ToArray(); }

                var identifiers = Safe(() => Bindings.Node.s_propertyIdentifierSet);
                using var writer = new StreamWriter(path, false, new UTF8Encoding(true));
                foreach (var type in types.Where(t => (match != null && match(t.Name)) || wanted.Contains(t.Name) || (typeNames != null && t.Name.EndsWith("Reference", StringComparison.Ordinal)
                                                         && (t.Name.Contains("Nation") || t.Name.Contains("Continent") || t.Name.Contains("Comp")
                                                             || t.Name.Contains("Stage") || t.Name.Contains("World"))))
                                       .OrderBy(t => t.Name))
                {
                    var method = type.GetMethod("GetPropertiesInternal", BindingFlags.Public | BindingFlags.Static | BindingFlags.DeclaredOnly);
                    if (method == null) continue;
                    var kindMethod = type.GetMethod("GetPropertyTypeInternal", BindingFlags.Public | BindingFlags.Static | BindingFlags.DeclaredOnly);
                    var contextMethod = type.GetMethod("GetContextsInternal", BindingFlags.Public | BindingFlags.Static | BindingFlags.DeclaredOnly);
                    var names = new List<string>();
                    try
                    {
                        var list = new Il2CppList.List<PropertyID>();
                        method.Invoke(null, new object[] { list });
                        for (int i = 0; i < list.Count; i++)
                        {
                            uint id = list[i].id;
                            string name = null;
                            if (identifiers != null) name = Safe(() => identifiers.GetInfo(id)?.Name);
                            names.Add((name ?? "#" + id) + Describe(kindMethod, contextMethod, id));
                        }
                    }
                    catch (Exception e) { writer.WriteLine($"## {type.FullName}: okunamadı ({e.Message})"); continue; }

                    writer.WriteLine();
                    writer.WriteLine($"## {type.FullName} ({names.Count})");
                    foreach (var n in names.OrderBy(n => n, StringComparer.Ordinal)) writer.WriteLine(n);
                }
            }
            catch (Exception e) { Plugin.L.LogWarning($"Özellik dökümü yazılamadı: {e.Message}"); }
        }

        private static string Describe(MethodInfo kindMethod, MethodInfo contextMethod, uint id)
        {
            var text = new StringBuilder();
            try
            {
                if (kindMethod?.Invoke(null, new object[] { id }) is BindingKind kind)
                {
                    text.Append("  [").Append(kind.Kind.ToString());
                    if (kind.IsList) text.Append(", list");
                    var valueType = Safe(() => kind.Type?.Name);
                    if (!string.IsNullOrEmpty(valueType)) text.Append(", ").Append(valueType);
                    text.Append(']');
                }
            }
            catch (Exception) { }
            try
            {
                var contexts = new Il2CppList.List<ContextID>();
                contextMethod?.Invoke(null, new object[] { id, contexts });
                if (contexts.Count > 0)
                {
                    var names = new List<string>();
                    for (int i = 0; i < contexts.Count; i++)
                    {
                        var context = contexts[i];
                        uint contextId = context.id;
                        names.Add(Safe(() => context.GetIdentifierSet().GetInfo(contextId)?.Name) ?? ("#" + contextId));
                    }
                    text.Append("  ctx: ").Append(string.Join(", ", names));
                }
            }
            catch (Exception) { }
            return text.ToString();
        }

        private static T Safe<T>(Func<T> read)
        {
            try { return read(); }
            catch (Exception) { return default; }
        }
    }
}
