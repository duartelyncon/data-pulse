/** Tema: cores em variáveis CSS (src/app.css), para que blocos escuros (.ink) só troquem as variáveis.
 *  Verde/vermelho/âmbar só para alta/queda/alerta. */
module.exports = {
  "darkMode": "class",
  "theme": {
    "extend": {
      "colors": {
        "primary": "rgb(var(--c-primary) / <alpha-value>)",
        "on-primary": "rgb(var(--c-on-primary) / <alpha-value>)",
        "success": "rgb(var(--c-success) / <alpha-value>)",
        "on-success": "rgb(var(--c-on-success) / <alpha-value>)",
        "error": "rgb(var(--c-error) / <alpha-value>)",
        "on-error": "rgb(var(--c-on-error) / <alpha-value>)",
        "warning": "rgb(var(--c-warning) / <alpha-value>)",
        "on-warning": "rgb(var(--c-on-warning) / <alpha-value>)",
        "stable": "rgb(var(--c-stable) / <alpha-value>)",
        "on-stable": "rgb(var(--c-on-stable) / <alpha-value>)",
        "faint": "rgb(var(--c-faint) / <alpha-value>)",
        "series": "rgb(var(--c-series) / <alpha-value>)",
        "series-2": "rgb(var(--c-series-2) / <alpha-value>)",
        "light-surface": "rgb(var(--c-surface) / <alpha-value>)",
        "dark-surface": "rgb(var(--c-surface) / <alpha-value>)",
        "light-on-surface": "rgb(var(--c-on-surface) / <alpha-value>)",
        "dark-on-surface": "rgb(var(--c-on-surface) / <alpha-value>)",
        "light-on-surface-variant": "rgb(var(--c-on-surface-variant) / <alpha-value>)",
        "dark-on-surface-variant": "rgb(var(--c-on-surface-variant) / <alpha-value>)",
        "light-surface-container-low": "rgb(var(--c-surface-container-low) / <alpha-value>)",
        "dark-surface-container-low": "rgb(var(--c-surface-container-low) / <alpha-value>)",
        "light-surface-container": "rgb(var(--c-surface-container) / <alpha-value>)",
        "dark-surface-container": "rgb(var(--c-surface-container) / <alpha-value>)",
        "light-surface-container-high": "rgb(var(--c-surface-container-high) / <alpha-value>)",
        "dark-surface-container-high": "rgb(var(--c-surface-container-high) / <alpha-value>)",
        "light-outline": "rgb(var(--c-outline) / <alpha-value>)",
        "dark-outline": "rgb(var(--c-outline) / <alpha-value>)",
        "light-outline-variant": "rgb(var(--c-outline-variant) / <alpha-value>)",
        "dark-outline-variant": "rgb(var(--c-outline-variant) / <alpha-value>)",
        "light-primary-accent": "rgb(var(--c-primary-accent) / <alpha-value>)",
        "dark-primary-accent": "rgb(var(--c-primary-accent) / <alpha-value>)",
        "light-primary-container": "rgb(var(--c-primary-container) / <alpha-value>)",
        "dark-primary-container": "rgb(var(--c-primary-container) / <alpha-value>)",
        "light-success-container": "rgb(var(--c-success-container) / <alpha-value>)",
        "dark-success-container": "rgb(var(--c-success-container) / <alpha-value>)",
        "light-success-text": "rgb(var(--c-success-text) / <alpha-value>)",
        "dark-success-text": "rgb(var(--c-success-text) / <alpha-value>)",
        "light-error-container": "rgb(var(--c-error-container) / <alpha-value>)",
        "dark-error-container": "rgb(var(--c-error-container) / <alpha-value>)",
        "light-error-text": "rgb(var(--c-error-text) / <alpha-value>)",
        "dark-error-text": "rgb(var(--c-error-text) / <alpha-value>)",
        "light-warning-container": "rgb(var(--c-warning-container) / <alpha-value>)",
        "dark-warning-container": "rgb(var(--c-warning-container) / <alpha-value>)",
        "light-warning-text": "rgb(var(--c-warning-text) / <alpha-value>)",
        "dark-warning-text": "rgb(var(--c-warning-text) / <alpha-value>)",
        "light-stable-container": "rgb(var(--c-stable-container) / <alpha-value>)",
        "dark-stable-container": "rgb(var(--c-stable-container) / <alpha-value>)"
      },
      "borderRadius": {
        "xs": "var(--r-xs)",
        "sm": "var(--r-sm)",
        "md": "var(--r-md)",
        "DEFAULT": "var(--r)",
        "lg": "var(--r-lg)",
        "xl": "var(--r-xl)",
        "ctl": "var(--r-ctl)",
        "full": "9999px"
      },
      "boxShadow": {
        "card": "inset 0 1px 0 0 rgba(255,255,255,0.045)",
        "card-hi": "inset 0 1px 0 0 rgba(255,255,255,0.07), 0 8px 24px -12px rgba(0,0,0,0.6)"
      },
      "spacing": {
        "xs": "4px",
        "sm": "8px",
        "md": "12px",
        "lg": "16px",
        "xl": "24px",
        "2xl": "32px",
        "3xl": "48px"
      },
      "fontFamily": {
        "display": [
          "\"Urbanist\"",
          "sans-serif"
        ],
        "headline": [
          "\"Urbanist\"",
          "sans-serif"
        ],
        "title": [
          "\"Urbanist\"",
          "sans-serif"
        ],
        "body": [
          "\"Urbanist\"",
          "sans-serif"
        ],
        "label": [
          "\"Urbanist\"",
          "sans-serif"
        ],
        "mono": [
          "\"JetBrains Mono\"",
          "monospace"
        ]
      },
      "fontSize": {
        "display-xl": [
          "52px",
          {
            "lineHeight": "56px",
            "letterSpacing": "-1.4px",
            "fontWeight": "700"
          }
        ],
        "display-lg": [
          "40px",
          {
            "lineHeight": "44px",
            "letterSpacing": "-1px",
            "fontWeight": "700"
          }
        ],
        "display-md": [
          "28px",
          {
            "lineHeight": "34px",
            "letterSpacing": "-0.6px",
            "fontWeight": "700"
          }
        ],
        "headline-lg": [
          "22px",
          {
            "lineHeight": "28px",
            "letterSpacing": "-0.3px",
            "fontWeight": "600"
          }
        ],
        "headline-md": [
          "16px",
          {
            "lineHeight": "22px",
            "letterSpacing": "-0.15px",
            "fontWeight": "600"
          }
        ],
        "title-sm": [
          "14px",
          {
            "lineHeight": "20px",
            "letterSpacing": "0px",
            "fontWeight": "600"
          }
        ],
        "body-md": [
          "14px",
          {
            "lineHeight": "20px",
            "letterSpacing": "0px",
            "fontWeight": "400"
          }
        ],
        "body-sm": [
          "13px",
          {
            "lineHeight": "18px",
            "letterSpacing": "0px",
            "fontWeight": "400"
          }
        ],
        "label-lg": [
          "13px",
          {
            "lineHeight": "18px",
            "letterSpacing": "0px",
            "fontWeight": "500"
          }
        ],
        "label-sm": [
          "12px",
          {
            "lineHeight": "16px",
            "letterSpacing": "0.1px",
            "fontWeight": "500"
          }
        ],
        "mono-sm": [
          "12px",
          {
            "lineHeight": "16px",
            "letterSpacing": "0px",
            "fontWeight": "400"
          }
        ]
      },
      "transitionDuration": {
        "state-change": "150ms",
        "surface-enter": "240ms"
      },
      "transitionDelay": {
        "state-change": "0ms",
        "surface-enter": "0ms"
      },
      "transitionTimingFunction": {
        "state-change": "cubic-bezier(0.2, 0, 0, 1)",
        "surface-enter": "cubic-bezier(0.16, 1, 0.3, 1)"
      }
    }
  },
  "content": [
    "./*.html",
    "./js/**/*.js"
  ],
  "plugins": [require("@tailwindcss/forms"), require("@tailwindcss/container-queries")]
};
