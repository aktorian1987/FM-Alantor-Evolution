//! The shares of a player's next sale that clubs are owed: the sell-on clauses of the game's Finances > Clauses page
//! (#334).
//!
//! When a club sells a player for a share of his next sale, the game copies the share out of the offer into an object
//! of a class of its own once the move is made (see [`NextSaleLayout`]): the player's UID, the club owed, the share in
//! percent and, for a share of the profit, the fee it is measured from. It keeps the object for years after the offer is
//! gone, in the slots of one of its pools (see `object_pool.rs`), which the editor finds by the class's vtable and reads
//! a chunk at a time, with no scan of the game's memory. An object holds [`OWED`] in its state while the share is owed,
//! and another value once it is over: [`PAID`] once the share was paid on a sale. A share of the profit stays owed when
//! the player moves on for no fee, and the game's Clauses page then no longer lists it (see
//! [`Session::moved_on_for_nothing`]).
//! The page lists the owed ones that concern its club, those it is owed and those its players carry; the editor shows
//! the same, in the player's profile, in his club's and in the export. Only reads memory.
//!
//! [`NextSaleLayout`]: crate::profile::NextSaleLayout

use std::collections::HashMap;
use std::fmt;

use fmlibre_mem::is_user_pointer;
use serde::Serialize;

use crate::clubs::ClubSummary;
use crate::players::{PlayerIndex, PlayerSummary};
use crate::profile::NextSaleLayout;
use crate::rtti;
use crate::session::Session;
use crate::text::read_fm_string;
use crate::transfer::MoveError;

/// What an object's state holds while its share is owed.
pub const OWED: u8 = 0xFF;

/// What an object's state holds once its share was paid on a sale: so did the four shares of #332's tests, after the
/// game made the onward moves to Bayern.
pub const PAID: u8 = 62;

/// How many owed shares are checked to point at a club: where most do not, the layout is not this build's.
const CHECKED: usize = 16;

/// A share of a player's next sale, as the game keeps it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NextSale {
    /// Where the object is.
    pub address: u64,
    /// The player's UID.
    pub player: u32,
    /// Where the club owed is: a `db::CLUB`.
    pub club: u64,
    /// The share, in percent.
    pub percentage: u8,
    /// The fee as the object holds it, in pounds (see [`NextSale::over`]).
    pub fee: u32,
    /// [`OWED`] while the share is owed.
    pub state: u8,
}

impl NextSale {
    /// Whether the share is owed: the game pays it when the player is next sold.
    pub fn owed(&self) -> bool {
        self.state == OWED
    }

    /// For a share of the profit, the fee it is measured from; none for a share of the whole fee. A fee of 0 is a share
    /// of the whole fee, and so is one of `0xFFFFFFFF`, which the game's Clauses page words as one (Distefano's 50% to
    /// Fiorentina).
    pub fn over(&self) -> Option<u32> {
        Some(self.fee).filter(|&fee| fee != 0 && fee != u32::MAX)
    }
}

/// A share of a player's next sale that a club is owed, with the club by its UID and name: as the profiles and the
/// export show it.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SaleShare {
    pub player_uid: u32,
    /// The club owed.
    pub club_uid: u32,
    pub club: Option<String>,
    /// The share, in percent.
    pub percentage: u8,
    /// For a share of the profit, the fee it is measured from, in pounds; none for a share of the whole fee.
    pub over: Option<u32>,
}

/// The owed shares that concern a club, as the game's Clauses page splits them: those the club is owed, from players it
/// sold, and those its own players carry, owed to other clubs.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
pub struct ClubSaleShares {
    pub owed: Vec<SaleShare>,
    pub carried: Vec<SaleShare>,
}

/// Why the shares cannot be read.
#[derive(Debug)]
pub enum NextSaleError {
    /// The layout does not place them, the game names no such class, or the pool of its objects is not found: a
    /// version of the game they have not been read in.
    Unknown,
    /// What the class holds does not read as shares owed to clubs: the layout is not this build's.
    Unread,
    Memory(fmlibre_mem::Error),
}

impl fmt::Display for NextSaleError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            NextSaleError::Unknown => {
                f.write_str("the editor does not know where this version of the game keeps its sell-on clauses")
            }
            NextSaleError::Unread => f.write_str("what the game keeps for its sell-on clauses does not read as them"),
            NextSaleError::Memory(err) => err.fmt(f),
        }
    }
}

impl std::error::Error for NextSaleError {}

