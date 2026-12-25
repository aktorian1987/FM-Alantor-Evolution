using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;

namespace DynamicAbility
{
    /// <summary>
    /// Formül. Oyundan bağımsızdır: anlık okumalar + önceki durum -> öneriler + yeni durum.
    ///
    /// Oyun maç maç puan vermediği için "son 8-10 maç" şöyle elde edilir: her güncellemede
    /// sezon toplamları (maç, dakika, ortalama puan) saklanır; iki güncelleme arasındaki fark o
    /// dönemin maçlarını ve ortalamasını verir ("pencere"). Form, son pencerelerin (yenisi daha
    /// ağır) ~10 maça kadar ağırlıklı ortalamasıdır.
    ///
    /// Beklenti lig içinden kurulur: aynı mevki grubunun lig ortalama puanı + eğim × (oyuncunun
    /// CA'sı − grubun ortalama CA'sı). Böylece hem lig seviyesi hem mevki farkı normalleşir.
    /// </summary>
    internal static class Engine
    {
        private const string DateFormat = "yyyy-MM-dd";

        public static UpdateResult Run(IReadOnlyList<PlayerSnapshot> players, ref SaveState state,
            DateTime date, string season, Settings s, bool forceCommit = false, bool previewOnly = false, bool seasonEnd = false)
        {
            state ??= new SaveState();
            var result = new UpdateResult { Date = date, Season = season };

            // Aynı dönemde ikinci kez basıldıysa durum ilerletilmez: sadece önizleme.
            bool commit = !previewOnly;
            if (previewOnly) result.NotCommittedReason = "panel önizlemesi (durum ilerletilmedi, hiçbir şey yazılmadı)";
            if (commit && !forceCommit && state.LastUpdate != null && state.Season == season
                && DateTime.TryParseExact(state.LastUpdate, DateFormat, CultureInfo.InvariantCulture, DateTimeStyles.None, out var last))
            {
                int days = (date - last).Days;
                if (days < s.MinDaysBetweenUpdates)
                {
                    commit = false;
                    result.NotCommittedReason = $"son güncellemeden bu yana {days} gün geçti (en az {s.MinDaysBetweenUpdates})";
                }
            }
            result.Committed = commit;
            var work = commit ? state : Clone(state);

            // Bir kerelik onarım (08.12.2026, genç PA kesintisi): eski kural artışları unuttuğu için sezonu artıda kapatan (sezon
            // toplamı ≥ 0) gencin birikmiş düşüşü sıfırlanır; kesilen PA bu güncellemede geri verilir. Sezon devrinden ÖNCE (devir
            // sezon toplamını sıfırlar).
            if (work.PaCutVersion < 1)
            {
                foreach (var st0 in work.Players.Values)
                    if (st0.TrialNet < 0 && st0.SeasonNet >= 0) st0.TrialNet = 0;
                if (commit) work.PaCutVersion = 1;
            }
            // İki yönlü genç PA'sına geçiş (10.12.2026): geçmişte net artıda olan gence ilk güncellemede birden PA verilmez; o artış zaten
            // verilmiş sayılır (tavanda kazanılmış PA iki kez de sayılmaz). Bundan sonraki artışlar PA'yı yükseltir.
            if (work.PaCutVersion < 2 && s.YoungPaTwoWay)
            {
                foreach (var st0 in work.Players.Values)
                    if (st0.TrialNet > 0 && st0.PaCut == 0) st0.PaCut = -st0.TrialNet;
                if (commit) work.PaCutVersion = 2;
            }

            var rolloverPa = new Dictionary<string, int>();
            if (work.Season != null && work.Season != season)
            {
                result.SeasonRolledOver = true;
                RollSeason(work, s, rolloverPa, date);
            }
            work.Season = season;

            // 1) Pencereler. Dönemin gün sayısı: son güncellemeden bu yana; sezonun ilk güncellemesinde sezon başından
            // (1 Temmuz) bu yana.
            int windowDays;
            if (work.LastUpdate != null && !result.SeasonRolledOver
                && DateTime.TryParseExact(work.LastUpdate, DateFormat, CultureInfo.InvariantCulture, DateTimeStyles.None, out var prev))
                windowDays = Math.Max(1, (date - prev).Days);
            else
                windowDays = Math.Max(30, (date - new DateTime(date.Month >= 7 ? date.Year : date.Year - 1, 7, 1)).Days);
            bool firstEver = work.LastUpdate == null; // bu kayıtta eklentinin ilk güncellemesi: telafi yok
            ObserveQualifiers(players, work, date, s);
            // Bir kerelik: önceki sürümde sezon devrinde sıfırlanmayan (geçen sezondan kalan) birikimler temizlenir.
            if (work.AccVersion < 2) { foreach (var st0 in work.Players.Values) { st0.Acc = 0; st0.BlockedUps = 0; } if (commit) work.AccVersion = 2; }
            // İstatistik sürümü 2 (30.11.2026): Apps/RatingSum artık yalnızca lig maçları. Eski durumdaki kulüp toplamlarıyla
            // fark alınamaz: bu güncellemede pencere açılmaz, yalnızca yeni temel kaydedilir.
            bool rebase = work.StatsVersion < 2 && !firstEver;
            if (commit) work.StatsVersion = 2;
            var playedNow = new HashSet<string>();
            var gameDelta = new Dictionary<string, int>();
            // Kayıp yazma (oyun kaydedilmeden kapatıldı) yalnızca toplu olaysa: son güncellemede yazılan oyuncuların en az LostWriteShare'i
            // tam eski değerinde. 2026/27 incelemesi (Reno Münz: karar −4, yazılan −14): gelişen gençte oyun her ay +1/+2 ekleyince CA
            // tek tek eski değere dönüyordu, eklenti düşüşü kayıp sanıp her ay yeniden yazıyordu (271 oyuncu, ligler −34..−62).
            // Kayıt geri alma artık kopyalarla (LeagueCycle.RestoreIfReverted) yakalanıyor.
            int writtenBefore = 0, unchanged = 0;
            foreach (var p in players)
                if (p.CA != null && work.Players.TryGetValue(p.Key, out var s0) && s0.LastCa != null && s0.LastWritten != 0)
                {
                    writtenBefore++;
                    if (p.CA.Value == s0.LastCa.Value) unchanged++;
                }
            bool lostWrites = writtenBefore >= 5 && unchanged >= s.LostWriteShare * writtenBefore;
            foreach (var p in players)
            {
                if (!work.Players.TryGetValue(p.Key, out var st))
                    work.Players[p.Key] = st = new PlayerState();
                // 10.12.2026 denetim: anahtar ad|doğum tarihi; aynı anahtarda başka kimlik = başka oyuncu -> eskinin bekleyen
                // değişikliği ve geçmişi ona geçmesin, sıfırdan başlar.
                else if (st.Uid != 0 && p.Uid != 0 && st.Uid != p.Uid)
                    work.Players[p.Key] = st = new PlayerState();
                st.LastSeen = date.ToString(DateFormat, CultureInfo.InvariantCulture);
                st.Name = p.Name;
                if (p.Uid != 0) st.Uid = p.Uid;
                // Oyunun kendi gelişimi: son okumadan bu yana CA değişimi, bizim yazdığımız hariç.
                if (p.CA != null)
                {
                    if (lostWrites && st.LastCa != null && st.LastWritten != 0 && p.CA.Value == st.LastCa.Value)
                    {
                        // Yazdığımız değer yok: büyük ihtimalle oyun yazmadan sonra kaydedilmeden kapatıldı.
                        // Değişiklik kaybolmasın, yeniden yazılmak üzere bekleyene eklenir; oyunun gelişimi sayılmaz.
                        // Tavandaki gençte düşüşü oyun gelişimle geri aldı (kaydetmeme değil): yeniden yazılmaz (Tamba, Mayıs 2032).
                        if (!(st.LastWritten < 0 && p.PA != null && p.CA.Value >= p.PA.Value - 1 && p.Age <= s.PaDropMaxAge))
                            st.VirtualCa += st.LastWritten;
                    }
                    else if (st.LastCa != null) gameDelta[p.Key] = p.CA.Value - st.LastCa.Value - st.LastWritten;
                    st.LastCa = p.CA.Value;
                    st.LastWritten = 0;
                }
                if (p.LeagueStatsMissing || p.CA == null) continue; // okunamadı: eski temel korunur, bu güncellemede değerlendirilmez
                // Lig dışında kiralık (iki sezon incelemesi: Stöger'in Avusturya'daki 11 maçı sezon toplamına ve formuna girdi): dönem
                // açılmaz, form pencereleri temizlenir; dönüşte (kulüp satırı değişir) ilk okuma yalnızca yeni temeldir.
                bool backFromLoan = st.LoanedOut && !p.OutsideLeague;
                // 10.12.2026 denetim: aynı lig içinde kulüp değişti (transfer/kiralık): oyunun satırı yalnızca yeni kulübü gösterir; fark
                // eski kulübün toplamını çıkarıp sahte bir form üretiyordu -> bu okuma yalnızca yeni temel.
                bool clubChanged = st.Club != null && p.Team != null && st.Club != p.Team;
                if (p.Team != null) st.Club = p.Team;
                if (p.OutsideLeague) { st.LoanedOut = true; st.Windows.Clear(); st.StreakCount = 0; st.StreakNear = 0; }
                else st.LoanedOut = false;
                var window = rebase || p.OutsideLeague || backFromLoan || clubChanged ? null : MakeWindow(p, st, s, windowDays, date);
                if (window != null)
                {
                    if (window.Apps > 0) { st.SeasonLeagueApps += window.Apps; st.SeasonLeagueRatingSum += window.Rating * window.Apps; }
                    st.Windows.Insert(0, window);
                    if (st.Windows.Count > 4) st.Windows.RemoveRange(4, st.Windows.Count - 4);
                    playedNow.Add(p.Key);
                }
                st.Apps = p.Apps;
                st.Minutes = p.Minutes;
                st.RatingSum = p.Rating * p.Apps;
                st.ContApps = p.ContApps;
                st.ClubApps = p.ClubApps;
                // Yerel kupa temeli (puan okunamadıysa eski temel kalır: maçlar bir sonraki güncellemede sayılır).
                if (p.DomApps == 0 || p.DomRating >= 3.0) { st.DomApps = p.DomApps; st.DomRatingSum = p.DomRating * p.DomApps; }
                if (p.DaysMissed != null) st.DaysMissed = p.DaysMissed.Value;
            }

            // 2) Lig modeli (etkin CA ile)
            var model = result.Model = BuildModel(players, work, s);
            BuildContModel(players, work, s, model, date);

            // 3) Oyuncu başına karar: önce değerlendirme (fark), sonra lig içi denge, sonra değişiklik
            var eligible = new List<(PlayerSnapshot p, PlayerState st, Proposal pr)>();
            foreach (var p in players)
            {
                var st = work.Players[p.Key];
                var pr = new Proposal { P = p, Ca = p.CA + st.VirtualCa, Pa = p.PA + st.VirtualPa,
                                        GameDelta = gameDelta.TryGetValue(p.Key, out var gd) ? gd : (int?)null };
                result.Proposals.Add(pr);

                if (rolloverPa.TryGetValue(p.Key, out var drop) && pr.Pa != null && pr.Ca != null)
                {
                    pr.DeltaPa = Math.Max(drop, pr.Ca.Value - pr.Pa.Value); // PA, CA'nın altına inmez
                    if (pr.DeltaPa != 0) pr.Reason = $"üst üste {st.BadSeasons} kötü sezon: PA düştü";
                }

                if (Evaluate(p, st, pr, model, s, playedNow.Contains(p.Key), date)) eligible.Add((p, st, pr));
                else if (st.StreakCount > 0 && ++st.StreakNear >= 2) { st.StreakCount = 0; st.StreakNear = 0; }
                // Değerlendirilmeyen ay (sakat/yedek/oynamadı/az maç) seriyi beklentiye yakın ay gibi duraklatır; ikincisi bitirir
                // (Corum test: Zabiri sakat + oynamadığı iki aydan sonra ×1,3 aldı).
            }
            // Denge (kullanıcı, 30.11.2026, 2028/29 incelemesi: 294 ↑ / 167 ↓): beklenti, bu güncellemede değerlendirilen oyuncular
            // arasında belirgin üstte (> +ölü bölge) ve altta (< −ölü bölge) kalan sayısı eşit olacak kadar kaydırılır (en fazla ±0,10).
            // CA seviyesine göre denge (Haziran 2032: ligin üst seviyesinde %39 altta / %28 üstte; model yıldızlardan biraz fazla
            // bekliyor): z bantlarında (CA − lig ort.) / std (>1,5 / 0,5..1,5 / −0,5..0,5 / <−0,5) farkın medyanı sıfıra çekilir.
            if (s.BandBalance && model.CaSd > 0)
                foreach (var band in eligible.GroupBy(e => Band((e.pr.Ca.Value - model.All.ca) / model.CaSd)))
                {
                    var diffs = band.Select(e => e.pr.Diff.Value).OrderBy(x => x).ToList();
                    if (diffs.Count < s.BandMinPlayers) continue;
                    double med = diffs[diffs.Count / 2];
                    foreach (var e in band)
                    {
                        e.pr.Diff -= med; e.pr.Expected += med;
                        if (e.pr.LeagueDiff != null) e.pr.LeagueDiff -= med;
                    }
                }
            // Kaleci dengesi (02.12.2026, Corum test üç sezon: kaleciler −41/−29/−58): kaleci farkının ortalaması 0 ama dağılımı çarpık
            // (≥+0,08 842 ay / ≤−0,08 1036 ay), lig dengesi saha oyuncularıyla örtüyor. Kalecilerde de belirgin üstte/altta kalan sayısı
            // ayrıca eşitlenir (yeniden oynatma: 2028/29 −57 -> −26, 2027/28 −29 -> −7; toplam değişmez). Sonra lig dengesi.
            // Bütün mevkiler (02.12.2026, kullanıcı: "evet, genişlet"; bos test iki sezon ATT +130/+164, DEF −69/−5; aylık fark
            // >+0,08 / <−0,08 oranı ATT 1,08, DEF 0,90): defans, orta saha ve forvet de kendi aralarında dengelenir. Yeniden oynatma:
            // bos 2026/27 ATT +104 -> +75, DEF −109 -> −49; Corum 2028/29 ATT +101 -> +79, DEF −30 -> −14; toplam aynı.
            foreach (var grp in new[] { PosGroup.GK, PosGroup.DEF, PosGroup.MID, PosGroup.ATT })
            {
                if (grp == PosGroup.GK ? !s.GkBalance : !s.GroupBalance) continue;
                var members = eligible.Where(e => e.p.Group == grp).ToList();
                double g = BalanceShift(members.Select(e => e.pr.Diff.Value).ToList(), s, s.GkBalanceMin);
                if (g != 0)
                    foreach (var e in members)
                    {
                        e.pr.Diff -= g; e.pr.Expected += g;
                        if (e.pr.LeagueDiff != null) e.pr.LeagueDiff -= g;
                    }
            }
            double shift = result.BalanceShift = BalanceShift(eligible.Select(e => e.pr.Diff.Value).ToList(), s);
            foreach (var (p, st, pr) in eligible)
            {
                if (shift != 0)
                {
                    pr.Diff -= shift; pr.Expected += shift; pr.ContExpected += shift;
                    if (pr.LeagueDiff != null) pr.LeagueDiff -= shift;
                }
                Apply(p, st, pr, model, s, firstEver, windowDays, work.UpdatesThisSeason == 0);
            }
            foreach (var pr in result.Proposals)
            {
                var st = work.Players[pr.P.Key];
                pr.Acc = st.Acc;
                // Sezon boyu beklenti: bu dönemde oynanan lig maçı ağırlığıyla; sezon başı çıtasıyla (bu sezon FMDY'nin verdiği
                // değişimin beklentiye etkisi çıkarılır, SeasonBar).
                if (pr.Expected != null && playedNow.Contains(pr.P.Key) && st.Windows.Count > 0 && st.Windows[0].Apps > 0 && !pr.P.OutsideLeague)
                {
                    st.SeasonExpSum += (pr.Expected.Value - BarAdj(pr, st.SeasonNet, model, s)) * st.Windows[0].Apps;
                    st.SeasonExpApps += st.Windows[0].Apps;
                }
                st.SeasonNet += pr.DeltaCa;
            }

            // 3a) Sezon yarısı istikrar (Ocak-Haziran arasındaki ilk güncelleme, sezonda en az 3 güncellemeden sonra).
            if (!seasonEnd && !work.MidSeasonDone && date.Month >= 1 && date.Month <= 6 && work.UpdatesThisSeason >= 3)
            {
                MidSeason(result, work, s);
                work.MidSeasonDone = true;
            }

            // 3b) Sezon sonu uzlaştırma (yalnızca kapanışta).
            if (seasonEnd) Reconcile(result, work, s);

            // 3c) Genç düşüşünde tavan denemesi (03.12.2026; kullanıcı: "gençlerde puanı düşürüyoruz ama oyun hemen tamamlıyor" ->
            // "evet, deneme kur"). Ölçüm (2aytest üç sezon): ≤21 yaşta −2,3'lük düşüşün +2,4'ünü, 22-24'te yarısını oyun bir sonraki
            // yazmaya kadar nitelikleriyle birlikte geri geliştiriyor; tavanıyla birlikte düşen 14 gençte (hepsi tavandaydı) geri
            // gelmedi. Deneme: ≤ PaDropMaxAge yaşındakilerin yarısında (anahtarın sabit özeti; TrialGroup 1) FMDY'nin net düşüşü kadar
            // PA da iner, yükselince geri gelir; diğer yarı (TrialGroup 2) kontrol. PaCutMode 0: kapalı (kesilen PA geri verilir),
            // 1: deneme (yarısı), 2: herkes.
            foreach (var pr in result.Proposals)
            {
                var p = pr.P;
                if (pr.Pa == null || pr.Ca == null || !work.Players.TryGetValue(p.Key, out var st)) continue;
                bool young = p.Age <= s.PaDropMaxAge && !p.OutsideLeague;
                if (s.PaCutMode == 1 && young && st.TrialGroup == 0) st.TrialGroup = PaCutGroup(p.Key) ? 1 : 2;
                bool cut = young && (s.PaCutMode == 2 || (s.PaCutMode == 1 && st.TrialGroup == 1));
                // 08.12.2026 sezon incelemesi (kullanıcı: "kesin yapalım"): TrialNet 0'ın üstüne çıkamıyordu, artışlar unutuluyordu ->
                // Sivertsen sezonda +3 +4 +3 −1 (net +9) ile PA −1; sezonu artıda bitiren 141 genç PA kaybetti. Artık gerçek net:
                // PA yalnızca FMDY'nin başladığı noktanın altına inildiği kadar kesilir.
                if (s.PaCutMode != 0 && young) st.TrialNet += pr.DeltaCa;
                if (!cut && st.PaCut == 0) continue;
                // Yaş sınırını aşan (25+) için TrialNet artık değişmez: gençken birikmiş gerçek düşüş kadar kesinti kalır, onarımla
                // sıfırlanmışsa geri verilir (2027/28 incelemesi: Nico Williams vb. 25'e basınca hatalı kesinti donup kalmıştı).
                // İki yönlü (10.12.2026, 12 sezonluk benzetim: gençlerin PA'sı yalnızca iniyordu, 18 yaşında başlayıp 22'yi geçenlerde
                // ortalama −1,6; rastgele formda bile −1,2): FMDY'nin net artışı da PA'yı o kadar yükseltir, gencin tavana uzaklığı FMDY
                // yüzünden değişmez. Eski kural (YoungPaTwoWay false): yalnızca net düşüş kadar kesinti.
                int target = s.YoungPaTwoWay ? -st.TrialNet : Math.Max(0, -st.TrialNet);
                int desired = s.PaCutMode == 0 ? 0 : (cut || !young) ? target : st.PaCut;
                int adj = st.PaCut - desired; // + geri verir, − keser
                int ca = pr.Ca.Value + pr.DeltaCa, pa = pr.Pa.Value + pr.DeltaPa;
                if (adj < 0) adj = -Math.Min(-adj, Math.Max(0, pa - ca));
                else adj = Math.Min(adj, 200 - pa);
                if (adj == 0) continue;
                pr.DeltaPa += adj;
                st.PaCut -= adj;
            }

            // 4) PA değerlendirmesi (sezonda ~2 kez): tavana dayanmış, hâlâ beklentinin üstünde oynayanlar
            if (PaReviewDue(work, date, s, seasonEnd))
            {
                result.PaReviewed = true;
                work.LastPaReview = date.ToString(DateFormat, CultureInfo.InvariantCulture);
                foreach (var pr in result.Proposals)
                {
                    var st = work.Players[pr.P.Key];
                    // Düşüş: aylarca süren kötü form (sinyal sayısı artışınkinden fazla ve en az PaBlockedNeeded).
                    if (pr.Pa != null && pr.Ca != null && st.BlockedDowns >= s.PaBlockedNeeded && st.BlockedDowns > st.BlockedUps)
                    {
                        int down = st.BlockedDowns >= 2 * s.PaBlockedNeeded ? 3 : 2;
                        down = Math.Min(down, pr.Pa.Value + pr.DeltaPa - 1);
                        if (down > 0)
                        {
                            pr.DeltaPa -= down;
                            int newPa = pr.Pa.Value + pr.DeltaPa, ca = pr.Ca.Value + pr.DeltaCa;
                            if (ca > newPa) { pr.DeltaCa -= ca - newPa; st.SeasonNet -= ca - newPa; } // CA PA'yı geçemez
                            pr.Reason = Join(pr.Reason, $"PA tavanında {st.BlockedDowns} kez düşüş hak etti: PA -{down}");
                        }
                        st.BlockedDowns = 0; st.BlockedUps = 0;
                        continue;
                    }
                    // Eşiğe ulaşmayan düşüş sinyalleri silinmez: sezon içinde birikir (sezon devrinde sıfırlanır), iyi aylar azaltır.
                    if (pr.Pa == null || st.BlockedUps < s.PaBlockedNeeded || (pr.Ca ?? 0) >= s.UpBlockCa) { st.BlockedUps = 0; continue; }
                    int up = st.BlockedUps >= 2 * s.PaBlockedNeeded ? 3 : 2;
                    up = Math.Min(up, 200 - (pr.Pa.Value + pr.DeltaPa));
                    if (up > 0)
                    {
                        pr.DeltaPa += up;
                        pr.Reason = Join(pr.Reason, $"PA tavanında {st.BlockedUps} kez artış hak etti: PA +{up}");
                    }
                    st.BlockedUps = 0;
                }
            }

            foreach (var pr in result.Proposals)
            {
                var st = work.Players[pr.P.Key];
                if (s.DryRun) { st.VirtualCa += pr.DeltaCa; st.VirtualPa += pr.DeltaPa; }
                // Aylık kayıt (oyuncu sayfası): bu dönemde oynadıysa ya da değiştiyse.
                bool played = playedNow.Contains(pr.P.Key) && st.Windows.Count > 0;
                if (commit && (played || pr.DeltaCa != 0))
                {
                    var w = played ? st.Windows[0] : null;
                    st.History.Insert(0, new MonthRecord
                    {
                        Date = date.ToString(DateFormat, CultureInfo.InvariantCulture), Apps = w?.Apps ?? 0, Minutes = w?.Minutes ?? 0,
                        Rating = w?.Rating ?? 0, Expected = pr.Expected, Delta = pr.DeltaCa, ContApps = w?.ContApps ?? 0, CupApps = w?.CupApps ?? 0,
                        Benched = w?.Benched ?? false, Injured = w?.Injured ?? false,
                        Form = pr.Form, Diff = pr.Diff, FormApps = pr.Matches, Note = pr.Reason,
                    });
                    if (st.History.Count > 24) st.History.RemoveRange(24, st.History.Count - 24);
                }
            }

            work.UpdatesThisSeason++;
            result.UpdateNumber = work.UpdatesThisSeason;
            work.LastUpdate = date.ToString(DateFormat, CultureInfo.InvariantCulture);
            if (commit) state = work;
            return result;
        }

