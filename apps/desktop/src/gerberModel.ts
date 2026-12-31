/**
 * Pure integer-nanometer Gerber X2 primitive model & RS-274X parser (S4.02).
 * No raw HTML/SVG string sinks, no float geometry storage.
 */

export interface GerberPadFlash {
  kind: 'flash';
  shape: 'circle' | 'rect';
  xNm: bigint;
  yNm: bigint;
  widthNm: bigint;
  heightNm: bigint;
  aperture: number;
}

export interface GerberTraceSeg {
  kind: 'trace';
  x1Nm: bigint;
  y1Nm: bigint;
  x2Nm: bigint;
  y2Nm: bigint;
  widthNm: bigint;
  aperture: number;
}

export interface GerberRegion {
  kind: 'region';
  points: Array<{ xNm: bigint; yNm: bigint }>;
}

export type GerberPrimitive = GerberPadFlash | GerberTraceSeg | GerberRegion;

export interface GerberBoundsNm {
  minXNm: bigint;
  minYNm: bigint;
  maxXNm: bigint;
  maxYNm: bigint;
}

export interface GerberViewportTransform {
  scalePxPerNm: number;
  offsetXPx: number;
  offsetYPx: number;
}

const FSLA_RE = /^%FSLAX(\d)(\d)Y(\d)(\d)\*%$/;
const MO_RE = /^%MO(MM|IN)\*%$/;
const AD_CIRCLE_RE = /^%ADD(\d+)C,([0-9.]+)(?:X[0-9.]+)*\*%$/;
const AD_RECT_RE = /^%ADD(\d+)[RO],([0-9.]+)X([0-9.]+)(?:X[0-9.]+)*\*%$/;
const AD_ROUNDRECT_RE = /^%ADD(\d+)RoundRect,([0-9.-]+(?:X[0-9.-]+){8,9})\*%$/;
const D_SEL_RE = /^(?:G54)?D(\d+)\*$/;
const XYD_RE = /^(?:G0[123])?(?:X(-?\d+))?(?:Y(-?\d+))?D0([123])\*$/;

function parseFixedToNm(digits: string, fracDigits: number, unitScaleNm: bigint): bigint {
  const neg = digits.startsWith('-');
  const absStr = neg ? digits.slice(1) : digits;
  if (!/^\d+$/.test(absStr)) {
    throw new Error(`INVALID_SCHEMA: invalid Gerber coordinate '${digits}'`);
  }
  const scaled = BigInt(absStr) * unitScaleNm;
  const denom = 10n ** BigInt(fracDigits);
  const val = scaled / denom;
  return neg ? -val : val;
}

function decimalMmToNm(raw: string, unitScaleNm: bigint): bigint {
  const parts = raw.split('.');
  if (parts.length > 2 || !/^\d+$/.test(parts[0] || '0') || (parts[1] !== undefined && !/^\d+$/.test(parts[1]))) {
    throw new Error(`INVALID_SCHEMA: invalid Gerber aperture size '${raw}'`);
  }
  const intPart = parts[0] || '0';
  const fracPart = parts[1] || '';
  const combined = BigInt(intPart + fracPart);
  const denom = 10n ** BigInt(fracPart.length);
  return (combined * unitScaleNm) / denom;
}

function signedDecimalToNm(raw: string, unitScaleNm: bigint): bigint {
  const neg = raw.startsWith('-');
  const absRaw = neg ? raw.slice(1) : raw;
  const val = decimalMmToNm(absRaw, unitScaleNm);
  return neg ? -val : val;
}

