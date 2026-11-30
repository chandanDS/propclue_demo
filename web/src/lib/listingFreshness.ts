// Public listing data stays fresh while a buyer keeps a page open, and on returning to it.
export const LIVE_LISTINGS = {
  staleTime: 0,
  refetchInterval: 30_000,
  refetchOnWindowFocus: true,
  refetchOnMount: "always" as const,
};