        /// <summary>
        /// Karar eşiği için bir maçın kredisi (Settings.MinMatches): maç başı CreditFullMinutes+ dk = 1, altında dakika başına
        /// CreditSlope düşer (70 dk 0,91 · 45 dk 0,70 · 30 dk 0,57). İlk 11 4 maçta, 70'te çıkan 5, yarım maç oynayan 6 maçta eşiği geçer.
        /// </summary>
        public static double MatchCredit(double minutesPerApp, Settings s) =>
            Math.Max(0, Math.Min(1.0, 1 - (s.CreditFullMinutes - minutesPerApp) * s.CreditSlope));

        /// <summary>Son güncellemeden bu yana oynanan maçlar; maç yoksa veya veri tutarsızsa null.</summary>
        private static Window MakeWindow(PlayerSnapshot p, PlayerState st, Settings s, int windowDays, DateTime date)
        {
            // Lig maçları (Apps/Rating yalnızca lig) ve kıta kupası maç sayısı. Yerel kupalar ve hazırlık hiç sayılmaz.
            int apps = p.Apps - st.Apps;
            // Ön elemeler (17 Ağustos öncesi) sayılmaz: taban, son görülen ön eleme toplamından aşağı olamaz.
            int cont = Before(date, s) ? 0 : Math.Max(0, p.ContApps - Math.Max(st.ContApps, Qual(st, date).apps));
            if (apps < 0) return null; // sayaç geri gitti (transfer): yeniden temel al
            if (apps == 0 && cont == 0) return null; // oynamadı
            double rating = 0;
            if (apps > 0)
            {
                rating = (p.Rating * p.Apps - st.RatingSum) / apps;
                if (double.IsNaN(rating) || rating < 3.0 || rating > 10.0) return null; // tutarsız fark
            }
            // Dakika yalnızca kulübün bütün resmi maçları için var: yedek oranı o maçlara göre.
            int minutes = Math.Max(0, p.Minutes - st.Minutes);
            // Yerel kupa (03.12.2026): son güncellemeden bu yana oynanan kupa maçları ve ortalaması (sezon toplamlarının farkı).
            // Temel yoksa (eski durum) ya da sayaç geri gittiyse (transfer) bu dönemde sayılmaz.
            int cup = 0; double cupRating = 0;
            if (s.DomesticCup && st.DomApps != null && p.DomApps > st.DomApps.Value && p.DomRating >= 3.0)
            {
                cup = p.DomApps - st.DomApps.Value;
                cupRating = (p.DomRating * p.DomApps - st.DomRatingSum) / cup;
                if (double.IsNaN(cupRating) || cupRating < 3.0 || cupRating > 10.0) { cup = 0; cupRating = 0; }
            }
            int clubApps = p.ClubApps > 0 && st.ClubApps > 0 ? p.ClubApps - st.ClubApps : apps + cont + cup;
            int missed = p.DaysMissed == null ? 0 : Math.Max(0, p.DaysMissed.Value - st.DaysMissed);
            // Uzun dönemde (tatil) sakatlık dönemi silmez (kullanıcı, 30.11.2026): sakat olduğu sürede maç yok, oynadıkları sayılır.
            bool two = s.UpdateMonths >= 2;
            bool injured = windowDays <= (two ? s.HolidayDays2 : s.HolidayDays)
                           && missed >= Math.Max(s.InjuryMinDays, (two ? s.InjuryShare2 : s.InjuryShare) * windowDays);
            bool benched = minutes > 0 && clubApps > 0 && minutes / (double)clubApps < s.BenchedMinutesPerApp;
            // Sakatlık geçirip yine de yeterince oynayan (kullanıcı, 03.12.2026: "sakatlık geçirmiş ama o dönem gerektiği kadar maça
            // çıkmış, yine de puan alamıyor"; 2027/28'de 48 dönem, ör. Akhomach Aralık 4 maç): dönemin maç kredisi karar eşiğini
            // (MinMatches) dolduruyorsa dönem sakatlık sayılmaz, maçları normal değerlendirilir. Az oynadıysa eskisi gibi atlanır.
            if (injured)
            {
                double perApp = clubApps > 0 && minutes > 0 ? minutes / (double)clubApps : 90;
                if ((apps + cup + cont) * MatchCredit(perApp, s) >= s.MinMatches - 1e-9) injured = false;
            }
            return new Window { Apps = apps, Minutes = minutes, Rating = rating, Injured = injured, Benched = benched, ContApps = cont, ClubApps = clubApps, CupApps = cup, CupRating = cupRating };
        }

