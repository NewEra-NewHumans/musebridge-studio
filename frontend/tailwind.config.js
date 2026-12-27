/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0b0f17",
        panel: "#121826",
        panel2: "#171f31",
        line: "#24304a",
        accent: "#22c55e",
      },
      fontFamily: {
        sans: ["'Microsoft YaHei'", "'PingFang SC'", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
