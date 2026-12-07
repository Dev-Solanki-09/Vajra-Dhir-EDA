# Project Report: Arduino UNO R3 — 3-LED (Red, Green, Blue) Blinker

**Date:** 2026-12-04  
**Project Directory:** `designs/arduino-uno-rgb-blinker/`  
**Truth Policy:** Every claim below reflects only what was actually generated, executed, and observed. Simplifications, missing tools, and non-simulated parts are stated explicitly.

---

## 1. How This Project Was Built (Step-by-Step)

1. **Circuit & Component Sizing:**
   - Designed a 5 V active-HIGH 3-LED blinker driven by 3 PWM-capable digital I/O pins of an Arduino UNO R3 (`D9`, `D10`, `D11`) with series current-limiting resistors and a `100 nF` decoupling capacitor across `+5V` and `GND`.
2. **KiCad Schematic & PCB Generation:**
   - Generated KiCad S-expression files [`board.kicad_sch`](board.kicad_sch) and [`board.kicad_pcb`](board.kicad_pcb) plus [`vajra.toml`](vajra.toml) and [`README.md`](README.md).
   - Copied `board.kicad_sch` and `board.kicad_pcb` into `.vd-dev/active-project/` so the running Vajra-Dhīr EDA daemon (`vd-daemon` on `http://127.0.0.1:41900`) loads and renders them in the workstation's **Schematic** and **PCB** tabs via `@vajradhir/kicanvas-core`.
3. **Arduino Firmware Sketch:**
   - Wrote [`firmware/arduino_uno_rgb_blinker.ino`](firmware/arduino_uno_rgb_blinker.ino) configuring pins `9`, `10`, and `11` as `OUTPUT` and cycling `RED -> GREEN -> BLUE -> ALL ON -> ALL OFF` in `400 ms` steps.
4. **SPICE Netlist & Transient Simulation:**
   - Wrote [`sim/blinker.cir`](sim/blinker.cir) and executed it with the real **`ngspice` WebAssembly solver** (`eecircuit-engine` from `packages/sim-worker/node_modules/eecircuit-engine/dist/eecircuit-engine.mjs`).
   - Exported all `236` solved transient samples (`0–1800 ms`) to [`sim/waveforms.json`](sim/waveforms.json).
5. **Interactive Simulation Viewer:**
   - Built [`sim/simulation_demo.html`](sim/simulation_demo.html), which embeds `waveforms.json` directly so you can play/pause/scrub the real SPICE waveforms alongside an animated board diagram.

---

## 2. Exact Pin Connections & Why the Full Arduino UNO Board Isn't Visible

### Why You Couldn't See a Full Arduino UNO Board
- **In the Schematic (`board.kicad_sch`):** `U1` (`MCU_Module:Arduino_UNO_R3`) was created as a **simplified 6-pin block** showing only the 6 pins wired to this circuit (`5V`, `GND1`, `9`, `10`, `11`, `GND2`). It does **not** draw the full 28+ UNO pins (`D0–D8`, `D12–D13`, `A0–A5`, `VIN`, `3.3V`, `RESET`, `IOREF`).
- **In the PCB (`board.kicad_pcb`):** `U1` uses a **1×6 2.54 mm pin header footprint** (`Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical`) representing a 6-pin breakout header to an Arduino UNO, **not** a full Arduino UNO R3 shield outline or 3D UNO model.
- **In `simulation_demo.html`:** The teal rectangle labeled `Arduino UNO R3` is a **2D canvas diagram** illustrating `D9`, `D10`, `D11` driving the 3 resistors and LEDs, not a photorealistic UNO render.

### Exact Pin-by-Pin Wiring Table

| Arduino UNO Pin | MCU Port / Function | Net Name | Series Resistor | LED & Polarity | Return |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`5V`** | 5 V Power Out | `+5V` | — | `C1` Pin 1 (`100 nF 50V`) | `GND` (`C1` Pin 2) |
| **`GND`** (`GND1`/`GND2`) | Ground Reference | `GND` | — | All LED Cathodes + `C1` Pin 2 | `GND` |
| **`D9`** | `PB1 / OC1A` (GPIO/PWM) | `LED_RED_DRV` | `R1` (`330 Ω`) | `D1` **Red LED** (Pin 2 Anode → Pin 1 Cathode) | `GND` |
| **`D10`** | `PB2 / OC1B` (GPIO/PWM) | `LED_GREEN_DRV` | `R2` (`220 Ω`) | `D2` **Green LED** (Pin 2 Anode → Pin 1 Cathode) | `GND` |
| **`D11`** | `PB3 / OC2A` (GPIO/PWM) | `LED_BLUE_DRV` | `R3` (`220 Ω`) | `D3` **Blue LED** (Pin 2 Anode → Pin 1 Cathode) | `GND` |

