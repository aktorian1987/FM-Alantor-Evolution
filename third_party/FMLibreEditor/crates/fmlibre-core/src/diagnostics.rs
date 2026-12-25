//! The report the app's Copy diagnostics puts on the clipboard, for a bug report: the app and the system, the game and
//! its build, where the editor found the game's data and how many of its samples decoded, and what its checks found,
//! as plain text. It is in English whatever the language of the app, for whoever reads the report, and the probe
//! prints the same lines. Nothing in it tells who the user is: no names of people or clubs, no save, and no paths, as
//! the game's path holds the account's name on macOS.

use crate::clubs::named_finance_class;
use crate::game::GAME_PLUGIN;
use crate::health::iso;
use crate::locate::Manager;
use crate::session::{FinanceClass, IGNORE_PROFILES, Session, profiles_ignored};

/// The report on the game `session` is connected to, from FMLibreEditor `version`. The checks are as they last ran,
/// when the app connected or reloaded: what the editor goes by now. Only reads memory.
pub fn diagnostics_report(session: &Session, version: &str) -> String {
    let mut lines = vec![
        format!("FMLibreEditor {version} on {} {}", system(), std::env::consts::ARCH),
        format!("Game: {}", session.game.name()),
        format!("{GAME_PLUGIN} build: {}", session.fingerprint),
        profile_line(session),
        format!("Object layout: {}", layout_line(session)),
        format!("Club finances: {}", finance_line(session)),
        writing_line(session),
        format!("In-game date: {}", date_line(session)),
        format!("Retirement manager: {}", retirement_line(session)),
        format!("Tactics manager: {}", manager_line(session, Manager::Tactics)),
        format!("Training manager: {}", manager_line(session, Manager::Training)),
        format!("Saves loaded: {}", saves_loaded_line(session)),
    ];
    lines.extend(session.arrays.describe());
    lines.push("Checks:".to_owned());
    lines.extend(session.health().results.iter().map(|result| format!("  {result}")));
    lines.join("\n") + "\n"
}

/// The in-game date, where it was read and how that place was found.
pub fn date_line(session: &Session) -> String {
    match session.date_place() {
        Some(place) => format!(
            "{} ({GAME_PLUGIN}+{:#x}, {})",
            session.game_date().map_or_else(|| "-".to_owned(), iso),
            place.rva,
            place.found.describe()
        ),
        None => "none (see the gameDate check)".to_owned(),
    }
}

/// Where the static pointer to the retirement manager is, and how it was found: looked for now when it was not before.
pub fn retirement_line(session: &Session) -> String {
    match session.retirement_place() {
        Some(place) => format!("{GAME_PLUGIN}+{:#x} ({})", place.rva, place.found.describe()),
        None => "not found".to_owned(),
    }
}

/// Where the static pointer to `manager` is, and how it was found: looked for now when it was not before.
pub fn manager_line(session: &Session, manager: Manager) -> String {
    match session.manager_place(manager) {
        Some(place) => format!("{GAME_PLUGIN}+{:#x} ({})", place.rva, place.found.describe()),
        None => "not found".to_owned(),
    }
}

/// How the editor reads the game's objects: as the layout file lays them out, with the fields the build's profile says
/// it lays out otherwise, or for a build without a profile those of the newest build of its kind (see
/// [`crate::profile::layout_lender`]), which its checks guard.
pub fn layout_line(session: &Session) -> String {
    let moved: Vec<String> = session
        .overrides
        .0
        .iter()
        .flat_map(|(section, fields)| {
            fields.iter().map(move |(field, offset)| format!("{section}.{field} {offset:#x}"))
        })
        .collect();
    let moved = if moved.is_empty() { String::new() } else { format!(", {}", moved.join(", ")) };
    match (&session.profile, &session.layout_from) {
        (Some(_), _) => format!("as the build profile says{moved}"),
        (None, Some(lender)) => format!("as {lender} lays it out, the newest build of this kind{moved}"),
        (None, None) => "the layout file's: no build of this kind has a profile".to_owned(),
    }
}

