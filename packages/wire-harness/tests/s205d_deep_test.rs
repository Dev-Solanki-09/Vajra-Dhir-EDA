use vd_wire_harness::*;

#[test]
fn test_exact_awg_physics_and_iec60757_codes() {
    let gauges = [
        AwgGauge::Awg18,
        AwgGauge::Awg20,
        AwgGauge::Awg22,
        AwgGauge::Awg24,
        AwgGauge::Awg26,
        AwgGauge::Awg28,
        AwgGauge::Awg30,
    ];
    for w in gauges.windows(2) {
        assert!(w[0].area_mm2() > w[1].area_mm2(), "area must strictly decrease with higher AWG");
        assert!(
            w[0].resistance_ohms_per_m() < w[1].resistance_ohms_per_m(),
            "resistance must strictly increase with higher AWG"
        );
    }

    let colors = [
        Iec60757Color::Black,
        Iec60757Color::Brown,
        Iec60757Color::Red,
        Iec60757Color::Orange,
        Iec60757Color::Yellow,
        Iec60757Color::Green,
        Iec60757Color::Blue,
        Iec60757Color::Violet,
        Iec60757Color::Grey,
        Iec60757Color::White,
    ];
    let mut codes: Vec<&str> = colors.iter().map(Iec60757Color::code).collect();
    codes.sort_unstable();
    codes.dedup();
    assert_eq!(codes.len(), 10);

    let conns = vec![
        HarnessConnector { designator: "J1".into(), mpn: "PH-2".into(), pin_count: 2 },
        HarnessConnector { designator: "J2".into(), mpn: "PH-2".into(), pin_count: 2 },
    ];
    let wires = vec![HarnessWire {
        signal_name: "PWR".into(),
        from_connector: "J1".into(),
        from_pin: 1,
        to_connector: "J2".into(),
        to_pin: 1,
        gauge: AwgGauge::Awg22,
        color: Iec60757Color::Red,
        length_mm: 250.0,
        rated_current_a: 1.5,
        is_twisted_pair: false,
        pair_partner_signal: None,
    }];
    let rep = WireHarnessCompiler::try_compile("PWR_TEST", &conns, &wires).expect("valid harness");
    // R = 0.0530 ohm/m * 0.25 m = 0.01325 ohm; Vdrop = 1.5 * 0.01325 * 1000 = 19.875 mV
    assert!((rep.wiring_table[0].calculated_resistance_ohms - 0.01325).abs() < 1e-9);
    assert!((rep.wiring_table[0].voltage_drop_mv - 19.875).abs() < 1e-9);
    // Copper mass = 0.326 mm^2 * 250 mm * 0.00896 g/mm^3 = 0.73024 g
    assert!((rep.total_copper_mass_g - 0.73024).abs() < 1e-9);
}

#[test]
fn test_strict_compile_rejections() {
    let conns = vec![
        HarnessConnector { designator: "J1".into(), mpn: "PH-2".into(), pin_count: 2 },
        HarnessConnector { designator: "J2".into(), mpn: "PH-2".into(), pin_count: 2 },
    ];
    let base = HarnessWire {
        signal_name: "S1".into(),
        from_connector: "J1".into(),
        from_pin: 1,
        to_connector: "J2".into(),
        to_pin: 1,
        gauge: AwgGauge::Awg24,
        color: Iec60757Color::Blue,
        length_mm: 100.0,
        rated_current_a: 0.5,
        is_twisted_pair: false,
        pair_partner_signal: None,
    };

    let mut bad_conn = base.clone();
    bad_conn.from_connector = "J9".into();
    assert!(matches!(
        WireHarnessCompiler::try_compile("H", &conns, &[bad_conn]),
        Err(HarnessError::UnknownConnector(_))
    ));

    let mut bad_pin = base.clone();
    bad_pin.to_pin = 3;
    assert!(matches!(
        WireHarnessCompiler::try_compile("H", &conns, &[bad_pin]),
        Err(HarnessError::PinOutOfBounds { .. })
    ));

    let dup_wire = HarnessWire { signal_name: "S2".into(), to_pin: 2, ..base.clone() };
    assert!(matches!(
        WireHarnessCompiler::try_compile("H", &conns, &[base.clone(), dup_wire]),
        Err(HarnessError::DuplicatePinTermination { .. })
    ));

    let mut bad_len = base.clone();
    bad_len.length_mm = f64::NAN;
    assert!(matches!(
        WireHarnessCompiler::try_compile("H", &conns, &[bad_len]),
        Err(HarnessError::InvalidWireLength { .. })
    ));

    let mut bad_cur = base.clone();
    bad_cur.rated_current_a = -0.1;
    assert!(matches!(
        WireHarnessCompiler::try_compile("H", &conns, &[bad_cur]),
        Err(HarnessError::InvalidCurrent { .. })
    ));

    let mut bad_tp = base;
    bad_tp.is_twisted_pair = true;
    bad_tp.pair_partner_signal = Some("MISSING".into());
    assert!(matches!(
        WireHarnessCompiler::try_compile("H", &conns, &[bad_tp]),
        Err(HarnessError::InvalidTwistedPair { .. })
    ));
}

