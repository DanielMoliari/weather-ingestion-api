import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type LocationCreate } from './client'

const MINUTE = 60_000

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: async () => unwrap(await api.GET('/health/ready')),
    staleTime: 5 * MINUTE,
  })
}

export function useOverview() {
  return useQuery({
    queryKey: ['overview'],
    queryFn: async () => unwrap(await api.GET('/api/v1/overview')).items,
    staleTime: MINUTE,
    refetchInterval: 2 * MINUTE,
  })
}

export function useForecast(locationId: number | undefined) {
  return useQuery({
    queryKey: ['forecast', locationId],
    enabled: locationId !== undefined,
    staleTime: 5 * MINUTE,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/locations/{location_id}/forecast', {
          params: { path: { location_id: locationId ?? 0 } },
        }),
      ).items,
  })
}

export function useDaily(locationId: number | undefined) {
  return useQuery({
    queryKey: ['daily', locationId],
    enabled: locationId !== undefined,
    staleTime: 5 * MINUTE,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/locations/{location_id}/weather/daily', {
          params: { path: { location_id: locationId ?? 0 } },
        }),
      ),
  })
}

export function useCreateLocation(onCreated: (id: number) => void) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: LocationCreate) =>
      unwrap(await api.POST('/api/v1/locations', { body })),
    onSuccess: async (location) => {
      await queryClient.invalidateQueries({ queryKey: ['overview'] })
      onCreated(location.id)
    },
  })
}

export function useIngestNow(locationId: number | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/ingestions', {
          body: { location_ids: locationId === undefined ? null : [locationId] },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries(),
  })
}
