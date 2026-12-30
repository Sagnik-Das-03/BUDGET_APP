import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from './api';
import type { TransferSuggestion } from './types';
import { useUndo } from './undoContext';

/** Yes (mark it a transfer, with an undo) or No (don't suggest it again)
 *  to one suggested pair: the Dashboard's list and the Import page. */
export function useAnswerTransfer() {
  const qc = useQueryClient();
  const offerUndo = useUndo();
  return useMutation({
    mutationFn: ({ s, yes }: { s: TransferSuggestion; yes: boolean }) => {
      const body = { transaction_id: s.transaction.transaction_id, other_profile: s.other_profile, other_transaction_id: s.other.transaction_id };
      return yes ? api.markTransfer(body) : api.dismissTransfer(body);
    },
    onSettled: () => qc.invalidateQueries(),  // every total changes
    onSuccess: (_r, { s, yes }) => {
      if (yes) offerUndo(`Marked "${s.transaction.description}" as transfer with ${s.other_profile}`,
        () => api.unmarkTransfer(s.transaction.transaction_id).then(() => qc.invalidateQueries()));
    },
  });
}
