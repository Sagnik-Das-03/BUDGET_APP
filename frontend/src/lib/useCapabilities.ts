import { useQuery } from '@tanstack/react-query';
import { api } from './api';
import type { Feature } from './types';

// One frontend build serves both the desktop app and the phone's read-only
// server (android/app/src/main/python/server.py). This is the single source
// of truth for what the one we're talking to offers: `readOnly` for editing,
// `has(feature)` for everything switched in backend/app/core/features.yaml.
// /api/capabilities answers before a login too, so the login screen can ask.
/** Shown where an AI feature would be while no model is set for it. */
export const AI_OFF_NOTE = 'This needs an AI model: log in as admin, add one on the Admin page and choose it for this feature.';

/** The AI's tasks (backend/app/llm/config.py, TASKS): each feature needs its task's model.
 *  query_parse: Ask, AI search, Quick add. summarize: AI Explain. train: AI training (Ask's model until it has its own). */
export type AiTask = 'autocomplete' | 'categorize' | 'query_parse' | 'summarize' | 'train';

export function useCapabilities() {
  const config = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, staleTime: Infinity });
  const aiOn = config.data?.features.ai ?? false;
  // Which tasks have a model set on the Admin page (backend/app/api/llm.py, llm_status).
  const llm = useQuery({ queryKey: ['llmStatus'], queryFn: api.llmStatus, staleTime: 5 * 60 * 1000, retry: false, enabled: aiOn });
  return {
    /** hidden: no AI here at all (the phone). off: no model set for the task, so the
     *  feature shows greyed out with AI_OFF_NOTE. ready: on. */
    aiFor: (task: AiTask): 'hidden' | 'off' | 'ready' => (!aiOn ? 'hidden' : llm.data?.models[task] ? 'ready' : 'off'),
    readOnly: config.data?.read_only ?? false,
    canClose: config.data?.can_close ?? false,
    /** The computer the app runs on (not another device on the Wi-Fi, not the phone). */
    thisComputer: config.data?.here ?? false,
    has: (feature: Feature) => config.data?.features[feature] ?? false,
  };
}
