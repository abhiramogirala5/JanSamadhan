import { useTranslation } from 'react-i18next';
import i18n from './i18n';

// Static UI copy is indexed by its English source. Keep complaint content untouched.
export const useLocale = () => useTranslation().i18n.resolvedLanguage || 'en';
export const dateLocale = () => (i18n.resolvedLanguage || 'en') + '-IN';
export function tr(text) {
  if (!text || !i18n.resolvedLanguage || i18n.resolvedLanguage === 'en') return text;
  return i18n.getResource(i18n.resolvedLanguage, 'translation', ['ui', text]) || text;
}

export const categoryLabel = value => tr(value?.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()));
