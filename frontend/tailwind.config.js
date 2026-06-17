/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        background: '#0f172a', // slate-900
        card: 'rgba(30, 41, 59, 0.7)', // slate-800 with opacity for glass
        primary: '#38bdf8', // sky-400
        secondary: '#818cf8', // indigo-400
        accent: '#f472b6', // pink-400
      },
      fontFamily: {
        sans: ['Inter', 'sans-serif'],
      }
    },
  },
  plugins: [],
}