impl From<fmlibre_mem::Error> for NextSaleError {
    fn from(err: fmlibre_mem::Error) -> Self {
        NextSaleError::Memory(err)
    }
}

/// The clubs owed, by where they are, as read: each one's UID and name, none for what is not a club. A list of shares
/// names each club many times; it is read once.
#[derive(Debug, Default)]
pub struct OwedClubs(HashMap<u64, Option<(u32, Option<String>)>>);

impl Session {
    /// Every share of a player's next sale the game keeps, owed or over, in the order of its pool. A share whose player's
    /// UID is not there twice, or whose club pointer or percentage cannot be one, is left out. Fails where the layout
    /// does not place them, or where most of them, or the clubs of the first owed ones, do not read as shares.
    pub fn next_sales(&self) -> Result<Vec<NextSale>, NextSaleError> {
        let layout = self.layout.next_sale.as_ref().ok_or(NextSaleError::Unknown)?;
        let vtables = self.next_sale_class.get_or_init(|| rtti::vtables(&self.process, &self.plugin, &layout.class));
        if vtables.is_empty() {
            return Err(NextSaleError::Unknown);
        }
        let pool = self.pool_to_read(layout.size, vtables).map_err(|err| match err {
            MoveError::Memory(err) => NextSaleError::Memory(err),
            _ => NextSaleError::Unknown,
        })?;
        let objects = pool.objects(&self.process, vtables)?;
        let shares: Vec<NextSale> =
            objects.iter().filter_map(|(address, bytes)| read_share(*address, bytes, layout)).collect();
        if 2 * shares.len() < objects.len() {
            return Err(NextSaleError::Unread);
        }
        // A layout that is not this build's reads another word as the club: it leads to no club.
        let checked: Vec<bool> =
            shares.iter().filter(|share| share.owed()).take(CHECKED).map(|share| self.is_club(share.club)).collect();
        if checked.iter().filter(|&&club| club).count() * 2 < checked.len() {
            return Err(NextSaleError::Unread);
        }
        Ok(shares)
    }

    /// The share `share` with its club's UID and name, from `clubs` or read now; none where its club pointer does not
    /// lead to a club.
    pub fn sale_share(&self, share: &NextSale, clubs: &mut OwedClubs) -> Option<SaleShare> {
        let (club_uid, club) = clubs.0.entry(share.club).or_insert_with(|| self.club_owed(share.club)).clone()?;
        Some(SaleShare { player_uid: share.player, club_uid, club, percentage: share.percentage, over: share.over() })
    }

    /// Whether what is at `at` is a club: a `db::CLUB`.
    fn is_club(&self, at: u64) -> bool {
        rtti::class_of(&self.process, &self.plugin, at).as_deref() == Some(rtti::mangled("db::CLUB").as_str())
    }

    /// Whether `share` is a share of the profit on the next sale of `player`, who has moved on for no fee since the sale
    /// that made it: his last club is not the club owed, nor one linked to it as a B team is, and his last fee reads 0.
    /// The game leaves such a share owed, and its Clauses page no longer lists it: on the issue's save, three players who
    /// had moved on for no fee; on the Empoli save, Léandre Kuavita, whom SK Beveren sold to Club Brugge for €2.2M with
    /// 20% of the profit, and who moved on to Al-Wehda for no fee on 1 July 2032. A loan leaves his last club and fee as
    /// they were. False for a share of the whole fee, which no page has shown to go so, and where the layout does not
    /// place the player's last club and fee.
    pub fn moved_on_for_nothing(&self, share: &NextSale, player: &PlayerSummary) -> bool {
        let p = &self.layout.player;
        let (Some(last_club), Some(last_fee)) = (p.last_club, p.last_fee) else {
            return false;
        };
        if share.over().is_none() {
            return false;
        }
        let club = self.process.read_u64(player.address + p.at(last_club, player.shift)).ok();
        let fee = self.process.read_u32(player.address + p.at(last_fee, player.shift)).ok();
        moved_on(club, fee, share.club, |last| self.is_club(last) && !self.clubs_linked(share.club, last))
    }

    /// The UID and name of the club at `club`; none where it is not a `db::CLUB`.
    fn club_owed(&self, club: u64) -> Option<(u32, Option<String>)> {
        if !self.is_club(club) {
            return None;
        }
        let uid = self.process.read_u32(club + self.layout.club.uid).ok()?;
        let name = self
            .process
            .read_u64(club + self.layout.club.name)
            .ok()
            .and_then(|name| read_fm_string(&self.process, name));
        Some((uid, name))
    }

