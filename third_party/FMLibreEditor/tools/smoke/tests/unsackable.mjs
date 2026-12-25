// The human manager's No Sacking (the game's "Become Unsackable"), where the build's layout places it: his profile
// reads it and anyone else's reads none; the probe reads what the app reads; set through the app's command, read back by
// the probe, logged as his, and undone; refused for a member of staff who is not the human manager, with nothing
// written. Then through his profile: Yes or No in its contract group, a checkbox while he is edited, Apply, and the Undo
// of the Changes tab.
import { SHOWN, VIS, sleep } from "../lib/app.mjs";

export const name = "unsackable";
export const writes = true;

const FIELD = "unsackable";

/** Opens the profile of the member of staff `member` from the Staff tab. */
async function openProfile(app, member) {
  await app.openTab("Staff");
  await app.setInput(`${VIS}(".search input")`, String(member.uid));
  const rows = `[...document.querySelectorAll("table.grid tbody tr")].filter(${SHOWN})`;
  await app.waitFor(`${rows}.length === 1 && ${rows}[0].textContent.includes(${JSON.stringify(member.name)})`, `the row of ${member.name}`);
  await app.click(`${rows}[0]`, `the row of ${member.name}`);
  const profile = `${VIS}(".profile:not(.popup)")`;
  await app.waitFor(`${profile} && ${profile}.getAttribute("aria-busy") === "false"`, `the profile of ${member.name}`, 30000);
  await sleep(500);
  return profile;
}

/** What the fact called `label` of the profile `profile` says, or null where it has none. */
function factOf(app, profile, label) {
  return app.js(
    `[...${profile}.querySelectorAll(".stat")].find((s) => s.querySelector("dt")?.textContent.trim() === ${JSON.stringify(label)})?.querySelector("dd")?.textContent.trim() ?? null`,
  );
}

export async function run({ app, report, probe }) {
  const staff = (await app.must("search_staff", { query: "", limit: 20 })).rows;
  const you = staff.find((member) => member.isHuman && member.clubUid != null);
  if (!you) {
    report.skip("No Sacking", "no human manager with a club among the staff");
    return;
  }
  const yours = await app.must("staff_details", { uid: you.uid });
  if (yours.unsackable === null) {
    report.skip("No Sacking", "the build's layout does not place it");
    return;
  }
  report.note(`witness: ${you.name} (${you.uid}) of ${you.club}, No Sacking ${yours.unsackable ? "on" : "off"}`);
  const before = Number(yours.unsackable);
  const values = await app.must("read_values", { entity: "staff", uid: you.uid });
  report.check("the probe reads what the app reads", probe.get("staff", you.uid, [FIELD])[FIELD] === before && values[FIELD] === before,
    `app ${values[FIELD]}, probe ${probe.get("staff", you.uid, [FIELD])[FIELD]}`);

  // Anyone else: no value, and nothing written.
  const other = staff.find((member) => !member.isHuman && member.clubUid != null);
  if (other) {
    const theirs = await app.must("staff_details", { uid: other.uid });
    const theirValues = await app.must("read_values", { entity: "staff", uid: other.uid });
    report.check(`${other.name}, not a human manager, has none`, theirs.unsackable === null && !(FIELD in theirValues));
    const refused = await app.must("apply_edits", { entity: "staff", uid: other.uid, edits: [{ field: FIELD, value: 1 }] });
    report.check(
      "refused for him, with nothing written",
      refused.applied.length === 0 && refused.failed[0]?.error.code === "edit.noRecord" && !(FIELD in probe.get("staff", other.uid, [FIELD])),
      refused.failed[0]?.error.code ?? "written",
    );
  }

  // Through the app's command, and undone.
  const set = await app.must("apply_edits", { entity: "staff", uid: you.uid, edits: [{ field: FIELD, value: 1 - before }] });
  const change = set.applied[0];
  report.check("sets it through the command", set.applied.length === 1 && set.failed.length === 0, JSON.stringify(set.failed));
  report.check("the probe reads it set", probe.get("staff", you.uid, [FIELD])[FIELD] === 1 - before);
  report.check("his profile reads it set", (await app.must("staff_details", { uid: you.uid })).unsackable === (before === 0));
  report.check("logged as his", change?.entity === "staff" && change?.uid === you.uid && change?.field === FIELD, JSON.stringify(change));
  const undone = await app.must("undo_change", { id: change.id });
  report.check("undone", undone.undoneAt != null && probe.get("staff", you.uid, [FIELD])[FIELD] === before);

  // Through his profile.
  const profile = await openProfile(app, you);
  const said = await factOf(app, profile, "Unsackable");
  report.check("his profile says it in its contract group", said === (before ? "Yes" : "No"), String(said));
  await app.click(`${profile}.querySelector("button.edit-toggle")`, "Edit");
  const box = `${profile}.querySelector('input[type="checkbox"][data-field="${FIELD}"]')`;
  await app.waitFor(box, "the No Sacking checkbox");
  await app.click(box, "the No Sacking checkbox");
  await app.waitFor(`${profile}.querySelector(".edit-count.pending")`, "one change to apply");
  await app.click(`${profile}.querySelector(".edit-footer button.primary")`, "Apply");
  await app.waitFor(`!${profile}.classList.contains("editing") && ${profile}.querySelector(".edit-report")?.textContent`, "the report");
  report.check("Edit mode writes it", probe.get("staff", you.uid, [FIELD])[FIELD] === 1 - before);
  report.check("his profile says it now", (await factOf(app, profile, "Unsackable")) === (before ? "No" : "Yes"));
  await app.shot("unsackable-applied");

  await app.openTab("Changes");
  const undo = `document.querySelector("table.changes-grid tbody tr td.col-status button")`;
  await app.waitFor(undo, "the change in the Changes tab");
  await app.click(undo, "Undo");
  await app.waitFor(`/Undone/.test(document.querySelector("table.changes-grid tbody tr td.col-status")?.textContent ?? "")`, "Undone");
  report.check("the Changes tab undoes it", probe.get("staff", you.uid, [FIELD])[FIELD] === before);
  await app.openTab("Staff");
  await app.press("Escape");
}
