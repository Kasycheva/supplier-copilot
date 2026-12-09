import { describe, expect, it } from 'vitest'
import { dictionaries, money, translate } from '../i18n'
import { href, parseRoute } from '../router'

describe('переклади', () => {
  it('в українського й англійського однаковий набір ключів і немає порожніх рядків', () => {
    const uk = Object.keys(dictionaries.uk).sort()
    const en = Object.keys(dictionaries.en).sort()
    expect(en).toEqual(uk)
    for (const lang of ['uk', 'en'] as const) for (const v of Object.values(dictionaries[lang])) expect(v.trim()).not.toBe('')
  })

  it('підставляє значення в шаблон', () => {
    expect(translate('uk', 'overview.findingsNote', { n: 18, total: 466 })).toBe('у 18 з 466 накладних')
    expect(translate('en', 'overview.findingsNote', { n: 18, total: 466 })).toBe('in 18 of 466 invoices')
  })

  it('гроші: український та англійський формат', () => {
    expect(money('30060.20', 'uk').replace(/\s/g, ' ')).toBe('30 060,20 грн')
    expect(money('30060.20', 'en')).toBe('UAH 30,060.20')
  })
})

describe('навигация', () => {
  it('розбирає адресу після #', () => {
    expect(parseRoute('#/invoices/42')).toMatchObject({ page: 'invoices', id: '42' })
    expect(parseRoute('#/analytics?product=BUTTER').params.get('product')).toBe('BUTTER')
    expect(parseRoute('').page).toBe('overview')
    expect(parseRoute('#/unknown').page).toBe('overview')
  })

  it('строит адрес', () => {
    expect(href('invoices', 7)).toBe('#/invoices/7')
    expect(href('contracts', null, { supplier: 'VF' })).toBe('#/contracts?supplier=VF')
  })
})
