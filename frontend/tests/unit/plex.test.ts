import { OUTCOMES } from '../../src/api/plex'
import { outcomeTone, titled, webLink } from '../../src/features/plex/parts'
import en from '../../src/i18n/en.json'
import fr from '../../src/i18n/fr.json'

// Every outcome the Plex tab can show has its name and its plain-words explanation, in both languages.
test('each outcome is named and explained in English and French', () => {
  for (const messages of [en, fr] as Record<string, string>[]) {
    for (const outcome of [...OUTCOMES, 'correct']) {
      expect(messages[`plex.outcome.${outcome}`], outcome).toBeTruthy()
      expect(messages[`plex.explain.${outcome}`], outcome).toBeTruthy()
    }
    for (const outcome of OUTCOMES.filter((o) => o !== 'request_mismatch')) {
      expect(messages[`plex.row.${outcome}`], outcome).toBeTruthy()
    }
  }
})

test('problems stand out, pending items do not', () => {
  expect(outcomeTone('wrong_match')).toBe('danger')
  expect(outcomeTone('waiting')).toBe('info')
  expect(outcomeTone('correct')).toBe('success')
  expect(outcomeTone('unknown')).toBe('neutral')
})

test('a title shows its year when known', () => {
  expect(titled('Dune', 2021)).toBe('Dune (2021)')
  expect(titled('Dune', null)).toBe('Dune')
  expect(titled(null, 2021)).toBe('—')
})

test('only web addresses become Plex links', () => {
  expect(webLink('http://plex.lan:32400/web')).toBe('http://plex.lan:32400/web')
  expect(webLink('javascript:alert(1)')).toBeNull()
  expect(webLink(null)).toBeNull()
})

describe('frame times', () => {
  it('reads like a player', async () => {
    const { clock } = await import('../../src/features/media/TitleMedia')
    expect(clock(65)).toBe('1:05')
    expect(clock(3750)).toBe('1:02:30')
    expect(clock(0)).toBe('0:00')
  })
})
