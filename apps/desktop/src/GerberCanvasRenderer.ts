/**
 * Pure Canvas2D Gerber X2 renderer (S4.02) — no raw HTML/SVG string sinks.
 */

import {
  type GerberBoundsNm,
  type GerberPrimitive,
  fitGerberViewport,
} from './gerberModel.ts';

export function renderGerberToCanvas(
  ctx: CanvasRenderingContext2D,
  primitives: GerberPrimitive[],
  bounds: GerberBoundsNm | null,
  widthPx: number,
  heightPx: number,
  copperColor = '#38BDF8',
): void {
  ctx.clearRect(0, 0, widthPx, heightPx);
  ctx.fillStyle = '#0B0E14';
  ctx.fillRect(0, 0, widthPx, heightPx);

  if (!bounds || primitives.length === 0) {
    return;
  }
  const xf = fitGerberViewport(bounds, widthPx, heightPx, 20);
  ctx.fillStyle = copperColor;
  ctx.strokeStyle = copperColor;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  for (const prim of primitives) {
    if (prim.kind === 'flash') {
      const cx = Number(prim.xNm) * xf.scalePxPerNm + xf.offsetXPx;
      const cy = -Number(prim.yNm) * xf.scalePxPerNm + xf.offsetYPx;
      if (prim.shape === 'rect') {
        const w = Math.max(1.5, Number(prim.widthNm) * xf.scalePxPerNm);
        const h = Math.max(1.5, Number(prim.heightNm) * xf.scalePxPerNm);
        ctx.fillRect(cx - w / 2, cy - h / 2, w, h);
      } else {
        const r = Math.max(1.5, (Number(prim.widthNm) / 2) * xf.scalePxPerNm);
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (prim.kind === 'trace') {
      const x1 = Number(prim.x1Nm) * xf.scalePxPerNm + xf.offsetXPx;
      const y1 = -Number(prim.y1Nm) * xf.scalePxPerNm + xf.offsetYPx;
      const x2 = Number(prim.x2Nm) * xf.scalePxPerNm + xf.offsetXPx;
      const y2 = -Number(prim.y2Nm) * xf.scalePxPerNm + xf.offsetYPx;
      ctx.lineWidth = Math.max(1.2, Number(prim.widthNm) * xf.scalePxPerNm);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    } else if (prim.points.length >= 3) {
      ctx.beginPath();
      ctx.moveTo(
        Number(prim.points[0].xNm) * xf.scalePxPerNm + xf.offsetXPx,
        -Number(prim.points[0].yNm) * xf.scalePxPerNm + xf.offsetYPx,
      );
      for (let i = 1; i < prim.points.length; i += 1) {
        ctx.lineTo(
          Number(prim.points[i].xNm) * xf.scalePxPerNm + xf.offsetXPx,
          -Number(prim.points[i].yNm) * xf.scalePxPerNm + xf.offsetYPx,
        );
      }
      ctx.closePath();
      ctx.fill();
    }
  }
}
