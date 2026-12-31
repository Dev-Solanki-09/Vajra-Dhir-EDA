---
name: ee-digital-comms-i2c-spi-uart-can-rs485
title: "Industrial & Digital Comms: I2C, SPI, UART, CAN-FD & RS-485"
description: "Design glitch-free wired communication buses: I2C rise-time pull-up bounds (<=400pF), SPI daisy/series damping, UART crossover verification, CAN 120-Ohm split termination, and RS-485 fail-safe biasing."
license: Apache-2.0
tags: [i2c, spi, uart, can, can-fd, rs485, pullup, termination]
version: 1.0.0
---

# Digital & Industrial Communications Bus Engineering

## 1. I2C Pull-Up & Bus Capacitance Sizing
- Max total bus capacitance `C_bus <= 400 pF` (Standard/Fast 100/400 kHz).
- Pull-up bounds:
  - `R_p(min) = (V_DD - V_OL(max)) / I_OL` (`>= (3.3 - 0.4) / 0.003 = 967 Ohm`; typical `2.2 kOhm – 4.7 kOhm`).
  - `R_p(max) = t_r / (0.8473 * C_bus)` (`1000 ns` max rise @ 100kHz, `300 ns` @ 400kHz -> with `C_bus = 100 pF`, `R_p(max) = 3.5 kOhm` for Fast Mode!).
- Both `SDA` AND `SCL` require pull-ups on ONLY ONE bus segment per voltage domain; scan for duplicate 7-bit slave addresses via Z3.

## 2. CAN / CAN-FD & RS-485 Robust Termination
- **CAN/CAN-FD (`FG-11`):** `120 Ohm` differential termination across `CANH-CANL` ONLY at the two physical bus ends; prefer **split termination** (`60.4 Ohm + 60.4 Ohm` with `4.7 nF / 100V` C0G center-tap to GND) for high-frequency common-mode noise rejection + low-C ESD diode (`PESD2CAN`).
- **RS-485:** `120 Ohm` termination + external fail-safe biasing (`560-680 Ohm` pull-up on A/`+` to 3.3V/5V and pull-down on B/`-` to GND) if transceiver isn't true fail-safe (`>= 200 mV` idle differential).
- **SPI (`>= 20 MHz`):** Add `22-33 Ohm` source series termination resistors near MCU `SCK`/`MOSI` driver pins to damp overshoot.