    /// The owed shares of the next sale of `player`, in the order the game keeps them, but those he has moved on from
    /// for no fee (see [`Session::moved_on_for_nothing`]); none where they cannot be read (see [`Session::next_sales`]).
    pub fn player_sale_shares(&self, player: &PlayerSummary) -> Option<Vec<SaleShare>> {
        let shares = self.next_sales().ok()?;
        let mut clubs = OwedClubs::default();
        let his = shares
            .iter()
            .filter(|share| share.owed() && share.player == player.uid && !self.moved_on_for_nothing(share, player));
        Some(his.filter_map(|share| self.sale_share(share, &mut clubs)).collect())
    }

    /// The owed shares that concern `club`: those it is owed, and those its players, as `players` has them, carry to
    /// other clubs; but those whose player has moved on from them for no fee (see [`Session::moved_on_for_nothing`]).
    pub fn club_sale_shares(&self, club: &ClubSummary, players: &PlayerIndex) -> Result<ClubSaleShares, NextSaleError> {
        let shares = self.next_sales()?;
        let mut clubs = OwedClubs::default();
        let mut found = ClubSaleShares::default();
        for share in shares.iter().filter(|share| share.owed()) {
            let player = players.get(share.player);
            let list = if share.club == club.address {
                &mut found.owed
            } else if player.is_some_and(|player| player.club_uid == Some(club.uid)) {
                &mut found.carried
            } else {
                continue;
            };
            if player.is_some_and(|player| self.moved_on_for_nothing(share, player)) {
                continue;
            }
            list.extend(self.sale_share(share, &mut clubs));
        }
        Ok(found)
    }

    /// The owed shares of the next sales of `players`, by their UIDs, but those a player has moved on from for no fee
    /// (see [`Session::moved_on_for_nothing`]); none where they cannot be read.
    pub fn owed_sale_shares(&self, players: &[&PlayerSummary]) -> Option<HashMap<u32, Vec<SaleShare>>> {
        let shares = self.next_sales().ok()?;
        let by_uid: HashMap<u32, &PlayerSummary> = players.iter().map(|&player| (player.uid, player)).collect();
        let mut clubs = OwedClubs::default();
        let mut found: HashMap<u32, Vec<SaleShare>> = HashMap::new();
        for share in shares.iter().filter(|share| share.owed()) {
            let Some(player) = by_uid.get(&share.player) else {
                continue;
            };
            if self.moved_on_for_nothing(share, player) {
                continue;
            }
            if let Some(share) = self.sale_share(share, &mut clubs) {
                found.entry(share.player_uid).or_default().push(share);
            }
        }
        Some(found)
    }
}

/// Whether a player whose last club is at `last_club` and whose last fee is `last_fee` has moved on for no fee from
/// the club owed, at `owed`: he left a club other than it for nothing, one `elsewhere` tells is a club apart from it.
fn moved_on(last_club: Option<u64>, last_fee: Option<u32>, owed: u64, elsewhere: impl FnOnce(u64) -> bool) -> bool {
    matches!((last_club, last_fee), (Some(last), Some(0)) if last != owed && is_user_pointer(last) && elsewhere(last))
}

