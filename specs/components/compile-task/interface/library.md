# Library

```
main(argv: list, *, repo_root: str = None) -> int
add_common_arguments(parser) -> None
build_context(args, *, needs_target: bool = True, repo_root: str = None) -> Context
compile_context(ctx: Context, *, repo_root: str = None) -> CompileOutcome
print_diagnostics(diagnostics: list, stream) -> None
```

`argv[0]` is the verb. `add_common_arguments` adds the `[common]` flags
of `interface/cli.md` to an `argparse` parser; `build_context` takes the
parsed namespace. Other task components reuse these four functions.
