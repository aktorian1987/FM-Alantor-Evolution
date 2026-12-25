using System;
using System.Collections.Generic;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Formülün önerdiği değişiklikleri oyuna yazar (CA, PA, nitelikler). Formül her zaman "sanal" fark
    /// biriktirir (Settings.DryRun = true); bu sınıf bekleyen sanal farkı oyuna yazıp sıfırlar. Yazılamayan
    /// oyuncunun farkı bekler ve bir sonraki güncellemede yeniden denenir.
    /// </summary>
    internal static class Writer
    {
        public sealed class Report
        {
            public int Written, Skipped, Failed, UnknownPosition;
            public readonly List<string> Lines = new List<string>();   // özet için
            public readonly StringBuilder Csv = new StringBuilder(
                "Oyuncu;Takım;Yaş;Rol;Mevki;CA önce;CA sonra;PA önce;PA sonra;Ham nitelik;Ekranda değişen nitelikler;Ham önce;Ham sonra" + Environment.NewLine);
        }

        public static Report Apply(UpdateResult result, SaveState state)
        {
            var report = new Report();
            var pending = new List<(Proposal pr, PlayerState st)>();
            foreach (var pr in result.Proposals)
                if (state.Players.TryGetValue(pr.P.Key, out var st) && (st.VirtualCa != 0 || st.VirtualPa != 0))
                    pending.Add((pr, st));
            if (pending.Count == 0) return report;

            var uids = new List<uint>();
            foreach (var (pr, _) in pending) if (pr.P.Uid != 0) uids.Add(pr.P.Uid);
            var found = PlayerMemory.Find(uids, out _);
            int dateSeed = result.Date.Year * 400 + result.Date.DayOfYear;

            foreach (var (pr, st) in pending)
            {
                // Araştırma (01.12.2026): bellek okuması (CA/PA/nitelik) try dışındaydı; bir oyuncuda hata bütün yazmayı yarıda kesiyor,
                // önceki oyuncular oyuna yazılmış ama durum kaydedilmemiş kalıyordu (sonraki ay aynı fark yeniden yazılırdı). Artık oyuncu başına.
                try { WriteOne(pr, st, found, dateSeed, report); }
                catch (Exception e) { report.Failed++; pr.Written = "yazılamadı (okuma hatası): " + e.Message; }
            }
            return report;
        }

        private static void WriteOne(Proposal pr, PlayerState st, Dictionary<uint, long> found, int dateSeed, Report report)
        {
            {
                var p = pr.P;
                string Skip(string why) { report.Skipped++; pr.Written = "yazılmadı: " + why; return why; }

                if (p.Uid == 0) { Skip("UniqueId okunamadı"); return; }
                if (!found.TryGetValue(p.Uid, out long address) || address == 0) { Skip("bellekte bulunamadı (ya da iki kez)"); return; }
                // PA okunamasa da (yalnızca CA değişiyorsa) yazılır: önce CA da hiç yazılmıyor, fark sonsuza kadar bekliyordu.
                if (p.CA == null || (p.PA == null && st.VirtualPa != 0)) { Skip("CA/PA okunamadı"); return; }

                int memCa = PlayerMemory.ReadCa(address), memPa = PlayerMemory.ReadPa(address);
                if (memCa != p.CA.Value) { Skip($"oyundaki CA ({memCa}) okunandan ({p.CA}) farklı"); return; }

                int targetCa = Math.Max(1, Math.Min(200, p.CA.Value + st.VirtualCa));
                int targetPa = memPa;
                if (st.VirtualPa != 0)
                {
                    if (memPa <= 0) { Skip("PA aralıklı (negatif) tutuluyor; PA yazılmaz"); return; }
                    if (memPa != p.PA.Value) { Skip($"oyundaki PA ({memPa}) okunandan ({p.PA}) farklı"); return; }
                    targetPa = Math.Max(1, Math.Min(200, p.PA.Value + st.VirtualPa));
                }
                if (targetPa > 0 && targetCa > targetPa) targetCa = targetPa; // CA, PA'yı aşmaz

                // Denetim (05.12.2026): mevki yalnızca Türkçe/İngilizce kısaltmalardan tanınıyor; başka oyun dilinde (Almanca "TW"…)
                // rol CM'ye düşüyor, kalecilere saha oyuncusu nitelikleri yazılabiliyordu. Mevki tanınmazsa hiç yazılmaz.
                if (Snapshots.ParseGroup(p.PositionRaw) == PosGroup.Unknown) { Skip("mevki tanınmadı (oyun dili desteklenmiyor olabilir)"); report.UnknownPosition++; return; }
                var role = AttributeShift.ParseRole(p.PositionRaw, p.Group);
                var before = PlayerMemory.ReadAttributesRaw(address);
                var after = before;
                int steps = targetCa - memCa, sign = Math.Sign(steps);
                for (int k = 0; k < Math.Abs(steps); k++)
                    after = AttributeShift.Apply(after, p.Group, p.PositionRaw, p.Age, sign, unchecked((int)p.Uid * 31 + dateSeed + k), out _);

                bool caDone = false, paDone = false;
                try
                {
                    if (targetPa != memPa) { PlayerMemory.WritePa(address, p.Uid, memPa, targetPa); paDone = true; }
                    if (targetCa != memCa) { PlayerMemory.WriteCa(address, p.Uid, memCa, targetCa); caDone = true; }
                    PlayerMemory.WriteAttributesRaw(address, p.Uid, before, after);
                }
                catch (Exception e)
                {
                    try { if (caDone) PlayerMemory.WriteCa(address, p.Uid, targetCa, memCa); } catch (Exception) { }
                    try { if (paDone) PlayerMemory.WritePa(address, p.Uid, targetPa, memPa); } catch (Exception) { }
                    report.Failed++;
                    pr.Written = "yazılamadı (geri alındı): " + e.Message;
                    return;
                }

                // Yazıldı: bekleyen fark sıfırlanır; oyunun kendi gelişimini ayırmak için yazdığımız not edilir.
                st.LastWritten += targetCa - memCa;
                st.VirtualCa = 0;
                st.VirtualPa = 0;
                report.Written++;

                var shown = new List<string>();
                int rawTotal = 0;
                for (int i = 0; i < after.Length; i++)
                {
                    if (after[i] == before[i]) continue;
                    rawTotal += after[i] - before[i];
                    int d0 = AttributeShift.Display(before[i]), d1 = AttributeShift.Display(after[i]);
                    if (d0 != d1) shown.Add($"{AttributeShift.Names[i]} {d0}->{d1}");
                }
                string pa = targetPa != memPa ? $", PA {memPa}->{targetPa}" : "";
                pr.Written = $"yazıldı: CA {memCa}->{targetCa}{pa}";
                report.Lines.Add($"  {p.Name,-28} {p.Team,-22} {p.Age,2}y {role,-4}  CA {memCa}->{targetCa}{pa}  ham {(rawTotal >= 0 ? "+" : "")}{rawTotal}"
                                 + (shown.Count > 0 ? "  ekranda: " + string.Join(", ", shown) : ""));
                report.Csv.AppendLine(string.Join(";", new[]
                {
                    Cell(p.Name), Cell(p.Team), p.Age.ToString(), role.ToString(), Cell(p.PositionRaw),
                    memCa.ToString(), targetCa.ToString(), memPa.ToString(), targetPa.ToString(), rawTotal.ToString(),
                    Cell(string.Join(", ", shown)),
                    // Kalıcılık ölçümü (03.12.2026): yazmadan önceki ve sonraki ham nitelikler (AttributeShift.Names sırasıyla, onaltılık).
                    // Bir sonraki yazmadaki "Ham önce" ile karşılaştırılınca oyunun arada neyi değiştirdiği görülür. Yalnızca kayıt.
                    BitConverter.ToString(before).Replace("-", ""), BitConverter.ToString(after).Replace("-", ""),
                }));
            }
        }

        private static string Cell(string text) =>
            text == null ? "" : text.IndexOfAny(new[] { ';', '"', '\n' }) < 0 ? text : "\"" + text.Replace("\"", "\"\"") + "\"";
    }
}