        /// <summary>Form, beklenti ve fark; oyuncu bu güncellemede değerlendirilebilirse true (aksi halde nedeni Reason'da).</summary>
        private static bool Evaluate(PlayerSnapshot p, PlayerState st, Proposal pr, LeagueModel model, Settings s, bool played, DateTime date)
        {
            if (pr.Ca == null) { pr.Reason = Join(pr.Reason, "CA okunamadı"); return false; }
            if (p.OutsideLeague) { pr.Reason = Join(pr.Reason, $"lig dışında kiralık ({p.LoanTo}): dokunulmadı"); return false; }

            // Form: yeni pencereden eskiye, ~FormMatches maça kadar. Sakatlık ve yedek dönemleri hiç sayılmaz
            // (kullanıcı, 30.11.2026: "formsuz saymayalım, hiç matematiğe sokmayalım").
            // Dakikaya göre ağırlık (kullanıcı, 30.11.2026: yedek kuralı "ya hep ya hiç" yerine): dönemin maçları, oynanan dakika
            // kadar "tam maç" sayılır (maç başına dakika = dönem dakikası / kulüp maçı). İlk 11'de oynanan kötü maçlar sonradan yedeğe
            // düşülse de tam ağırlıkla girer; kısa girişler az etki eder. Yalnızca neredeyse hep kısa girişli dönem (< 30 dk/maç) atlanır.
            double weightSum = 0, ratingSum = 0, decay = 1, contWeight = 0, leagueFull = 0, contFull = 0, leagueCredit = 0, contCredit = 0, cupFull = 0, cupSum = 0, cupCredit = 0;
            foreach (var w in st.Windows)
            {
                if (w.Injured || w.Benched) continue;
                double perApp = w.Minutes > 0 ? w.Minutes / (double)Math.Max(1, w.ClubApps > 0 ? w.ClubApps : w.Apps + w.ContApps) : 90;
                double full = Math.Min(1.0, perApp / 75.0); // maç başına tam maç karşılığı (75+ dk = tam maç: oyundan alınan ilk 11 de tam sayılır)
                double weight = w.Apps * full * decay;
                ratingSum += w.Rating * weight;
                weightSum += weight;
                contWeight += w.ContApps * full * decay;
                leagueFull += w.Apps * full;
                contFull += w.ContApps * full;
                // Yerel kupa: lig formuna CupWeight ağırlığıyla katılır (eşik kredisi vermez).
                if (w.CupApps > 0 && w.CupRating >= 3.0)
                {
                    double cupW = w.CupApps * full * s.CupWeight;
                    ratingSum += w.CupRating * cupW * decay;
                    weightSum += cupW * decay;
                    cupCredit += w.CupApps * MatchCredit(perApp, s);
                    cupFull += cupW; cupSum += w.CupRating * w.CupApps;
                    pr.CupMatches += w.CupApps;
                }
                double credit = MatchCredit(perApp, s); // karar eşiği için (ağırlık değil)
                leagueCredit += w.Apps * credit;
                contCredit += w.ContApps * credit;
                pr.Matches += w.Apps;
                pr.ContMatches += w.ContApps;
                pr.FormMinutes += w.Minutes;
                decay *= s.WindowDecay;
                if (leagueFull + contFull + cupFull >= s.FormMatches) break;
            }
            if (pr.CupMatches > 0) pr.CupForm = cupSum / pr.CupMatches;
            pr.FullMatches = leagueCredit + cupCredit;
            if (weightSum > 0) pr.Form = ratingSum / weightSum;
            // Kullanıcı: "180 üstü herkesin beklentisini eşitle, 180'den sonra beklentiyi artırma" -> beklenti CA en fazla ExpectCapCa ile.
            pr.Expected = model.Expected(p.Group, Math.Min(pr.Ca.Value, s.ExpectCapCa), p.Team);
            // Rotasyon: maç başı az oynayanın (oyundan alınan / sonradan giren) puanı tam maçtan düşük çıkar; beklenti dakikaya göre iner.
            int clubAppsForMinutes = p.ClubApps > 0 ? p.ClubApps : p.Apps + p.ContApps;
            // Lig modelinin ortalama eksik dakikasına göre ortalanır (yalnızca aşağı çekmek yeniden oynatmada ligleri +256 -> +695 şişirdi):
            // ortalamadan az oynayanın beklentisi iner, tam oynayanınki biraz çıkar, ortalama beklenti değişmez.
            if (pr.Expected != null && clubAppsForMinutes > 0 && p.Minutes > 0)
                pr.Expected -= s.MinutesExpectK * (MinuteShortfall(p.Minutes, clubAppsForMinutes, s) - model.MeanShortfall);
            // Kazanılan güç çıtayı yükseltir (kullanıcı, Arda Okan Kurtulan: "gücü 10'dan fazla arttı ama beklenti pek artmadı"): FM'de
            // CA ile puan ilişkisi zayıf (lig eğimi ~0,008/CA), istikrarlı iyi oynayanın çıtası hiç kapanmıyordu. Son 12 ayda FMDY'nin
            // verdiği her ±1 beklentiyi ayrıca GainExpectK kadar oynatır (düşende iner: toparlanma kolaylaşır).
            int recentGain = RecentGain(st, date);
            if (pr.Expected != null && recentGain != 0) pr.Expected += s.GainExpectK * recentGain;
            if (pr.Form != null && pr.Expected != null) pr.Diff = pr.LeagueDiff = pr.Form - pr.Expected;

            // Kıta kupası (kullanıcı, 30.11.2026): kalitesi sezonun bütün kıta kupası maçlarından (en az 3), beklentisi ligin
            // kıta kupası oynayanlarından; ağırlığı form penceresindeki kıta kupası maçı × 1,5. Pencerede kıta kupası maçı
            // yoksa etkisi yok (aylar önceki iyi bir grup aşaması her güncellemeyi itmesin).
            var (contApps, contRating) = ContEffective(p, st, date, s);
            pr.ContApps = contApps;
            // Takımın bu sezonki Avrupa kupası (oyundan, lig okumasında): sezon boyu hatırlanır (elenince oyun artık vermiyor).
            if (p.Cup != null) st.SeasonCup = p.Cup;
            pr.Cup = p.Cup ?? st.SeasonCup;
            if (contApps > 0)
            {
                pr.ContForm = contRating;
                // Kupa zorluğu (kullanıcı: "Konferans nispeten kolay, Şampiyonlar Ligi farklı; İngiltere'nin 6.'sı Konferans'ta bedava
                // puan kasar"). Gerçek kupa oyundan okunur (02.12.2026; takım farkından tahmin güvenilir bulunmadı: aydan aya ±0,2
                // oynuyordu). Avrupa beklentisi = oyuncunun lig beklentisi + kupanın ortak farkı (ŞL −0,035 / AL +0,02 / KL +0,075:
                // 2026/27 ve 2027/28'de aynı). Kupa bilinmiyorsa ligin Avrupa oynayanlarından kurulan eski beklenti.
                // Lig gücü payı (03.12.2026; kullanıcı: "Fenerbahçe, Galatasaray ŞL'de underdog ama beklenti ligdekiyle aynı"):
                // lig beklentisi zayıf rakiplere karşı kurulduğu için zayıf ligin oyuncusu Avrupa'da hep altta kalıyordu.
                pr.ContExpected = pr.Cup != null && pr.Expected != null
                    ? pr.Expected + CupUplift(pr.Cup, s) + ContLeagueAdj(model, s)
                    : model.ContExpected(Math.Min(pr.Ca.Value, s.ExpectCapCa));
            }
            if (contWeight > 0 && contApps >= s.ContMinApps && contRating > 0)
            {
                if (pr.ContExpected != null)
                {
                    double contDiff = ContDiff(pr, s).Value;
                    // Avrupa'nın payı en fazla üçte bir (kullanıcı: "ligde ortalama olup yalnızca Konferans'tan bu kadar + çok fazla").
                    double cw = Math.Min(s.ContWeight * contWeight, ContCap(weightSum, s));
                    pr.Diff = pr.LeagueDiff == null ? contDiff : WithEurope(pr.LeagueDiff.Value, weightSum, cw, contDiff, pr.Cup, s);
                }
            }

            if (!played) { pr.Reason = Join(pr.Reason, "son dönemde oynamadı"); return false; }
            if (st.Windows[0].Benched) { pr.Reason = Join(pr.Reason, "bu dönem çoğunlukla yedek: değerlendirilmedi"); return false; }
            if (st.Windows[0].Injured) { pr.Reason = Join(pr.Reason, "bu dönem sakatlık: değerlendirilmedi"); return false; }
            // Kıta kupası maçları yalnızca kıta formu hesaba girdiyse sayılır (sezon incelemesi: 4 lig + 1 kıta maçı, kıta formu
            // kullanılmadığı halde "5 maç" sayılıp değişiklik yapılıyordu).
            bool contUsed = contWeight > 0 && contApps >= s.ContMinApps && contRating > 0 && pr.ContExpected != null;
            // Yerel kupa maçları eşiği doldurur (kullanıcı, 03.12.2026: "kupa maçı sayılsın"); en az MinLeagueMatches lig maçı şartı durur.
            pr.FullMatches = leagueCredit + cupCredit + (contUsed ? contCredit : 0);
            if (pr.FullMatches < s.MinMatches - 1e-9 || pr.FormMinutes < s.MinMinutes) { pr.Reason = Join(pr.Reason, "yetersiz maç/dakika"); return false; }
            // Corum test incelemesi: lig maçı olmadan yalnızca Avrupa maçlarıyla +1 (Redzepi, Klapija: 0 lig maçı). Formda en az
            // MinLeagueMatches tam lig maçı olmalı.
            if (leagueFull < s.MinLeagueMatches || pr.LeagueDiff == null) { pr.Reason = Join(pr.Reason, "yetersiz maç/dakika (lig)"); return false; }
            if (pr.Diff == null) { pr.Reason = Join(pr.Reason, "lig modeli kurulamadı"); return false; }
            pr.ContUsed = contUsed;
            return true;
        }

