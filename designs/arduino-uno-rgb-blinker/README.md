# Arduino UNO R3 - 3-LED (Red, Green, Blue) Blinker

## Verified Connections (5V GPIO, Active-HIGH)
- **U1 (Arduino UNO R3)** `D9 (PB1/OC1A)` -> **R1 (330 ohm)** -> **D1 Red LED (Anode -> Cathode)** -> **GND** (`~9.1 mA` @ `Vf = 2.0V`)
- **U1 (Arduino UNO R3)** `D10 (PB2/OC1B)` -> **R2 (220 ohm)** -> **D2 Green LED (Anode -> Cathode)** -> **GND** (`~12.7 mA` @ `Vf = 2.2V`)
- **U1 (Arduino UNO R3)** `D11 (PB3/OC2A)` -> **R3 (220 ohm)** -> **D3 Blue LED (Anode -> Cathode)** -> **GND** (`~8.2 mA` @ `Vf = 3.2V`)
- **C1 (100 nF 50V)** decoupling capacitor across `+5V` and `GND`.
