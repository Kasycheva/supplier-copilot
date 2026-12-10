import type { Key } from './i18n'

/** Назва виду розбіжності мовою інтерфейсу (невідомий вид — як є). */
export function kindLabel(t: (k: Key) => string, kind: string): string {
  const key = `kind.${kind}` as Key
  const text = t(key)
  return text === key ? kind : text
}

/** «ТОВ «Вершкова Ферма»» → «Вершкова Ферма»: у таблицях юридична форма не потрібна. */
export function shortName(name: string): string {
  return name
    .replace(/^(ТОВ|ФОП|ПП|АТ|LLC|Ltd\.?)\s+/u, '')
    .replace(/^[«"](.*)[»"]$/u, '$1')
    .replace(/,?\s+(Co\.\s+)?(Ltd\.?|Limited|LLC|Inc\.?)$/iu, '')
}
