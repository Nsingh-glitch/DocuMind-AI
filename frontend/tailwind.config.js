/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#090b10",
        panel: "#11141b",
        raised: "#171b24",
        line: "#282d38",
        muted: "#8a91a0",
        accent: "#b5f36d",
        blueglow: "#8ca7ff",
      },
      boxShadow: {
        glow: "0 0 32px rgba(181, 243, 109, 0.12)",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
