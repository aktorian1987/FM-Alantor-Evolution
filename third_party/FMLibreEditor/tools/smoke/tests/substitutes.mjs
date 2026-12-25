// A started league's substitution rule, changed and put back through the app's commands.

export const name = "substitutes";
export const writes = true;

export async function run({ app, report }) {
  const read = (again) => app.must("competition_substitutes", { again });
  const before = await read(false);
  if (before.unavailable) {
    report.note("Skipped: substitution rules unavailable (" + before.unavailable + ").");
    return;
  }
  const witness = before.competitions[11]?.rule ? ["11", before.competitions[11]]
    : Object.entries(before.competitions).find(([, entry]) => entry.rule !== null);
  if (!witness) {
    report.note("Skipped: no competition with a readable substitution rule.");
    return;
  }
  const [key, { rule }] = witness;
  const uid = Number(key);
  const to = before.options.find((option) => option.named !== rule.named);
  report.check("offers another bench size", to !== undefined);
  if (!to) {
    return;
  }
  const change = await app.must("set_competition_substitutes", { uid, rule: to.number });
  try {
    report.check("logs the competition and both rules", change?.uid === uid && change.field === "substitutes"
      && change.old === rule.number && change.new === to.number);
    const after = await read(true);
    report.check("reads back the new substitution rule", after.competitions[uid]?.rule?.number === to.number);
  } finally {
    if (change) {
      await app.must("undo_change", { id: change.id });
    }
  }
  const restored = await read(true);
  report.check("reads back the original substitution rule", restored.competitions[uid]?.rule?.number === rule.number);
}
