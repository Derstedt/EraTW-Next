# Do not enumerate every system font on Windows

- Frontend Draft #28, base `5cd4283`. [Issue #39](https://github.com/Derstedt/EraTW-Next/issues/39) records a Windows 11 failure from enumerating system fonts even on a minimal Godot 4.7 Mono project; both repository native runners reject the resulting HRESULT. Review the maintainer's [independent candidate #40](https://github.com/Derstedt/EraTW-Next/pull/40) on its exact head `b1bdd62`.
- Integrate the small Windows-only lookup change: ask the engine for each existing preferred family directly, accept only the effective name and representative CJK glyphs, retain the existing named fallback, and don't change non-Windows discovery, input, VM, font priority or CI stderr gates.
- Run the local Linux neutral native suite as a regression and verify the exact integration head's Windows pipeline separately. The collaborator's older Windows run is supporting evidence, not a fresh run of this integration.
