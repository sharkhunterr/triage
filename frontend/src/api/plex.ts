import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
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
