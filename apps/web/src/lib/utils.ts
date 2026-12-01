import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}


/** Resolve a color design token (see index.css) for libraries that need a literal color. */
export function tokenColor(name: string, alpha = 1): string {
  const channels =
    typeof window === 'undefined'
      ? ''
      : getComputedStyle(document.documentElement).getPropertyValue(`--color-${name}`).trim();
  return channels ? `rgb(${channels} / ${alpha})` : 'currentColor';
}