        /// <summary>
        /// Lig içi denge kayması: |fark| > ölü bölge olanlar arasında üstte ve altta kalan sayısını eşitleyen en küçük kayma
        /// (−0,10..+0,10, 0,005 adım). 30'dan az oyuncu değerlendirildiyse 0.
        /// </summary>
        /// <summary>
        /// Sezon sonu uzlaştırma (kullanıcı, Haziran 2032, Arda Güler: sezon ortalaması 7,17 / beklenti 7,23 — beklentide — ama Aralık-
        /// Şubat düşüşü −2 getirdi, toparlanınca geri verilmedi): kapanışta, ligde en az ReconcileMinApps maç oynayanın sezon puanı
        /// beklentiyle karşılaştırılır. Fark ölü bölgedeyse sezon toplamı en fazla ±1'e; belirgin üstteyse eksi toplam 0'a; belirgin
        /// alttaysa artı toplam 0'a çekilir. Yalnızca sıfıra doğru; tavandaki genç (PA düşüşü kuralı) ve lig dışında kiralık hariç.
        /// </summary>
        private static void Reconcile(UpdateResult result, SaveState work, Settings s)
        {
            foreach (var pr in result.Proposals)
            {
                var p = pr.P;
                if (pr.Ca == null || pr.Expected == null || p.OutsideLeague) continue;
                // Tavandaki genç (iki sezon incelemesi: tamamen muaftı, 10 genç beklentisi kadar sezonla fazla artıyla kaldı — Cubarsí,
                // Kenan Yıldız): düşüş yalnızca bu sezon tavanda kazandığı PA ile birlikte geri alınır (yalnızca CA düşerse oyun geri büyütür).
                bool youngCeiling = p.PA != null && p.Age <= s.PaDropMaxAge && pr.Ca.Value >= p.PA.Value - 1;
                if (!work.Players.TryGetValue(p.Key, out var st)) continue;
                var sl = SeasonLeague(p, st);
                if (sl.apps < s.ReconcileMinApps || sl.rating <= 0) continue;
                // Araştırma (01.12.2026): uzlaştırma yalnızca lig puanını sezon SONU CA'sının beklentisiyle karşılaştırıyordu -> Avrupa'da
                // parlayanlardan (Minteh, Alisson Santos) ve sezonda gelişenlerden (Cucho Hernández: sezon 6,96, sezon boyu beklenti 6,84,
                // sonuç −2) geri alıyordu; 2026/27'de toplam −120. Artık sezon boyu beklenti + Avrupa formu (aylık kararla aynı ağırlık).
                double seasonDiff = SeasonPerf(p, st, pr, s, BarAdj(pr, st.SeasonNet - pr.DeltaCa, result.Model, s)).Value;
                int net = st.SeasonNet, target = net;
                if (Math.Abs(seasonDiff) <= s.Deadband)
                {
                    target = Math.Max(-1, Math.Min(1, net));
                    // Yön kuralı (kullanıcı, 03.12.2026, Salah: sezon +0,05..+0,10 üstünde ama −1 ile kapattı — "beklentinin üstünde
                    // oynamış ama gücü düşmüş, sezon sonu iade etmemiz lazım"): bant içinde de sezonu beklentinin hafif üstünde
                    // (≥ ReconcileSignBand) kapatan eksiyle, hafif altında kapatan artıyla kalmaz. 2aytest 2026/27'de ~31 + ~45 oyuncu.
                    if (seasonDiff >= s.ReconcileSignBand && target < 0) target = 0;
                    else if (seasonDiff <= -s.ReconcileSignBand && target > 0) target = 0;
                }
                else if (seasonDiff > 0 && net < 0) target = 0;
                else if (seasonDiff < 0 && net > 0) target = 0;
                // Kademeli sınır (kullanıcı onayı, iki sezon incelemesi: ±0,08'de uçurum — +0,07 ile +4 -> +1, +0,09 ile +5 kalıyordu):
                // ölü bölgenin dışında aynı yöndeki sezon toplamı en fazla 1 + (|fark| − 0,08) / 0,02 (0,10 -> 2, 0,14 -> 4, 0,20 -> 7).
                if (Math.Abs(seasonDiff) > s.Deadband && Math.Sign(target) == Math.Sign(seasonDiff))
                {
                    int allowed = 1 + (int)Math.Floor((Math.Abs(seasonDiff) - s.Deadband) / s.ReconcileRampStep);
                    if (Math.Abs(target) > allowed) target = Math.Sign(target) * allowed;
                }
                // İstikrar (kullanıcı, 01.12.2026): sezonu belirgin üstünde/altında geçirip hiç değişmemiş düzenli oyuncu ±1.
                bool consistency = target == 0 && Math.Abs(seasonDiff) > s.ConsistencyDiff && sl.apps >= s.ConsistencyEndApps && Regular(p, s);
                if (consistency) target = seasonDiff > 0 ? 1 : -1;
                int fix = target - net;
                if (fix == 0) continue;
                int ca = pr.Ca.Value + pr.DeltaCa, pa = (pr.Pa ?? 200) + pr.DeltaPa;
                int paFix = 0;
                if (fix > 0)
                {
                    // Pozitif düzeltme tavanı aşarsa PA da yükselir (aylık "tavanında iyi oynuyor" kuralı gibi); 190 artış sınırı geçerli.
                    // İade (bu sezon FMDY'nin kendi düşürdüğünü geri vermek) "artış" değildir: 190 sınırı yalnızca sezon toplamını
                    // artıya geçirecek kısma uygulanır (Haaland 2026/27: lig +0,10, sınır yüzünden −2 iade edilemedi).
                    int refund = Math.Min(fix, Math.Max(0, -net));
                    fix = refund + Math.Min(fix - refund, Math.Max(0, s.UpBlockCa - (ca + refund)));
                    if (ca + fix > pa) paFix = Math.Min(ca + fix, 200) - pa;
                }
                else
                {
                    // Kullanıcı (08.12.2026, Javi Galán: Şubat–Nisan +3 +2, Haziran biraz düştü, sezon +0,09 -> tek seferde −5): sezonu
                    // beklentinin üstünde kapatan, kapanış güncellemesinde (aylık düşüş dahil) en fazla 3 düşer; fazlası silinir.
                    if (seasonDiff >= 0)
                        fix = Math.Max(fix, Math.Min(0, -s.ReconcileMaxDropAbove - Math.Min(0, pr.DeltaCa)));
                    if (fix == 0) continue;
                    if (youngCeiling)
                    {
                        int undo = Math.Min(-fix, st.SeasonPaRaised);
                        if (undo == 0) continue; // tavanda kazanılmış PA yok: oyun geri büyütür, düşüş PA değerlendirmesine kalır
                        fix = -undo; paFix = -undo; st.SeasonPaRaised -= undo;
                        if (TwoWayYoung(p, st, s)) st.PaCut += undo; // birlikte geri alınan PA (3c iki kez kesmesin)
                    }
                    fix = Math.Max(fix, 1 - ca);
                }
                if (fix == 0) continue;
                pr.DeltaCa += fix;
                pr.DeltaPa += paFix;
                st.SeasonNet += fix;
                st.Acc = 0;
                string what = consistency && net == 0 ? "sezon sonu istikrar" : "sezon sonu uzlaştırma";
                pr.Reason = Join(pr.Reason, $"{what} (sezon farkı {seasonDiff:+0.00;-0.00}): {fix:+0;-0}");
            }
        }

        /// <summary>
        /// Sezon yarısı istikrar (kullanıcı, 01.12.2026: "sezon yarısına kadar istikrar yapan da alsın"): ilk yarıyı belirgin üstünde/
        /// altında geçirip henüz hiç değişmemiş düzenli oyuncuya ±1 (2026/27 yeniden oynatması: 31 +1 / 73 −1, 9'u sezon sonunda 0'a döndü).
        /// </summary>
        private static void MidSeason(UpdateResult result, SaveState work, Settings s)
        {
            foreach (var pr in result.Proposals)
            {
                var p = pr.P;
                if (pr.Ca == null || p.OutsideLeague || !Regular(p, s)) continue;
                if (!work.Players.TryGetValue(p.Key, out var st) || st.SeasonNet != 0) continue;
                var sl = SeasonLeague(p, st);
                if (sl.apps < s.ConsistencyMidApps || sl.rating <= 0) continue;
                double? perf = SeasonPerf(p, st, pr, s, BarAdj(pr, st.SeasonNet - pr.DeltaCa, result.Model, s));
                if (perf == null || Math.Abs(perf.Value) <= s.ConsistencyDiff) continue;
                int ca = pr.Ca.Value + pr.DeltaCa, pa = (pr.Pa ?? 200) + pr.DeltaPa;
                int change = perf > 0 ? 1 : -1;
                if (change > 0 && ca >= Math.Min(pa, s.UpBlockCa)) continue;
                if (change < 0 && (ca <= 1 || (p.PA != null && p.Age <= s.PaDropMaxAge && ca >= pa - 1))) continue;
                pr.DeltaCa += change;
                st.SeasonNet += change;
                st.Acc = 0;
                pr.Reason = Join(pr.Reason, $"sezon yarısı istikrar (sezon farkı {perf:+0.00;-0.00}): {change:+0;-0}");
            }
        }

        /// <summary>Maç başına en az RegularMinutesPerApp dakika (kulübün resmi maçlarına göre).</summary>
        private static bool Regular(PlayerSnapshot p, Settings s)
        {
            int apps = p.ClubApps > 0 ? p.ClubApps : p.Apps + p.ContApps;
            return apps > 0 && p.Minutes >= s.RegularMinutesPerApp * apps;
        }

        /// <summary>
        /// Sezon performansı: lig puanı − sezon boyu (maç ağırlıklı) beklenti; kıta kupası formu aylık kararla aynı ağırlıkla
        /// (maç × ContWeight) katılır. Sezon boyu beklenti yoksa (eski durum) bu güncellemenin beklentisi.
        /// </summary>
        /// barAdj: bu güncellemenin beklentisinde bu sezon FMDY'nin verdiği değişimin payı (sezon başı çıtası için çıkarılır).
        /// addExp/addApps: henüz eklenmemiş bu dönemin beklentisi (sezon içi tavan, Apply'da).
        private static double? SeasonPerf(PlayerSnapshot p, PlayerState st, Proposal pr, Settings s, double barAdj = 0, double addExp = 0, int addApps = 0)
        {
            double? exp = st.SeasonExpApps + addApps > 0 ? (st.SeasonExpSum + addExp * addApps) / (st.SeasonExpApps + addApps) : pr.Expected - barAdj;
            var sl = SeasonLeague(p, st);
            if (exp == null || sl.apps <= 0 || sl.rating <= 0) return null;
            double league = sl.rating - exp.Value;
            if (pr.ContApps >= s.ContMinApps && pr.ContForm != null && pr.ContExpected != null)
            {
                double cw = Math.Min(s.ContWeight * pr.ContApps, ContCap(sl.apps, s));
                return WithEurope(league, sl.apps, cw, ContDiff(pr, s).Value + barAdj, pr.Cup, s);
            }
            return league;
        }

