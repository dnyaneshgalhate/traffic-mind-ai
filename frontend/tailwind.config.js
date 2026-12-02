/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { 950: "#090C10", 900: "#0E1217", 850: "#12171E", 800: "#181E27", 700: "#222A35", 600: "#2E3845",
               500: "#445063", 400: "#6B7889", 300: "#93A1B3", 200: "#C0CAD6", 100: "#E4EAF1" },
        tele: { DEFAULT: "#38D0F2", dim: "#1C7F96", faint: "#0F3A47" },
        sig: { red: "#FF4B4B", amber: "#FFB21F", green: "#2EE07F" },
      },
      fontFamily: {
        display: ['"Barlow Condensed"', "system-ui", "sans-serif"],
        sans: ["Barlow", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
