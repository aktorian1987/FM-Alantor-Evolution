// Checks app/src/personality.ts against cases.csv: RootTourist's in-game edits on Steam build 26797085 (issue #273),
// one row per edit, with the eight values, the age, whether the player is a newgen, the level of the favourite club he
// plays for and the personality the game then showed. Run from the repository after `npm ci` in app/:
//
//   node tools/personality/check.mjs
//
// It needs no game. The TypeScript is turned into JavaScript with the interface's own compiler, so any Node will do.

import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const app = join(here, "..", "..", "app");
const ts = createRequire(join(app, "package.json"))("typescript");
const source = readFileSync(join(app, "src", "personality.ts"), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { personalityType } = await import(`data:text/javascript,${encodeURIComponent(outputText)}`);

/** "Low Self-Belief" → "lowSelfBelief", the key personality.ts uses. */
const keyOf = (name) => {
  const words = name.split(/[^A-Za-z]+/).filter(Boolean);
  return words.map((w, i) => (i === 0 ? w.toLowerCase() : w[0].toUpperCase() + w.slice(1).toLowerCase())).join("");
};

const [header, ...lines] = readFileSync(join(here, "cases.csv"), "utf8").trim().split(/\r?\n/);
const columns = header.split(",");
let failed = 0;
for (const line of lines) {
  const row = Object.fromEntries(line.split(",").map((cell, i) => [columns[i], cell]));
  const n = (key) => Number(row[key]);
  const values = {
    determination: n("determination"),
    leadership: n("leadership"),
    ambition: n("ambition"),
    loyalty: n("loyalty"),
    pressure: n("pressure"),
    professionalism: n("professionalism"),
    sportsmanship: n("sportsmanship"),
    temperament: n("temperament"),
  };
  const player = { age: n("age"), newgen: row.newgen === "1", devotedClub: n("favourite_club_level") === 100 };
  const got = personalityType(values, player);
  const want = keyOf(row.personality_in_game);
  if (got !== want) {
    failed++;
    console.error(`${row.test}: the game showed ${want}, the rules give ${got}`);
  }
}
console.log(`${lines.length - failed} of ${lines.length} cases match`);
process.exit(failed === 0 ? 0 : 1);