        /// <summary>
        /// Sezon başı çıtası (03.12.2026; kullanıcı: "sezon başındaki beklentiyle ölçülsün, Porozo bir anda yok oldu — en adil
        /// şekilde çözelim"): beklenti, kazanılan güçle (lig eğimi × CA farkı + GainExpectK) yükselir; sezon içi adımları frenlemesi
        /// doğru, ama kapanışta aynı yükseliş ikinci kez ceza oluyordu (Porozo: sezon başı 6,85, sonda 7,04 -> +9 -> +1).
        /// Bu sezonun FMDY değişiminin (seasonNet) beklentiye kattığı pay; SeasonBar kapalıysa 0.
        /// </summary>
        private static double BarAdj(Proposal pr, int seasonNet, LeagueModel model, Settings s)
        {
            if (!s.SeasonBar || seasonNet == 0 || pr.Ca == null || model == null) return 0;
            int ca = pr.Ca.Value;
            double Eff(int c) => Math.Max(Math.Min(c, s.ExpectCapCa), model.FloorCa);
            return s.GainExpectK * seasonNet + model.OwnSlope(pr.P?.Team) * (Eff(ca) - Eff(ca - seasonNet));
        }

        /// <summary>
        /// Sezon lig maçı ve ortalaması: oyunun satırı ya da kulüp değiştirdiyse (FMDY dönemlerinde daha çok maç var) FMDY'nin
        /// dönemlerden topladığı sezon toplamı (aynı ligde transferde oyunun satırı yalnızca yeni kulübü verir).
        /// </summary>
        /// <summary>Avrupa ağırlığının üst sınırı: toplam içinde en fazla ContMaxShare (lig ağırlığı × pay / (1 − pay)).</summary>
        private static double ContCap(double leagueWeight, Settings s) => leagueWeight * s.ContMaxShare / (1 - s.ContMaxShare);

        /// <summary>
        /// Lig farkı + Avrupa'nın etkisi. Avrupa lige destekçidir (kullanıcı, 03.12.2026: Jadon Sancho ligde beklentisinin altında,
        /// Konferans Ligi'nden +9 — "+9 almasın, +3 alsın; Avrupa lige destekçi gibi olması lazım"): Avrupa'nın lig farkını oynatabileceği
        /// miktar kupa başına sınırlıdır (ContShift: KL ±0,10 / AL ±0,12 / ŞL ±0,15). Ligde beklentisinde oynayıp Avrupa'da çok iyi oynayan
        /// sezonda yaklaşık +2..+5 alır; ligde de iyi oynayan için Avrupa bunun üstüne eklenir.
        /// </summary>
        internal static double WithEurope(double leagueDiff, double leagueWeight, double contWeight, double contDiff, string cup, Settings s)
        {
            double shift = contWeight * (contDiff - leagueDiff) / (leagueWeight + contWeight);
            double cap = cup == "CL" ? s.ContShiftCL : cup == "EL" ? s.ContShiftEL : s.ContShiftKL;
            return leagueDiff + Math.Max(-cap, Math.Min(cap, shift));
        }

        /// <summary>Kupanın ortak (Avrupa − lig) puan farkı: kolay kupada beklenti yükselir.</summary>
        /// <summary>Tavan denemesinde grup: anahtarın sabit (çalıştırmadan bağımsız) özeti çiftse tavanı da inen grup.</summary>
        /// <summary>Genç PA'sı FMDY'nin net değişimini iki yönde izliyor mu (3c).</summary>
        private static bool TwoWayYoung(PlayerSnapshot p, PlayerState st, Settings s) =>
            s.YoungPaTwoWay && s.PaCutMode != 0 && p.Age <= s.PaDropMaxAge && !p.OutsideLeague && (s.PaCutMode == 2 || st.TrialGroup == 1);

        internal static bool PaCutGroup(string key)
        {
            uint h = 2166136261;
            foreach (char c in key ?? "") { h ^= c; h *= 16777619; }
            return ((h >> 7) & 1) == 0;
        }

        internal static double CupUplift(string cup, Settings s) => cup == "CL" ? s.CupUpCL : cup == "KL" ? s.CupUpKL : s.CupUpEL;
        // Ligin ortalama gücüne (beklenti örneğinin ortalama CA'sı) göre Avrupa beklentisi payı; ±ContLeagueMax ile sınırlı.
        internal static double ContLeagueAdj(LeagueModel model, Settings s) => model.All.n == 0 ? 0
            : Math.Max(-s.ContLeagueMax, Math.Min(s.ContLeagueMax, s.ContLeagueSlope * (model.All.ca - s.ContLeagueRefCa)));

        /// <summary>Kupa değeri (iyi Avrupa farkının çarpanı): ŞL > AL > KL; kupa bilinmiyorsa 1.</summary>
        internal static double CupValue(string cup, Settings s) => cup == "CL" ? s.CupValueCL : cup == "EL" ? s.CupValueEL : cup == "KL" ? s.CupValueKL : 1;

        /// <summary>Avrupa farkı (form − beklenti); iyiyse kupa değeriyle çarpılır (kötü Avrupa farkı olduğu gibi: yorgunluk/vitrin).</summary>
        private static double? ContDiff(Proposal pr, Settings s)
        {
            if (pr.ContForm == null || pr.ContExpected == null) return null;
            double d = pr.ContForm.Value - pr.ContExpected.Value;
            return d > 0 ? d * CupValue(pr.Cup, s) : d;
        }

        /// <summary>Son 12 ayda FMDY'nin verdiği toplam CA değişimi (aylık kayıtlardan; sezon sonu düzeltmeleri dahil).</summary>
        private static int RecentGain(PlayerState st, DateTime date)
        {
            int sum = 0;
            foreach (var h in st.History)
                if (DateTime.TryParseExact(h.Date, DateFormat, CultureInfo.InvariantCulture, DateTimeStyles.None, out var d) && d < date && (date - d).TotalDays <= 365)
                    sum += h.Delta;
            return sum;
        }

        /// <summary>Maç başına tam maçtan eksik dakika oranı (0 = tam maç, 0,5 = maç başı ~42 dk).</summary>
        private static double MinuteShortfall(int minutes, int clubApps, Settings s) =>
            1 - Math.Min(1.0, minutes / (double)Math.Max(1, clubApps) / s.FullMatchMinutes);

        private static (int apps, double rating) SeasonLeague(PlayerSnapshot p, PlayerState st) =>
            st.SeasonLeagueApps > p.Apps && st.SeasonLeagueRatingSum > 0
                ? (st.SeasonLeagueApps, st.SeasonLeagueRatingSum / st.SeasonLeagueApps)
                : (p.Apps, p.Rating);

        private static int Band(double z) => z > 1.5 ? 4 : z > 0.5 ? 3 : z > -0.5 ? 2 : 1;

        public static double BalanceShift(IReadOnlyList<double> diffs, Settings s, int minPlayers = 30)
        {
            if (!s.Balance || diffs.Count < minPlayers) return 0;
            double best = 0; int bestGap = int.MaxValue;
            for (int k = 0; k <= 20; k++)
                foreach (double d in k == 0 ? new[] { 0.0 } : new[] { k * 0.005, -k * 0.005 })
                {
                    int up = 0, down = 0;
                    foreach (var x in diffs) { if (x - d > s.Deadband) up++; else if (x - d < -s.Deadband) down++; }
                    int gap = Math.Abs(up - down);
                    if (gap < bestGap) { bestGap = gap; best = d; }
                }
            return best;
        }

