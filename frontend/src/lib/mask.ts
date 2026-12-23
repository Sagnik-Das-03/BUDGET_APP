import { fmtMoney, fmtMoneyShort } from './format';
import { MASK } from './numbers';

export { MASK };

/** How a chart writes amounts, in its tooltips and along its axis. */
export interface Amounts { money: (v: number) => string; axis: (v: number) => string }
const SHOWN: Amounts = { money: fmtMoney, axis: fmtMoneyShort };
const HIDDEN: Amounts = { money: () => MASK, axis: () => '' };
export const amountsFor = (revealed: boolean): Amounts => (revealed ? SHOWN : HIDDEN);
