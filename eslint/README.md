# lint/eslint

ESLint with typescript-eslint, for packages that Biome cannot fully lint (Svelte and Astro files) or that want
type-aware rules Biome lacks. It goes **with** [`lint/typescript`](../typescript/README.md), never instead of it:
that bundle's check runs `tsc --noEmit` and Biome on the TypeScript, JavaScript, CSS and JSON, and this one adds
ESLint (and the Svelte and Astro checkers) on top. A package with only plain TypeScript and no need for the
type-aware rules does not install this bundle.

Verified on 2026-12-23 with eslint 10.17.0, @eslint/js 10.0.1, typescript-eslint 8.77.0,
eslint-plugin-svelte 3.24.1, eslint-plugin-astro 3.2.3, svelte 5.63.0, svelte-check 4.8.2, prettier 3.10.3,
prettier-plugin-svelte 4.2.0, prettier-plugin-astro 1.1.2, `typescript` aliased to `@typescript/typescript6`
6.0.2 and `tsc` from TypeScript 7.1.2 (below), bun 1.5.0, Node 26.15 (`astro check` was not run).

## What it installs

| File | Kind | What it is |
|---|---|---|
| `.lint/eslint.config.js` | managed | `lintConfig(plugins, options)`: a function returning the flat-config array. |
| `.lint/check.d/eslint.sh` | managed | Per package: `eslint --max-warnings 0 .`; `svelte-check` or `astro check` when `package.json` names `svelte` or `astro`; `prettier --check` on `.svelte` and `.astro` when the package has a Prettier config. |
| `<pkg>/eslint.config.js` | package seed | Imports the plugins, calls `lintConfig`, adds the project's own blocks. |
| `<pkg>/.prettierrc.json` | package seed | Prettier for `.svelte` and `.astro` only, matching Biome's formatter (2 spaces, width 100, double quotes, trailing commas). |

## Departure from "exports an array"

The base is a function, not an array. A file in `.lint/` is resolved by Node from `.lint/` upwards, which never
reaches `web/node_modules` when the package is not at the repository root, so a base that imported
`@eslint/js` or `typescript-eslint` itself would fail for every package in a sub-folder. The package's own
`eslint.config.js` does the imports and passes them in; the base imports nothing.

ESLint looks for a configuration from each file's own folder upwards. In a package whose root holds `.lint/`, it would
take the base in there for one and stop with "TypeError: Unexpected function" (seen with eslint 10.17.0), so the seed's
`ignores` names `.lint`. An `eslint.config.js` installed before 2026-12-23 at a repository's root needs that entry added
by hand: `lint.py sync` does not touch seeds.

## What the base holds

- `@eslint/js` recommended, typescript-eslint `strictTypeChecked` and `stylisticTypeChecked`, with
  `projectService: true` (no per-project `project` list).
- `reportUnusedDisableDirectives` and `reportUnusedInlineConfigs` at error: a disable comment that no longer
  suppresses anything claims a constraint that stopped being true. Run with `--max-warnings 0`.
- Kept from the ESLint configs the projects already ran, each with its reason in the file:
  numbers allowed in template literals, `_`-prefixed bindings may be unused, arrow-shorthand void calls allowed,
  `||` allowed on strings, ternary and short-circuit statements allowed.
- Not carried over: the existing configs' `prefer-optional-chain`, `no-unnecessary-condition` and `no-unsafe-enum-*` offs. Their
  reasons were that `noUncheckedIndexedAccess` was off and enums were in use; the `lint/typescript` tsconfig turns
  the first on and forbids the second (`erasableSyntaxOnly`), so those rules stay at error.
- JavaScript files and `*.config.ts` get `disableTypeChecked` (no tsconfig covers them).
- Test files (`*.test.*`, `*.spec.*`, `test/`, `tests/`, `e2e/`, `__tests__/`): the `no-unsafe-*` rules,
  `no-explicit-any`, `no-non-null-assertion`, `unbound-method`, `require-await` and `no-empty-function` are off,
  because a test builds fixtures and reads responses loosely and asserting on a value is the check.