        /// <summary>Değerlendirilen oyuncu için birikim ve CA değişimi (fark denge kaymasından sonra).</summary>
        private static void Apply(PlayerSnapshot p, PlayerState st, Proposal pr, LeagueModel model, Settings s, bool firstEver, int windowDays, bool seasonFirst)
        {
            if (pr.ContUsed && pr.ContExpected != null && pr.ContForm != null)
                pr.Reason = Join(pr.Reason, $"Avrupa {pr.ContApps} maç {pr.ContForm:0.00} (beklenti {pr.ContExpected:0.00})");
            if (pr.CupMatches > 0 && pr.CupForm != null)
                pr.Reason = Join(pr.Reason, $"yerel kupa {pr.CupMatches} maç {pr.CupForm:0.00}");

            double diff = pr.Diff.Value, abs = Math.Abs(diff);
            if (abs <= s.Deadband)
            {
                // Normal oynuyor: eski birikim söner (Greenwood: sonradan beklentisinde oynadığı halde −0,98 taşıyordu).
                // Seri sürerken (kullanıcı, 01.12.2026: süreklilik) tek bir yakın ay seriyi bozmaz: birikim az söner, seri durur;
                // üst üste ikinci yakın ay seriyi bitirir.
                // İki aylık düzende (seri ödülü, 03.12.2026) beklentiye yakın bir dönem seriyi bitirir.
                if (s.UpdateMonths < 2 && st.StreakCount > 0 && ++st.StreakNear < 2) st.Acc *= s.StreakNearDecay;
                else { st.StreakCount = 0; st.StreakNear = 0; st.StreakSum = 0; st.Acc *= s.AccDecay; }
                pr.Reason = Join(pr.Reason, "beklentiye yakın");
                return;
            }

            double strength = Math.Min(s.MaxStrength, (abs - s.Deadband) / (s.FullDiff - s.Deadband));
            double step = s.MinStep + (1 - s.MinStep) * strength;
            bool up = diff > 0;
            step *= up ? s.AgeUp(p.Age) : s.AgeDown(p.Age);
            // Adım katsayısı (03.12.2026, kullanıcı: "uçlar biraz daha genişlesin" -> "evet, uygula"): bos test üç sezon yeniden
            // oynatması ×1,25: oyuncuların %86'sı aynı, ±10 ve üstü 7 -> 20, uçlar +12/−11 -> +13/−13, toplam şişmedi.
            step *= s.StepScale;
            // Seri: aynı yönde üst üste aylar adımı büyütür (1,0 / 1,1 / 1,2 / 1,3); ters yön seriyi yeniden başlatır.
            int dir = up ? 1 : -1;
            if (st.StreakCount > 0 && st.StreakDir == dir) { st.StreakCount++; st.StreakSum += abs; }
            else { st.StreakCount = 1; st.StreakDir = dir; st.StreakSum = abs; }
            st.StreakNear = 0;
            bool twoMonth = s.UpdateMonths >= 2;
            // Seri bonusu yalnızca sezon toplamı ±StreakMaxNet'in altındayken: aksi halde tavana (±9..10) ulaşan 1 -> 9 (yeniden
            // oynatma; kullanıcı kuralı: tavana sezonda 1-2 oyuncu). |net| < 4 ile 3.
            // İki aylık düzende seri ödülü (kullanıcı, 03.12.2026: "2 dönem artıda bitirene ekstra buff, 3 dönem daha çok, artıların
            // kalitesine göre bir buff daha" -> "evet, uygula"): 1,0 / 1,15 / 1,30 / 1,45 × kalite (serinin ortalama farkı 0,12 -> 0,
            // 0,22+ -> +%30); sezon toplamı sınırı yok (uçlar için). Yeniden oynatma (2aytest iki sezon): en yüksek +8/+7 -> +10/+11,
            // toplam şişmedi (+258 -> +242, +118 -> +86; fazlayı sezon sonu uzlaştırması geri alıyor), korelasyon 0,79/0,78 -> 0,79/0,77.
            var mults = twoMonth ? s.StreakMult2 : s.StreakMult;
            double streak = twoMonth || Math.Abs(st.SeasonNet) < s.StreakMaxNet ? mults[Math.Min(st.StreakCount, mults.Length) - 1] : 1.0;
            if (twoMonth && st.StreakCount >= 2 && s.StreakQuality > 0)
                streak *= 1 + Math.Max(0, Math.Min(1, (st.StreakSum / st.StreakCount - s.StreakQualityFrom) / s.StreakQualitySpan)) * s.StreakQuality;
            // Tavan koruması: PA sınırındaki oyuncunun artışı seri ödülü almaz (yeniden oynatma: Leković seriyle PA'yı aştı, tavandaki
            // genç sezon sonu uzlaştırmasından muaf olduğu için +6 -> +11 kaldı).
            if (up && p.PA != null && pr.Ca.Value + 1 >= p.PA.Value) streak = Math.Min(streak, 1.0);
            step *= streak;
            if (streak > 1.001) pr.Reason = Join(pr.Reason, $"seri: üst üste {st.StreakCount}. {(twoMonth ? "dönem" : "ay")} (×{streak.ToString("0.00", CultureInfo.InvariantCulture).Replace('.', ',')})");
            // Lig içi konum: ligin çok üstündeki oyuncunun artışı sınırlı (Süper Lig'de 160 CA için +10 imkânsız). Haziran 2032
            // (kullanıcı, Galatasaray şampiyon, Shea Lacey 7,43 ile +0: "+10 imkânsız olsun ama harika sezonda +1 bile almamış"):
            // fren artık adımı küçültmüyor (birikim hiç dolmuyordu). Kullanıcı (ikinci karar): "üst sınır koymayalım, her + biraz
            // daha zorlaşsın: 1-2 normal, 3 zorlaşsın, 4 daha da, 5 çok aşırı zor (ligin içinden geçiyor olsun)" -> sezonun 3., 4.,
            // 5., 6.+ artışı için gereken birikim × (1 + h × StarHard), h = 1 − konum çarpanı (ligin ortası 0, en tepe ~0,9).
            // 2031/32 yeniden oynatması: üst seviyedeki 274 oyuncudan +1:30, +2:29, +3:11, +4:5 (ör. Lamine Yamal), +5 yok.
            // Haziran 2032 (kullanıcı: "şampiyon Man City toplamda -14, genel olarak o kadar olmaması lazım"): zorlaşma yalnızca
            // artışta olunca yıldız +2'de takılıp −5 alabiliyordu (güçlü 4 takımın toplamı 10 ligde −58) -> düşüşte de aynı zorlaşma.
            // Kullanıcı (aynı gün): "160'ta biraz, 180'de daha fazla zorlaştırabiliriz" -> lig içi konumun yanında mutlak CA'ya göre
            // zorluk (AbsHard: CA 145'te 0, 180'de 0,9); ikisinden büyüğü.
            double leagueHard = model.CaSd > 0 ? 1 - s.Standing((pr.Ca.Value - model.All.ca) / model.CaSd) : 0;
            double starHard = Math.Max(leagueHard, s.AbsHard(pr.Ca.Value));
            if (starHard > 0.01) pr.Reason = Join(pr.Reason, pr.Ca.Value > 180 ? "çok üst seviye (her artış zorlaşır)" : "üst seviye (3. değişiklikten sonra her değişiklik zorlaşır)");
            // Telafi: uzun bir dönemde (tatil vb.) oynanan maç sayısına göre birden fazla güncellemenin karşılığı.
            // k = dönemin gün sayısı / normal aralık (18 gün = 1, 90 gün = 5); oyuncunun o dönemdeki maçı (÷2) ile sınırlı,
            // böylece tatilde az oynayan fazla telafi almaz ve normal dönemde maç sayısı ne olursa olsun k = 1.
            // Kesirli telafi (kullanıcı, 02.12.2026: ayda bir güncellemede yuvarlama sezonu ~%15 büyütüyordu: 30/18 = 1,67 -> 2).
            // Birikim gerçek oranla (30 gün = 1,67 güncelleme) artar; bu güncellemede en fazla yukarı yuvarlanmış kadar değişiklik.
            double byDays = windowDays / (double)Math.Max(1, s.IntervalDays);
            double byApps = Math.Max(1.0, st.Windows[0].Apps / s.MatchesPerUpdate);
            // Sezonun ilk güncellemesinde telafi yok: dönem sezon başından (hazırlık dahil) sayıldığı için gün sayısı büyük,
            // maç sayısı az; az maç gürültülüdür (Greenwood/Kökçü: 3-4 maçla telafi ×2 -> −1).
            // İki ayda bir (03.12.2026): sezonun ilk güncellemesi Ekim'de olabilir (Ağustos'ta lig başlamamışsa); ~8 maçlık iki aylık
            // dönem telafisiz tek değişiklikle kalmasın -> ilk güncellemede de dönemde en az SeasonFirstCatchUpApps lig maçı varsa telafi.
            bool noCatchUp = firstEver || (seasonFirst && st.Windows[0].Apps < s.SeasonFirstCatchUpApps);
            double catchUpFactor = noCatchUp ? 1.0 : Math.Max(1.0, Math.Min(s.MaxCatchUp, Math.Min(byDays, byApps)));
            int catchUp = (int)Math.Ceiling(catchUpFactor - 1e-9);
            // Form yön değiştirdiyse ters yöndeki eski birikim sıfırlanır ("düşüş borcu" toparlanmayı geciktirmesin).
            if ((up && st.Acc < 0) || (!up && st.Acc > 0)) st.Acc = 0;
            st.Acc += (up ? step : -step) * catchUpFactor;
            if (catchUpFactor > 1.05) pr.Reason = Join(pr.Reason, $"telafi ×{catchUpFactor:0.0} ({st.Windows[0].Apps} maçlık dönem)");

            // Sezon içi tavan (03.12.2026; kullanıcı: "Porozo bir anda yok oldu, en adil şekilde çözelim"): sezon toplamı, o ana kadarki
            // sezon performansının (sezon başı çıtasıyla) kapanışta hak ettireceğinden en fazla RunCapMargin fazla açılır. Kimseden geri
            // almaz, yalnızca hak edilmeyen yükselişi durdurur (Porozo: dönemlik farklar +0,13..+0,21, sezon +0,12 -> +9 olmuştu, sonra −8).
            int runCap = int.MaxValue;
            if (s.RunCapMargin >= 0 && pr.Expected != null)
            {
                var slr = SeasonLeague(p, st);
                if (slr.apps >= s.RunCapMinApps)
                {
                    double ba = BarAdj(pr, st.SeasonNet, model, s);
                    int wa = st.Windows[0].Apps > 0 && !p.OutsideLeague ? st.Windows[0].Apps : 0;
                    double? sdr = SeasonPerf(p, st, pr, s, ba, pr.Expected.Value - ba, wa);
                    if (sdr != null)
                    {
                        double sd = up ? sdr.Value : -sdr.Value;
                        int allowed = sd > s.Deadband ? 1 + (int)Math.Floor((sd - s.Deadband) / s.ReconcileRampStep) : 1;
                        runCap = allowed + s.RunCapMargin;
                    }
                }
            }

            // Değişiklikler tek tek: her biri sezon yükü, sezon tavanı ve PA tavanından geçer; güncellemede en fazla catchUp.
            if (up && st.BlockedDowns > 0) st.BlockedDowns--; // iyi ay, potansiyel düşüşü sinyalini bir azaltır
            int changes = 0;
            while (changes < catchUp)
            {
                int change = st.Acc > 0 ? 1 : -1;
                int net = st.SeasonNet + pr.DeltaCa;
                // Sezon yükü: sezonun net değişiminden uzaklaşan yönde eşik giderek artar; sıfıra dönen yönde 1.
                bool away = net == 0 || Math.Sign(net) == change;
                double need = away ? s.SeasonNeed(Math.Abs(net)) : 1.0;
                if (change > 0 && pr.Ca.Value + pr.DeltaCa >= s.UpBlockCa)
                {
                    st.Acc = 0;
                    pr.Reason = Join(pr.Reason, $"CA {s.UpBlockCa} ve üstü: artış yok");
                    break;
                }
                if (change > 0)
                {
                    // Yükselişte: mutlak CA zorluğunun 180 üstü kısmı da (oyuncunun o anki CA'sıyla); 180 üstünde +2 de zorlaşır.
                    int caNow = pr.Ca.Value + pr.DeltaCa;
                    double hUp = Math.Max(leagueHard, s.AbsHardUp(caNow));
                    int n = Math.Abs(net + change);
                    double hard = n == 2 && caNow >= 180 ? s.StarHard2High : s.StarHard(n);
                    if (hUp > 0) need *= 1 + hUp * hard;
                }
                else if (starHard > 0) need *= 1 + starHard * s.StarHard(Math.Abs(net + change));
                if (Math.Abs(st.Acc) < need)
                {
                    if (changes == 0)
                    {
                        string what = up ? "artış birikiyor" : "düşüş birikiyor";
                        pr.Reason = Join(pr.Reason, need > 1 ? $"{what} (sezon yükü: {Math.Abs(st.Acc):0.0}/{need:0.0})" : what);
                    }
                    break;
                }
                if (Math.Abs(net + change) > s.SeasonCap)
                {
                    st.Acc = change * need * 0.99;
                    pr.Reason = Join(pr.Reason, "sezon tavanına ulaştı");
                    break;
                }
                if (Math.Sign(net + change) == change && Math.Abs(net + change) > runCap)
                {
                    st.Acc = change * Math.Min(Math.Abs(st.Acc), need * 0.9);
                    pr.Reason = Join(pr.Reason, up ? "sezon geneli henüz daha fazlasını taşımıyor" : "sezon geneli henüz daha fazla düşüş gerektirmiyor");
                    break;
                }
                int currentCa = pr.Ca.Value + pr.DeltaCa, pa = (pr.Pa ?? 200) + pr.DeltaPa;
                if (change > 0 && currentCa + 1 > pa)
                {
                    // Kullanıcı (Haziran 2032): "CA'sı tavanda olan oyuncu tavanında oynuyorsa PA'sı artsın, gidecek yeri yok" ->
                    // hak edilen her +1'de PA da +1 (tavan oyuncuyla yükselir). PA 200'deyse eski davranış (PA değerlendirmesine aday).
                    if (pa < 200)
                    {
                        pr.DeltaPa += 1;
                        st.SeasonPaRaised++;
                        if (TwoWayYoung(p, st, s)) st.PaCut -= 1; // iki yönlü genç PA'sında bu artış zaten sayıldı (aşağıdaki 3c iki kez vermesin)
                        if (!pr.Reason?.Contains("PA da yükseldi") ?? true) pr.Reason = Join(pr.Reason, "tavanında iyi oynuyor: PA da yükseldi");
                    }
                    else
                    {
                        st.Acc = 0.5;
                        st.BlockedUps++;
                        pr.Reason = Join(pr.Reason, "PA tavanında (PA değerlendirmesine aday)");
                        break;
                    }
                }
                if (change < 0 && pr.Pa != null && p.Age <= s.PaDropMaxAge && currentCa >= pa - 1)
                {
                    // Tavandaki genç: oyun CA'yı gelişimle PA'ya geri çıkarır, düşüş tutmaz -> potansiyel düşüşü sinyali.
                    st.Acc = -0.5;
                    st.BlockedDowns++;
                    pr.Reason = Join(pr.Reason, "PA tavanında, düşüşü oyun geri alıyor (PA değerlendirmesine aday)");
                    break;
                }
                if (change < 0 && currentCa <= 1) { st.Acc = 0; break; }

                st.Acc -= change * need; // sezon yükü kadar birikim harcanır
                pr.DeltaCa += change;
                changes++;
            }
            if (pr.DeltaCa != 0) pr.Reason = Join(pr.Reason, pr.DeltaCa > 0 ? "beklentinin üstünde" : "beklentinin altında");
        }

        /// <summary>
        /// Milli turnuva (kullanıcı, 30.11.2026): Dünya Kupası / Avrupa Şampiyonası / Copa América bitince tek seferlik ödül, en fazla
        /// ±NatMaxAward, en az NatMinApps maç; elemeler ve dostluk hariç. Haziran-Eylül okumalarında satırlar izlenir (NatSeen).
        /// </summary>
        public static bool NationalObserve(IReadOnlyList<PlayerSnapshot> players, SaveState state, DateTime date)
        {
            bool observed = false;
            int year = date.Year;
            foreach (var p in players)
            {
                if (p.National.Count == 0) continue;
                if (!state.Players.TryGetValue(p.Key, out var st)) state.Players[p.Key] = st = new PlayerState { Name = p.Name };
                foreach (var row in p.National)
                {
                    st.NatSeen[$"{row.Name}|{year}"] = new NatRow { Name = row.Name, Apps = row.Apps, Rating = row.Rating };
                    observed = true;
                }
            }
            return observed;
        }

