import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from './api';

/** "Add" on an expected payment (Recurring, Needs attention): saves a copy of
 *  its last one, dated today, then everything that counts it is fetched again. */
export function useAddExpected() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (key: string) => api.addRecurring(key),
    onSuccess: () => queryClient.invalidateQueries(),
  });
}
