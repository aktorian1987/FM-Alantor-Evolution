// The personality the game gives a player ("Model Citizen", "Determined"...), worked out from his values the way the
// game does: a fixed list of rules, the first that holds names it, Balanced when none does. The list was found by
// RootTourist on Steam build 26797085 (FM 27.1.1) and checked against 518 players and in-game edits (issue #273); his
// in-game cases are tools/personality/cases.csv, which tools/personality/check.mjs runs this against.
//
// This file imports nothing, so that the check can load it on its own.

/** The personality types, in the order the game tries them. */
export const PERSONALITY_TYPES = [
  "modelCitizen",
  "perfectionist",
  "temperamental",
  "bornLeader",
  "charismaticLeader",
  "leader",
  "modelProfessional",
  "professional",
  "slack",
  "casual",
  "driven",
  "mercenary",
  "fickle",
  "veryAmbitious",
  "ambitious",
  "determined",
  "unambitious",
  "unsporting",
  "realist",
  "honest",
  "sporting",
  "easilyDiscouraged",
  "lowDetermination",
  "devoted",
  "veryLoyal",
  "loyal",
  "spineless",
  "lowSelfBelief",
  "ironWilled",
  "resilient",
  "lightHearted",
  "spirited",
  "resolute",
  "jovial",
  "fairlyDetermined",
  "fairlyProfessional",
  "fairlyAmbitious",
  "fairlyLoyal",
  "fairlySporting",
  "balanced",
] as const;

export type PersonalityType = (typeof PERSONALITY_TYPES)[number];

/** The values the type is worked out from, 1–20 as the game shows them. */
export interface PersonalityValues {
  determination: number;
  leadership: number;
  ambition: number;
  loyalty: number;
  pressure: number;
  professionalism: number;
  sportsmanship: number;
  temperament: number;
}

export interface PersonalityPlayer {
  age: number;
  /** Whether the game made him (a newgen): only newgens are given the negative types. */
  newgen: boolean;
  /** Whether he plays for a club among his favourites at level 100: the editor does not read it yet. */
  devotedClub?: boolean;
}

/** The first players the game makes have UIDs from here: the guess where the newgen flag cannot be read. */
export const FIRST_NEWGEN_UID = 2_002_000_000;

/** The personality type the game gives a player with `values`. */
export function personalityType(values: PersonalityValues, player: PersonalityPlayer): PersonalityType {
  const { determination: d, leadership: l, ambition: a, loyalty: lo, pressure: p } = values;
  const { professionalism: pr, sportsmanship: s, temperament: t } = values;
  const adult = player.age >= 23;
  const newgen = player.newgen;
  const rules: [PersonalityType, boolean][] = [
    ["modelCitizen", d >= 15 && lo >= 15 && p >= 15 && pr >= 15 && s >= 15 && t >= 15 && a >= 12],
    ["perfectionist", d >= 14 && a >= 14 && pr >= 14 && t <= 9],
    ["temperamental", newgen && pr <= 10 && t <= 4],
    ["bornLeader", adult && l >= 19 && d >= 20],
    ["charismaticLeader", adult && l >= 19 && s >= 18 && t >= 18],
    ["leader", adult && l >= 19],
    ["modelProfessional", adult && pr >= 20],
    ["professional", pr >= 18],
    ["slack", newgen && d <= 9 && pr <= 1],
    ["casual", newgen && d <= 9 && pr <= 4],
    ["driven", d >= 18 && a >= 12],
    ["mercenary", newgen && a >= 16 && lo <= 3],
    ["fickle", newgen && a >= 16 && lo <= 6],
    ["veryAmbitious", a >= 20 && lo <= 9],
    ["ambitious", a >= 16 && lo <= 9],
    ["determined", d >= 18],
    ["unambitious", newgen && a <= 5 && lo >= 11],
    ["unsporting", newgen && s <= 1 && d >= 11],
    ["realist", newgen && s <= 4 && d >= 11],
    ["honest", s >= 20 && d <= 9],
    ["sporting", s >= 18 && d <= 9],
    ["easilyDiscouraged", newgen && d <= 1 && a <= 9],
    ["lowDetermination", newgen && d <= 5 && a <= 9],
    // The loyal types have no lower bound on ambition: a newgen with little is Unambitious first.
    ["devoted", lo >= 20 && a <= 7 && player.devotedClub === true],
    ["veryLoyal", lo >= 20 && a <= 7],
    ["loyal", lo >= 18 && a <= 7],
    ["spineless", newgen && d <= 9 && p <= 1],
    ["lowSelfBelief", newgen && d <= 9 && p <= 3],
    ["ironWilled", d >= 15 && p >= 20],
    ["resilient", d >= 15 && p >= 17],
    ["lightHearted", p >= 15 && s >= 15 && t >= 10],
    ["spirited", p >= 15 && pr >= 11 && t >= 10],
    ["resolute", d >= 15 && pr >= 15],
    ["jovial", p >= 15 && pr <= 10 && t >= 10],
    ["fairlyDetermined", d >= 15],
    ["fairlyProfessional", pr >= 15],
    ["fairlyAmbitious", a >= 15],
    ["fairlyLoyal", lo >= 15],
    ["fairlySporting", s >= 15],
  ];
  return rules.find(([, holds]) => holds)?.[0] ?? "balanced";
}
