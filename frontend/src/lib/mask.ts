import { fmtMoney, fmtMoneyShort } from './format';

/** In place of an amount while numbers are hidden. Always the same, so its
 * length doesn't give away how large the amount is. */
export const MASK = '••••••';

/** How a chart writes amounts, in its tooltips and along its axis. */
export interface Amounts { money: (v: number) => string; axis: (v: number) => string }
const SHOWN: Amounts = { money: fmtMoney, axis: fmtMoneyShort };
const HIDDEN: Amounts = { money: () => MASK, axis: () => '' };
export const amountsFor = (revealed: boolean): Amounts => (revealed ? SHOWN : HIDDEN);
