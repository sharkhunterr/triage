import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { api, type Schemas } from './client'
import type { PathMapping } from './settings'

export type PlexLibrary = Schemas['PlexLibraryOut']
export type PathPreview = Schemas['PreviewOut']
export type SonarrRootFolder = Schemas['SonarrRootFolderOut']
export type MatchWebhookSecret = Schemas['MatchWebhookSecret']

/** The movie and show libraries of the saved Plex, and which ones the match check reads. */
export const usePlexLibraries = (enabled: boolean) =>
  useQuery({
    queryKey: ['plex-libraries'],
    queryFn: () => api<PlexLibrary[]>('/plex/libraries'),
    enabled,
    retry: false,
  })

export const useSonarrRootFolders = (enabled: boolean) =>
  useQuery({
    queryKey: ['sonarr-root-folders'],
    queryFn: () => api<SonarrRootFolder[]>('/sonarr/root-folders'),
    enabled,
    retry: false,
  })

/** One Radarr or Sonarr folder translated with the mappings being edited, and the Plex item there. */
export const usePathPreview = (manager: 'radarr' | 'sonarr', mappings: PathMapping[], enabled: boolean) =>
  useQuery({
    queryKey: ['path-preview', manager, mappings],
    queryFn: () =>
      api<PathPreview>('/plex/path-preview', {
        method: 'POST',
        body: { manager, path_mappings: mappings },
      }),
    enabled,
    retry: false,
    staleTime: 30_000,
  })

export function useRegenerateMatchWebhookSecret() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api<MatchWebhookSecret>('/settings/match-webhook-secret', { method: 'POST' }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['settings'] }),
  })
}

// ---------------------------------------------------------------------- the Plex tab
export type CheckSummary = Schemas['CheckSummary']
export type CheckDetail = Schemas['CheckDetail']
export type CheckSides = Schemas['SidesOut']
export type CheckSide = Schemas['SideOut']
export type CheckRequestSide = Schemas['RequestSideOut']
export type ChecksPage = Schemas['ChecksPage']
export type PlexSummary = Schemas['PlexSummary']
export type PlexStats = Schemas['PlexStats']
export type Outcome = (typeof OUTCOMES)[number]

/** Every outcome, problems first — the order of the list and of the filter. */
export const OUTCOMES = [
  'wrong_match',
  'unmatched',
  'merged',
  'split',
  'request_mismatch',
  'folder_not_found',
  'cannot_verify',
] as const

export type CheckFilters = { outcome?: string; kind?: 'movie' | 'series'; state?: string; scan?: number }

export const usePlexSummary = () =>
  useQuery({
    queryKey: ['plex-summary'],
    queryFn: () => api<PlexSummary>('/plex/summary'),
    refetchInterval: 30_000,
  })

export const usePlexStats = (enabled = true) =>
  useQuery({
    queryKey: ['plex-stats'],
    queryFn: () => api<PlexStats>('/plex/stats'),
    refetchInterval: 60_000,
    enabled,
  })

export const usePlexChecks = (filters: CheckFilters, page: number, size: number) =>
  useQuery({
    queryKey: ['plex-checks', filters, page, size],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), size: String(size) })
      if (filters.outcome) params.set('outcome', filters.outcome)
      if (filters.kind) params.set('kind', filters.kind)
      if (filters.state) params.set('state', filters.state)
      if (filters.scan) params.set('scan', String(filters.scan))
      return api<ChecksPage>(`/plex/checks?${params}`)
    },
    placeholderData: keepPreviousData,
    refetchInterval: 15_000,
  })

export const usePlexCheck = (id: number | null) =>
  useQuery({
    queryKey: ['plex-check', id],
    queryFn: () => api<CheckDetail>(`/plex/checks/${id}`),
    enabled: id !== null,
  })

function useRefreshChecks() {
  const client = useQueryClient()
  return () =>
    Promise.all(
      ['plex-checks', 'plex-check', 'plex-summary', 'plex-stats', 'plex-corrections', 'plex-scans'].map(
        (key) => client.invalidateQueries({ queryKey: [key] }),
      ),
    )
}

export function useRecheck() {
  const refresh = useRefreshChecks()
  return useMutation({
    mutationFn: (id: number) => api<{ queued: boolean }>(`/plex/checks/${id}/recheck`, { method: 'POST' }),
    // the check runs in the background: look again in a few seconds
    onSuccess: () => {
      setTimeout(refresh, 3_000)
      return refresh()
    },
  })
}

/** The owner says Radarr/Sonarr holds the wrong title (#43): Triage never writes there, the problem
 * leaves the list marked to fix in Radarr/Sonarr. */
export function useManagerWrong() {
  const refresh = useRefreshChecks()
  return useMutation({
    mutationFn: (id: number) => api<CheckSummary>(`/plex/checks/${id}/manager-wrong`, { method: 'POST' }),
    onSuccess: () => refresh(),
  })
}

export function useIgnore() {
  const refresh = useRefreshChecks()
  return useMutation({
    mutationFn: (id: number) => api<CheckSummary>(`/plex/checks/${id}/ignore`, { method: 'POST' }),
    onSuccess: () => refresh(),
  })
}

