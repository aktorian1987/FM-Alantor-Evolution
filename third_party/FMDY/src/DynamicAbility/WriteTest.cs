using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Yazma testi (5. adım). Yalnızca adında "test" geçen kayıtta çalışır.
    /// İlk basış: kendi kadrondan bir oyuncunun CA'sını +1 yazar (binding ile bellek değeri aynıysa).
    /// Sonraki basışlar (aynı kayıt): yazmaz, oyuncunun güncel CA'sını raporlar (kaydet/yükle kalıcılık testi).
    /// </summary>
    internal static class WriteTest
    {
        public static Spec Build() => new Spec()
            .Value("GameName", "CurrentGameDate", Snapshots.Team + ".Name")
            .List(Snapshots.Team + ".Players",
                new Spec().Value("Name", "UniqueId", "PlayerCurrentAbility", "PlayerPotentialAbility", "Age")
                    .Value(Snapshots.PositionPaths), 70, "OwnPlayers");

        public static void OnRead(GameRecord raw)
        {
            var report = new StringBuilder();
            void Say(string line, bool warn = false)
            {
                report.AppendLine(line);
                if (warn) Plugin.L.LogWarning("Yazma testi: " + line); else Plugin.L.LogInfo("Yazma testi: " + line);
            }

            string save = Snapshots.SaveKey(raw.Get("GameName"));
            if (save == null) { Say("Kayıt adı okunamadı; iptal.", true); return; }
            if (save.ToLowerInvariant().IndexOf("test", StringComparison.Ordinal) < 0)
            {
                Say($"Bu kayıt ({save}) bir test kopyası değil. Yazma yalnızca adında \"test\" geçen kayıtta yapılır; "
                    + "kariyeri \"Farklı Kaydet\" ile adında test geçen bir kopyaya kaydet.", true);
                return;
            }
            if (!GameMemory.TryVerifyBuild(out var error)) { Say(error, true); return; }
            if (!PlayerMemory.CareerLoaded()) { Say("Bellekte yüklü kariyer bulunamadı; iptal.", true); return; }
            Say($"Oyun sürümü: {GameMemory.BuildName}. Kayıt: {save}.");

            // Kendi kadrondan UID'si okunabilen oyuncular
            var players = new List<(string name, uint uid, int ca, int pa)>();
            foreach (var p in raw.Items("OwnPlayers"))
            {
                string name = Snapshots.Text(p.Get("Name"));
                int? ca = Snapshots.Int(p, "PlayerCurrentAbility"), pa = Snapshots.Int(p, "PlayerPotentialAbility");
                if (name == null || ca == null || !uint.TryParse(p.Get("UniqueId"), NumberStyles.None, CultureInfo.InvariantCulture, out uint uid) || uid == 0) continue;
                players.Add((name, uid, ca.Value, pa ?? 0));
            }
            if (players.Count == 0) { Say("Kadroda UniqueId'si okunabilen oyuncu yok; iptal.", true); return; }

            var uids = new List<uint>();
            foreach (var p in players) uids.Add(p.uid);
            var found = PlayerMemory.Find(uids, out int scanned);
            int matched = 0, same = 0;
            foreach (var p in players)
                if (found.TryGetValue(p.uid, out long a) && a != 0)
                {
                    matched++;
                    if (PlayerMemory.ReadCa(a) == p.ca) same++;
                }
            Say($"Bellekte {scanned} oyuncu tarandı; kadrodaki {players.Count} oyuncudan {matched} tanesi UID ile bulundu, {same} tanesinin CA'sı ekrandakiyle aynı.");

            string folder = Plugin.OutputFolder();
            Directory.CreateDirectory(folder);
            string statePath = Path.Combine(folder, $"{DataNames.WriteTest}-{Output.SafeName(save)}.txt");

            if (File.Exists(statePath))
            {
                // Kalıcılık kontrolü: yazma yapılmaz.
                var kv = new Dictionary<string, string>();
                foreach (var line in File.ReadAllLines(statePath))
                {
                    int eq = line.IndexOf('=');
                    if (eq > 0) kv[line.Substring(0, eq)] = line.Substring(eq + 1);
                }
                uint uid = uint.Parse(kv["uid"], CultureInfo.InvariantCulture);
                int before = int.Parse(kv["once"], CultureInfo.InvariantCulture), after = int.Parse(kv["sonra"], CultureInfo.InvariantCulture);
                int? screen = null;
                foreach (var p in players) if (p.uid == uid) screen = p.ca;
                int? memory = found.TryGetValue(uid, out long addr) && addr != 0 ? PlayerMemory.ReadCa(addr) : (int?)null;
                Say($"Kalıcılık kontrolü: {kv["oyuncu"]} (UID {uid}) için yazılan CA {before} -> {after}. "
                    + $"Şu an: ekran {(screen?.ToString() ?? "kadroda yok")}, bellek {(memory?.ToString() ?? "bulunamadı")}.");
                string verdict = screen == after && memory == after ? "KALICI: yazılan değer duruyor."
                    : screen == before || memory == before ? "GERİ DÖNMÜŞ: değer yazmadan önceki haline dönmüş."
                    : "BELİRSİZ: değer ne yazılan ne eski değer (oyunun kendi gelişimi değiştirmiş olabilir).";
                Say(verdict, !verdict.StartsWith("KALICI", StringComparison.Ordinal));

                // Nitelik ölçümü: hedef oyuncu + CA'sına dokunulmamış 2 kontrol oyuncusu.
                if (!kv.ContainsKey("kontrol"))
                {
                    var controls = new List<uint>();
                    foreach (var p in players)
                        if (p.uid != uid && controls.Count < 2 && found.TryGetValue(p.uid, out long ca) && ca != 0) controls.Add(p.uid);
                    kv["kontrol"] = string.Join(",", controls);
                    File.AppendAllText(statePath, $"kontrol={kv["kontrol"]}{Environment.NewLine}", new UTF8Encoding(true));
                }
                // Takım testi (kullanıcı, 30.11.2026: "+1 çok dar; tüm takımı yapalım, farklı mevki/roller de test
                // edilsin"; "birine +1 birine +3, her senaryoyu görelim"): kontrol oyuncuları hariç bütün kadro,
                // CA değişimi oyuncudan oyuncuya +1, +3, +5, +10, −1, −3, −5 döngüsü (düşüş kuralı: fiziksel düşmez).
                // Nitelikler her ±1 için ayrı dağıtılır.
                int[] deltas = { +1, +3, +5, +10, -1, -3, -5 };
                var controlSet = new HashSet<uint>();
                foreach (var part in kv["kontrol"].Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
                    controlSet.Add(uint.Parse(part, CultureInfo.InvariantCulture));
                string teamPath = Path.Combine(folder, $"{DataNames.TeamTest}-{Output.SafeName(save)}.txt");
                var teamRoles = new Dictionary<uint, string>();
                if (!File.Exists(teamPath))
                {
                    var lines = new List<string> { "uid;oyuncu;rol;mevki;yas;yon;ca_once;ca_sonra;pa_once;pa_sonra;ham_toplam" };
                    int index = 0, written = 0;
                    Say($"TAKIM TESTİ: {players.Count - controlSet.Count} oyuncu (kontroller hariç); CA değişimi sırayla +1, +3, +5, +10, -1, -3, -5.");
                    foreach (var pl in players)
                    {
                        if (controlSet.Contains(pl.uid)) continue;
                        if (!found.TryGetValue(pl.uid, out long address) || address == 0) { Say($"{pl.name}: bellekte yok, atlandı.", true); continue; }
                        GameRecord rec = null;
                        foreach (var r in raw.Items("OwnPlayers"))
                            if (r.Get("UniqueId") == pl.uid.ToString(CultureInfo.InvariantCulture)) rec = r;
                        string position = null;
                        if (rec != null) foreach (var path in Snapshots.PositionPaths) position ??= Snapshots.Text(rec.Get(path));
                        var group = Snapshots.ParseGroup(position);
                        var role = AttributeShift.ParseRole(position, group);
                        int age = rec == null ? 27 : Snapshots.Int(rec, "Age") ?? 27;

                        int curCa = PlayerMemory.ReadCa(address), curPa = PlayerMemory.ReadPa(address);
                        // CA'sı önceki testte nitelik verilmeden +1 yazılan oyuncu: dağıtım onun ilk CA'sından başlar.
                        int start = pl.uid == uid ? before : curCa;
                        int delta = deltas[index % deltas.Length];
                        int sign = Math.Sign(delta);
                        index++;
                        int newCa = Math.Max(1, Math.Min(200, start + delta));
                        int newPa = sign > 0 && curPa > 0 && newCa + 5 > curPa ? Math.Min(200, newCa + 5) : curPa;

                        var beforeAttrs = PlayerMemory.ReadAttributesRaw(address);
                        var newAttrs = beforeAttrs;
                        for (int k = 0; k < Math.Abs(newCa - start); k++)
                            newAttrs = AttributeShift.Apply(newAttrs, group, position, age, sign, (int)pl.uid + k, out _);
                        var shown = new List<string>();
                        int rawTotal = 0, hidden = 0;
                        for (int i = 0; i < newAttrs.Length; i++)
                        {
                            if (newAttrs[i] == beforeAttrs[i]) continue;
                            rawTotal += newAttrs[i] - beforeAttrs[i];
                            int d0 = AttributeShift.Display(beforeAttrs[i]), d1 = AttributeShift.Display(newAttrs[i]);
                            if (d0 == d1) hidden++; else shown.Add($"{AttributeShift.Names[i]} {d0}->{d1}");
                        }

                        bool caDone = false, paDone = false;
                        try
                        {
                            if (newPa != curPa) { PlayerMemory.WritePa(address, pl.uid, curPa, newPa); paDone = true; }
                            PlayerMemory.WriteCa(address, pl.uid, curCa, newCa); caDone = true;
                            PlayerMemory.WriteAttributesRaw(address, pl.uid, beforeAttrs, newAttrs);
                        }
                        catch (Exception e)
                        {
                            try { if (caDone) PlayerMemory.WriteCa(address, pl.uid, newCa, curCa); } catch (Exception) { }
                            try { if (paDone) PlayerMemory.WritePa(address, pl.uid, newPa, curPa); } catch (Exception) { }
                            Say($"{pl.name}: yazılamadı (eski değerler geri yüklendi): {e.Message}", true);
                            continue;
                        }
                        written++;
                        string dir = (newCa - start >= 0 ? "+" : "") + (newCa - start);
                        lines.Add($"{pl.uid};{pl.name};{role};{position};{age};{dir};{curCa};{newCa};{curPa};{newPa};{rawTotal}");
                        teamRoles[pl.uid] = $"{dir} {role}";
                        Say($"{pl.name} [{role}, {position}, {age} yaş]: CA {curCa}->{newCa}{(newPa != curPa ? $", PA {curPa}->{newPa}" : "")}, "
                            + $"ham {(rawTotal >= 0 ? "+" : "")}{rawTotal}; ekranda: {(shown.Count == 0 ? "-" : string.Join(", ", shown))}"
                            + (hidden > 0 ? $" (+{hidden} nitelik ekrana yansımayacak kadar)" : ""));
                        if (pl.uid == uid)
                        {
                            kv["sonra"] = newCa.ToString(CultureInfo.InvariantCulture);
                            after = newCa;
                        }
                    }
                    File.WriteAllLines(teamPath, lines, new UTF8Encoding(true));
                    var sb = new StringBuilder();
                    foreach (var k in new[] { "oyuncu", "uid", "once", "sonra", "pa_bellek", "tarih", "kontrol" })
                        if (kv.ContainsKey(k)) sb.Append(k).Append('=').Append(kv[k]).Append(Environment.NewLine);
                    sb.Append("takim=").Append(teamPath).Append(Environment.NewLine);
                    File.WriteAllText(statePath, sb.ToString(), new UTF8Encoding(true));
                    Say($"TAKIM TESTİ YAZILDI: {written} oyuncu. Ayrıntılar: {teamPath}");
                    Say("Oyunda birkaç oyuncunun profilini aç ve yukarıdaki değerlere bak; sonra kaydet, 3 hafta ilerlet ve tekrar Ctrl+F7.");
                }
                else
                {
                    // Takım kalıcılık kontrolü
                    int kept = 0, reverted = 0, other = 0, missing = 0;
                    var odd = new List<string>();
                    foreach (var line in File.ReadAllLines(teamPath))
                    {
                        var c = line.Split(';');
                        if (c.Length < 11 || !uint.TryParse(c[0], NumberStyles.None, CultureInfo.InvariantCulture, out uint tid)) continue;
                        teamRoles[tid] = c[5] + " " + c[2];
                        int caOnce = int.Parse(c[6], CultureInfo.InvariantCulture), caSonra = int.Parse(c[7], CultureInfo.InvariantCulture);
                        if (!found.TryGetValue(tid, out long ta) || ta == 0) { missing++; continue; }
                        int now = PlayerMemory.ReadCa(ta);
                        if (now == caSonra) kept++;
                        else if (now == caOnce) { reverted++; odd.Add($"{c[1]} {caSonra}->{now} (geri döndü)"); }
                        else { other++; odd.Add($"{c[1]} yazılan {caSonra}, şimdi {now}"); }
                    }
                    Say($"TAKIM KALICILIĞI: {kept} oyuncuda CA yazıldığı gibi, {reverted} geri dönmüş, {other} farklı, {missing} kadroda/bellekte yok."
                        + (odd.Count > 0 ? " " + string.Join("; ", odd) : ""), reverted + other > 0);
                }

                var tracked = new List<uint>();
                foreach (var pl in players) if (teamRoles.ContainsKey(pl.uid) || controlSet.Contains(pl.uid)) tracked.Add(pl.uid);
                foreach (var cu in controlSet) teamRoles[cu] = "kontrol";
                TrackAttributes(folder, save, raw.Get("CurrentGameDate"), tracked, teamRoles, players, found, Say);

                Say("Yeni bir yazma denemesi için bu dosyayı sil: " + statePath);
                File.AppendAllText(Path.Combine(folder, DataNames.WriteTestReportFile), $"--- {DateTime.Now.IsoTime()}{Environment.NewLine}{report}", new UTF8Encoding(true));
                return;
            }

            // İlk yazma: CA'sı PA'sının altında olan, bellek değeri ekranla aynı ilk oyuncu.
            foreach (var p in players)
            {
                if (!found.TryGetValue(p.uid, out long address) || address == 0) continue;
                int memCa = PlayerMemory.ReadCa(address), memPa = PlayerMemory.ReadPa(address);
                if (memCa != p.ca) continue;
                if (p.ca >= 199 || (p.pa > 0 && p.ca >= p.pa)) continue;
                try
                {
                    PlayerMemory.WriteCa(address, p.uid, p.ca, p.ca + 1);
                }
                catch (Exception e) { Say($"{p.name}: yazma başarısız: {e.Message}", true); break; }
                File.WriteAllText(statePath,
                    $"oyuncu={p.name}{Environment.NewLine}uid={p.uid}{Environment.NewLine}once={p.ca}{Environment.NewLine}sonra={p.ca + 1}{Environment.NewLine}"
                    + $"pa_bellek={memPa}{Environment.NewLine}tarih={DateTime.Now.IsoTime()}{Environment.NewLine}", new UTF8Encoding(true));
                Say($"YAZILDI: {p.name} (UID {p.uid}) CA {p.ca} -> {p.ca + 1} (bellekte geri okundu). PA {p.pa} değişmedi.");
                Say("Şimdi oyunda bu oyuncunun profilini aç ve CA/yıldızlarına bak; sonra kaydet, kariyeri yeniden yükle ve tekrar Ctrl+F7'ye bas.");
                File.AppendAllText(Path.Combine(folder, DataNames.WriteTestReportFile), $"--- {DateTime.Now.IsoTime()}{Environment.NewLine}{report}", new UTF8Encoding(true));
                return;
            }
            Say("Uygun oyuncu bulunamadı (bellek ile ekran CA'sı eşleşen ve PA'sının altında olan yok); hiçbir şey yazılmadı.", true);
            File.AppendAllText(Path.Combine(folder, DataNames.WriteTestReportFile), $"--- {DateTime.Now.IsoTime()}{Environment.NewLine}{report}", new UTF8Encoding(true));
        }

        /// <summary>
        /// İzlenen oyuncuların ham niteliklerini nitelikler-&lt;kayıt&gt;.csv'ye ekler ve her oyuncu için
        /// bir önceki ölçüme göre değişenleri raporlar.
        /// </summary>
        private static void TrackAttributes(string folder, string save, string gameDate, List<uint> tracked, Dictionary<uint, string> roles,
            List<(string name, uint uid, int ca, int pa)> players, Dictionary<uint, long> found, Action<string, bool> say)
        {
            string path = Path.Combine(folder, $"{DataNames.Attributes}-{Output.SafeName(save)}.csv");
            var names = AttributeShift.Names;
            var previous = new Dictionary<uint, string[]>();
            if (File.Exists(path))
                foreach (var line in File.ReadAllLines(path))
                {
                    var cells = line.Split(';');
                    if (cells.Length > 6 && uint.TryParse(cells[3], NumberStyles.None, CultureInfo.InvariantCulture, out uint id)) previous[id] = cells;
                }
            else
            {
                var header = new StringBuilder("Zaman;OyunTarihi;Oyuncu;UID;Rol;CA;PA");
                foreach (var a in names) header.Append(';').Append(a);
                File.WriteAllText(path, header + Environment.NewLine, new UTF8Encoding(true));
            }

            GameText.TryParseGameDate(gameDate, out var date);
            foreach (uint id in tracked)
            {
                if (!found.TryGetValue(id, out long address) || address == 0 || !PlayerMemory.StillIs(address, id))
                { say($"Nitelik ölçümü: UID {id} bellekte bulunamadı.", true); continue; }
                string name = "?";
                foreach (var p in players) if (p.uid == id) name = p.name;
                int ca = PlayerMemory.ReadCa(address), pa = PlayerMemory.ReadPa(address);
                var attrs = PlayerMemory.ReadAttributesRaw(address);
                string role = roles.TryGetValue(id, out var r) ? r : "?";

                var row = new StringBuilder($"{DateTime.Now.IsoTime()};{date.Iso()};{name};{id};{role};{ca};{pa}");
                foreach (var v in attrs) row.Append(';').Append(v);
                File.AppendAllText(path, row + Environment.NewLine, new UTF8Encoding(true));

                if (previous.TryGetValue(id, out var before))
                {
                    var changes = new List<string>();
                    int sum = 0;
                    for (int i = 0; i < names.Length; i++)
                        if (int.TryParse(before[7 + i], out int old) && old != attrs[i])
                        {
                            changes.Add($"{names[i]} {old}->{attrs[i]}");
                            sum += attrs[i] - old;
                        }
                    say($"Nitelikler ({role}) {name}: CA {before[5]}->{ca}, önceki ölçüm {before[1]}: "
                        + (changes.Count == 0 ? "değişen nitelik yok." : $"{changes.Count} nitelik değişti, ham toplam {(sum >= 0 ? "+" : "")}{sum}: {string.Join(", ", changes)}"), false);
                }
                else say($"Nitelikler ({role}) {name}: CA {ca}, PA {pa}; ilk ölçüm kaydedildi.", false);
            }
            say("Nitelik ölçümleri: " + path, false);
        }
    }
}
