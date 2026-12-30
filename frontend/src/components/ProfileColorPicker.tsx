import { useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { ColorSwatchInput } from './ColorSwatchInput';

/** A profile's colour on its card and in the charts (Settings > My profiles).
 *  The picker reports every step of a drag; this saves once it stops. */
export function ProfileColorPicker({ profile, picked, shown }: { profile: string; picked?: string | null; shown: string }) {
  const queryClient = useQueryClient();
  const [value, setValue] = useState(shown);
  const timer = useRef<number | undefined>(undefined);
  const [was, setWas] = useState(shown);
  if (was !== shown) {  // saved, or changed elsewhere
    setWas(shown);
    setValue(shown);
  }
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const save = useMutation({
    mutationFn: (color: string | null) => api.setProfileColor(profile, color),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['accountMe'] });
      queryClient.invalidateQueries({ queryKey: ['accountView'] });
    },
  });
  return (
    <ColorSwatchInput
      size="sm" value={value} title={`Colour of ${profile}`}
      onChange={(color) => {
        setValue(color);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => save.mutate(color), 500);
      }}
      footer={(
        <button type="button" disabled={!picked || save.isPending}
          onClick={() => { window.clearTimeout(timer.current); save.mutate(null); }}
          className="w-full rounded px-2 py-1 text-left text-xs text-muted-foreground hover:bg-muted disabled:opacity-50">
          {picked ? 'Automatic colour' : 'Automatic colour (now)'}
        </button>
      )}
    />
  );
}
