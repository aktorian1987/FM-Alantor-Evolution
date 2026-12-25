// Setting tactical familiarity to a custom percentage: the dialog Set tactics opens from More actions. It sets each
// player of the team to the percentage of the tactic's best, from 10 (the least the screen shows for an option) to 100,
// where Max tactics sets 100 (see `familiarity.rs`). The game shows the new areas once it moves on.

import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { setTeamTactics } from "./editing";
import { describeError, formatPercent } from "./format";
import { squadText as text, teamLabel } from "./labels";
import type { ClubTeam, TeamReport } from "./types";
import { useModal } from "./useModal";

interface TacticsDialogProps {
  clubUid: number;
  clubName: string;
  team: ClubTeam;
  /** Called once the game has written the new familiarity: the squad and the change log read it again. */
  onApplied: (report: TeamReport) => void;
  /** Cancel, or Escape. */
  onClose: () => void;
}

/** The least the screen shows for an option's familiarity, and the most. */
const MIN = 10;
const MAX = 100;
/** The percentages offered beside the input. */
const PRESETS = [25, 50, 65, 80, 100];

export function TacticsDialog({ clubUid, clubName, team, onApplied, onClose }: TacticsDialogProps) {
  const base = useId();
  const id = (part: string) => `${base}-${part}`;
  const dialog = useRef<HTMLDivElement>(null);
  const slider = useRef<HTMLInputElement>(null);
  const running = useRef(false);
  const alive = useRef(true);

  const [draft, setDraft] = useState("65");
  const [setting, setSetting] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const words = text.tacticsDialog;

  useModal(dialog, !setting, onClose);

  // Nothing is written until a percentage is given: focus starts on the slider, which also steps with the arrows.
  useEffect(() => {
    alive.current = true;
    slider.current?.focus();
    return () => {
      alive.current = false;
    };
  }, []);

  const whole = Number(draft);
  const valid = Number.isInteger(whole) && whole >= MIN && whole <= MAX;
  const percent = valid ? whole : MIN;

  const apply = async () => {
    if (!valid || running.current) {
      return;
    }
    running.current = true;
    setSetting(true);
    setFailure(null);
    try {
      const report = await setTeamTactics(clubUid, team.index, percent);
      onApplied(report);
      onClose();
    } catch (e) {
      if (alive.current) {
        setFailure(describeError(e));
      }
    } finally {
      running.current = false;
      if (alive.current) {
        setSetting(false);
      }
    }
  };

  return createPortal(
    // A click beside the dialog does nothing, and keeps focus where it is.
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          event.preventDefault();
        }
      }}
    >
      <div
        ref={dialog}
        className="modal move-dialog tactics-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={id("title")}
        aria-describedby={id("desc")}
        aria-busy={setting || undefined}
        tabIndex={-1}
      >
        <header className="modal-head">
          <h2 id={id("title")}>{words.title}</h2>
          <p className="move-player">{[clubName, teamLabel(team), text.players(team.players.length)].join(" · ")}</p>
        </header>

        <div className="modal-body">
          <p id={id("desc")} className="note">
            {words.description}
          </p>

          <section className="move-section" aria-labelledby={id("familiarity")}>
            <h3 id={id("familiarity")}>{words.percentage}</h3>
            <form
              id={id("form")}
              noValidate
              onSubmit={(event) => {
                event.preventDefault();
                void apply();
              }}
            >
              <div className="tactics-controls">
                <input
                  ref={slider}
                  className="tactics-slider"
                  type="range"
                  min={MIN}
                  max={MAX}
                  step={1}
                  value={percent}
                  disabled={setting}
                  aria-label={words.percentage}
                  onChange={(event) => setDraft(event.currentTarget.value)}
                />
                <span className="move-money">
                  <input
                    id={id("percent")}
                    className={valid ? "move-input tactics-number" : "move-input tactics-number invalid"}
                    type="number"
                    min={MIN}
                    max={MAX}
                    step={1}
                    value={draft}
                    readOnly={setting}
                    aria-label={words.percentage}
                    aria-invalid={!valid || undefined}
                    aria-describedby={valid ? undefined : id("percent-note")}
                    onChange={(event) => setDraft(event.currentTarget.value)}
                    onWheel={(event) => event.currentTarget.blur()}
                  />
                  <span className="move-unit" aria-hidden="true">
                    %
                  </span>
                </span>
              </div>
              {!valid && (
                <p id={id("percent-note")} className="move-note invalid">
                  {words.range}
                </p>
              )}
              <div className="move-mode tactics-presets" role="group" aria-label={words.presets}>
                {PRESETS.map((value) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={percent === value}
                    disabled={setting}
                    onClick={() => setDraft(String(value))}
                  >
                    {formatPercent(value)}
                  </button>
                ))}
              </div>
            </form>
          </section>
        </div>

        {failure !== null && (
          <div className="banner move-error" role="alert">
            {failure}
          </div>
        )}

        <footer className="modal-foot">
          <span className="move-foot-note">{words.hint}</span>
          <button type="submit" form={id("form")} className="primary" disabled={!valid || setting}>
            {setting ? words.applying : words.apply}
          </button>
          <button type="button" disabled={setting} onClick={onClose}>
            {words.cancel}
          </button>
        </footer>
      </div>
    </div>,
    document.body,
  );
}