export function parseRs274xSubset(text: string): {
  primitives: GerberPrimitive[];
  bounds: GerberBoundsNm | null;
  units: 'MM' | 'IN';
} {
  let fracX = -1;
  let fracY = -1;
  let units: 'MM' | 'IN' = 'MM';
  let unitScaleNm = 1_000_000n;
  const apertures = new Map<number, { shape: 'circle' | 'rect'; widthNm: bigint; heightNm: bigint }>();
  let currentAp = -1;
  let curX = 0n;
  let curY = 0n;
  let inMacro = false;
  let inRegion = false;
  let regionPts: Array<{ xNm: bigint; yNm: bigint }> = [];
  const primitives: GerberPrimitive[] = [];

  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('G04') || line === 'M02*') {
      continue;
    }
    if (inMacro) {
      if (line.endsWith('%')) {
        inMacro = false;
      }
      continue;
    }
    if (line.startsWith('%AM')) {
      if (!line.endsWith('*%')) {
        inMacro = true;
      }
      continue;
    }
    if (line.startsWith('%TF.') || line.startsWith('%TA.') || line.startsWith('%TO.') || line === '%TD*%') {
      continue;
    }
    if (line.startsWith('%LP')) {
      continue;
    }
    if (line === 'G36*') {
      inRegion = true;
      regionPts = [];
      continue;
    }
    if (line === 'G37*') {
      if (inRegion && regionPts.length >= 3) {
        primitives.push({ kind: 'region', points: regionPts });
      }
      inRegion = false;
      regionPts = [];
      continue;
    }
    if (line.startsWith('%FSLA')) {
      const m = FSLA_RE.exec(line);
      if (!m) {
        throw new Error(`INVALID_SCHEMA: malformed RS-274X FSLA header '${line}'`);
      }
      const ix = Number(m[1]);
      const fx = Number(m[2]);
      const iy = Number(m[3]);
      const fy = Number(m[4]);
      if (ix < 1 || ix > 6 || iy < 1 || iy > 6 || fx < 1 || fx > 9 || fy < 1 || fy > 9) {
        throw new Error(`INVALID_SCHEMA: out-of-range RS-274X FSLA digits '${line}'`);
      }
      fracX = fx;
      fracY = fy;
      continue;
    }
    const mo = MO_RE.exec(line);
    if (mo) {
      units = mo[1] as 'MM' | 'IN';
      unitScaleNm = units === 'MM' ? 1_000_000n : 25_400_000n;
      continue;
    }
    const ad = AD_CIRCLE_RE.exec(line);
    if (ad) {
      const code = Number(ad[1]);
      if (code < 10) {
        throw new Error(`INVALID_SCHEMA: aperture D${code} must be >= 10`);
      }
      const d = decimalMmToNm(ad[2], unitScaleNm);
      apertures.set(code, { shape: 'circle', widthNm: d, heightNm: d });
      continue;
    }
    const adr = AD_RECT_RE.exec(line);
    if (adr) {
      const code = Number(adr[1]);
      if (code < 10) {
        throw new Error(`INVALID_SCHEMA: aperture D${code} must be >= 10`);
      }
      apertures.set(code, {
        shape: 'rect',
        widthNm: decimalMmToNm(adr[2], unitScaleNm),
        heightNm: decimalMmToNm(adr[3], unitScaleNm),
      });
      continue;
    }
    const adrr = AD_ROUNDRECT_RE.exec(line);
    if (adrr) {
      const code = Number(adrr[1]);
      if (code < 10) {
        throw new Error(`INVALID_SCHEMA: aperture D${code} must be >= 10`);
      }
      const nums = adrr[2].split('X').map((s) => signedDecimalToNm(s, unitScaleNm));
      const rNm = nums[0] < 0n ? -nums[0] : nums[0];
      let minX = nums[1];
      let maxX = nums[1];
      let minY = nums[2];
      let maxY = nums[2];
      for (let idx = 3; idx < 9; idx += 2) {
        if (nums[idx] < minX) minX = nums[idx];
        if (nums[idx] > maxX) maxX = nums[idx];
        if (nums[idx + 1] < minY) minY = nums[idx + 1];
        if (nums[idx + 1] > maxY) maxY = nums[idx + 1];
      }
      apertures.set(code, {
        shape: 'rect',
        widthNm: (maxX - minX) + 2n * rNm,
        heightNm: (maxY - minY) + 2n * rNm,
      });
      continue;
    }
    const dsel = D_SEL_RE.exec(line);
    if (dsel) {
      const code = Number(dsel[1]);
      if (code >= 10) {
        currentAp = code;
      }
      continue;
    }
    const xyd = XYD_RE.exec(line);
    if (xyd) {
      if (fracX < 0 || fracY < 0) {
        throw new Error('INVALID_SCHEMA: Gerber coordinates encountered before %FSLA header');
      }
      const nextX = xyd[1] !== undefined ? parseFixedToNm(xyd[1], fracX, unitScaleNm) : curX;
      const nextY = xyd[2] !== undefined ? parseFixedToNm(xyd[2], fracY, unitScaleNm) : curY;
      const op = xyd[3];
      if (inRegion) {
        if (op === '2') {
          if (regionPts.length >= 3) {
            primitives.push({ kind: 'region', points: regionPts });
          }
          regionPts = [{ xNm: nextX, yNm: nextY }];
        } else if (op === '1') {
          if (regionPts.length === 0) {
            regionPts.push({ xNm: curX, yNm: curY });
          }
          regionPts.push({ xNm: nextX, yNm: nextY });
        }
        curX = nextX;
        curY = nextY;
        continue;
      }
      if (op === '1') {
        const ap = apertures.get(currentAp);
        if (ap === undefined) {
          throw new Error(`INVALID_SCHEMA: D01 draw using undefined aperture D${currentAp}`);
        }
        primitives.push({
          kind: 'trace',
          x1Nm: curX,
          y1Nm: curY,
          x2Nm: nextX,
          y2Nm: nextY,
          widthNm: ap.widthNm,
          aperture: currentAp,
        });
      } else if (op === '3') {
        const ap = apertures.get(currentAp);
        if (ap === undefined) {
          throw new Error(`INVALID_SCHEMA: D03 flash using undefined aperture D${currentAp}`);
        }
        primitives.push({
          kind: 'flash',
          shape: ap.shape,
          xNm: nextX,
          yNm: nextY,
          widthNm: ap.widthNm,
          heightNm: ap.heightNm,
          aperture: currentAp,
        });
      }
      curX = nextX;
      curY = nextY;
    }
  }

  return {
    primitives,
    bounds: computeGerberBounds(primitives),
    units,
  };
}