/// The share whose object at `address` starts with `bytes`, laid out as `layout` says; none where the player's UID is
/// not there twice, the club pointer cannot be one or the percentage is not one.
fn read_share(address: u64, bytes: &[u8], layout: &NextSaleLayout) -> Option<NextSale> {
    let take =
        |at: u64, len: usize| -> Option<&[u8]> { bytes.get(usize::try_from(at).ok()?..).and_then(|b| b.get(..len)) };
    let word = |at: u64| Some(u32::from_le_bytes(take(at, 4)?.try_into().ok()?));
    let byte = |at: u64| Some(take(at, 1)?[0]);
    let player = word(layout.player)?;
    if player == 0 || word(layout.player_again)? != player {
        return None;
    }
    let club = u64::from_le_bytes(take(layout.club, 8)?.try_into().ok()?);
    let percentage = byte(layout.percentage)?;
    if !is_user_pointer(club) || !(1..=100).contains(&percentage) {
        return None;
    }
    Some(NextSale { address, player, club, percentage, fee: word(layout.fee)?, state: byte(layout.state)? })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn layout() -> NextSaleLayout {
        crate::layout_for(27).expect("FM27 layout").next_sale.expect("the shares of next sales")
    }

    const CITY: u64 = 0x02ce_6b46_b950;

    /// An object as Game Pass 0.9.2562.0 laid out the share Manchester City were owed of Rayan Cherki's next sale, after
    /// it was paid: 50% of the profit over Â£10,000,000, the fee twice.
    fn object(uid: u32, club: u64, fee: u32, state: u8, percentage: u8) -> Vec<u8> {
        let mut bytes = vec![0; 0x28];
        bytes[..8].copy_from_slice(&0x7ffe_abd4_7778_u64.to_le_bytes());
        bytes[0x08..0x0C].copy_from_slice(&uid.to_le_bytes());
        bytes[0x0C..0x10].copy_from_slice(&uid.to_le_bytes());
        bytes[0x10..0x18].copy_from_slice(&club.to_le_bytes());
        bytes[0x18..0x1C].copy_from_slice(&fee.to_le_bytes());
        bytes[0x1C..0x20].copy_from_slice(&fee.to_le_bytes());
        bytes[0x20] = state;
        bytes[0x22] = percentage;
        bytes
    }

    #[test]
    fn a_share_of_the_profit_keeps_the_fee_it_is_measured_from() {
        let share = read_share(0x10, &object(49056279, CITY, 10_000_000, PAID, 50), &layout()).expect("a share");
        assert_eq!(
            share,
            NextSale { address: 0x10, player: 49056279, club: CITY, percentage: 50, fee: 10_000_000, state: PAID }
        );
        assert_eq!(share.over(), Some(10_000_000));
        assert!(!share.owed());
    }

    #[test]
    fn no_fee_and_the_fee_of_none_are_shares_of_the_whole_fee() {
        // Filippo Distefano's 50% to Fiorentina, which the game's Clauses page words as a share of the next fee.
        let share = read_share(0, &object(43500222, CITY, u32::MAX, OWED, 50), &layout()).expect("a share");
        assert!(share.owed());
        assert_eq!(share.over(), None);
        // Elliot Anderson's 25% to Manchester City.
        assert_eq!(
            read_share(0, &object(28127254, CITY, 0, OWED, 25), &layout()).map(|share| share.over()),
            Some(None)
        );
    }

    #[test]
    fn a_share_is_left_once_the_player_moved_on_for_no_fee() {
        const BEVEREN: u64 = 0x01f1_6280_18b0;
        const BRUGGE: u64 = 0x01f1_627d_4710;
        let apart = |_: u64| true;
        // Léandre Kuavita: sold by SK Beveren to Club Brugge for €2.2M, free to Al-Wehda on 1 July 2032.
        assert!(moved_on(Some(BRUGGE), Some(0), BEVEREN, apart));
        // Edoardo Biondini, at Juventus since Empoli sold him: his last club is the club owed.
        assert!(!moved_on(Some(BEVEREN), Some(7_576_040), BEVEREN, apart));
        // Free from the club owed itself, or from a club linked to it, as R. Madrid B is to R. Madrid.
        assert!(!moved_on(Some(BEVEREN), Some(0), BEVEREN, apart));
        assert!(!moved_on(Some(BRUGGE), Some(0), BEVEREN, |_| false));
        // Sold on for a fee; and the fee of none that some players of the database have.
        assert!(!moved_on(Some(BRUGGE), Some(2_000_000), BEVEREN, apart));
        assert!(!moved_on(Some(BRUGGE), Some(u32::MAX), BEVEREN, apart));
        // Not known, or no club.
        assert!(!moved_on(None, Some(0), BEVEREN, apart));
        assert!(!moved_on(Some(BRUGGE), None, BEVEREN, apart));
        assert!(!moved_on(Some(0), Some(0), BEVEREN, apart));
    }

    #[test]
    fn what_cannot_be_a_share_is_none() {
        let mut uids = object(28127254, CITY, 0, OWED, 25);
        uids[0x0C] ^= 1;
        assert_eq!(read_share(0, &uids, &layout()), None);
        assert_eq!(read_share(0, &object(0, CITY, 0, OWED, 25), &layout()), None);
        assert_eq!(read_share(0, &object(28127254, 0, 0, OWED, 25), &layout()), None);
        assert_eq!(read_share(0, &object(28127254, CITY, 0, OWED, 0), &layout()), None);
        assert_eq!(read_share(0, &object(28127254, CITY, 0, OWED, 101), &layout()), None);
        assert_eq!(read_share(0, &object(28127254, CITY, 0, OWED, 25)[..0x20], &layout()), None);
    }
}
