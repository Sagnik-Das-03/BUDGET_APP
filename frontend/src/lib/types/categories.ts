/** Categories, their groups, custom KPIs and rename rules. */
export interface Category {
  id: number;
  name: string;
  color_hex: string;
  is_active: boolean;
  counts_as_expense: boolean;
  is_essential: boolean;
  is_income: boolean;
  /** The built-in Transfer category: in no total, set only by Mark as transfer. */
  is_transfer: boolean;
  group_id: number | null;
  /** Money in under it is a refund: taken off its spending, not counted as income. */
  refunds?: boolean;
}

/** A money bucket categories belong to (Expenses, Savings, Investments, or one
 * you added in Settings). `key` is its name in KPI formulas. */
export interface CategoryGroup {
  id: number;
  key: string;
  name: string;
  color_hex: string;
  counts_as_expense: boolean;
  built_in: boolean;
  category_count: number;
}

export interface GroupTotal {
  key: string;
  name: string;
  color_hex: string;
  counts_as_expense: boolean;
  built_in: boolean;
  total: number;
  /** Categories in this group with any money this period, largest first. */
  categories: { name: string; color_hex: string; total: number }[];
}

/** `percent`: the formula is a share already, like savings / expenses. */
export type KpiFormat = 'money' | 'pct_of_income' | 'percent';

export interface KpiDefinition {
  id: number;
  name: string;
  formula: string;
  format: KpiFormat;
  description: string | null;
}

export interface KpiResult {
  value: number | null;
  error: string | null;
}

export type KpiValue = KpiDefinition & KpiResult;

export interface KpiPreview {
  is_share: boolean;
  this_month: KpiResult;
  last_month: KpiResult;
}

export interface KpiVariable {
  name: string;
  label: string;
  kind: 'total' | 'group';
  hint: string;
}

/** A name kept by bulk rename (backend/app/money/renames.py): later rows named
 *  like `example` (other numbers, dates or months) get `description`. */
export interface RenameRule {
  id: number;
  example: string;
  description: string;
}
