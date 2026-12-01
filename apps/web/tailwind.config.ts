import type { Config } from 'tailwindcss';

// Every color maps to a design token in src/index.css. Tailwind's default palette is
// replaced (not extended) so stray `blue-500`-style classes cannot creep back in.
const token = (name: string) => `rgb(var(--color-${name}) / <alpha-value>)`;

const config: Config = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      black: '#000',
      bg: token('bg'),
      panel: token('panel'),
      card: token('card'),
      'card-hover': token('card-hover'),
      line: token('line'),
      fg: token('fg'),
      muted: token('muted'),
      accent: token('accent'),
      'accent-strong': token('accent-strong'),
      'on-accent': token('on-accent'),
      success: token('success'),
      warning: token('warning'),
      danger: token('danger'),
    },
    extend: {
      fontFamily: {
        sans: ['var(--font-sans)'],
        mono: ['var(--font-mono)'],
      },
      borderRadius: {
        sm: 'var(--radius-sm)',
        DEFAULT: 'var(--radius-sm)',
        md: 'var(--radius-md)',
        lg: 'var(--radius-lg)',
      },
    },
  },
  plugins: [],
};

export default config;
