CREATE TABLE IF NOT EXISTS vault_symbols (
    symbol_lib_id VARCHAR PRIMARY KEY,
    source_repo VARCHAR,
    source_sha256 VARCHAR,
    pin_count INTEGER,
    default_fp VARCHAR,
    raw_sexpr VARCHAR
);

CREATE TABLE IF NOT EXISTS vault_symbol_pins (
    symbol_lib_id VARCHAR,
    pin_number VARCHAR,
    pin_name VARCHAR,
    elec_type VARCHAR,
    x_nm BIGINT,
    y_nm BIGINT,
    rot_mdeg INTEGER,
    abs_min_mv INTEGER,
    abs_max_mv INTEGER,
    max_current_ma DOUBLE,
    requires_cap_nf DOUBLE,
    internal_rd_ohm DOUBLE,
    pull_bias VARCHAR,
    PRIMARY KEY (symbol_lib_id, pin_number)
);

CREATE TABLE IF NOT EXISTS vault_footprints (
    footprint_id VARCHAR PRIMARY KEY,
    source_repo VARCHAR,
    source_sha256 VARCHAR,
    pad_count INTEGER,
    unique_pin_cnt INTEGER,
    has_courtyard BOOLEAN,
    has_pin1_mark BOOLEAN,
    crtyd_min_x_nm BIGINT,
    crtyd_min_y_nm BIGINT,
    crtyd_max_x_nm BIGINT,
    crtyd_max_y_nm BIGINT,
    step_rel_path VARCHAR,
    step_offset_json VARCHAR,
    raw_sexpr VARCHAR
);

CREATE TABLE IF NOT EXISTS vault_footprint_pads (
    footprint_id VARCHAR,
    pad_index INTEGER,
    pad_number VARCHAR,
    pad_type VARCHAR,
    pad_shape VARCHAR,
    x_nm BIGINT,
    y_nm BIGINT,
    size_x_nm BIGINT,
    size_y_nm BIGINT,
    drill_nm BIGINT,
    layers_json VARCHAR,
    PRIMARY KEY (footprint_id, pad_index)
);

CREATE TABLE IF NOT EXISTS vault_parts (
    part_uid VARCHAR PRIMARY KEY,
    mpn VARCHAR,
    manufacturer VARCHAR,
    lcsc_id VARCHAR,
    jlc_part_class VARCHAR,
    lifecycle_status VARCHAR,
    in_stock_qty INTEGER,
    unit_price_usd DOUBLE,
    distributor_json VARCHAR,
    category VARCHAR,
    symbol_lib_id VARCHAR,
    footprint_id VARCHAR,
    datasheet_sha256 VARCHAR,
    datasheet_json VARCHAR,
    spice_model_ref VARCHAR,
    verified_level VARCHAR
);

CREATE TABLE IF NOT EXISTS vault_derating_curves (
    part_uid VARCHAR,
    curve_kind VARCHAR,
    provenance VARCHAR,
    points_json VARCHAR,
    PRIMARY KEY (part_uid, curve_kind)
);

CREATE TABLE IF NOT EXISTS vault_datasheet_citations (
    citation_id VARCHAR PRIMARY KEY,
    part_uid VARCHAR,
    pdf_sha256 VARCHAR,
    page_num INTEGER,
    crop_png_sha256 VARCHAR,
    bbox_json VARCHAR,
    verified_by VARCHAR,
    verified_at_utc VARCHAR
);

CREATE TABLE IF NOT EXISTS vault_silicon_errata (
    errata_id VARCHAR PRIMARY KEY,
    mpn_family VARCHAR,
    severity VARCHAR,
    condition_expr VARCHAR,
    mitigation_text VARCHAR,
    source_url VARCHAR
);
