//! How many substitutes a competition's matches take (#275; see docs/recon/fm27-league-rules.md, "Substitutes on the
//! bench").
//!
//! The game has 92 substitution rules written into its code, by number: how many substitutes a team may name, how many
//! may come on, in how many stoppages where the rule limits them, and how many more in extra time where it allows some.
//! A stage of a competition names one in its record (`subr`), and a league stage being played keeps it in its settings
//! (`[prize_money] subs_rule`), the same `LEAGUE_SETTINGS` the prize money is read from; the game makes the fixture's
//! text from it ("5 subs can be used in 3 stoppages, from a maximum of 9 named"). A competition can have placeholder
//! stages besides its real ones, with the id 'NULL' and the default rule 1 in their settings: only the settings of real
//! stages that have started count. A change writes the new number over each of them, and its undo puts each back; the
//! game sets next season's stage up from its own files again, as it does the prize money.

use std::collections::BTreeMap;
use std::fmt;

use serde::Serialize;

use crate::coded::Coded;
use crate::prize_money::{Holder, PrizeError, PrizeMoney, PrizeStage};
use crate::records::key;
use crate::rtti;
use crate::session::Session;
use crate::transfer::{MoveError, Patch};

/// One of the game's substitution rules. `varies`: the game takes two values for it by another argument (rules 22
/// and 28), so the first is shown and the rule is never offered.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SubstitutionRule {
    pub named: u8,
    pub used: u8,
    pub windows: Option<u8>,
    pub extra_time: Option<u8>,
    pub varies: bool,
}

impl fmt::Display for SubstitutionRule {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{} named, {} used", self.named, self.used)?;
        if let Some(windows) = self.windows {
            write!(f, ", in {windows} windows")?;
        }
        if let Some(extra) = self.extra_time {
            write!(f, ", {extra} more in extra time")?;
        }
        Ok(())
    }
}

const fn rule(named: u8, used: u8, windows: Option<u8>, extra_time: Option<u8>, varies: bool) -> SubstitutionRule {
    SubstitutionRule { named, used, windows, extra_time, varies }
}

