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
      'line-strong': token('line-strong'),
      fg: token('fg'),
      muted: token('muted'),
      subtle: token('subtle'),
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
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },
      borderRadius: {
        sm: 'var(--radius-sm)',
        DEFAULT: 'var(--radius-sm)',
        md: 'var(--radius-md)',
        lg: 'var(--radius-lg)',
        xl: 'var(--radius-xl)',
      },
      boxShadow: {
        pop: '0 0 0 1px rgb(var(--color-line)), 0 8px 24px -6px rgb(0 0 0 / 0.6), 0 2px 6px -2px rgb(0 0 0 / 0.4)',
        card: '0 1px 0 0 rgb(255 255 255 / 0.03) inset',
      },
      transitionTimingFunction: {
        out: 'var(--ease-out)',
        'in-out': 'var(--ease-in-out)',
      },
      transitionDuration: {
        fast: 'var(--dur-fast)',
        base: 'var(--dur-base)',
        slow: 'var(--dur-slow)',
      },
    },
  },
  plugins: [],
};

export default config;