// ---------------------------------------------------------------------- corrections (US2, US4)
export type Candidate = Schemas['CandidateOut']
export type CorrectionRow = Schemas['CorrectionRow']
export type CorrectionsPage = Schemas['CorrectionsPage']

export const useCandidates = (id: number | null, enabled: boolean) =>
  useQuery({
    queryKey: ['plex-candidates', id],
    queryFn: () => api<Candidate[]>(`/plex/checks/${id}/candidates`),
    enabled: enabled && id !== null,
    retry: false,
  })

/** The correction runs in the background: the lists are read again a few times while it settles. */
function useAfterWork() {
  const refresh = useRefreshChecks()
  return () => {
    for (const delay of [2_000, 5_000, 12_000]) setTimeout(refresh, delay)
    return refresh()
  }
}

export function useFix() {
  const after = useAfterWork()
  return useMutation({
    mutationFn: ({ id, candidate }: { id: number; candidate?: string }) =>
      api<{ queued: boolean }>(`/plex/checks/${id}/fix`, {
        method: 'POST',
        body: candidate ? { candidate_guid: candidate } : {},
      }),
    onSuccess: () => after(),
  })
}

/** Split in Plex an item that merged two titles (#43): checked and undoable like a correction. */
export function useSplit() {
  const after = useAfterWork()
  return useMutation({
    mutationFn: (id: number) => api<{ queued: boolean }>(`/plex/checks/${id}/split`, { method: 'POST' }),
    onSuccess: () => after(),
  })
}

/** Both apps hold a wrong title (#46): Plex takes the one found on TMDB, Radarr is left to fix. */
export function useDefine() {
  const after = useAfterWork()
  return useMutation({
    mutationFn: ({ id, tmdbId }: { id: number; tmdbId: number }) =>
      api<{ queued: boolean }>(`/plex/checks/${id}/define`, { method: 'POST', body: { tmdb_id: tmdbId } }),
    onSuccess: () => after(),
  })
}

/** Radarr holds the wrong title (#49): replaced by the right one on the same folder, files kept. */
export function useReplaceInRadarr() {
  const after = useAfterWork()
  return useMutation({
    mutationFn: ({ id, tmdbId }: { id: number; tmdbId?: number }) =>
      api<{ queued: boolean }>(`/plex/checks/${id}/replace-in-radarr`, {
        method: 'POST',
        body: tmdbId ? { tmdb_id: tmdbId } : {},
      }),
    onSuccess: () => after(),
  })
}

export function useUndoReplacement() {
  const after = useAfterWork()
  return useMutation({
    mutationFn: (id: number) =>
      api<{ queued: boolean }>(`/radarr/replacements/${id}/undo`, { method: 'POST' }),
    onSuccess: () => after(),
  })
}

export function useUndoCorrection() {
  const after = useAfterWork()
  return useMutation({
    mutationFn: (id: number) => api<{ queued: boolean }>(`/plex/corrections/${id}/undo`, { method: 'POST' }),
    onSuccess: () => after(),
  })
}

export function useCorrectionPages(q: string | undefined, enabled: boolean) {
  return useInfiniteQuery({
    queryKey: ['plex-corrections', q],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams()
      if (q) params.set('q', q)
      if (pageParam) params.set('cursor', String(pageParam))
      return api<CorrectionsPage>(`/plex/corrections?${params}`)
    },
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled,
  })
}

// ---------------------------------------------------------------------- scans (US3) and tips (US6)
export type MatchScan = Schemas['MatchScanOut']
export type NamingTip = Schemas['NamingTipOut']

export const useMatchScans = () =>
  useQuery({
    queryKey: ['plex-scans'],
    queryFn: () => api<MatchScan[]>('/plex/scans'),
    refetchInterval: (query) => (query.state.data?.some((s) => s.state === 'running') ? 2_000 : 15_000),
  })

export const useNamingTips = () =>
  useQuery({ queryKey: ['plex-tips'], queryFn: () => api<NamingTip[]>('/plex/tips'), retry: false })

export function useStartMatchScan() {
  const refresh = useRefreshChecks()
  return useMutation({
    mutationFn: (body: { manager: 'radarr' | 'sonarr'; root_folder_path: string }) =>
      api<MatchScan>('/plex/scans', { method: 'POST', body }),
    onSuccess: () => refresh(),
  })
}

export function useScanAction() {
  const after = useAfterWork()
  return useMutation({
    mutationFn: ({ id, action }: { id: number; action: 'cancel' | 'fix-certain' | 'delete' }) =>
      action === 'delete'
        ? api<unknown>(`/plex/scans/${id}`, { method: 'DELETE' })
        : api<unknown>(`/plex/scans/${id}/${action}`, { method: 'POST' }),
    onSuccess: () => after(),
  })
}

/** Both sides of a check read afresh (posters, overviews, runtimes) and which side is wrong (#38). */
export const useCheckSides = (id: number | null) =>
  useQuery({
    queryKey: ['plex-check-sides', id],
    queryFn: () => api<CheckSides>(`/plex/checks/${id}/sides`),
    enabled: id !== null,
    retry: false,
    staleTime: 60_000,
  })
