import js from "@eslint/js";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";
// Svelte: import svelte from "eslint-plugin-svelte"; and import svelteConfig from "./svelte.config.js";
// Astro: import astro from "eslint-plugin-astro";
// Globals: import globals from "globals";
import lintConfig from "./{{LINT}}/eslint.config.js";

export default defineConfig(
  { ignores: [".lint", "dist", "build", ".svelte-kit", ".astro"] },
  lintConfig(
    { js, tseslint /* , svelte, astro */ },
    { tsconfigRootDir: import.meta.dirname /* , svelteConfig */ },
  ),
  // Project-only settings below, each rule change with its reason, for example:
  // { languageOptions: { globals: { ...globals.browser } } },
  // { files: ["scripts/**"], rules: { "no-console": "off" } },
);
