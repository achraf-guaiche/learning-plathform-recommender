import type { QueryClient } from '@tanstack/react-query'

export const SUGGESTIONS = 'suggestions'

/** After a choice that changes them. The list on screen stays: it must not move under a finger. */
export function suggestionsChanged(client: QueryClient) {
  void client.invalidateQueries({ queryKey: [SUGGESTIONS], refetchType: 'none' })
}

/** Lists made from something that is no longer true, or was just deleted. */
export function forgetSuggestions(client: QueryClient) {
  client.removeQueries({ queryKey: [SUGGESTIONS] })
}