        /// <summary>Ödül günü (25 Temmuz) geçti ve bu ligde ödülü verilmemiş bir turnuva var mı.</summary>
        public static bool NationalDue(SaveState state, DateTime date, Settings s)
        {
            if (state == null || date < new DateTime(date.Year, s.NatAwardMonth, s.NatAwardDay)) return false;
            string suffix = "|" + date.Year;
            return state.Players.Values.Any(st => st.NatSeen.Keys.Any(k => k.EndsWith(suffix, StringComparison.Ordinal) && !state.NatAwarded.Contains(k)));
        }

        /// <summary>
        /// Ödül, döngüdeki bütün liglerin turnuva oyuncuları tek havuzda (aynı turnuva, aynı ölçü): beklenti = havuz ortalaması
        /// + eğim × (CA − havuz ort. CA); eğim havuzdan (≥ NatModelMinPlayers, 0..0,015), yoksa NatDefaultSlope. |fark| ≤ NatDeadband
        /// -> 0; sonra her NatStep için 1 (en fazla NatMaxAward) × yaş çarpanı (artışta lig içi konum freni), PA tavanı. Daha önce
        /// verilmiş ödül (NatGiven) varsa yeniden değerlendirilir ve yalnızca fark yazılır. Sezon tavanına girmez.
        /// </summary>
        public static List<UpdateResult> NationalAward(IReadOnlyList<(IReadOnlyList<PlayerSnapshot> players, SaveState state)> leagues, DateTime date, Settings s)
        {
            var results = leagues.Select(_ => new UpdateResult { Date = date, Committed = true }).ToList();
            string suffix = "|" + date.Year;
            var due = new SortedSet<string>(StringComparer.Ordinal);
            foreach (var (_, state) in leagues)
                foreach (var st in state.Players.Values)
                    foreach (var key in st.NatSeen.Keys)
                        if (key.EndsWith(suffix, StringComparison.Ordinal) && !state.NatAwarded.Contains(key)) due.Add(key);
            if (due.Count == 0) return results;

            var models = leagues.Select(l => BuildModel(l.players, l.state, s)).ToList();
            foreach (var tournament in due)
            {
                string name = tournament.Split('|')[0];
                var entries = new List<(int league, PlayerSnapshot p, PlayerState st, NatRow row, int ca, int old)>();
                // 10.12.2026 denetim: iki izlenen lig arasında kiralık oyuncu iki ligde de görünüyor, ödülü iki kez alıyordu. Oyuncu bir kez
                // (oynadığı ligde; yalnızca ana ligdeyse orada) değerlendirilir.
                var playing = new HashSet<uint>(leagues.SelectMany(l => l.players).Where(p => p.Uid != 0 && !p.OutsideLeague).Select(p => p.Uid));
                var taken = new HashSet<uint>();
                for (int i = 0; i < leagues.Count; i++)
                {
                    var (players, state) = leagues[i];
                    if (state.NatAwarded.Contains(tournament)) continue;
                    foreach (var p in players)
                    {
                        if (p.CA == null || !state.Players.TryGetValue(p.Key, out var st) || !st.NatSeen.TryGetValue(tournament, out var row)) continue;
                        if (p.Uid != 0 && ((p.OutsideLeague && playing.Contains(p.Uid)) || !taken.Add(p.Uid))) continue;
                        if (row.Apps < s.NatMinApps || row.Rating < 3) continue;
                        int old = st.NatGiven.TryGetValue(tournament, out var g) ? g : 0;
                        entries.Add((i, p, st, row, p.CA.Value + st.VirtualCa - old, old)); // CA ödül öncesine göre
                    }
                }
                if (entries.Count > 0)
                {
                    double meanCa = entries.Average(e => (double)e.ca), meanRating = entries.Average(e => e.row.Rating);
                    double slope = s.NatDefaultSlope;
                    if (entries.Count >= s.NatModelMinPlayers)
                    {
                        double sxy = 0, sxx = 0;
                        foreach (var e in entries) { sxy += (e.ca - meanCa) * (e.row.Rating - meanRating); sxx += (e.ca - meanCa) * (e.ca - meanCa); }
                        if (sxx > 0) slope = Math.Clamp(sxy / sxx, 0.0, 0.015);
                    }
                    foreach (var (league, p, st, row, ca, old) in entries)
                    {
                        var model = models[league];
                        double expected = meanRating + slope * (Math.Min(ca, s.ExpectCapCa) - meanCa);
                        double diff = row.Rating - expected, abs = Math.Abs(diff);
                        int award = 0;
                        bool up = diff > 0;
                        if (abs > s.NatDeadband)
                        {
                            int units = Math.Min(s.NatMaxAward, (int)Math.Floor((abs - s.NatDeadband) / s.NatStep) + 1);
                            double factor = up ? s.AgeUp(p.Age) : s.AgeDown(p.Age);
                            if (up && model.CaSd > 0) factor *= s.Standing((ca - model.All.ca) / model.CaSd);
                            award = Math.Min(s.NatMaxAward, (int)Math.Round(units * factor, MidpointRounding.AwayFromZero));
                            int pa = (p.PA ?? 200) + st.VirtualPa;
                            award = up ? Math.Min(award, Math.Max(0, Math.Min(pa, s.UpBlockCa) - ca)) : Math.Min(award, Math.Max(0, ca - 1));
                        }
                        int delta = up ? award : -award;
                        if (leagues[league].state.NatReportOnly.Contains(tournament)) delta = old; // yalnızca rapor (ödül değişmez)
                        int change = delta - old;
                        int year = int.Parse(tournament.Split('|')[1], CultureInfo.InvariantCulture);
                        st.NatResults.RemoveAll(x => x.Tournament == name && x.Year == year);
                        st.NatResults.Add(new NatResult { Tournament = name, Year = year, Team = p.Team, Age = p.Age, Ca = ca,
                                                          Apps = row.Apps, Rating = row.Rating, Expected = expected, Award = delta });
                        if (delta != 0 || old != 0) st.NatGiven[tournament] = delta;
                        if (change == 0) continue;
                        st.VirtualCa += change;
                        string was = old != 0 ? $" (önceki ödül {old:+0;-0}, düzeltme {change:+0;-0})" : "";
                        results[league].Proposals.Add(new Proposal
                        {
                            P = p, Ca = p.CA + st.VirtualCa - change, Pa = (p.PA ?? 200) + st.VirtualPa, DeltaCa = change,
                            Form = row.Rating, Expected = expected, Diff = diff, Matches = row.Apps,
                            Reason = $"{name}: {row.Apps} maç {row.Rating:0.00} (beklenti {expected:0.00}) -> {delta:+0;-0;0}{was}",
                        });
                    }
                }
                foreach (var (_, state) in leagues)
                {
                    if (!state.NatAwarded.Contains(tournament)) state.NatAwarded.Add(tournament);
                    state.NatReportOnly.Remove(tournament);
                }
            }
            // Eski yılların izleri temizlenir.
            foreach (var (_, state) in leagues)
                foreach (var st in state.Players.Values)
                {
                    foreach (var key in st.NatSeen.Keys.Where(k => !k.EndsWith(suffix, StringComparison.Ordinal)).ToList()) st.NatSeen.Remove(key);
                    foreach (var key in st.NatGiven.Keys.Where(k => !k.EndsWith(suffix, StringComparison.Ordinal)).ToList()) st.NatGiven.Remove(key);
                }
            return results;
        }

        /// <summary>
        /// Kaçan sezon kapanışı (2029/30 incelemesi: kullanıcı duraklarda beklemeden devam edince 7 ligin kapanışı yapılamadı, yeni sezona
        /// geçildi). Oyun önceki sezonun kategori satırlarını hâlâ veriyor: geçen sezon bu ligde izlenen oyuncular için sezon sonu
        /// istatistikleriyle bir "kapanış" oyuncu listesi. Dakika yok: son güncellemedeki maç başına dakika oranıyla tahmin edilir.
        /// </summary>
        public static List<PlayerSnapshot> LateClosingPlayers(IReadOnlyList<PlayerSnapshot> players, SaveState state)
        {
            var list = new List<PlayerSnapshot>();
            foreach (var p in players)
            {
                if (p.PrevSeason == null || p.PrevSeason != state.Season) continue;
                if (!state.Players.TryGetValue(p.Key, out var st) || st.LastCa == null) continue; // geçen sezon bu ligde değildi
                double perApp = st.ClubApps > 0 ? st.Minutes / (double)st.ClubApps : 90;
                int extra = Math.Max(0, p.PrevClubApps - st.ClubApps);
                list.Add(new PlayerSnapshot
                {
                    Key = p.Key, Uid = p.Uid, Name = p.Name, Team = p.Team, PositionRaw = p.PositionRaw, Group = p.Group, Age = p.Age,
                    CA = p.CA, PA = p.PA, LoanFrom = p.LoanFrom, LoanTo = p.LoanTo, OutsideLeague = p.OutsideLeague,
                    Apps = p.PrevApps, Rating = p.PrevRating, ClubApps = p.PrevClubApps, Minutes = st.Minutes + (int)Math.Round(extra * perApp),
                    DaysMissed = st.DaysMissed, ContApps = p.PrevContApps, ContRating = p.PrevContRating, StatsSeason = p.PrevSeason,
                });
            }
            return list;
        }

        private static int SeasonYear(DateTime date) => date.Month >= 7 ? date.Year : date.Year - 1;
        private static bool Before(DateTime date, Settings s) =>
            date >= new DateTime(date.Year, 7, 1) && date < new DateTime(date.Year, s.ContQualEndMonth, s.ContQualEndDay);
        private static (int apps, double sum) Qual(PlayerState st, DateTime date) =>
            st != null && st.ContQualYear == SeasonYear(date) ? (st.ContQualApps, st.ContQualSum) : (0, 0.0);

        /// <summary>Sezonluk kıta kupası maçı ve ortalaması, ön elemeler (17 Ağustos öncesi) hariç.</summary>
        public static (int apps, double rating) ContEffective(PlayerSnapshot p, PlayerState st, DateTime date, Settings s)
        {
            if (date == default || Before(date, s)) return date == default ? (p.ContApps, p.ContRating) : (0, 0);
            var (qa, qs) = Qual(st, date);
            // Ön eleme puanı okunamadan kaydedildiyse (0): ön elemeler sezon ortalamasında sayılır (Greg Taylor: 4 maç 7,13 ->
            // 1 ön eleme 0 puanla düşülünce "3 maç 9,51" çıktı).
            if (qa > 0 && qs < 3.0 * qa) qs = qa * p.ContRating;
            int apps = p.ContApps - qa;
            if (apps <= 0) return (0, 0);
            double rating = (p.ContApps * p.ContRating - qs) / apps;
            return double.IsNaN(rating) || rating < 3 || rating > 10 ? (0, 0) : (apps, rating);
        }

        /// <summary>
        /// 1 Temmuz - 17 Ağustos: oyuncuların o sezonki kıta kupası toplamı "ön eleme" olarak saklanır (sezon arası kontrollerde
        /// de çağrılır). Kategori satırı yeni sezona ait değilse (oyun eski sezonu gösteriyor) atlanır.
        /// </summary>
        public static bool ObserveQualifiers(IReadOnlyList<PlayerSnapshot> players, SaveState state, DateTime date, Settings s)
        {
            if (!Before(date, s)) return false;
            int year = SeasonYear(date);
            bool changed = false;
            foreach (var p in players)
            {
                if (p.LeagueStatsMissing || p.StatsSeason == null || !p.StatsSeason.StartsWith(year + "/", StringComparison.Ordinal)) continue;
                if (!state.Players.TryGetValue(p.Key, out var st))
                {
                    if (p.ContApps == 0) continue;
                    state.Players[p.Key] = st = new PlayerState { Name = p.Name };
                }
                if (st.ContQualYear == year && st.ContQualApps == p.ContApps) continue;
                if (p.ContApps > 0 && p.ContRating < 3) continue; // puan okunamadı: bu kontrolde kaydetme
                st.ContQualYear = year;
                st.ContQualApps = p.ContApps;
                st.ContQualSum = p.ContApps * p.ContRating;
                changed = true;
            }
            return changed;
        }

        private static void BuildContModel(IReadOnlyList<PlayerSnapshot> players, SaveState state, Settings s, LeagueModel model, DateTime date)
        {
            var sample = new List<(double rating, double ca)>();
            foreach (var p in players)
            {
                if (p.CA == null || p.OutsideLeague || p.LeagueStatsMissing) continue;
                state.Players.TryGetValue(p.Key, out var st);
                var (apps, rating) = ContEffective(p, st, date, s);
                if (apps < s.ContMinApps || rating < 3) continue;
                sample.Add((rating, p.CA.Value + (st?.VirtualCa ?? 0)));
            }
            if (sample.Count < s.ContModelMinPlayers) return;
            model.Cont = (sample.Average(x => x.rating), sample.Average(x => x.ca), sample.Count);
        }

