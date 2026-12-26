import { useQuery } from '@tanstack/react-query';
import { api } from './api';
import type { Feature } from './types';

// One frontend build serves both the desktop app and the phone's read-only
// server (android/app/src/main/python/server.py). This is the single source
// of truth for what the one we're talking to offers: `readOnly` for editing,
// `has(feature)` for everything switched in backend/app/core/features.yaml.
// /api/capabilities answers before a login too, so the login screen can ask.
export function useCapabilities() {
  const config = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, staleTime: Infinity });
  return {
    readOnly: config.data?.read_only ?? false,
    canClose: config.data?.can_close ?? false,
    has: (feature: Feature) => config.data?.features[feature] ?? false,
  };
}
