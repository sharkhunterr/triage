import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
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
export type ChecksPage = Schemas['ChecksPage']
export type PlexSummary = Schemas['PlexSummary']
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
  'not_in_plex',
  'waiting',
] as const

export type CheckFilters = { outcome?: string; kind?: 'movie' | 'series'; state?: string }

export const usePlexSummary = () =>
  useQuery({
    queryKey: ['plex-summary'],
    queryFn: () => api<PlexSummary>('/plex/summary'),
    refetchInterval: 30_000,
  })

export const usePlexChecks = (filters: CheckFilters, page: number, size: number) =>
  useQuery({
    queryKey: ['plex-checks', filters, page, size],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), size: String(size) })
      if (filters.outcome) params.set('outcome', filters.outcome)
      if (filters.kind) params.set('kind', filters.kind)
      if (filters.state) params.set('state', filters.state)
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
      ['plex-checks', 'plex-check', 'plex-summary'].map((key) =>
        client.invalidateQueries({ queryKey: [key] }),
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

export function useIgnore() {
  const refresh = useRefreshChecks()
  return useMutation({
    mutationFn: (id: number) => api<CheckSummary>(`/plex/checks/${id}/ignore`, { method: 'POST' }),
    onSuccess: () => refresh(),
  })
}