        private static LeagueModel BuildModel(IReadOnlyList<PlayerSnapshot> players, SaveState state, Settings s)
        {
            var model = new LeagueModel { Slope = s.DefaultSlope, MinSample = s.ModelMinSample };
            var sample = new List<(PosGroup g, double rating, double ca)>();
            var teamOf = new List<string>(); // sample ile aynı sırada: oyuncunun takımı (takım gücü terimi)
            double shortSum = 0;
            foreach (var p in players)
            {
                if (p.CA == null || p.OutsideLeague || p.LeagueStatsMissing || p.Apps < s.ModelMinApps || p.Minutes < s.ModelMinMinutes || p.Rating < 3) continue;
                int allApps = Math.Max(p.Apps, p.ClubApps); // dakika kulübün bütün maçları için
                if (p.Minutes / (double)allApps < s.ModelMinutesPerApp) continue; // çoğunlukla yedek: puanı lig ortalamasını bozmasın
                int virt = state.Players.TryGetValue(p.Key, out var st) ? st.VirtualCa : 0;
                // Yıldız sapması (10.12.2026, 12 sezonluk benzetim): FMDY iyi oynayanın CA'sını artırdığı için CA ile puan arasındaki ilişki
                // zamanla FMDY'nin kendi kararlarıyla şişiyordu (eğim 0,0060 -> 0,0098): ligin en üstündekiler iyi oynasalar da sezonda −0,5
                // alıyordu. Model, FMDY'nin son 24 aydaki değişimleri çıkarılmış CA ile kurulur (beklenti yine oyuncunun bugünkü CA'sıyla).
                int own = s.ModelWithoutOwnChanges && st != null ? st.History.Sum(h => h.Delta) : 0;
                sample.Add((p.Group, p.Rating, p.CA.Value + virt - own));
                teamOf.Add(p.Team);
                shortSum += MinuteShortfall(p.Minutes, allApps, s);
            }
            model.Players = sample.Count;
            model.MeanShortfall = sample.Count > 0 ? shortSum / sample.Count : 0;
            if (sample.Count == 0) return model;

            model.All = (sample.Average(x => x.rating), sample.Average(x => x.ca), sample.Count);
            double meanCa = model.All.ca, varCa = 0;
            foreach (var x in sample) varCa += (x.ca - meanCa) * (x.ca - meanCa);
            model.CaSd = sample.Count > 1 ? Math.Sqrt(varCa / (sample.Count - 1)) : 0;
            // Beklenti tabanı (kullanıcı, Aralık 2026: "50 CA bir adamı Süper Lig'de oynatsam 6,5 oynasa da beklentiden yüksek gelip
            // güçlenir mi, oyuncu kasma olur mu?"): beklenti CA'ya göre doğrusal; ligde düzenli oynayanların en zayıf %5'inin altına
            // uzatılmaz (veri yok; FM'de 90 dk oynayanın puanı nadiren 6,3'ün altına iner). Corum test 2026/27: 80-95 CA'da beklenti
            // gerçek puanla uyumlu (+0,01), en zayıf düzenli oyuncu 79 CA.
            if (sample.Count >= s.ModelMinPlayers)
            {
                var cas = sample.Select(x => x.ca).OrderBy(x => x).ToList();
                // %5 dilimin 10 altı: en zayıf gerçek düzenli oyuncular etkilenmez (Premier League %5 = 116, en zayıf 87), birkaç "kasılan"
                // oyuncu tabanı aşağı çekemez (dilim 300+ oyuncudan; Süper Lig 101 -> taban 91).
                model.FloorCa = cas[(int)Math.Floor(s.ExpectFloorQuantile * (cas.Count - 1))] - s.ExpectFloorMargin;
            }
            // Kaleci modeli için en az kaleci: 8, küçük ligde takım sayısının 2 eksiği (en az 5). 10.12.2026 benzetim: 8–9 takımlı ligde
            // bir kalecinin sakatlığı sayıyı 8'in altına düşürüp o güncellemede bütün kalecileri değerlendirme dışı bırakıyordu.
            int teams = players.Where(p => !string.IsNullOrEmpty(p.Team) && !p.OutsideLeague).Select(p => p.Team).Distinct().Count();
            int gkMin = Math.Clamp(teams - 2, 5, Math.Max(5, s.GkGroupMinPlayers));
            foreach (var g in sample.GroupBy(x => x.g))
            {
                if (g.Key == PosGroup.Unknown || g.Count() < (g.Key == PosGroup.GK ? gkMin : s.GroupMinPlayers)) continue;
                model.Groups[g.Key] = (g.Average(x => x.rating), g.Average(x => x.ca), g.Count());
            }

            // Ortak eğim: (puan − grup ort.) ile (CA − grup ort.) arasındaki regresyon
            if (sample.Count >= s.ModelMinPlayers)
            {
                double sxy = 0, sxx = 0;
                foreach (var x in sample)
                {
                    var g = model.Groups.TryGetValue(x.g, out var found) ? found : model.All;
                    sxy += (x.ca - g.ca) * (x.rating - g.rating);
                    sxx += (x.ca - g.ca) * (x.ca - g.ca);
                }
                if (sxx > 0)
                {
                    model.Slope = Math.Clamp(sxy / sxx, 0.004, 0.020);
                    model.SlopeFitted = true;
                }
            }
            // Takım gücü (10.12.2026, kullanıcı: "Club strength first"). 12 sezonluk benzetim: tek eğim "daha iyi oyuncu" ile "daha iyi
            // takımı" karıştırıyordu (FM'de güçlü takımın oyuncusu aynı yetenekle daha yüksek puan alır): aynı gizli yetenekte güçlü
            // takımların düzenli oyuncuları sezonda +0,5 CA, zayıflarınki −0,5, lige yeni çıkanlar −0,5. Beklenti iki parçaya ayrılır:
            // takım içi (CA − takımın düzenli oyuncularının ort. CA'sı) ve takımlar arası (takım ort. − grup ort.), iki eğim birlikte
            // çözülür. Benzetimde zayıf takım −0,41..−0,85 -> −0,02..+0,18, güçlü +0,49..+0,72 -> +0,08..+0,35; gerçek yetenekle ilişki aynı.
            // En az TeamMinPlayers düzenli oyuncusu olmayan takımda (ve kıta kupası beklentisinde) eski tek eğim.
            if (s.TeamModel && sample.Count >= s.ModelMinPlayers)
            {
                foreach (var t in Enumerable.Range(0, sample.Count).Where(i => !string.IsNullOrEmpty(teamOf[i])).GroupBy(i => teamOf[i]))
                    if (t.Count() >= s.TeamMinPlayers) model.TeamMean[t.Key] = t.Average(i => sample[i].ca);
                double a11 = 0, a12 = 0, a22 = 0, b1 = 0, b2 = 0;
                for (int i = 0; i < sample.Count; i++)
                {
                    if (teamOf[i] == null || !model.TeamMean.TryGetValue(teamOf[i], out var tm)) continue;
                    var x = sample[i];
                    var g = model.Groups.TryGetValue(x.g, out var found) ? found : model.All;
                    double u = x.ca - tm, v = tm - g.ca, y = x.rating - g.rating;
                    a11 += u * u; a12 += u * v; a22 += v * v; b1 += u * y; b2 += v * y;
                }
                double det = a11 * a22 - a12 * a12;
                if (model.TeamMean.Count >= s.TeamModelMinTeams && det > 0) // çok küçük ligde takım ortalamaları gürültülü
                {
                    model.SlopeIn = Math.Clamp((b1 * a22 - b2 * a12) / det, 0.004, 0.020);
                    model.SlopeTeam = Math.Clamp((a11 * b2 - a12 * b1) / det, 0.0, 0.040);
                    model.TeamFitted = true;
                }
                else model.TeamMean.Clear();
            }
            return model;
        }

        /// <summary>Sezon devri: kötü sezon sayacı, PA düşüşleri, sezon toplamlarının sıfırlanması.</summary>
        private static void RollSeason(SaveState state, Settings s, Dictionary<string, int> paDrops, DateTime date)
        {
            // 10.12.2026 denetim (uzun kariyer): ligden ayrılan oyuncular hiç silinmiyordu (Premier League durumu 4 sezonda 723 -> 1526
            // oyuncu, 2,5 -> 6,9 MB; her kontrolde okunuyor). ForgetAfterDays boyunca görülmeyen ve bekleyen değişikliği olmayan silinir.
            var forget = new List<string>();
            foreach (var (key, st) in state.Players)
            {
                // Yalnızca LastSeen (görüldüğü her okumada yazılır). Eski kayıtlarda yok: bugünden sayılmaya başlar (10.12.2026 denetim:
                // geçmiş tarihi yedek sayılınca sürümden sonraki ilk devirde uzun süredir oynamayan kadro oyuncusu siliniyordu).
                string seen = st.LastSeen;
                if (seen == null || !DateTime.TryParseExact(seen, DateFormat, CultureInfo.InvariantCulture, DateTimeStyles.None, out var seenDate))
                { st.LastSeen ??= date.ToString(DateFormat, CultureInfo.InvariantCulture); continue; }
                if ((date - seenDate).TotalDays < s.ForgetAfterDays) continue;
                if (st.VirtualCa != 0 || st.VirtualPa != 0 || st.PaCut != 0) continue;
                forget.Add(key);
            }
            foreach (var key in forget) state.Players.Remove(key);
            foreach (var (key, st) in state.Players)
            {
                st.BadSeasons = st.SeasonNet <= s.BadSeasonNet ? st.BadSeasons + 1 : 0;
                if (st.BadSeasons >= 2) paDrops[key] = st.BadSeasons >= 3 ? -3 : -2;
                st.SeasonNet = 0;
                st.Apps = st.Minutes = st.DaysMissed = 0;
                st.ContApps = st.ClubApps = 0;
                st.DomApps = 0; st.DomRatingSum = 0;
                // Kullanıcı (30.11.2026, Greenwood: bu sezon 8,20 oynarken "↓ düşüş 1,0"): birikim sezona aittir, yeni sezona taşınmaz.
                st.Acc = 0;
                st.BlockedUps = 0; // PA tavanı sinyali de sezona ait (kullanıcı: "her sezon yeni bir başlangıç")
                st.BlockedDowns = 0;
                st.RatingSum = 0;
                st.Windows.Clear();
                st.StreakCount = 0; st.StreakDir = 0; st.StreakNear = 0; st.StreakSum = 0;
                st.SeasonExpSum = 0; st.SeasonExpApps = 0;
                st.SeasonLeagueApps = 0; st.SeasonLeagueRatingSum = 0;
                st.SeasonPaRaised = 0;
                st.SeasonCup = null;
            }
            state.UpdatesThisSeason = 0;
            state.MidSeasonDone = false;
        }

        /// <summary>
        /// PA değerlendirmesi tarihe bağlı (sezon testi, 30.11.2026: "9. güncellemede" kuralı tatille oynayan kullanıcıda
        /// sezonda 8 güncelleme olduğu için hiç tetiklenmedi): son değerlendirmeden (yoksa sezon başından, 1 Temmuz)
        /// bu yana PaReviewDays geçtiyse, ya da sezon sonu kapanışında (son değerlendirmeden en az 30 gün sonra).
        /// </summary>
        private static bool PaReviewDue(SaveState state, DateTime date, Settings s, bool seasonEnd)
        {
            var seasonStart = new DateTime(date.Month >= 7 ? date.Year : date.Year - 1, 7, 1);
            var last = seasonStart;
            if (state.LastPaReview != null
                && DateTime.TryParseExact(state.LastPaReview, DateFormat, CultureInfo.InvariantCulture, DateTimeStyles.None, out var reviewed)
                && reviewed > last) last = reviewed;
            int days = (date - last).Days;
            return days >= s.PaReviewDays || (seasonEnd && days >= 30);
        }

        private static string Join(string a, string b) => string.IsNullOrEmpty(a) ? b : a + "; " + b;

        private static SaveState Clone(SaveState state) =>
            JsonSerializer.Deserialize<SaveState>(JsonSerializer.Serialize(state));
    }
}