- `svelte` passed in: `eslint-plugin-svelte` recommended and its `prettier` config, the TypeScript parser for
  `<script lang="ts">`, and in `.svelte` files the `no-unsafe-*`, `no-confusing-void-expression` and `no-undef`
  rules off: typescript-eslint cannot see through a `.svelte` import (every component and prop resolves to
  `any`), `{@render}` is markup and not a void call, and `svelte-check` holds the types in those files.
- `astro` passed in: `eslint-plugin-astro` recommended and the TypeScript parser for the frontmatter, with the
  type-aware rules off in `.astro` files (`astro check` holds the types there).

## TypeScript 7 and typescript-eslint

TypeScript 7.0 ships no JavaScript API and typescript-eslint imports `typescript` (peer range `<6.1.0`; with 7.0.2
installed ESLint stops with "typescript-eslint does not support TS 7.0"). The supported setup is
to alias both, so `tsc` is 7.0 and `typescript` is the 6.0 API:

```json
"devDependencies": {
  "typescript": "npm:@typescript/typescript6@6.0.2",
  "@typescript/native": "npm:typescript@7.1.2"
}
```

`.bin/tsc` is then TypeScript 7.0 (what `lint/typescript` runs) and `.bin/tsc6` the old one. Drop the aliases when
typescript-eslint supports TypeScript 7.1's API. This bundle's tsconfig is the `lint/typescript` one; `tsc` is
not run here, because `lint/typescript`'s check already runs it (and `svelte-check` and `astro check` cover the
files `tsc` cannot read).

## Formatting: Biome for what it formats well, Prettier for `.svelte` and `.astro`

Biome's Svelte and Astro support is experimental (formatting needs `html.experimentalFullSupportEnabled` and
`html.formatter.enabled`, and its lint rules report false positives in them), so `lint/typescript`'s seed
excludes those files from Biome. Prettier with `prettier-plugin-svelte` (4.x, Svelte 5) and
`prettier-plugin-astro` is the mature formatter for them, and the one the existing Svelte project already uses. Prettier therefore formats only those files (`prettier --check "**/*.svelte" "**/*.astro"`);
Biome formats everything else, so the two never touch the same file. ESLint does no formatting: typescript-eslint's
stylistic set has no formatting rules, and `svelte.configs.prettier` turns off the template rules that overlap.
The seed `.prettierrc.json` names both plugins: delete the entry for the framework the package does not use, and
install the other as a devDependency.

## Audit, 2026-11-17

`strictTypeChecked` plus `stylisticTypeChecked` is the strictest shared pair typescript-eslint offers: its
[shared configs](https://typescript-eslint.io/users/configs/) page (read 2026-11-17) layers `strict-type-checked` on
`recommended-type-checked` and `strict`. The `all` config, which enables every rule, is left out because the page
advises against it ("We do not recommend TypeScript projects extend from `plugin:@typescript-eslint/all`": its
rules conflict with each other and it is not stable under semver). `reportUnusedDisableDirectives` and
`reportUnusedInlineConfigs` are already at `error`. No change was made.

## Sources

- typescript-eslint: [shared configs](https://typescript-eslint.io/users/configs/),
  [typed linting](https://typescript-eslint.io/getting-started/typed-linting/) (`projectService`).
- ESLint: [configuration files](https://eslint.org/docs/latest/use/configure/configuration-files) (flat config,
  `defineConfig`), [`--max-warnings`](https://eslint.org/docs/latest/use/command-line-interface).
- Svelte: [eslint-plugin-svelte](https://sveltejs.github.io/eslint-plugin-svelte/user-guide/),
  [prettier-plugin-svelte](https://github.com/sveltejs/prettier-plugin-svelte). Astro:
  [eslint-plugin-astro](https://ota-meshi.github.io/eslint-plugin-astro/user-guide/),
  [prettier-plugin-astro](https://github.com/withastro/prettier-plugin-astro).
- TypeScript 7 and the 6.0 API: [announcing TypeScript 7.0](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/).
- Biome on Svelte and Astro: [language support](https://biomejs.dev/internals/language-support/).