export function computeGerberBounds(primitives: GerberPrimitive[]): GerberBoundsNm | null {
  if (primitives.length === 0) {
    return null;
  }
  let minX = 0n;
  let minY = 0n;
  let maxX = 0n;
  let maxY = 0n;
  let init = false;

  const expand = (x: bigint, y: bigint, rx: bigint, ry: bigint): void => {
    const lx = x - rx;
    const rxEdge = x + rx;
    const ly = y - ry;
    const ryEdge = y + ry;
    if (!init) {
      minX = lx;
      maxX = rxEdge;
      minY = ly;
      maxY = ryEdge;
      init = true;
      return;
    }
    if (lx < minX) minX = lx;
    if (rxEdge > maxX) maxX = rxEdge;
    if (ly < minY) minY = ly;
    if (ryEdge > maxY) maxY = ryEdge;
  };

  for (const p of primitives) {
    if (p.kind === 'flash') {
      expand(p.xNm, p.yNm, p.widthNm / 2n, p.heightNm / 2n);
    } else if (p.kind === 'trace') {
      const r = p.widthNm / 2n;
      expand(p.x1Nm, p.y1Nm, r, r);
      expand(p.x2Nm, p.y2Nm, r, r);
    } else {
      for (const pt of p.points) {
        expand(pt.xNm, pt.yNm, 0n, 0n);
      }
    }
  }
  return { minXNm: minX, minYNm: minY, maxXNm: maxX, maxYNm: maxY };
}

export function fitGerberViewport(
  bounds: GerberBoundsNm | null,
  canvasWidthPx: number,
  canvasHeightPx: number,
  paddingPx = 16,
): GerberViewportTransform {
  if (!bounds || canvasWidthPx <= 0 || canvasHeightPx <= 0) {
    return { scalePxPerNm: 1e-6, offsetXPx: 0, offsetYPx: 0 };
  }
  const wNm = Number(bounds.maxXNm - bounds.minXNm);
  const hNm = Number(bounds.maxYNm - bounds.minYNm);
  const availW = Math.max(1, canvasWidthPx - 2 * paddingPx);
  const availH = Math.max(1, canvasHeightPx - 2 * paddingPx);
  const sx = wNm > 0 ? availW / wNm : availW;
  const sy = hNm > 0 ? availH / hNm : availH;
  const scale = Math.min(sx, sy);
  const cxNm = Number(bounds.minXNm + bounds.maxXNm) / 2;
  const cyNm = Number(bounds.minYNm + bounds.maxYNm) / 2;
  return {
    scalePxPerNm: Number.isFinite(scale) && scale > 0 ? scale : 1e-6,
    offsetXPx: canvasWidthPx / 2 - cxNm * scale,
    offsetYPx: canvasHeightPx / 2 + cyNm * scale,
  };
}
