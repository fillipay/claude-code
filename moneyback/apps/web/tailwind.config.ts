import type { Config } from "tailwindcss";

export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: { 50: "#eef7f2", 100: "#d6ede0", 600: "#1f7a52", 700: "#17603f", 800: "#124d33", 900: "#0c3322" },
        ink: { 50: "#f6f7f9", 100: "#eceef2", 200: "#dde0e6", 300: "#c4c9d2", 500: "#5b6472", 700: "#343b46", 800: "#252b34", 900: "#14181f" },
      },
      fontFamily: { sans: ["system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"] },
    },
  },
  plugins: [],
} satisfies Config;
