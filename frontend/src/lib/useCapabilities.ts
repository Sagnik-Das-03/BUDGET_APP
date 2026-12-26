import { useQuery } from '@tanstack/react-query';
import { api } from './api';
import type { Feature } from './types';

// One frontend build serves both the desktop app and the phone's read-only
// server (android/app/src/main/python/server.py). This is the single source
// of truth for what the one we're talking to offers: `readOnly` for editing,
// `has(feature)` for everything switched in backend/app/core/features.yaml.
// /api/capabilities answers before a login too, so the login screen can ask.
/** Shown where the AI would be while no model is installed. */
export const AI_OFF_NOTE = 'AI is off: no AI model is installed yet. Install one on the Admin page (log in as admin).';

export function useCapabilities() {
  const config = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, staleTime: Infinity });
  const aiOn = config.data?.features.ai ?? false;
  // The runtime and at least one model (backend/app/llm/router.py, `available`).
  const llm = useQuery({ queryKey: ['llmStatus'], queryFn: api.llmStatus, staleTime: 5 * 60 * 1000, retry: false, enabled: aiOn });
  return {
    /** hidden: no AI here at all (the phone). off: shown greyed out with AI_OFF_NOTE. */
    ai: (!aiOn ? 'hidden' : llm.data?.available ? 'ready' : 'off') as 'hidden' | 'off' | 'ready',
    readOnly: config.data?.read_only ?? false,
    canClose: config.data?.can_close ?? false,
    has: (feature: Feature) => config.data?.features[feature] ?? false,
  };
}
