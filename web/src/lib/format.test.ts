import { describe, expect, it } from 'vitest'
import {
  aqiLevel,
  formatDay,
  formatTime,
  formatWeekdayHour,
  iconUrl,
  parseLocationInput,
  pollutantLevel,
  relativeTime,
  skyPhase,
  windDirection,
} from './format'

describe('horário local da cidade', () => {
  it('aplica o deslocamento de fuso da OpenWeather', () => {
    expect(formatTime('2026-12-20T02:30:00Z', -10800)).toBe('23:30')
    expect(formatWeekdayHour('2026-12-20T02:30:00Z', -10800)).toBe('sáb 23h')
  })

  it('mostra a data do resumo diário sem mudar de dia por causa do fuso do navegador', () => {
    expect(formatDay('2026-12-19')).toBe('sáb, 19/12')
  })
})

describe('tempo relativo', () => {
  const now = new Date('2026-12-20T12:00:00Z')
  it.each([
    ['2026-12-20T11:59:30Z', 'agora'],
    ['2026-12-20T11:52:00Z', 'há 8 min'],
    ['2026-12-20T09:00:00Z', 'há 3 h'],
    ['2026-12-18T12:00:00Z', 'há 2 d'],
  ])('%s → %s', (value, expected) => {
    expect(relativeTime(value, now)).toBe(expected)
  })
})

describe('vento', () => {
  it.each([
    [0, 'N'],
    [44, 'NE'],
    [90, 'L'],
    [225, 'SO'],
    [359, 'N'],
    [-90, 'O'],
  ])('%i° → %s', (degrees, expected) => {
    expect(windDirection(degrees)).toBe(expected)
  })
})

describe('qualidade do ar', () => {
  it('usa a escala de 1 a 5 da OpenWeather e tolera o AQI em float', () => {
    expect(aqiLevel(1).label).toBe('Boa')
    expect(aqiLevel(3.0).label).toBe('Moderada')
    expect(aqiLevel(9).label).toBe('Muito ruim')
  })

  it('classifica cada poluente pelas faixas da documentação', () => {
    const pm25 = [10, 25, 50, 75]
    expect(pollutantLevel(pm25, 9.9)).toBe(1)
    expect(pollutantLevel(pm25, 10)).toBe(2)
    expect(pollutantLevel(pm25, 74.9)).toBe(4)
    expect(pollutantLevel(pm25, 75)).toBe(5)
  })
})

describe('fase do céu', () => {
  const sunrise = '2026-12-20T08:15:00Z'
  const sunset = '2026-12-20T21:45:00Z'
  it.each([
    ['2026-12-20T08:30:00Z', 'dawn'],
    ['2026-12-20T15:00:00Z', 'day'],
    ['2026-12-20T21:30:00Z', 'dusk'],
    ['2026-12-21T02:00:00Z', 'night'],
    ['2026-12-21T15:00:00Z', 'day'],
  ])('%s → %s', (now, expected) => {
    expect(skyPhase(new Date(now), sunrise, sunset)).toBe(expected)
  })

  it('sem nascer e pôr do sol, assume dia', () => {
    expect(skyPhase(new Date(), null, null)).toBe('day')
  })
})

describe('campo de cadastro', () => {
  it.each([
    ['Curitiba,BR', { city: 'Curitiba,BR' }],
    ['  Recife  ', { city: 'Recife' }],
    ['-23.55, -46.63', { latitude: -23.55, longitude: -46.63 }],
    ['-22.9 -43.2', { latitude: -22.9, longitude: -43.2 }],
    ['95, 10', null],
    ['a', null],
  ])('%j', (text, expected) => {
    expect(parseLocationInput(text)).toEqual(expected)
  })
})

describe('ícones', () => {
  it('usa o código de ícone da OpenWeather e cai no ícone neutro', () => {
    expect(iconUrl('10d', true)).toBe('/meteocons/anim/10d.svg')
    expect(iconUrl('xx', false)).toBe('/meteocons/static/na.svg')
  })
})