#[test]
fn test_yaml_crossover_pin_mapping_and_rejections() {
    let crossover = r#"
connectors:
  J1:
    type: JST-GH-4
    pins: [1, 2, 3, 4]
  J2:
    type: JST-GH-4
    pins: [1, 2, 3, 4]

cables:
  W1:
    gauge: 26 AWG
    length: 0.5
    colors: [BK, RD, BU, GN]

connections:
  -
    - J1: [1, 3]
    - W1: [2, 4]
    - J2: [4, 2]
"#;
    let rep = WireHarnessCompiler::try_parse_yaml_and_compile("XOVER", crossover).expect("valid crossover");
    assert_eq!(rep.total_wires_count, 2);
    assert_eq!(rep.wiring_table[0].from_endpoint, "J1:1");
    assert_eq!(rep.wiring_table[0].to_endpoint, "J2:4");
    assert_eq!(rep.wiring_table[0].color_code, "RD");
    assert_eq!(rep.wiring_table[1].from_endpoint, "J1:3");
    assert_eq!(rep.wiring_table[1].to_endpoint, "J2:2");
    assert_eq!(rep.wiring_table[1].color_code, "GN");
    assert_eq!(rep.wiring_table[0].cut_length_mm, 510.0);

    // Non-numeric length must fail closed
    let bad_len = crossover.replace("0.5", "not_a_number");
    assert!(matches!(
        WireHarnessCompiler::try_parse_yaml_and_compile("BAD", &bad_len),
        Err(HarnessError::InvalidYaml(_))
    ));

    // Pin count mismatch must fail closed
    let bad_pins = crossover.replace("J2: [4, 2]", "J2: [1, 2, 3]");
    assert!(matches!(
        WireHarnessCompiler::try_parse_yaml_and_compile("BAD", &bad_pins),
        Err(HarnessError::InvalidYaml(_))
    ));

    // Unsupported AWG must fail closed
    let bad_awg = crossover.replace("26 AWG", "12 AWG");
    assert!(matches!(
        WireHarnessCompiler::try_parse_yaml_and_compile("BAD", &bad_awg),
        Err(HarnessError::InvalidYaml(_))
    ));
}

#[test]
fn test_svg_xml_escape_and_csv_rfc4180_escaping() {
    let conns = vec![
        HarnessConnector { designator: "J1".into(), mpn: "A".into(), pin_count: 1 },
        HarnessConnector { designator: "J2".into(), mpn: "B".into(), pin_count: 1 },
    ];
    let wires = vec![HarnessWire {
        signal_name: "SIG, \"1\"".into(),
        from_connector: "J1".into(),
        from_pin: 1,
        to_connector: "J2".into(),
        to_pin: 1,
        gauge: AwgGauge::Awg24,
        color: Iec60757Color::White,
        length_mm: 100.0,
        rated_current_a: 0.2,
        is_twisted_pair: false,
        pair_partner_signal: None,
    }];
    let rep = WireHarnessCompiler::try_compile("<script>&\"'test", &conns, &wires).expect("valid");
    let svg = WireHarnessCompiler::export_svg(&rep);
    assert!(!svg.contains("<script>"));
    assert!(svg.contains("&lt;script&gt;&amp;&quot;&apos;test"));

    let csv = WireHarnessCompiler::export_cut_list_csv(&rep);
    assert!(csv.contains("\"SIG, \"\"1\"\"\""));
}
