#!/usr/bin/env python3
"""Generate lint/typescript/biome.jsonc, the managed Biome base, from an installed Biome.

    python3 -I lint/typescript/gen-biome.py --biome <path>/node_modules/.bin/biome [--out FILE]

The decisions live in the tables below; the rule list and each rule's framework domain come from
the Biome given (`configuration_schema.json` next to it, and `biome explain <rule>`), so a Biome
upgrade is: run this with the new binary, read the diff, add a reason for any new rule left off.
Never edit biome.jsonc by hand: the next run would drop the edit.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# ---- Rules turned off in the stable groups, each with the reason printed above it.
OFF = {
    "complexity": {
        "noVoid": "`void promise` is how a deliberately unawaited promise is marked for noFloatingPromises.",
        "noExcessiveLinesPerFunction": "A React component or a test `describe` callback is one long function by design; noExcessiveCognitiveComplexity measures what matters.",
        "useSimplifiedLogicExpression": "Its De Morgan rewrites (`!a || !b` into `!(a && b)`) are not simpler.",
    },
    "correctness": {
        "noNodejsModules": "Fires on every `node:` import: right for a browser-only package, wrong for scripts and servers. A browser package turns it on in its biome.json.",
        "noProcessGlobal": "`process` is the Node and Bun runtime global; importing it from `node:process` adds noise without protection.",
        "noUndeclaredVariables": "tsc is authoritative (TS2304) and knows ambient types; Biome does not (`Bun`, Vite defines) and reports them.",
        "noUnresolvedImports": "Its resolver does not follow `export { x } from \"pkg\"` re-exports and reports them as missing; tsc reports real unresolved imports (TS2307, TS2305).",
        "useImportExtensions": "Wants `.js` on relative imports, which `moduleResolution: bundler` (Vite, Bun) does not need. A Node-native ESM package turns it on in its biome.json.",
        "useJsonImportAttributes": "Vite and Bun import JSON without `with { type: \"json\" }`. A Node-native ESM package turns it on in its biome.json.",
    },
    "performance": {
        "noAwaitInLoops": "Sequential awaiting is often required (ordering, rate limits, back-pressure); parallelising is a design decision, not a defect.",
        "noDelete": "With exactOptionalPropertyTypes an optional property cannot be set to undefined, so `delete` is the only way to clear it.",
        "noNamespaceImport": "`import * as` is the documented form for several libraries (zod, path, Sentry) and tree-shakes in current bundlers.",
        "noJsxPropsBind": "Inline arrow functions in JSX props are the React idiom; the cost the rule cites does not show in practice.",
        "useTopLevelRegex": "Engines compile a regex literal once per call site; hoisting buys nothing measurable and separates a pattern from its use.",
    },
    "security": {
        "noSecrets": "Entropy heuristic with no allow-list: it flags CSS selectors, Japanese text and test strings. Secret scanning belongs to a dedicated scanner.",
    },
    "style": {
        "noTernary": "Ternaries are idiomatic in expressions and JSX; noNestedTernary stays on.",
        "noMagicNumbers": "Flags every literal in layout, maths and table code; not a defect class.",
        "noJsxLiterals": "An i18n rule; these are private English-only tools.",
        "useNumericSeparators": "Churn on hex masks, ids and data tables for no defect prevented.",
        "useNamingConvention": "Wire formats, game data and platform names do not follow one case; it needs a per-project convention, so a project that has one turns it on.",
        "useGlobalThis": "`window` is the correct, readable name in browser code.",
        "noContinue": "A `continue` guard clause is clearer than nesting the loop body.",
        "useNamedCaptureGroup": "Positional groups are fine in short regexes; named groups are noise there.",
        "useExportsLast": "`export const` and `export function` are written where they are declared; the rule bans exactly that.",
        "noHexColors": "Design tokens in CSS are hex.",
        "noImplicitBoolean": "`<Input disabled />` is the JSX idiom, and useConsistentCurlyBraces would fight the explicit form.",
        "noInlineStyles": "Dynamic values (computed widths, CSS variables) have no other place in React; static styles belong in CSS and review catches them.",
        "noProcessEnv": "Configuration is read from the environment at the edge of Node and Bun programs.",
        "useDefaultSwitchClause": "A `default` defeats TypeScript's exhaustiveness check; useExhaustiveSwitchCases (type-aware) replaces it.",
        "useDestructuring": "Taste: its rewrites are often longer than the code they replace.",
        "noDefaultExport": "Vite, Astro, Svelte and ESLint configs, lazy routes and framework pages require a default export.",
        "noExcessiveLinesPerFile": "A line count says nothing about cohesion; test files and data tables are long.",
        "useConsistentTestIt": "`it` and `test` are interchangeable in bun, vitest and Playwright, and projects mix them.",
    },
    "suspicious": {
        "noLeakedRender": "Not type-aware: it flags every non-boolean `x && <jsx>`, including the string, object and function operands this code uses, which cannot leak a `0`.",
        "noBitwiseOperators": "Binary formats, bit flags and hashing use them on purpose; tsc's types catch an `&` written for `&&`.",
        "noEqualsToNull": "`x == null` is the accepted null-or-undefined test and noDoubleEquals allows it (ignoreNull); the two rules contradict each other.",
    },
}

# ---- Rules that stay at error with options: (group, rule) -> (options JSON, reason).
OPTIONS = {
    ("suspicious", "noConsole"): ('{ "allow": ["warn", "error", "info"] }', "warn, error and info are the logging channels; console.log is debugging output. A CLI package turns the rule off in an override."),
    ("style", "noIncrementDecrement"): ('{ "allowForLoopAfterthoughts": true }', "`i++` in a for-loop header is the idiom the rule's own docs allow."),
    ("style", "useConsistentArrayType"): ('{ "syntax": "shorthand" }', "`T[]` over `Array<T>`, as the projects already write it."),
    ("style", "useFilenamingConvention"): ('{ "filenameCases": ["camelCase", "kebab-case", "PascalCase"] }', "kebab-case modules and PascalCase components both occur; snake_case and mixed names are what it catches."),
    ("suspicious", "useBaseline"): ('{ "available": "newly" }', "Our UIs run in evergreen browsers; `newly` still reports features that are not in all three engines yet."),
}

# ---- Nursery rules chosen one by one (language level or type-aware, no false positives measured).
NURSERY = {
    "noAccidentalBitwiseOperators", "noArgumentsCallerOrCallee", "noArrayMethodsOnArguments",
    "noAsyncPromiseFinally", "noAwaitInPromiseMethods", "noBaseToString", "noBooleanSortComparator",
    "noChainedComparison", "noConstantComparisons", "noDoubleComparison", "noDuplicateTypeConstituents",
    "noErasingOperation", "noExtendNative", "noFloatingPromises", "noImpliedEval", "noInvalidFetchOptions",
    "noInvalidPropertyInitValue", "noInvalidRemoveEventListener", "noJsonUnsafeValues", "noLateEventControl",
    "noMeaninglessVoidOperator", "noMismatchedMapKey", "noMisplacedListElements", "noMissingThrow",
    "noMisusedPromises", "noNegationInEqualityCheck", "noNewArray", "noNewRequire", "noNonScalableViewport",
    "noNumberArgumentOutOfRange", "noObjectConstructor", "noObsoleteAttributes", "noObsoleteTags", "noOctal",
    "noPathConcat", "noPseudoElementInFunctionalPseudoClass", "noReactDirectStateMutation",
    "noRedundantTypeConstituents", "noReturnArrayPush", "noReturnInFinally", "noSelfImport",
    "noSelfNestedLayer", "noSinglePromiseInPromiseMethods", "noSubtractionComparison",
    "noUninvokedArrayCallback", "noUnmodifiedLoopCondition", "noUnnecessaryStringTrim",
    "noUnresolvedDefaultImport", "noUnsafeIframeSandbox", "noUnsafePlusOperands", "noUnsafeReturn",
    "noUnsafeUnaryMinus", "noUselessAssignment", "noUselessAwait", "noUselessCall", "noUselessDateGetTime",
    "noUselessFallbackInSpread", "noUselessLengthCheck", "noUselessParameterPropertyAssignment",
    "noUselessQualifier", "noUselessRecursion", "noUselessSpread", "noUselessSplice", "noUselessTypeAssertion",
    "noUselessTypeConversion", "noXorAsExponentiation", "useAccessorPairs", "useAwaitThenable",
    "useBigintLiterals", "useConsistentTupleLabels", "useDisposables", "useExhaustiveSwitchCases",
    "useFlatMathMinMax", "useGlobalRegexInMatchAll", "useGlobalRegexInReplaceAll", "useIncludes",
    "useNullishCoalescing", "useObjectFromEntries", "usePromiseRejectErrors", "useRegexpExec", "useSetSize",
    "useSimplifiedBooleanReturn", "useStringStartsEndsWith", "useUnaryMinus", "useValidCharacterComparison",
}
NURSERY_OPTIONS = {
    "useNullishCoalescing": ('{ "ignorePrimitives": { "string": true } }', "`||` on a string deliberately treats the empty string as missing."),
}

# ---- Frameworks the house does not use, or uses in a few projects. The rules of a domain listed here
# are not named in the file (their default severity is warn or info): `domains: none` keeps them off,
# and a project that uses the framework sets `linter.domains.<name>` to "all" in its biome.json.
# Playwright rules are named at error under the e2e override instead, so they cannot hit unit tests.
DOMAINS_NONE = ["drizzle", "next", "playwright", "qwik", "reactNative", "solid", "turborepo", "vue"]
# Rules Biome files under an unused framework although they are general: named at error anyway.
GENERAL_DESPITE_DOMAIN = {"useImageSize"}
E2E_GLOBS = ["**/e2e/**", "**/*.e2e.*"]

# ---- Relaxed in test files only: (group, rule) -> reason. A test builds fixtures and reads responses
# loosely, so the escape-hatch rules would add noise there; application code keeps them.
TEST_GLOBS = ["**/*.test.*", "**/*.spec.*", "**/test/**", "**/tests/**", "**/__tests__/**", "**/e2e/**"]
TEST_OFF = {
    ("style", "noNonNullAssertion"): "A test asserts on a value it has just built or read; `!` after the assertion is the shorthand.",
    ("suspicious", "noExplicitAny"): "A fixture or a parsed JSON response is read loosely; the assertion on it is the check.",
    ("nursery", "noUnsafeReturn"): "Returning an `any` fixture field from a helper is the same loose read.",
    ("suspicious", "noEmptyBlockStatements"): "No-op mock callbacks are normal in tests.",
    ("suspicious", "useAwait"): "Async mocks and Playwright callbacks stand in for Promise-returning APIs without awaiting anything.",
}

GROUP_TITLES = {
    "a11y": "Accessibility (JSX and HTML; applies only where such markup exists)",
    "complexity": "Complexity",
    "correctness": "Correctness",
    "performance": "Performance",
    "security": "Security",
    "style": "Style",
    "suspicious": "Suspicious code",
}

HEADER = """\
// Managed by lint-standards typescript. Do not edit; project changes go in <package>/biome.json. Update with: lint.py sync.
//
// Every stable Biome rule at "error", each rule turned "off" with its reason on the line above, and
// the nursery rules chosen one by one. Written for Biome 2.6.x; rule docs are at
// https://biomejs.dev/linter/rules/ . Nursery rules are experimental: Biome may rename, move or
// change one in any release, so after a Biome bump the bundle (never the project copy) is
// regenerated with lint/typescript/gen-biome.py and its diff read.
// Generated from {version}.
{{
  // This file is read through `extends`, never as a project root. Without `false`, Biome reads a
  // package whose root contains `.lint/` as two root configurations and stops.
  "root": false,
  "files": {{
    // A file type Biome has no parser for is skipped, not an error.
    "ignoreUnknown": true
  }},
  "json": {{
    // Tool configuration is JSON with comments: pyrightconfig.json and the other managed files
    // carry their "Managed by" line in a comment.
    "parser": {{ "allowComments": true }}
  }},
  // YAML and Markdown are left to their own tools (see the README): Biome would rewrite the files
  // other bundles ship, such as the Unreal `.clang-tidy` and its rules document.
  "yaml": {{ "formatter": {{ "enabled": false }}, "linter": {{ "enabled": false }} }},
  "markdown": {{ "formatter": {{ "enabled": false }}, "linter": {{ "enabled": false }} }},
  "formatter": {{
    "enabled": true,
    "indentStyle": "space",
    "indentWidth": 2,
    "lineWidth": 100,
    "lineEnding": "lf"
  }},
  "javascript": {{
    "formatter": {{
      "quoteStyle": "double",
      "semicolons": "always",
      "trailingCommas": "all"
    }}
  }},
  "assist": {{
    "enabled": true,
    "actions": {{ "source": {{ "organizeImports": "on" }} }}
  }},
"""


def defname(group):
    return "A11y" if group == "a11y" else group.capitalize()


def explain_domains(biome, rule):
    text = subprocess.run([biome, "explain", rule], capture_output=True, text=True, check=True).stdout
    return re.findall(r"- Name: (\w+)\n- The rule is", text)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--biome", required=True, help="path to the biome binary or its node_modules/.bin shim")
    ap.add_argument("--out", default=str(Path(__file__).with_name("biome.jsonc")))
    args = ap.parse_args()

    real = Path(args.biome).resolve()
    pkg = real.parent.parent
    defs = json.loads((pkg / "configuration_schema.json").read_text())["$defs"]
    version = json.loads((pkg / "package.json").read_text())["version"]

    def stable(group):
        return [r for r in defs[defname(group)]["properties"] if r not in ("preset", "recommended")]

    for group, rules in OFF.items():
        for rule in rules:
            if rule not in stable(group):
                sys.exit(f"{group}.{rule} is not a stable rule of Biome {version}")
    for group, rule in OPTIONS:
        if rule not in stable(group):
            sys.exit(f"{group}.{rule} is not a stable rule of Biome {version}")
    nursery = defs["Nursery"]["properties"]
    for rule in NURSERY:
        if rule not in nursery:
            sys.exit(f"nursery.{rule} does not exist in Biome {version}")

    playwright = []
    out = [HEADER.format(version=f"Biome {version}")]
    w = out.append

    def entries(items, pad):
        """Write (comments, text) items as JSON members: commas between them, none after the last."""
        for n, (comments, text) in enumerate(items):
            for c in comments:
                w(f"{pad}// {c}")
            w(f"{pad}{text}" + ("," if n < len(items) - 1 else ""))

    def named(rule, level="error", options=None):
        return f'"{rule}": "{level}"' if options is None else f'"{rule}": {{ "level": "{level}", "options": {options} }}'

    w('  "linter": {')
    w('    "enabled": true,')
    w('    "domains": {')
    entries([([], f'"{d}": "none"') for d in DOMAINS_NONE], "      ")
    w("    },")
    w('    "rules": {')
    w('      // Every rule is listed so its severity is "error": most rules default to warn or info, and `biome ci`')
    w('      // passes on those. `preset: "all"` is the ratchet: a rule a later Biome adds to the stable groups')
    w("      // runs at its default severity until this file lists it.")
    w('      "preset": "all",')
    for group in sorted(GROUP_TITLES):
        w("")
        w(f"      // ---- {GROUP_TITLES[group]}")
        w(f'      "{group}": {{')
        items = []
        for rule in stable(group):
            domains = explain_domains(args.biome, rule)
            if domains and "react" not in domains and "test" not in domains and "project" not in domains and rule not in GENERAL_DESPITE_DOMAIN:
                if "playwright" in domains:
                    playwright.append((group, rule))
                continue
            if rule in OFF.get(group, {}):
                items.append(([f"Off: {OFF[group][rule]}"], named(rule, "off")))
            elif (group, rule) in OPTIONS:
                opts, why = OPTIONS[(group, rule)]
                items.append(([f"Option: {why}"], named(rule, options=opts)))
            else:
                items.append(([], named(rule)))
        entries(items, "        ")
        w("      },")
    w("")
    w("      // ---- Nursery, chosen one by one. Experimental. The type-aware ones use Biome's own inference, not tsc's.")
    w('      "nursery": {')
    items = []
    for rule in sorted(NURSERY):
        if rule in NURSERY_OPTIONS:
            opts, why = NURSERY_OPTIONS[rule]
            items.append(([f"Option: {why}"], named(rule, options=opts)))
        else:
            items.append(([], named(rule)))
    entries(items, "        ")
    w("      }")
    w("    }")
    w("  },")

    def rule_override(comment, globs, groups):
        w("    {")
        w(f"      // {comment}")
        w(f'      "includes": {json.dumps(globs)},')
        w('      "linter": {')
        w('        "rules": {')
        for n, group in enumerate(sorted(groups)):
            w(f'          "{group}": {{')
            entries(groups[group], "            ")
            w("          }" + ("," if n < len(groups) - 1 else ""))
        w("        }")
        w("      }")
        w("    }")

    by_test = {}
    for (group, rule), why in TEST_OFF.items():
        by_test.setdefault(group, []).append(([f"Off in tests: {why}"], named(rule, "off")))
    by_pw = {}
    for group, rule in playwright:
        by_pw.setdefault(group, []).append(([], named(rule)))
    w('  "overrides": [')
    rule_override("Test files: the escape hatches below are allowed there (reason on each).", TEST_GLOBS, by_test)
    out[-1] += ","
    rule_override("Playwright rules, named at error only where Playwright specs live.", E2E_GLOBS, by_pw)
    w("  ]")
    w("}")
    Path(args.out).write_text("\n".join(out) + "\n")
    # Print it the way the base's own formatter settings would, so `biome ci` on .lint/ passes.
    with tempfile.TemporaryDirectory() as cfg:
        Path(cfg, "biome.json").write_text('{"formatter":{"indentStyle":"space","indentWidth":2,"lineWidth":100}}')
        subprocess.run([args.biome, "format", "--write", f"--config-path={cfg}", args.out], check=True, capture_output=True)
    print(f"{args.out}: Biome {version}, {sum(len(OFF[g]) for g in OFF)} rules off, {len(NURSERY)} nursery, {len(playwright)} Playwright")


if __name__ == "__main__":
    main()
