// The app's Select (Radix) needs a real browser's pointer events. Tests swap
// it for a plain <select> with the same label and options:
//   vi.mock('@/components/ui/select', () => import('./nativeSelect'));
// then fireEvent.change(screen.getByLabelText('…'), { target: { value: 'Food' } }).
import { Children, isValidElement, type ReactElement, type ReactNode } from 'react';

type Props = { children?: ReactNode; value?: string; id?: string; 'aria-label'?: string; disabled?: boolean };
type Found = { id?: string; label?: string; options: { value: string; text: ReactNode }[] };

function walk(node: ReactNode, found: Found) {
  Children.forEach(node, (child) => {
    if (!isValidElement(child)) return;
    const el = child as ReactElement<Props>;
    if (el.type === SelectTrigger) { found.label = el.props['aria-label']; found.id = el.props.id; }
    if (el.type === SelectItem) { found.options.push({ value: el.props.value ?? '', text: el.props.children }); return; }
    walk(el.props.children, found);
  });
}

export function Select({ value, onValueChange, children, disabled }: Props & { onValueChange?: (v: string) => void }) {
  const found: Found = { options: [] };
  walk(children, found);
  return (
    <select id={found.id} aria-label={found.label} value={value ?? ''} disabled={disabled} onChange={(e) => onValueChange?.(e.target.value)}>
      {!found.options.some((o) => o.value === (value ?? '')) && <option value={value ?? ''} />}
      {found.options.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
    </select>
  );
}
export function SelectTrigger(): null { return null; }
export function SelectValue(): null { return null; }
export function SelectContent({ children }: Props) { return <>{children}</>; }
export function SelectItem({ children }: Props) { return <>{children}</>; }
export function SelectGroup({ children }: Props) { return <>{children}</>; }
export function SelectLabel({ children }: Props) { return <>{children}</>; }
export function SelectSeparator() { return null; }
export function SelectScrollUpButton() { return null; }
export function SelectScrollDownButton() { return null; }
