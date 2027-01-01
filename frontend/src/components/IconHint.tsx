import type { ComponentProps, ReactElement } from 'react';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';

/** The app's own label under an icon button, on hover and on keyboard focus,
 *  in place of the browser's slow grey title. What a drawer's or menu's
 *  trigger passes down (asChild) goes on through to the button itself. */
export function IconHint({ label, children, ...passed }: { label: string; children: ReactElement } & ComponentProps<typeof TooltipTrigger>) {
  return (
    <Tooltip>
      <TooltipTrigger asChild {...passed}>{children}</TooltipTrigger>
      <TooltipContent side="bottom" align="end">{label}</TooltipContent>
    </Tooltip>
  );
}
