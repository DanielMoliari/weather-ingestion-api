const CONDITIONS: Record<string, { label: string; icon: string }> = {
  Clear: { label: 'Céu limpo', icon: '01d' },
  Clouds: { label: 'Nublado', icon: '03d' },
  Rain: { label: 'Chuva', icon: '10d' },
  Drizzle: { label: 'Garoa', icon: '09d' },
  Thunderstorm: { label: 'Tempestade', icon: '11d' },
  Snow: { label: 'Neve', icon: '13d' },
}

const HAZE = { label: 'Névoa', icon: '50d' }

export function condition(main: string) {
  return CONDITIONS[main] ?? HAZE
}