/// The records the editor reads and writes the clubs' money in: those of the class of the full finance record, how that
/// class was told (see [`FinanceClass`]), and how many of its records look real, nearly all where the layout fits them.
/// On a build without a profile, a class found by its name whose records too few look real, the layout not fitting
/// them, is said as such.
pub fn finance_line(session: &Session) -> String {
    let place = |vtable: u64| {
        let plugin = &session.plugin;
        if plugin.contains(vtable) {
            format!("{GAME_PLUGIN}+{:#x}", vtable - plugin.base)
        } else {
            format!("{vtable:#x}")
        }
    };
    let name = session.layout.club_finance.class.as_deref();
    let (class, vtable) = match session.finance_class() {
        Some(FinanceClass::Named(vtable)) => {
            (format!("{} ({}, by its name)", name.unwrap_or("?"), place(vtable)), vtable)
        }
        Some(FinanceClass::Shared(vtable)) => {
            (format!("the class nearly all records that look real share ({})", place(vtable)), vtable)
        }
        None => {
            let array = session.arrays.clubs.as_ref();
            let named = name.zip(array).and_then(|(name, array)| {
                named_finance_class(&session.process, &session.plugin, array, &session.layout, name)
            });
            return match named.and_then(|vtable| Some((vtable, session.finance_records(vtable)?))) {
                Some((vtable, (records, real))) => format!(
                    "none: {real} of {records} records of {} ({}) look real, too few for the layout to fit them",
                    name.unwrap_or("?"),
                    place(vtable)
                ),
                None => "no class of the full record found, so no club's money is written".to_owned(),
            };
        }
    };
    match session.finance_records(vtable) {
        Some((records, real)) => format!("{class}, {real} of {records} records look real"),
        None => class,
    }
}

/// Where the static pointer to the game's own object is, how it was found, and the saves the game has loaded since it
/// started, which that object counts: what tells the editor that the game has loaded a save since it read it.
pub fn saves_loaded_line(session: &Session) -> String {
    if session.layout.game.is_none() {
        return "not read on this system yet".to_owned();
    }
    match (session.game_place(), session.loads()) {
        (Some(place), Some(loads)) => {
            format!(
                "{GAME_PLUGIN}+{:#x} ({}): {loads} loaded since the game started",
                place.rva,
                place.found.describe()
            )
        }
        (Some(place), None) => format!("{GAME_PLUGIN}+{:#x} ({}), count unreadable", place.rva, place.found.describe()),
        (None, _) => "not found".to_owned(),
    }
}

fn profile_line(session: &Session) -> String {
    match &session.profile {
        Some(profile) => format!("Build profile: {}", profile.name),
        None if profiles_ignored() => format!("Build profile: none, as {IGNORE_PROFILES} is set"),
        None => "Build profile: none for this build".to_owned(),
    }
}

/// Whether the system lets the app write to the game, for a build without a profile whether editing it was allowed,
/// and whether writes wait for the data to be read again, the game having loaded a save since the editor read it.
fn writing_line(session: &Session) -> String {
    let system = if session.process.can_write() {
        "the system lets the app write to the game"
    } else {
        "the system does not let the app write to the game"
    };
    let allowed = if session.known_build() {
        ""
    } else if session.writes_allowed() {
        "; editing this build was allowed (Edit anyway)"
    } else {
        "; editing this build is not allowed yet (Edit anyway)"
    };
    let save = if session.save_changed() {
        "; the game has loaded a save, or gone back to its main menu, since the editor read it: nothing is written until \
         Reload data"
    } else {
        ""
    };
    format!("Writing: {system}{allowed}{save}")
}

fn system() -> &'static str {
    match std::env::consts::OS {
        "windows" => "Windows",
        "macos" => "macOS",
        other => other,
    }
}
