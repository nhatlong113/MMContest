import type { Config } from 'tailwindcss';

// Visual language follows docs/de-xuat-y-tuong (warm magenta accent, teal for "ok", amber for warnings).
const config: Config = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#FBF2F7',
          100: '#F5E9F1',
          200: '#E7C4DA',
          300: '#D78FBA',
          400: '#C2448F',
          500: '#B01C76',
          600: '#A50064',
          700: '#870052',
          800: '#6A0041',
          900: '#4D0030',
        },
        ok: { 50: '#EAF6F3', 200: '#BFE0D9', 600: '#168674', 700: '#0F6B5C' },
        warn: { 50: '#FDF1E3', 200: '#F6D3A8', 600: '#D97706', 700: '#B45309' },
        ink: { DEFAULT: '#1F1A24', mute: '#5E5866', line: '#E4E1E8', surface: '#F8F7FA' },
      },
      fontFamily: {
        sans: ['"Be Vietnam Pro"', 'Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
    },
  },
  plugins: [],
};

export default config;
