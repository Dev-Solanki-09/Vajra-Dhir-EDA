## Description
<!-- Brief summary of changes and technical motivation -->

## Architectural Invariant Checklist
- [ ] Preserves immutable UUIDv7, signed `i64` nanometer coordinates, and `i32` millidegrees.
- [ ] Complies with repository license (`GPL-3.0-or-later`) and passes `python scripts/check_licenses.py` + `node scripts/check-spdx-firewall.mjs`.
- [ ] Includes deterministic offline tests executing with $0 API cost and zero credentials.
- [ ] No fake passes, silent skips, `except: pass`, `Math.random()`, `innerHTML`, or non-test `.unwrap()`.
- [ ] Passes `scripts/verify.ps1` (13 gates) and `python scripts/check_parity.py --release`.
- [ ] All commits signed off with `git commit -s` (DCO).
