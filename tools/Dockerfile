# The checkers that come as programs, taken out of their makers' images so that Dependabot can follow them.
#   docker build --output <folder> tools
FROM koalaman/shellcheck:v0.12.0 AS shellcheck
FROM mvdan/shfmt:v3.15.0 AS shfmt
FROM mstruebing/editorconfig-checker:4.1.0 AS editorconfig-checker
FROM oven/bun:1.5.0 AS bun

FROM scratch
COPY --from=shellcheck /bin/shellcheck /
COPY --from=shfmt /bin/shfmt /
COPY --from=editorconfig-checker /usr/bin/editorconfig-checker /
COPY --from=bun /usr/local/bin/bun /
