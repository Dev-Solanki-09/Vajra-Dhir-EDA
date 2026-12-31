# Architecture Decision Record 0003 — Flat `EngineTransport` Execution Model

- **Status:** Accepted
- **Date:** 2026-12-31
- **Context:** Artificial Ring 1 / Ring 2 separation complicated local execution and mixed licensing concerns with process isolation needs.
- **Decision:** Model all EDA/simulation/CAD engines via a flat `EngineTransport` abstraction (`InProcess`, `PythonVenv`, `LocalSubprocess`, `LocalContainer`, `RemoteSSH`) configured in `engines/registry.toml` and pinned in `engines/lock.toml`.
- **Consequences:** Execution boundaries reflect purely technical constraints (crash safety, non-reentrant C state such as `ngspice`, ABI isolation such as `OCP` vs `nanocct`, OS availability, and RAM bursting).
