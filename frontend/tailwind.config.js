/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  corePlugins: {
    // Disable Tailwind's preflight reset so Dashboard.css and design-system.css
    // maintain exact visual fidelity across Dark and Light themes.
    preflight: false,
  },
  theme: {
    extend: {
      fontFamily: {
        sans: ['Plus Jakarta Sans', 'Inter', '-apple-system', 'BlinkMacSystemFont', 'sans-serif'],
        mono: ['JetBrains Mono', 'monospace'],
      },
      colors: {
        accent: '#4F46E5',
      },
      spacing: {
        4.5: '1.125rem',
      },
    },
  },
  plugins: [],
}