/// The table in the game's code, read on Game Pass 0.9.2562.0 from the functions that make a fixture's text: the number
/// named (`game_plugin+0x1b66d30`), used (`+0xf3f80`), the stoppages (a table at `+0x4b22222`) and the extra time's
/// (a table at `+0x4b2227f`). Rules 22 and 28 show their first values.
pub const SUBSTITUTION_RULES: [SubstitutionRule; 92] = [
    rule(7, 3, None, None, false),     // 0
    rule(5, 3, None, None, false),     // 1
    rule(3, 3, None, None, false),     // 2
    rule(5, 3, None, None, false),     // 3
    rule(7, 3, None, None, false),     // 4
    rule(4, 3, None, None, false),     // 5
    rule(4, 3, None, None, false),     // 6
    rule(6, 3, None, None, false),     // 7
    rule(12, 3, None, None, false),    // 8
    rule(7, 7, None, None, false),     // 9
    rule(9, 3, None, None, false),     // 10
    rule(5, 3, None, None, false),     // 11
    rule(5, 3, None, None, false),     // 12
    rule(5, 3, None, None, false),     // 13
    rule(5, 3, None, None, false),     // 14
    rule(6, 3, None, None, false),     // 15
    rule(8, 5, None, None, false),     // 16
    rule(9, 5, None, None, false),     // 17
    rule(15, 15, None, None, false),   // 18
    rule(0, 0, None, None, false),     // 19
    rule(7, 5, None, None, false),     // 20
    rule(7, 4, None, None, false),     // 21
    rule(5, 3, None, None, true),      // 22
    rule(5, 5, None, None, false),     // 23
    rule(9, 6, None, None, false),     // 24
    rule(11, 3, None, None, false),    // 25
    rule(9, 4, None, None, false),     // 26
    rule(6, 3, None, None, false),     // 27
    rule(10, 10, None, None, true),    // 28
    rule(4, 4, None, None, false),     // 29
    rule(7, 6, None, None, false),     // 30
    rule(5, 5, None, None, false),     // 31
    rule(7, 5, None, None, false),     // 32
    rule(12, 6, None, None, false),    // 33
    rule(9, 3, None, None, false),     // 34
    rule(12, 7, None, None, false),    // 35
    rule(12, 8, None, None, false),    // 36
    rule(12, 9, None, None, false),    // 37
    rule(12, 10, None, None, false),   // 38
    rule(12, 11, None, None, false),   // 39
    rule(12, 12, None, None, false),   // 40
    rule(10, 3, None, None, false),    // 41
    rule(5, 5, None, None, false),     // 42
    rule(9, 3, None, None, false),     // 43
    rule(7, 3, None, None, false),     // 44
    rule(12, 3, None, None, false),    // 45
    rule(11, 6, None, None, false),    // 46
    rule(9, 7, None, None, false),     // 47
    rule(12, 5, None, None, false),    // 48
    rule(9, 5, None, None, false),     // 49
    rule(12, 4, None, None, false),    // 50
    rule(7, 5, None, None, false),     // 51
    rule(7, 3, None, None, false),     // 52
    rule(5, 5, None, None, false),     // 53
    rule(12, 4, Some(3), None, false), // 54
    rule(9, 6, None, Some(3), false),  // 55
    rule(7, 5, Some(3), None, false),  // 56
    rule(12, 5, None, None, false),    // 57
    rule(9, 5, Some(3), None, false),  // 58
    rule(10, 5, Some(3), None, false), // 59
    rule(10, 5, Some(3), None, false), // 60
    rule(12, 5, Some(3), None, false), // 61
    rule(7, 5, Some(3), None, false),  // 62
    rule(9, 5, Some(3), None, false),  // 63
    rule(11, 5, None, None, false),    // 64
    rule(11, 10, None, None, false),   // 65
    rule(10, 5, None, None, false),    // 66
    rule(12, 5, Some(3), None, false), // 67
    rule(10, 5, None, None, false),    // 68
    rule(11, 5, Some(3), None, false), // 69
    rule(11, 5, None, None, false),    // 70
    rule(6, 5, Some(3), None, false),  // 71
    rule(6, 5, None, None, false),     // 72
    rule(15, 5, Some(3), None, false), // 73
    rule(15, 5, None, None, false),    // 74
    rule(15, 5, Some(3), None, false), // 75
    rule(7, 3, Some(3), None, false),  // 76
    rule(7, 3, Some(3), None, false),  // 77
    rule(5, 5, Some(3), None, false),  // 78
    rule(11, 5, Some(3), None, false), // 79
    rule(7, 4, None, None, false),     // 80
    rule(12, 7, Some(3), None, false), // 81
    rule(15, 6, Some(3), None, false), // 82
    rule(12, 6, Some(3), None, false), // 83
    rule(15, 6, None, None, false),    // 84
    rule(9, 7, Some(3), None, false),  // 85
    rule(10, 10, None, None, false),   // 86
    rule(9, 7, Some(3), None, false),  // 87
    rule(7, 7, Some(3), None, false),  // 88
    rule(9, 9, None, None, false),     // 89
    rule(9, 9, Some(3), None, false),  // 90
    rule(5, 5, None, None, false),     // 91
];

/// The rule numbered `number`, if the table has one.
pub fn substitution_rule(number: u8) -> Option<&'static SubstitutionRule> {
    SUBSTITUTION_RULES.get(usize::from(number))
}

/// Whether the editor offers the rule numbered `number`: every one of the table but the one that names nobody (19) and
/// the two whose values vary (22, 28). None names more than 15, so a team's selection of 26 places always holds them.
pub fn offered(number: u8) -> bool {
    substitution_rule(number).is_some_and(|rule| rule.named > 0 && !rule.varies)
}

/// Whether a stage with the four-character id `id` is a real one, not one of the placeholders ('NULL') some
/// competitions keep beside their stages.
fn real_stage(id: u32) -> bool {
    id != key(b"NULL")
}

/// The substitution rule of a competition, as the settings of its real stages that have started hold it, and those
/// settings, which a change is written to.
#[derive(Debug, Clone, Serialize)]
pub struct CompetitionSubstitutes {
    pub uid: u32,
    /// None when the settings disagree.
    pub rule: Option<u8>,
    #[serde(skip)]
    pub settings: Vec<u64>,
}

/// A change of a competition's rule, planned or written: the rule its settings held (none where they disagreed), each
/// write over the byte it found, and the stages that held the settings, checked again before a write and an undo.
#[derive(Debug, Clone)]
pub struct SubstitutionChange {
    pub from: Option<u8>,
    to: u8,
    patches: Vec<Patch>,
    holders: Vec<Holder>,
    /// The competition's matches not played yet, each copy of each, with the rule it held: written after the
    /// settings, and put back by an undo only where the copy still leads to the competition and holds what was written.
    matches: Vec<MatchRule>,
}

