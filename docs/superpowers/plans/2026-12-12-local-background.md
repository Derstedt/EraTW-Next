# Local backdrop keyed by an existing native observation

Base: Draft #28 at 1d6fae6; visual-only, not #29. No new public schema, no file writes inside player content and no archive/asset importer.
1. On existing native fixture, explicitly map FLAG:0 values 0 and 10 to two generated PNGs, observe unmapped 20 with fallback. Add startup and transition assertions first and run the missing-UI RED.
2. Accept only a bounded, opt-in local JSON profile with flat PNG filenames relative to it. Read only a single job at a time with a replaceable latest pending job; on new session/key reset texture immediately. Before decode and publication, compare the original job token to the newest token.
3. Reuse the existing opaque reading rail, layer selected PNG over fallback art, show clear fallback status for missing or invalid assets, and leave ownership, Save/Load and protocol untouched.
4. Exercise stale completion deterministically, run exact native entry points/Python and report missing real-window and player assets separately. Publish only the independent draft branch.
