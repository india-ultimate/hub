/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          '"Plus Jakarta Sans"',
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          '"Segoe UI"',
          "Roboto",
          "sans-serif"
        ],
        serif: ["DM Serif Text", "serif"],
        display: ["Outfit", "sans-serif"],
        body: ['"Plus Jakarta Sans"', "sans-serif"]
      },
      // The Flowbite scales blue, green, yellow, orange and teal are the brand ramps;
      // red, pink, purple and indigo are unchanged.
      colors: {
        field: {
          indigo: { 50: "#EEF1FA", 500: "#21388E", 700: "#172966" },
          peacock: { 50: "#E7F5FC", 500: "#0B9BD7", 700: "#06729F" },
          saffron: { 50: "#FEF3E6", 500: "#F7941D", 700: "#A45A06" },
          marigold: { 50: "#FFF8DB", 500: "#FFC20E", 700: "#8A6400" },
          green: { 50: "#E7F5EE", 500: "#0A8A4E", 700: "#076238" }
        },
        red: {
          50: "#FDF2F2",
          100: "#FDE8E8",
          200: "#FBD5D5",
          300: "#F8B4B4",
          400: "#F98080",
          500: "#F05252",
          600: "#E02424",
          700: "#C81E1E",
          800: "#9B1C1C",
          900: "#771D1D"
        },
        orange: {
          50: "#FEF3E6",
          100: "#FFECD6",
          200: "#FCD6AC",
          300: "#FBC185",
          400: "#F9AB5A",
          500: "#F7941D",
          600: "#B65F00",
          700: "#A45A06",
          800: "#784303",
          900: "#4F2C03"
        },
        yellow: {
          50: "#FFF8DB",
          100: "#FEF1C6",
          200: "#FCE39A",
          300: "#FDD468",
          400: "#FFC20E",
          500: "#D7A108",
          600: "#9C6E00",
          700: "#8A6400",
          800: "#694C00",
          900: "#4A3500"
        },
        green: {
          50: "#E7F5EE",
          100: "#D5EBE0",
          200: "#B1D8C3",
          300: "#8EC5A7",
          400: "#6AB189",
          500: "#449E6C",
          600: "#02884C",
          700: "#087643",
          800: "#076238",
          900: "#053F25"
        },
        teal: {
          50: "#E7F5FC",
          100: "#D7EFFC",
          200: "#ABD8F0",
          300: "#82C4E8",
          400: "#55B0DF",
          500: "#0B9BD7",
          600: "#007EB3",
          700: "#06729F",
          800: "#045577",
          900: "#033A52"
        },
        blue: {
          50: "#EEF1FA",
          100: "#DDE3F5",
          200: "#BCC7EA",
          300: "#95A6DB",
          400: "#6479C2",
          500: "#3D56AA",
          600: "#2C469C",
          700: "#21388E",
          800: "#172966",
          900: "#0F1B45"
        },
        indigo: {
          50: "#F0F5FF",
          100: "#E5EDFF",
          200: "#CDDBFE",
          300: "#B4C6FC",
          400: "#8DA2FB",
          500: "#6875F5",
          600: "#5850EC",
          700: "#5145CD",
          800: "#42389D",
          900: "#362F78"
        },
        purple: {
          50: "#F6F5FF",
          100: "#EDEBFE",
          200: "#DCD7FE",
          300: "#CABFFD",
          400: "#AC94FA",
          500: "#9061F9",
          600: "#7E3AF2",
          700: "#6C2BD9",
          800: "#5521B5",
          900: "#4A1D96"
        },
        pink: {
          50: "#FDF2F8",
          100: "#FCE8F3",
          200: "#FAD1E8",
          300: "#F8B4D9",
          400: "#F17EB8",
          500: "#E74694",
          600: "#D61F69",
          700: "#BF125D",
          800: "#99154B",
          900: "#751A3D"
        }
      },
      keyframes: {
        "dialog-in": {
          from: { opacity: "0", transform: "translateY(0.5rem)" },
          to: { opacity: "1", transform: "none" }
        },
        // The disc tumbles in and lands tilted: the throw didn't land.
        "disc-land": {
          from: {
            opacity: "0",
            transform: "translate(-0.5rem, -0.75rem) rotate(-192deg)"
          },
          to: { opacity: "1", transform: "rotate(-12deg)" }
        },
        // A line that draws itself; the line sets pathLength="1".
        draw: {
          from: { strokeDasharray: "1", strokeDashoffset: "1" },
          to: { strokeDasharray: "1", strokeDashoffset: "0" }
        },
        "sheet-in": {
          from: { opacity: "0", transform: "translateY(2rem)" },
          to: { opacity: "1", transform: "none" }
        },
        "drawer-in": {
          from: { opacity: "0", transform: "translateX(2rem)" },
          to: { opacity: "1", transform: "none" }
        }
      },
      animation: {
        "dialog-in": "dialog-in 200ms ease-out",
        "disc-land": "disc-land 350ms ease-out both",
        draw: "draw 600ms ease-out both",
        "sheet-in": "sheet-in 250ms ease-out",
        "drawer-in": "drawer-in 250ms ease-out"
      }
    }
  },
  plugins: [require("@tailwindcss/typography")],
  safelist: [
    "text-green-600",
    "dark:text-green-500",
    "bg-green-100",
    "bg-green-700",
    "after:border-green-100",
    "dark:after:border-green-700",
    "text-red-600",
    "dark:text-red-500",
    "bg-red-100",
    "bg-red-700",
    "after:border-red-100",
    "dark:after:border-red-700",
    "bg-gray-100",
    "bg-gray-700",
    "after:border-gray-100",
    "dark:after:border-gray-700",
    {
      pattern:
        /bg-(red|green|blue|violet|yellow|cyan|rose|lime|indigo|purple|pink|sky|emerald|fuchsia|teal|amber)-(100|900)/,
      variants: ["dark"]
    },
    {
      pattern:
        /text-(red|green|blue|violet|yellow|cyan|rose|lime|indigo|purple|pink|sky|emerald|fuchsia|teal|amber)-(300|800)/,
      variants: ["dark"]
    }
  ],
  darkMode: "class"
};
