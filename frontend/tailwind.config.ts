import type { Config } from "tailwindcss";
const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: { extend: {
    colors: { ink: "#111827", muted: "#667085", line: "#EAECF0", canvas: "#F7F8FA", brand: { DEFAULT: "#635BFF", dark: "#5148E5", soft: "#F0EFFF" } },
    boxShadow: { panel: "0 1px 2px rgba(16,24,40,.04), 0 8px 24px rgba(16,24,40,.035)" },
    fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"] }
  } }, plugins: []
};
export default config;
