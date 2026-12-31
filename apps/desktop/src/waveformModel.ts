/**
 * Pure uPlot waveform normalizer & peak-preserving decimation (S4.02).
 */

export interface WaveformMetrics {
  sampleCount: number;
  minV: number;
  maxV: number;
  meanV: number;
  rippleMvPp: number;
  overshootPct: number;
  settlingTimeUs: number;
}

export interface NormalizedWaveform {
  timeS: number[];
  voltageV: number[];
  metrics: WaveformMetrics;
}

export function normalizeWaveformSeries(
  timeS: number[],
  voltageV: number[],
  targetNominalV: number,
  maxPoints = 2000,
): NormalizedWaveform {
  if (timeS.length !== voltageV.length) {
    throw new Error('INVALID_SCHEMA: timeS and voltageV lengths must match');
  }
  if (timeS.length === 0) {
    throw new Error('INVALID_SCHEMA: waveform series must be non-empty');
  }
  if (!Number.isFinite(targetNominalV)) {
    throw new Error('INVALID_SCHEMA: targetNominalV must be finite');
  }
  if (!Number.isInteger(maxPoints) || maxPoints < 4) {
    throw new Error('INVALID_SCHEMA: maxPoints must be an integer >= 4');
  }

  let prevT = -Infinity;
  let minV = Infinity;
  let maxV = -Infinity;
  let sum = 0;

  for (let i = 0; i < timeS.length; i += 1) {
    const t = timeS[i];
    const v = voltageV[i];
    if (!Number.isFinite(t) || !Number.isFinite(v)) {
      throw new Error(`INVALID_SCHEMA: non-finite waveform value at index ${i}`);
    }
    if (i > 0 && t <= prevT) {
      throw new Error(`INVALID_SCHEMA: waveform time axis must be strictly increasing at index ${i}`);
    }
    prevT = t;
    if (v < minV) minV = v;
    if (v > maxV) maxV = v;
    sum += v;
  }

  const meanV = sum / voltageV.length;
  const tailStart = Math.floor(voltageV.length * 0.6);
  let tailMin = Infinity;
  let tailMax = -Infinity;
  for (let i = tailStart; i < voltageV.length; i += 1) {
    const v = voltageV[i];
    if (v < tailMin) tailMin = v;
    if (v > tailMax) tailMax = v;
  }
  const rippleMvPp = Math.max(0, (tailMax - tailMin) * 1000);
  const overshootPct =
    targetNominalV > 0 ? Math.max(0, ((maxV - targetNominalV) / targetNominalV) * 100) : 0;

  const band = Math.max(0.05, Math.abs(targetNominalV) * 0.05);
  let settledIdx = 0;
  for (let i = voltageV.length - 1; i >= 0; i -= 1) {
    if (Math.abs(voltageV[i] - targetNominalV) > band) {
      settledIdx = Math.min(voltageV.length - 1, i + 1);
      break;
    }
  }
  const settlingTimeUs = timeS[settledIdx] * 1e6;

  // Peak-preserving min/max bucket decimation so transient spikes never vanish
  let outT = timeS;
  let outV = voltageV;
  if (timeS.length > maxPoints) {
    const bucketCount = Math.floor((maxPoints - 2) / 2);
    const bucketSize = (timeS.length - 2) / bucketCount;
    outT = [timeS[0]];
    outV = [voltageV[0]];
    for (let b = 0; b < bucketCount; b += 1) {
      const start = 1 + Math.floor(b * bucketSize);
      const end = Math.min(timeS.length - 1, 1 + Math.floor((b + 1) * bucketSize));
      if (start >= end) continue;
      let loIdx = start;
      let hiIdx = start;
      for (let i = start + 1; i < end; i += 1) {
        if (voltageV[i] < voltageV[loIdx]) loIdx = i;
        if (voltageV[i] > voltageV[hiIdx]) hiIdx = i;
      }
      if (loIdx <= hiIdx) {
        outT.push(timeS[loIdx]);
        outV.push(voltageV[loIdx]);
        if (hiIdx !== loIdx) {
          outT.push(timeS[hiIdx]);
          outV.push(voltageV[hiIdx]);
        }
      } else {
        outT.push(timeS[hiIdx]);
        outV.push(voltageV[hiIdx]);
        outT.push(timeS[loIdx]);
        outV.push(voltageV[loIdx]);
      }
    }
    outT.push(timeS[timeS.length - 1]);
    outV.push(voltageV[voltageV.length - 1]);
  }

  return {
    timeS: outT,
    voltageV: outV,
    metrics: {
      sampleCount: timeS.length,
      minV: Number(minV.toFixed(6)),
      maxV: Number(maxV.toFixed(6)),
      meanV: Number(meanV.toFixed(6)),
      rippleMvPp: Number(rippleMvPp.toFixed(3)),
      overshootPct: Number(overshootPct.toFixed(3)),
      settlingTimeUs: Number(settlingTimeUs.toFixed(3)),
    },
  };
}
