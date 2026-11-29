// Managed by lint-standards eslint. Do not edit; project changes go in <package>/eslint.config.js. Update with: lint.py sync.
//
// The shared ESLint base: @eslint/js recommended, typescript-eslint strictTypeChecked and
// stylisticTypeChecked with the project service, test-file relaxations, and opt-in Svelte and Astro
// blocks. It imports nothing: this file sits in .lint/, where Node cannot see a package's
// node_modules, so the package's eslint.config.js imports the plugins and hands them in.
//
//   import js from "@eslint/js";
//   import tseslint from "typescript-eslint";
//   import lintConfig from "../.lint/eslint.config.js";
//   export default defineConfig(lintConfig({ js, tseslint }, { tsconfigRootDir: import.meta.dirname }));
//
// Pass `svelte` (eslint-plugin-svelte) and `svelteConfig` (the project's svelte.config.js) for Svelte,
// `astro` (eslint-plugin-astro) for Astro. Formatting is not ESLint's job: Biome formats TypeScript,
// JavaScript, CSS and JSON, Prettier formats .svelte and .astro (see README.md).

/**
 * @typedef {object} Plugins Imported by the package.
 * @property {any} js
 * @property {any} tseslint
 * @property {any} [svelte]
 * @property {any} [astro]
 */

/**
 * @typedef {object} Options
 * @property {string} tsconfigRootDir `import.meta.dirname` of the package's eslint.config.js.
 * @property {object} [svelteConfig]
 */

/**
 * @param {Plugins} plugins
 * @param {Options} options
 */
export default function lintConfig(
  { js, tseslint, svelte, astro },
  { tsconfigRootDir, svelteConfig },
) {
  /** Type information is needed by the type-checked rules, which only work on files a tsconfig includes. */
  const unchecked = ["**/*.{js,mjs,cjs}", "**/*.config.{ts,mts,cts}"];

  return [
    js.configs.recommended,
    ...tseslint.configs.strictTypeChecked,
    ...tseslint.configs.stylisticTypeChecked,
    {
      languageOptions: {
        parserOptions: { projectService: true, tsconfigRootDir },
      },
      linterOptions: {
        // A disable comment that no longer suppresses anything claims a constraint that stopped being true.
        reportUnusedDisableDirectives: "error",
        reportUnusedInlineConfigs: "error",
      },
      rules: {
        // Numbers in template literals are safe and idiomatic; every other non-string stays an error.
        "@typescript-eslint/restrict-template-expressions": ["error", { allowNumber: true }],
        // A leading underscore marks a binding that is deliberately unused, as tsc's noUnusedParameters does.
        "@typescript-eslint/no-unused-vars": [
          "error",
          {
            args: "after-used",
            argsIgnorePattern: "^_",
            varsIgnorePattern: "^_",
            caughtErrorsIgnorePattern: "^_",
            destructuredArrayIgnorePattern: "^_",
            ignoreRestSiblings: true,
          },
        ],
        // `onClick={() => doThing()}` is the idiom in templates and event handlers.
        "@typescript-eslint/no-confusing-void-expression": [
          "error",
          { ignoreArrowShorthand: true },
        ],
        // `||` on a string deliberately treats the empty string as missing.
        "@typescript-eslint/prefer-nullish-coalescing": [
          "error",
          { ignorePrimitives: { string: true } },
        ],
        // `cond ? a() : b()` and `ok && f()` as statements are common, readable idioms.
        "@typescript-eslint/no-unused-expressions": [
          "error",
          { allowTernary: true, allowShortCircuit: true },
        ],
      },
    },
    {
      // Files outside any tsconfig have no type information; they get the syntax-only rules.
      files: unchecked,
      ...tseslint.configs.disableTypeChecked,
    },
    {
      // Tests build fixtures and read JSON responses loosely: asserting on a value is the check, so the
      // escape-hatch rules would only add noise there. Application code keeps them.
      files: [
        "**/*.{test,spec}.{ts,tsx,js,jsx}",
        "**/test/**",
        "**/tests/**",
        "**/e2e/**",
        "**/__tests__/**",
      ],
      rules: {
        "@typescript-eslint/no-explicit-any": "off",
        "@typescript-eslint/no-non-null-assertion": "off",
        "@typescript-eslint/no-unsafe-assignment": "off",
        "@typescript-eslint/no-unsafe-member-access": "off",
        "@typescript-eslint/no-unsafe-call": "off",
        "@typescript-eslint/no-unsafe-argument": "off",
        "@typescript-eslint/no-unsafe-return": "off",
        // `expect(obj.method)` matchers and mock stubs are not unbound calls.
        "@typescript-eslint/unbound-method": "off",
        // Async mocks stand in for Promise-returning APIs without awaiting anything.
        "@typescript-eslint/require-await": "off",
        // No-op mock callbacks are normal in tests.
        "@typescript-eslint/no-empty-function": "off",
      },
    },
    ...(svelte
      ? [
          ...svelte.configs.recommended,
          // Turns off the formatting rules Prettier owns for the template.
          ...svelte.configs.prettier,
          {
            files: ["**/*.svelte", "**/*.svelte.ts", "**/*.svelte.js"],
            languageOptions: {
              parserOptions: {
                parser: tseslint.parser,
                extraFileExtensions: [".svelte"],
                svelteConfig,
              },
            },
          },
          {
            // typescript-eslint cannot see through a .svelte import: every component, export and prop
            // resolves to `any`, so the no-unsafe-* rules would report the missing types, not untyped
            // values. svelte-check holds the types in .svelte files; .ts files keep these rules.
            // `{@render snippet()}` is a template tag that emits markup, not a void call used as a value.
            // no-undef is off for TypeScript files by typescript-eslint's own advice (tsc and svelte-check
            // report an undeclared name); it stays on for .svelte files, where it would flag `console`.
            files: ["**/*.svelte"],
            rules: {
              "no-undef": "off",
              "@typescript-eslint/no-unsafe-assignment": "off",
              "@typescript-eslint/no-unsafe-member-access": "off",
              "@typescript-eslint/no-unsafe-call": "off",
              "@typescript-eslint/no-unsafe-return": "off",
              "@typescript-eslint/no-unsafe-argument": "off",
              "@typescript-eslint/no-confusing-void-expression": "off",
            },
          },
        ]
      : []),
    ...(astro
      ? [
          ...astro.configs.recommended,
          {
            files: ["**/*.astro"],
            languageOptions: {
              parserOptions: { parser: tseslint.parser, extraFileExtensions: [".astro"] },
            },
          },
          {
            // Astro's frontmatter is not a module TypeScript's project service can resolve a file for;
            // `astro check` holds the types there.
            files: ["**/*.astro"],
            ...tseslint.configs.disableTypeChecked,
          },
        ]
      : []),
  ];
}
