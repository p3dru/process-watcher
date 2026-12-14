import js from "@eslint/js";
import globals from "globals";

// GJS: os módulos "gi://", "resource://" e "cairo" só existem dentro do GNOME Shell.
export default [
  js.configs.recommended,
  {
    files: ["extension/**/*.js", "tests/shell/**/*.js"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      globals: {
        ...globals.es2021,
        console: "readonly",
        global: "readonly",
        log: "readonly",
        logError: "readonly",
        print: "readonly",
        TextEncoder: "readonly",
        TextDecoder: "readonly",
      },
    },
    rules: {
      "no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
      "prefer-const": "error",
      "no-var": "error",
      eqeqeq: ["error", "smart"],
      curly: ["error", "multi-or-nest", "consistent"],
    },
  },
];
