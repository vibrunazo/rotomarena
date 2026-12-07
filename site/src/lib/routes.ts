// Every internal link goes through here. Moving the Pokémon pages under a game prefix later (a multi-game site)
// means changing these paths, moving the page files, and adding redirects in site/public/_redirects.
export const routes = {
  home: '/',
  // A benchmark's current leaderboard is its page (data.boardHref); this is for archived versions
  board: (id: string) => `/leaderboard/${id}/`,
  benchmarks: '/benchmarks/',
  archive: '/benchmarks/archive/',
  bench: (id: string) => `/benchmarks/${id}/`,
  matches: '/matches/',
  teams: '/teams/',
  retracted: '/retracted/',
  paper: '/paper/',
  // the exact rules and settings of each version (the main board's at /methods/)
  methods: '/methods/',
  methodsFor: (boardId: string) => `/methods/${boardId}/`,
  citation: '/paper/#citation',
  faq: '/faq/',
  submit: '/submit/',
  changelog: '/changelog/',
  credits: '/credits/',
  model: (configId: string) => `/models/${configId}/`,
  match: (slug: string) => `/matches/${slug}/`,
  retractedMatch: (slug: string) => `/retracted/${slug}/`,
};
