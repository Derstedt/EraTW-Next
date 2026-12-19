# Make the current input self-explanatory

- Draft #28 frontend only, base `9b406d9` with exact tests green. Player-facing design review recorded separately. No change to engine translation, timer, controls bridge or data format.
- Xbox XAG 114 treats the expected type of data and effect of activation as context a player should see before acting. The current footer says “确认” even when there is nothing to confirm, and its common placeholder disappears while typing.
- Keep a compact, visible label beside the actual input (“编号”, “文字”, or both), express submit versus continue in the action, and preserve the current input owner. Verify real keyboard submission of WAIT and INPUTS at 720×420, exact request receipts, welcome prompt and restored number state in the original neutral fixture.
- No physical IME, screen-reader, or full-game compliance claim; publish tested Draft only.