/// One copy of one of the competition's matches: its object, the entry that leads it to the competition, and the
/// rule it held.
#[derive(Debug, Clone, Copy)]
struct MatchRule {
    object: u64,
    entry: u64,
    before: u8,
}

impl SubstitutionChange {
    pub fn is_empty(&self) -> bool {
        self.patches.is_empty() && self.matches.iter().all(|found| found.before == self.to)
    }

    /// How many copies of the competition's matches the change writes to.
    pub fn matches(&self) -> usize {
        self.matches.iter().filter(|found| found.before != self.to).count()
    }
}

/// Why a substitution rule could not be read or changed.
#[derive(Debug)]
pub enum SubstitutionError {
    NotInLayout,
    NotOffered,
    NoSettings,
    Prize(PrizeError),
}

impl fmt::Display for SubstitutionError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NotInLayout => f.write_str("this build does not expose substitution rules"),
            Self::NotOffered => f.write_str("this substitution rule cannot be selected"),
            Self::NoSettings => f.write_str("no started stage has substitution settings for this competition"),
            Self::Prize(err) => err.fmt(f),
        }
    }
}

impl std::error::Error for SubstitutionError {}

impl Coded for SubstitutionError {
    fn code(&self) -> &'static str {
        match self {
            Self::NotInLayout => "subs.notInLayout",
            Self::NotOffered => "subs.notOffered",
            Self::NoSettings => "subs.noSettings",
            Self::Prize(err) => err.code(),
        }
    }

    fn params(&self) -> Vec<(&'static str, String)> {
        match self {
            Self::Prize(err) => err.params(),
            _ => Vec::new(),
        }
    }
}

impl From<PrizeError> for SubstitutionError {
    fn from(err: PrizeError) -> Self {
        Self::Prize(err)
    }
}

impl Session {
    pub fn places_substitution_rules(&self) -> bool {
        self.substitution_offsets().is_ok()
    }

    fn substitution_offsets(&self) -> Result<(u64, u64), SubstitutionError> {
        self.layout
            .prize_money
            .as_ref()
            .and_then(|layout| Some((layout.stage_id?, layout.subs_rule?)))
            .ok_or(SubstitutionError::NotInLayout)
    }

    /// Reads a rule only from a started stage that has a real id, even when its settings pay nothing.
    fn stage_substitution_rule(&self, prize: &PrizeMoney, id: u64, rule: u64) -> Result<Option<u8>, PrizeError> {
        if let Some(stage) = prize.stage_address.filter(|_| prize.stage == PrizeStage::Started)
            && real_stage(self.process.read_u32(stage + id)?)
        {
            return Ok(Some(self.process.read_bytes(prize.settings + rule, 1)?[0]));
        }
        Ok(None)
    }

    /// The competitions with real started settings, from a prize money pass.
    pub fn competition_substitutes(
        &self,
        found: &[PrizeMoney],
    ) -> Result<BTreeMap<u32, CompetitionSubstitutes>, SubstitutionError> {
        let (id, rule) = self.substitution_offsets()?;
        let mut competitions = BTreeMap::new();
        for prize in found {
            let Some(competition) = &prize.competition else { continue };
            let Some(number) = self.stage_substitution_rule(prize, id, rule)? else { continue };
            let entry = competitions.entry(competition.uid).or_insert_with(|| CompetitionSubstitutes {
                uid: competition.uid,
                rule: Some(number),
                settings: Vec::new(),
            });
            if entry.rule != Some(number) {
                entry.rule = None;
            }
            entry.settings.push(prize.settings);
        }
        Ok(competitions)
    }

    /// Plans a change across the competition's started stages, reading the byte each one holds.
    pub fn plan_substitution_change(
        &self,
        found: &[PrizeMoney],
        uid: u32,
        to: u8,
    ) -> Result<SubstitutionChange, SubstitutionError> {
        if !offered(to) {
            return Err(SubstitutionError::NotOffered);
        }
        let (id, rule) = self.substitution_offsets()?;
        let mut holders = Vec::new();
        let mut patches = Vec::new();
        let mut competitions: Vec<u64> = Vec::new();
        let mut from = None;
        for prize in found.iter().filter(|prize| prize.competition.as_ref().is_some_and(|c| c.uid == uid)) {
            let Some(number) = self.stage_substitution_rule(prize, id, rule)? else { continue };
            if holders.is_empty() {
                from = Some(number);
            } else if from != Some(number) {
                from = None;
            }
            holders.push(prize.holder()?);
            patches.push(Patch { address: prize.settings + rule, before: vec![number], after: vec![to] });
            if let Some(stage) = prize.stage_address
                && let Some(layout) = self.layout.prize_money.as_ref()
                && let Ok(competition) = self.process.read_u64(stage + layout.competition)
                && !competitions.contains(&competition)
            {
                competitions.push(competition);
            }
        }
        if holders.is_empty() {
            return Err(SubstitutionError::NoSettings);
        }
        if from == Some(to) {
            patches.clear();
        }
        let matches = self.competition_matches(&competitions)?;
        Ok(SubstitutionChange { from, to, patches, holders, matches })
    }

