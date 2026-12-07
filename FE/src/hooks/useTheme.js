import { useState, useEffect } from "react";

const STORAGE_KEY = "memvid-theme";
const THEME_EVENT = "studymap:theme";

/**
 * useTheme — toggle dark/light mode.
 * - Đọc preference từ localStorage (persist qua reload)
 * - Fallback về system preference (prefers-color-scheme)
 * - Toggle class "dark" trên <html> element
 */
export function useTheme() {
  const [isDark, setIsDark] = useState(() => {
    // 1. Check localStorage first
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "dark") return true;
      if (saved === "light") return false;
    } catch {}
    // 2. Fallback: system preference
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
  });

  // Apply class to <html> whenever isDark changes
  useEffect(() => {
    const html = document.documentElement;
    if (isDark) {
      html.classList.add("dark");
    } else {
      html.classList.remove("dark");
    }
    // Persist preference, then tell the other instances
    try {
      const value = isDark ? "dark" : "light";
      if (localStorage.getItem(STORAGE_KEY) !== value) {
        localStorage.setItem(STORAGE_KEY, value);
        window.dispatchEvent(new Event(THEME_EVENT));
      }
    } catch {}
  }, [isDark]);

  // V93-F4: every useTheme() instance (header toggle, account page Appearance) shows the same
  // theme: a change is announced and the others re-read the stored choice.
  useEffect(() => {
    const sync = () => {
      try {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved === "dark" || saved === "light") setIsDark(saved === "dark");
      } catch { /* storage blocked: keep this instance as it is */ }
    };
    window.addEventListener(THEME_EVENT, sync);
    return () => window.removeEventListener(THEME_EVENT, sync);
  }, []);

  const toggleTheme = () => setIsDark((prev) => !prev);
  const setLight = () => setIsDark(false);
  const setDark  = () => setIsDark(true);

  return { isDark, toggleTheme, setLight, setDark };
}
