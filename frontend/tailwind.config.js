/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        serif: ["DM Serif Text", "serif"],
        display: ["Outfit", "sans-serif"],
        body: ['"Plus Jakarta Sans"', "sans-serif"]
      },
      // The palette flowbite's plugin used to set; keeps every colour as it was.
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
          50: "#FFF8F1",
          100: "#FEECDC",
          200: "#FCD9BD",
          300: "#FDBA8C",
          400: "#FF8A4C",
          500: "#FF5A1F",
          600: "#D03801",
          700: "#B43403",
          800: "#8A2C0D",
          900: "#771D1D"
        },
        yellow: {
          50: "#FDFDEA",
          100: "#FDF6B2",
          200: "#FCE96A",
          300: "#FACA15",
          400: "#E3A008",
          500: "#C27803",
          600: "#9F580A",
          700: "#8E4B10",
          800: "#723B13",
          900: "#633112"
        },
        green: {
          50: "#F3FAF7",
          100: "#DEF7EC",
          200: "#BCF0DA",
          300: "#84E1BC",
          400: "#31C48D",
          500: "#0E9F6E",
          600: "#057A55",
          700: "#046C4E",
          800: "#03543F",
          900: "#014737"
        },
        teal: {
          50: "#EDFAFA",
          100: "#D5F5F6",
          200: "#AFECEF",
          300: "#7EDCE2",
          400: "#16BDCA",
          500: "#0694A2",
          600: "#047481",
          700: "#036672",
          800: "#05505C",
          900: "#014451"
        },
        blue: {
          50: "#EBF5FF",
          100: "#E1EFFE",
          200: "#C3DDFD",
          300: "#A4CAFE",
          400: "#76A9FA",
          500: "#3F83F8",
          600: "#1C64F2",
          700: "#1A56DB",
          800: "#1E429F",
          900: "#233876"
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
        }
      },
      animation: { "dialog-in": "dialog-in 200ms ease-out" }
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
