// The sell-on clauses in a club's finances (#334), as the game's Finances > Clauses page lists them: the shares of
// players' next sales the club is owed, of players it sold, each with the club the player is at; then those its own
// players carry, each with the club owed. Read only, from the game each time the finances show: the editor reads the
// one pool of the game's that keeps them, with no scan. Nothing shows for a club with none, or where the editor cannot
// read them on this version of the game, and the list stays folded under its heading, which counts them, until it is
// opened: a big club can have dozens. A player's name opens his profile over the club's.

import { useEffect, useState } from "react";
import { call } from "./api";
import { formatMoney, formatNumber } from "./format";
import { clubProfileText as text, profileText, squadText } from "./labels";
import { ClubLogo, PICTURE_SIZE, WithPicture } from "./Picture";
import { PlayerDialog } from "./PlayerProfile";
import { Fact } from "./ProfileParts";
import type { ClubSaleShare, ClubSaleShares, PlayerSummary, SaleShare } from "./types";

/**
 * A share in the words of a contract's sell-on clause of its kind (8 of the whole fee, 9 of the profit), with the fee a
 * share of the profit is measured from rounded, as the game's Clauses page rounds it ("Signed for €7M").
 */
function shareText(share: SaleShare): string {
  const percent = profileText.clauseCondition(share.over === null ? 8 : 9, share.percentage);
  return share.over === null
    ? percent
    : profileText.clauseProfitShare(percent, formatMoney(share.over, { notation: "compact", maximumFractionDigits: 1 }));
}

/** The clauses of the club `club`, read when its finances show and whenever the data is read again. */
export function SellOnClauses({ club, version }: { club: number; version: number }) {
  const [read, setRead] = useState<ClubSaleShares | null>(null);
  // The player whose profile is open over the club's.
  const [shown, setShown] = useState<PlayerSummary | null>(null);

  useEffect(() => {
    let alive = true;
    call<ClubSaleShares>("club_sale_shares", { club }).then(
      (found) => alive && setRead(found),
      // A failed read shows nothing, as none does: the finances above stay as they are.
      () => alive && setRead(null),
    );
    return () => {
      alive = false;
    };
  }, [club, version]);

  const dialog = shown && <PlayerDialog player={shown} version={version} onClose={() => setShown(null)} />;
  if (read === null || (read.owed.length === 0 && read.carried.length === 0)) {
    return dialog || null;
  }

  /** A row: the player, who opens his profile, and the share with the other club under it: his, or the one owed. */
  const row = ({ player, share }: ClubSaleShare, index: number, owed: boolean) => {
    const other = owed
      ? { uid: player.clubUid, name: player.club }
      : { uid: share.clubUid, name: share.club ?? String(share.clubUid) };
    return (
      <Fact
        key={index}
        label={
          <button
            type="button"
            className="name name-link"
            aria-haspopup="dialog"
            title={squadText.openProfile}
            onClick={() => setShown(player)}
          >
            {player.name}
          </button>
        }
        title={owed ? undefined : profileText.saleShareTitle(other.name ?? "")}
      >
        <span>{shareText(share)}</span>
        {other.name !== null && (
          <span className="sell-on-club">
            <WithPicture
              inline
              picture={other.uid !== null && <ClubLogo uid={other.uid} name={other.name} size={PICTURE_SIZE.textLogo} />}
            >
              {other.name}
            </WithPicture>
          </span>
        )}
      </Fact>
    );
  };

  return (
    <details className="sell-on">
      <summary>
        {text.sellOnClauses}
        <span className="group-aside">{formatNumber(read.owed.length + read.carried.length)}</span>
      </summary>
      {read.owed.length > 0 && (
        <>
          <h5>{text.sellOnOwed}</h5>
          <dl className="stats">{read.owed.map((entry, index) => row(entry, index, true))}</dl>
        </>
      )}
      {read.carried.length > 0 && (
        <>
          <h5>{text.sellOnCarried}</h5>
          <dl className="stats">{read.carried.map((entry, index) => row(entry, index, false))}</dl>
        </>
      )}
      {dialog}
    </details>
  );
}
