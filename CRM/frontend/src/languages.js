export const LANG_LABELS = {
  en: 'English', hi: 'हिंदी', te: 'తెలుగు', ta: 'தமிழ்', mr: 'मराठी',
  kn: 'ಕನ್ನಡ', gu: 'ગુજરાતી', bn: 'বাংলা', pa: 'ਪੰਜਾਬੀ', ml: 'മലയാളം', ur: 'اردو'
};
export const LANG_OPTIONS = Object.entries(LANG_LABELS).map(([code, full]) => ({
  code, full, label: code.toUpperCase()
}));
export const LANG_CODES = Object.fromEntries(LANG_OPTIONS.map(({ code }) => [code, code + '-IN']));
export const CATEGORIES = ['roads', 'water_supply', 'electricity', 'waste_management', 'drainage',
  'infrastructure', 'parks', 'health', 'education', 'public_services', 'law_enforcement', 'street_lights', 'noise_pollution', 'other'];