---

## 3. Is the Simulation Real or Fake? (100% Honest Audit)

### What IS Real
1. **Real Physics / Circuit Solver:** `sim/blinker.cir` was solved by **`ngspice` compiled to WebAssembly** (`eecircuit-engine`), evaluating nonlinear Shockley diode equations (`.model D_RED`, `D_GREEN`, `D_BLUE`) and KVL/KCL across `0–1800 ms` (`236` samples, `0` solver errors).
2. **Real Measured Numbers in `waveforms.json` & `simulation_demo.html`:** Every voltage and current plotted in `simulation_demo.html` comes directly from those `236` `eecircuit-engine` output samples:
   - `RED_ON` (`t = 207 ms`): `V(d9) = 5.00 V`, `V(d1_a) = 1.73 V`, `I_RED = 9.90 mA`
   - `GRN_ON` (`t = 601 ms`): `V(d10) = 5.00 V`, `V(d2_a) = 2.07 V`, `I_GRN = 13.33 mA`
   - `BLU_ON` (`t = 1001 ms`): `V(d11) = 5.00 V`, `V(d3_a) = 3.11 V`, `I_BLU = 8.58 mA`
   - `ALL_ON` (`t = 1401 ms`): `I_total = 31.81 mA` (`9.90 + 13.33 + 8.58 mA`)
   - `ALL_OFF` (`t = 1701 ms`): `0.00 V`, `0.00 mA`
3. **Real KiCad Parsing:** `@vajradhir/kicanvas-core` parsed `board.kicad_sch` (`15` wires, `26` symbol entries) and `board.kicad_pcb` (`8` footprints, `13` `F.Cu` trace segments) inside the live Vajra-Dhīr EDA workstation (`http://127.0.0.1:41900`).

### What is Simplified / Mocked / Not Executed (Honest Limitations)
1. **Arduino Firmware (`.ino`) Was NOT Emulated on an AVR CPU:** There is no `simavr` or `Renode` ATmega328P execution running `arduino_uno_rgb_blinker.ino`. Instead, `VD9`, `VD10`, and `VD11` in `blinker.cir` are **ideal `PWL` (piecewise-linear) `0 V / 5 V` sources** manually programmed to match the `.ino` `400 ms` blink sequence.
2. **Ideal GPIO Output Stage:** Real ATmega328P I/O pins have ~20–30 Ω internal output resistance (dropping `5.0 V` slightly to ~`4.7–4.8 V` at `10–13 mA`). Because `blinker.cir` uses ideal `5.00 V` sources, real hardware LED currents will be ~5–8% lower than the simulated values.
3. **Generic Diode SPICE Models:** `D_RED`, `D_GREEN`, and `D_BLUE` use generic parameters (`IS`, `N`, `RS`) approximating typical 5 mm LED forward voltages (`1.73 V`, `2.07 V`, `3.11 V`), not manufacturer `.lib` spice subcircuits.
4. **Workstation `Lab & Sim` Tab vs. Standalone `simulation_demo.html`:**
   - Inside Vajra-Dhīr EDA's **Lab & Sim** tab, `Sim (F6)` displays the built-in buck-converter PDN/Bode demo view, and `POST /api/v1/sim/tran` returned HTTP `500` because native `ngspice.dll` is not installed on this Windows host.
   - Because of that, the 3-LED transient simulation was run via `eecircuit-engine` WASM from the CLI and visualized in `sim/simulation_demo.html`.
5. **External KiCad ERC/DRC Not Run:** `POST /api/v1/kicad/erc` returned HTTP `404` because `kicad-cli` is not installed on `PATH`.
6. **No Physical Hardware Build:** Status is unfabricated (`NOT_FABRICATED`); no real Arduino UNO or PCB has been wired or measured with a multimeter/oscilloscope.
