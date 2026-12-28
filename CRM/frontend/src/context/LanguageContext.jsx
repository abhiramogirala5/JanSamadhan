import { LANG_CODES } from '../languages';
import React, { createContext, useContext, useEffect } from 'react';
import { useTranslation } from 'react-i18next';

const LanguageContext = createContext({ activeLang: 'en-IN', setActiveLang: () => {} });

export function LanguageProvider({ children }) {
  const { i18n } = useTranslation();
  const activeLang = LANG_CODES[i18n.resolvedLanguage] || 'en-IN';
  const setActiveLang = value => {
    const code = value.split('-')[0];
    if (LANG_CODES[code]) i18n.changeLanguage(code);
  };
  useEffect(() => {
    document.documentElement.lang = activeLang;
    document.documentElement.dir = activeLang === 'ur-IN' ? 'rtl' : 'ltr';
  }, [activeLang]);

  return (
    <LanguageContext.Provider value={{ activeLang, setActiveLang }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  return useContext(LanguageContext);
}