    /// Every copy of the matches that lead to one of `competitions`, with the rule each holds: the game keeps only
    /// the matches not played yet. None where the layout does not place a match's rule. One pass over the game's memory.
    fn competition_matches(&self, competitions: &[u64]) -> Result<Vec<MatchRule>, SubstitutionError> {
        let Some((layout, rule, entry_at, competition_at)) = self.match_rule_layout() else {
            return Ok(Vec::new());
        };
        let vtables = self.fixture_class.get_or_init(|| rtti::vtables(&self.process, &self.plugin, &layout.class));
        if vtables.is_empty() || competitions.is_empty() {
            return Ok(Vec::new());
        }
        let objects = rtti::objects(&self.process, &self.plugin, vtables).map_err(PrizeError::Memory)?;
        let mut found = Vec::new();
        for object in objects.into_values().flatten() {
            let Ok(entry) = self.process.read_u64(object + entry_at) else { continue };
            if !fmlibre_mem::is_user_pointer(entry) {
                continue;
            }
            if !self.process.read_u64(entry + competition_at).is_ok_and(|at| competitions.contains(&at)) {
                continue;
            }
            if let Ok(bytes) = self.process.read_bytes(object + rule, 1) {
                found.push(MatchRule { object, entry, before: bytes[0] });
            }
        }
        Ok(found)
    }

    /// The match layout with the three places a match's rule takes, when it has them.
    fn match_rule_layout(&self) -> Option<(&crate::profile::FixtureLayout, u64, u64, u64)> {
        let layout = self.layout.fixture.as_ref()?;
        Some((layout, layout.subs_rule?, layout.competition_entry?, layout.entry_competition?))
    }

    pub fn apply_substitution_change(&self, plan: &SubstitutionChange) -> Result<(), SubstitutionError> {
        if let Some(lock) = self.structure_lock() {
            return Err(PrizeError::Write(MoveError::Locked(lock)).into());
        }
        self.check_holders(&plan.holders)?;
        self.write_patches(&plan.patches).map_err(PrizeError::Write)?;
        // Each copy over the rule it held when planned; one played or changed since is left as it is.
        if let Some((_, rule, _, _)) = self.match_rule_layout() {
            for found in plan.matches.iter().filter(|found| found.before != plan.to) {
                let _ = self.write_patch(found.object + rule, &[found.before], &[plan.to]);
            }
        }
        Ok(())
    }

    pub fn undo_substitution_change(&self, done: &SubstitutionChange) -> Result<(), SubstitutionError> {
        self.check_holders(&done.holders)?;
        self.undo_patches(&done.patches).map_err(PrizeError::Write)?;
        // A match played since is gone, and its block may hold another match: only a copy that still leads to the
        // same entry and holds the rule written is put back.
        if let Some((_, rule, entry_at, _)) = self.match_rule_layout() {
            for found in done.matches.iter().filter(|found| found.before != done.to) {
                if self.process.read_u64(found.object + entry_at).is_ok_and(|entry| entry == found.entry) {
                    let _ = self.write_patch(found.object + rule, &[done.to], &[found.before]);
                }
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn table() {
        assert_eq!(substitution_rule(58), Some(&rule(9, 5, Some(3), None, false)));
        assert_eq!(substitution_rule(73), Some(&rule(15, 5, Some(3), None, false)));
        assert_eq!(substitution_rule(36), Some(&rule(12, 8, None, None, false)));
        for number in [19, 22, 28, 92, 255] {
            assert!(!offered(number));
        }
        assert!(offered(0) && offered(91));
        assert!(SUBSTITUTION_RULES.iter().all(|rule| rule.named <= 15));
    }

    #[test]
    fn stage_ids() {
        assert!(!real_stage(u32::from_le_bytes(*b"LLUN")));
        assert!(real_stage(u32::from_le_bytes(*b"gael")));
    }
}
