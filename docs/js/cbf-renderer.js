/**
 * Chu Bong-Foo (朱邦復) Five-Style Parametric Brush & Stroke Decoder Engine
 * Pure JavaScript ES-Module port of src/cbf_core.py, src/build_2010_fonts.py & src/cbf_strokes.py.
 *
 * Supports:
 *   - 1992 SCG.EXE 24x24 MO24 CHANGA stroke decoding (18 classes)
 *   - 2000 CGB.EXE 128x128 ALLCON semantic vector decoding (11 classes + optical layout)
 *   - All 5 styles from 《倉頡輸入法與中文字形產生器》 Ch. 10:
 *       明體 (0x03), 黑體 (0x83), 圓體 (0x95), 楷體 (0x61), 隸體 (0x72)
 *   - Special DOS effects: BX=4 空心 (hollow), BX=5 斜體 (italic X+Y/8)
 *   - Progressive stroke-by-stroke animation, highlight inspection, Pixel Grid & SVG export
 */

export const STYLES = {
  ming: {
    key: 'ming', nameZh: '明體', fullName: '朱氏明體', clHex: '0x03',
    desc: '橫細直粗・三角鱗角・刀口起筆',
    b7Monoline: false, b6FourPhase: false, b5FrameMod: false, b4RoundBrush: false,
    wVert: 7.1, wHoriz: 2.55, xScale: 1.0, yScale: 1.0, hTiltDeg: 0.0,
  },
  hei: {
    key: 'hei', nameZh: '黑體', fullName: '朱氏黑體', clHex: '0x83',
    desc: '橫直等粗・方筆平切・現代俐落',
    b7Monoline: true, b6FourPhase: false, b5FrameMod: false, b4RoundBrush: false,
    wVert: 6.7, wHoriz: 5.9, xScale: 1.0, yScale: 1.0, hTiltDeg: 0.0,
  },
  yuan: {
    key: 'yuan', nameZh: '圓體', fullName: '朱氏圓體', clHex: '0x95',
    desc: '橫直等粗・圓起圓收・軟圓轉角',
    b7Monoline: true, b6FourPhase: false, b5FrameMod: false, b4RoundBrush: true,
    wVert: 6.5, wHoriz: 5.8, xScale: 1.0, yScale: 1.0, hTiltDeg: 0.0,
  },
  kai: {
    key: 'kai', nameZh: '楷體', fullName: '朱氏楷體', clHex: '0x61',
    desc: '四段筆形・橫畫抗肩・外鬆內緊',
    b7Monoline: false, b6FourPhase: true, b5FrameMod: true, b4RoundBrush: false,
    wVert: 6.4, wHoriz: 4.45, xScale: 0.98, yScale: 1.0, hTiltDeg: 4.2,
  },
  li: {
    key: 'li', nameZh: '隸體', fullName: '朱氏隸體', clHex: '0x72',
    desc: '扁方寬博・藏鋒平波・每字一磔',
    b7Monoline: false, b6FourPhase: true, b5FrameMod: true, b4RoundBrush: true,
    wVert: 6.8, wHoriz: 5.75, xScale: 1.06, yScale: 0.83, hTiltDeg: 0.0,
  },
};

export const CGB_FN_NAMES = [
  'UNK', 'ALLDTWC (橫)', 'ALLJBMM (直)', 'ALLODYJ (撇)', 'ALLQKMF (捺)',
  'ALLWFR (點)', 'ALLQAMO (提)', 'ALLCPI (豎鉤)', 'ALLUCPI (豎彎鉤)',
  'ALLIPI (斜鉤)', 'ALLLNE (斜線)', 'ALLNU (乙形弧)',
];

// ---------------------------------------------------------------------------
// 1. 1992 SCG.EXE MO24 CHANGA Stroke Decoder -> 0..200 Vector Strokes
// ---------------------------------------------------------------------------
function sx24(x) { return 12.0 + (Math.min(23.0, Math.max(0.0, x)) / 22.0) * 176.0; }
function sy24(y) { return 12.0 + (Math.min(23.0, Math.max(0.0, y)) / 23.0) * 176.0; }

export function scgRoutineName(retIp, parIp) {
  switch (retIp) {
    case 0x1F87: return 'DTWC (橫)';
    case 0x1F06:
      if (parIp === 0x1A1B) return 'ST0502 (豎彎鉤)';
      if (parIp === 0x1B13) return 'CPI (豎鉤)';
      if (parIp === 0x1AD6) return 'ST0504 (橫折鉤)';
      if (parIp === 0x198A) return 'JBMM+提 (豎提)';
      return 'JBMM (直)';
    case 0x20D7: return 'STR900 (撇/捺)';
    case 0x202C: return 'NEWQKMF (捺/點)';
    case 0x1C51: return 'ST0704 (捺)';
    case 0x2276: return 'RIGT (右點)';
    case 0x220A: return 'LEFTW (左點)';
    case 0x19D7: return 'ST0501 (提)';
    case 0x25DC: return 'SLANT (斜橫)';
    case 0x1BB8: return 'ST0702 (戈鉤)';
    case 0x1DD3: return 'ST0904 (彎鉤)';
    case 0x1CAC: case 0x1DAD: case 0x1DBA: case 0x1EA9: return 'STR990 (短撇)';
    case 0x1954: return 'HOOKP (短撇鉤)';
    case 0x1E66: return 'ST0A02 (巛)';
    case 0x1C10: return 'OUTOS (斜筆)';
    default: return `0x${retIp.toString(16).toUpperCase()}`;
  }
}

export function decodeSCGStrokes(rawRecs) {
  if (!rawRecs || !rawRecs.length) return [];
  const strokes = [];
  const hSpans = [];

  for (const rec of rawRecs) {
    const [retIp, x1, y1, x2] = rec;
    if (retIp === 0x1F87) {
      hSpans.push([Math.min(x1, x2), Math.max(x1, x2), y1]);
    }
  }

  const findCornerA1 = (vx, vy) => {
    for (const [xl, xr, hy] of hSpans) {
      if (Math.abs(hy - vy) <= 1.5) {
        if (Math.abs(xl - vx) <= 1.2) return 12;
        if (Math.abs(xr - vx) <= 1.2) return 22;
        if (xl < vx && vx < xr) return 32;
      }
    }
    return 0;
  };
  const findCornerA2 = (vx, vy) => {
    for (const [xl, xr, hy] of hSpans) {
      if (Math.abs(hy - vy) <= 1.5) {
        if (Math.abs(xl - vx) <= 1.2) return 13;
        if (Math.abs(xr - vx) <= 1.2) return 23;
        if (xl < vx && vx < xr) return 32;
      }
    }
    return 0;
  };

  rawRecs.forEach((rec, rawIdx) => {
    const [retIp, x1, y1, x2, y2, dh, par] = rec;
    const fx1 = +x1, fy1 = +y1, fx2 = +x2, fy2 = +y2;
    const label = scgRoutineName(retIp, par);

    if (retIp === 0x1F87) {
      const xl = Math.min(fx1, fx2), xr = Math.max(fx1, fx2);
      if (xr - xl < 0.5) return;
      const conn = (dh & 0x02) !== 0;
      strokes.push({
        stype: 1, a1: conn ? 2 : 0, a2: conn ? 2 : 0, kind: 'heng', label, rawIdx, raw: rec,
        pts: [[sx24(xl), sy24(fy1)], [sx24(xr), sy24(fy1)]],
      });
    } else if (retIp === 0x1F06) {
      const yt = Math.min(fy1, fy2), yb = Math.max(fy1, fy2);
      if (par === 0x1A1B) {
        const xr = Math.max(fx1 + 2.0, fx2);
        strokes.push({
          stype: 3, a1: findCornerA1(fx1, yt), a2: 5, kind: 'bend', label, rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(yt)], [sx24(fx1), sy24(yb)], [sx24(xr), sy24(yb)]],
        });
      } else if (par === 0x1B13) {
        strokes.push({
          stype: 1, a1: findCornerA1(fx1, yt), a2: 4, kind: 'shu', label, rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(yt)], [sx24(fx1), sy24(yb)]],
        });
      } else if (par === 0x1AD6) {
        let a1 = findCornerA1(fx1, yt);
        if (a1 === 0) a1 = 22;
        // ST0504 only calls JBMM for the upper straight stem; the true bottom y2
        // of the curved leg + hook is carried in the immediately preceding DTWC/ST0904 record!
        let ybFull = yb;
        if (rawIdx > 0) {
          const prev = rawRecs[rawIdx - 1];
          if ((prev[0] === 0x1F87 || prev[0] === 0x1DD3) && prev[3] === x1 && prev[4] > ybFull) {
            ybFull = +prev[4];
          }
        }
        const xBot = Math.max(0.0, fx1 - Math.min(2.2, (ybFull - yt) * 0.16));
        strokes.push({
          stype: 2, a1, a2: 4, kind: 'curve', label, rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(yt)], [sx24(fx1), sy24(yt * 0.42 + ybFull * 0.58)], [sx24(xBot), sy24(ybFull)]],
        });
      } else if (par === 0x198A) {
        strokes.push({
          stype: 1, a1: findCornerA1(fx1, yt), a2: 2, kind: 'shu', label, rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(yt)], [sx24(fx1), sy24(yb)]],
        });
        const rx = Math.min(22.0, fx1 + 4.0), ry = Math.max(0.0, yb - 2.4);
        strokes.push({
          stype: 1, a1: 2, a2: 7, kind: 'ti', label: '豎提-提', rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(yb)], [sx24(rx), sy24(ry)]],
        });
      } else {
        if (yb - yt < 0.5) return;
        strokes.push({
          stype: 1, a1: findCornerA1(fx1, yt), a2: findCornerA2(fx1, yb), kind: 'shu', label, rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(yt)], [sx24(fx1), sy24(yb)]],
        });
      }
    } else if (retIp === 0x20D7) {
      const dx = fx2 - fx1, dy = fy2 - fy1;
      if (fx1 >= fx2) {
        if (dy > Math.abs(dx) * 1.9 && dy >= 10) {
          const ymid = fy1 + dy * 0.42;
          strokes.push({
            stype: 7, a1: findCornerA1(fx1, fy1), a2: 7, kind: 'pie', label: 'STR900 (豎撇)', rawIdx, raw: rec,
            pts: [
              [sx24(fx1), sy24(fy1)], [sx24(fx1), sy24(ymid)],
              [sx24(fx1 * 0.85 + fx2 * 0.15), sy24(fy1 * 0.25 + fy2 * 0.75)],
              [sx24(fx2), sy24(fy2)],
            ],
          });
        } else {
          strokes.push({
            stype: 2, a1: findCornerA1(fx1, fy1), a2: 7, kind: 'pie', label: 'STR900 (撇)', rawIdx, raw: rec,
            pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.70 + fx2 * 0.30), sy24(fy1 * 0.35 + fy2 * 0.65)], [sx24(fx2), sy24(fy2)]],
          });
        }
      } else {
        strokes.push({
          stype: 2, a1: 7, a2: 0, kind: 'na', label: 'STR900 (捺)', rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.62 + fx2 * 0.38), sy24(fy1 * 0.32 + fy2 * 0.68)], [sx24(fx2), sy24(fy2)]],
        });
      }
    } else if (retIp === 0x202C || retIp === 0x1C51) {
      const dist = Math.hypot(fx2 - fx1, fy2 - fy1);
      if (dist <= 5.5 && retIp === 0x202C) {
        strokes.push({
          stype: 2, a1: 7, a2: 8, kind: 'dian', label: 'NEWQKMF (短點)', rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.45 + fx2 * 0.55), sy24(fy1 * 0.65 + fy2 * 0.35)], [sx24(fx2), sy24(fy2)]],
        });
      } else {
        strokes.push({
          stype: 2, a1: 7, a2: 0, kind: 'na', label, rawIdx, raw: rec,
          pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.60 + fx2 * 0.40), sy24(fy1 * 0.28 + fy2 * 0.72)], [sx24(fx2), sy24(fy2)]],
        });
      }
    } else if (retIp === 0x2276) {
      const span = Math.abs(fx2 - fx1) + Math.abs(fy2 - fy1);
      const ex = span >= 1.5 ? fx2 : Math.min(22.0, fx1 + 2.0);
      const ey = span >= 1.5 ? fy2 : Math.min(23.0, fy1 + 2.5);
      strokes.push({
        stype: 2, a1: 7, a2: 8, kind: 'dian', label, rawIdx, raw: rec,
        pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.40 + ex * 0.60), sy24(fy1 * 0.68 + ey * 0.32)], [sx24(ex), sy24(ey)]],
      });
    } else if (retIp === 0x220A) {
      const dy = Math.max(2.0, fy2 - fy1);
      const ex = Math.max(0.0, fx1 - Math.min(2.4, dy * 0.35));
      const ey = Math.max(fy1 + 2.0, fy2);
      strokes.push({
        stype: 2, a1: 7, a2: 8, kind: 'dian', label, rawIdx, raw: rec,
        pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.65 + ex * 0.35), sy24(fy1 * 0.45 + ey * 0.55)], [sx24(ex), sy24(ey)]],
      });
    } else if (retIp === 0x19D7 || retIp === 0x25DC) {
      const [xl, yl, xr, yr] = fx1 >= fx2 ? [fx2, fy2, fx1, fy1] : [fx1, fy1, fx2, fy2];
      strokes.push({
        stype: 1, a1: 0, a2: retIp === 0x19D7 ? 7 : 2,
        kind: retIp === 0x19D7 ? 'ti' : 'heng', label, rawIdx, raw: rec,
        pts: [[sx24(xl), sy24(yl)], [sx24(xr), sy24(yr)]],
      });
    } else if (retIp === 0x1BB8) {
      strokes.push({
        stype: 2, a1: 0, a2: 5, kind: 'curve', label, rawIdx, raw: rec,
        pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.72 + fx2 * 0.28), sy24(fy1 * 0.30 + fy2 * 0.70)], [sx24(fx2), sy24(fy2)]],
      });
    } else if (retIp === 0x1DD3) {
      const cx = Math.min(22.0, Math.max(fx1, fx2) + 2.2);
      strokes.push({
        stype: 2, a1: 7, a2: 4, kind: 'curve', label, rawIdx, raw: rec,
        pts: [[sx24(fx1), sy24(fy1)], [sx24(cx), sy24(0.5 * (fy1 + fy2))], [sx24(fx2), sy24(fy2)]],
      });
    } else if (retIp === 0x1CAC || retIp === 0x1DAD || retIp === 0x1DBA || retIp === 0x1EA9) {
      strokes.push({
        stype: 2, a1: findCornerA1(fx1, fy1), a2: 7, kind: 'pie', label, rawIdx, raw: rec,
        pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.65 + fx2 * 0.35), sy24(fy1 * 0.40 + fy2 * 0.60)], [sx24(fx2), sy24(fy2)]],
      });
    } else if (retIp === 0x1954) {
      const dy = Math.max(2.5, fy2 - fy1);
      const ex = Math.max(0.0, fx1 - Math.max(2.2, dy * 0.52));
      strokes.push({
        stype: 2, a1: 22, a2: 7, kind: 'pie', label, rawIdx, raw: rec,
        pts: [[sx24(fx1), sy24(fy1)], [sx24(fx1 * 0.72 + ex * 0.28), sy24(fy1 * 0.40 + fy2 * 0.60)], [sx24(ex), sy24(fy2)]],
      });
    } else if (retIp === 0x1E66) {
      const dx = Math.max(2.0, Math.abs(fx1 - fx2));
      const ymid = 0.5 * (fy1 + fy2);
      const stepX = Math.max(3.0, dx + 0.8);
      for (let k = 0; k < 3; k++) {
        const xs = Math.min(22.0, fx1 + k * stepX);
        const xm = Math.max(0.0, xs - dx);
        strokes.push({
          stype: 3, a1: 0, a2: 8, kind: 'bend', label, rawIdx, raw: rec,
          pts: [[sx24(xs), sy24(fy1)], [sx24(xm), sy24(ymid)], [sx24(xs), sy24(fy2)]],
        });
      }
    } else if (retIp === 0x1C10) {
      const dx = fx2 - fx1, dy = fy2 - fy1;
      const dist = Math.hypot(dx, dy);
      if (dist < 0.8) return;
      let kind = 'heng', a1 = 0, a2 = 0;
      if (dx > 0 && dy < 0) { kind = 'ti'; a1 = 0; a2 = 7; }
      else if (dx < 0 && dy > 0) { kind = 'pie'; a1 = 0; a2 = 7; }
      else if (dx > 0 && dy > 0) {
        if (dist <= 6.0) { kind = 'dian'; a1 = 7; a2 = 8; }
        else { kind = 'na'; a1 = 7; a2 = 0; }
      }
      strokes.push({
        stype: 1, a1, a2, kind, label, rawIdx, raw: rec,
        pts: [[sx24(fx1), sy24(fy1)], [sx24(fx2), sy24(fy2)]],
      });
    }
  });

  return strokes;
}

// ---------------------------------------------------------------------------
// 2. 2000 CGB.EXE 128x128 ALLCON Semantic Vector Decoder
// ---------------------------------------------------------------------------
function sx120(x) { return 12.0 + (Math.min(120.0, Math.max(0.0, x)) / 120.0) * 176.0; }
function sy120(y) { return 12.0 + (Math.min(120.0, Math.max(0.0, y)) / 120.0) * 176.0; }

export function decodeCGBStrokes(rawVecs) {
  if (!rawVecs || !rawVecs.length) return [];
  const strokes = [];
  const hSpans = [], vSpans = [], dotPts = [];

  for (const rec of rawVecs) {
    const [fid, x1, y1, x2, y2] = rec;
    if (fid === 1) {
      const xl = Math.min(x1, x2), xr = Math.max(x1, x2);
      if (xr - xl >= 3) hSpans.push([xl, xr, y1]);
    } else if (fid === 2 || fid === 7) {
      const yt = Math.min(y1, y2), yb = Math.max(y1, y2);
      if (yb - yt >= 3) vSpans.push([x1, yt, yb]);
    } else if (fid === 5) {
      dotPts.push([0.5 * (x1 + x2), 0.5 * (y1 + y2)]);
    }
  }

  const isHeartWogou = (vx, yt, xr, yb) => {
    if (vx < 20 || vx > 62 || (xr - vx) < 32 || yb < 85) return false;
    const hasL = dotPts.some(([dx, dy]) => dx < vx + 2 && dy >= yt - 15);
    const hasR = dotPts.some(([dx, dy]) => dx > xr - 28 && dy <= yb - 12);
    return hasL && hasR;
  };
  const findCornerA1 = (vx, vy) => {
    for (const [xl, xr, hy] of hSpans) {
      if (Math.abs(hy - vy) <= 7.5) {
        if (Math.abs(xl - vx) <= 6.5) return 12;
        if (Math.abs(xr - vx) <= 6.5) return 22;
        if (xl < vx && vx < xr) return 32;
      }
    }
    return 0;
  };
  const findCornerA2 = (vx, vy) => {
    for (const [xl, xr, hy] of hSpans) {
      if (Math.abs(hy - vy) <= 7.5) {
        if (Math.abs(xl - vx) <= 6.5) return 13;
        if (Math.abs(xr - vx) <= 6.5) return 23;
        if (xl < vx && vx < xr) return 32;
      }
    }
    return 0;
  };
  const hEndConn = (hx, hy) => vSpans.some(([vx, yt, yb]) => Math.abs(vx - hx) <= 6.5 && hy >= yt - 7 && hy <= yb + 7);

  let i = 0;
  while (i < rawVecs.length) {
    const rec = rawVecs[i];
    const [fid, x1, y1, x2, y2, ang, par] = rec;
    let fx1 = +x1, fy1 = +y1, fx2 = +x2, fy2 = +y2;
    const label = CGB_FN_NAMES[fid] || `FN#${fid}`;

    if (fid === 1) {
      const xl = Math.min(fx1, fx2), xr = Math.max(fx1, fx2);
      if (xr - xl >= 2.0) {
        const a1 = (par === 0 && hEndConn(xl, fy1)) ? 2 : 0;
        const a2 = (par === 0 && hEndConn(xr, fy1)) ? 2 : 0;
        strokes.push({ stype: 1, a1, a2, kind: 'heng', label, rawIdx: i, raw: rec, pts: [[sx120(xl), sy120(fy1)], [sx120(xr), sy120(fy1)]] });
      }
      i++; continue;
    }

    if (fid === 2) {
      const yt = Math.min(fy1, fy2), yb = Math.max(fy1, fy2);
      if (i + 1 < rawVecs.length && rawVecs[i + 1][0] === 8) {
        const [, nx1, ny1, nx2, ny2] = rawVecs[i + 1];
        if (Math.abs(nx1 - x1) <= 6 && Math.abs(Math.min(ny1, ny2) - yt) <= 8) {
          const xr = Math.max(nx1 + 10.0, nx2);
          const ybU = Math.max(yb, Math.max(ny1, ny2));
          const a1 = findCornerA1(fx1, yt);
          if (isHeartWogou(fx1, yt, xr, ybU)) {
            const sx0 = sx120(fx1), sy0 = sy120(yt), sx2 = sx120(xr), sy2 = sy120(ybU);
            strokes.push({
              stype: 2, a1: 0, a2: 5, kind: 'curve', label: 'ALLUCPI (臥鉤)', rawIdx: i, raw: rec,
              pts: [[sx0, sy0], [sx0 + (sx2 - sx0) * 0.16, sy2 + 2.0], [sx2, sy2]],
            });
          } else {
            strokes.push({
              stype: 3, a1, a2: 5, kind: 'bend', label: 'ALLUCPI (豎彎鉤)', rawIdx: i, raw: rec,
              pts: [[sx120(fx1), sy120(yt)], [sx120(fx1), sy120(ybU)], [sx120(xr), sy120(ybU)]],
            });
          }
          i += 2; continue;
        }
      }
      if (yb - yt >= 2.0) {
        strokes.push({
          stype: 1, a1: findCornerA1(fx1, yt), a2: findCornerA2(fx1, yb), kind: 'shu', label, rawIdx: i, raw: rec,
          pts: [[sx120(fx1), sy120(yt)], [sx120(fx1), sy120(yb)]],
        });
      }
      i++; continue;
    }

    if (fid === 3) {
      if (fy2 < fy1) { [fx1, fy1, fx2, fy2] = [fx2, fy2, fx1, fy1]; }
      const dx = fx2 - fx1, dy = fy2 - fy1;
      if (Math.hypot(dx, dy) >= 2.5) {
        const a1 = findCornerA1(fx1, fy1);
        if (dy > Math.abs(dx) * 1.9 && dy >= 48.0) {
          const ymid = fy1 + dy * 0.42;
          strokes.push({
            stype: 7, a1, a2: 7, kind: 'pie', label: 'ALLODYJ (豎撇)', rawIdx: i, raw: rec,
            pts: [
              [sx120(fx1), sy120(fy1)], [sx120(fx1), sy120(ymid)],
              [sx120(fx1 * 0.85 + fx2 * 0.15), sy120(fy1 * 0.25 + fy2 * 0.75)],
              [sx120(fx2), sy120(fy2)],
            ],
          });
        } else {
          strokes.push({
            stype: 2, a1, a2: 7, kind: 'pie', label, rawIdx: i, raw: rec,
            pts: [[sx120(fx1), sy120(fy1)], [sx120(fx1 * 0.70 + fx2 * 0.30), sy120(fy1 * 0.35 + fy2 * 0.65)], [sx120(fx2), sy120(fy2)]],
          });
        }
      }
      i++; continue;
    }

    if (fid === 4) {
      if (fy2 < fy1) { [fx1, fy1, fx2, fy2] = [fx2, fy2, fx1, fy1]; }
      const dist = Math.hypot(fx2 - fx1, fy2 - fy1);
      if (dist >= 2.0) {
        if (dist <= 22.0) {
          strokes.push({
            stype: 2, a1: 7, a2: 8, kind: 'dian', label: 'ALLQKMF (短點)', rawIdx: i, raw: rec,
            pts: [[sx120(fx1), sy120(fy1)], [sx120(fx1 * 0.42 + fx2 * 0.58), sy120(fy1 * 0.65 + fy2 * 0.35)], [sx120(fx2), sy120(fy2)]],
          });
        } else {
          strokes.push({
            stype: 2, a1: 7, a2: 0, kind: 'na', label, rawIdx: i, raw: rec,
            pts: [[sx120(fx1), sy120(fy1)], [sx120(fx1 * 0.60 + fx2 * 0.40), sy120(fy1 * 0.28 + fy2 * 0.72)], [sx120(fx2), sy120(fy2)]],
          });
        }
      }
      i++; continue;
    }

    if (fid === 5) {
      if (fy2 < fy1) { [fx1, fy1, fx2, fy2] = [fx2, fy2, fx1, fy1]; }
      const dist = Math.hypot(fx2 - fx1, fy2 - fy1);
      let ex = fx2, ey = fy2;
      if (dist < 8.0) {
        ex = fx2 >= fx1 ? Math.min(119.0, fx1 + 9.0) : Math.max(0.0, fx1 - 9.0);
        ey = Math.min(119.0, fy1 + 11.0);
      }
      const cx = ex >= fx1 ? fx1 * 0.40 + ex * 0.60 : fx1 * 0.65 + ex * 0.35;
      const cy = ex >= fx1 ? fy1 * 0.68 + ey * 0.32 : fy1 * 0.45 + ey * 0.55;
      strokes.push({
        stype: 2, a1: 7, a2: 8, kind: 'dian', label, rawIdx: i, raw: rec,
        pts: [[sx120(fx1), sy120(fy1)], [sx120(cx), sy120(cy)], [sx120(ex), sy120(ey)]],
      });
      i++; continue;
    }

    if (fid === 6) {
      const xl = Math.min(fx1, fx2), xr = Math.max(fx1, fx2);
      const yt = Math.min(fy1, fy2), yb = Math.max(fy1, fy2);
      if (Math.hypot(xr - xl, yb - yt) >= 2.0) {
        strokes.push({
          stype: 1, a1: 0, a2: 7, kind: 'ti', label, rawIdx: i, raw: rec,
          pts: [[sx120(xl), sy120(yb)], [sx120(xr), sy120(yt)]],
        });
      }
      i++; continue;
    }

    if (fid === 7) {
      const yt = Math.min(fy1, fy2), yb = Math.max(fy1, fy2);
      if (yb - yt >= 2.0) {
        strokes.push({
          stype: 1, a1: findCornerA1(fx1, yt), a2: 4, kind: 'shu', label, rawIdx: i, raw: rec,
          pts: [[sx120(fx1), sy120(yt)], [sx120(fx1), sy120(yb)]],
        });
      }
      i++; continue;
    }

    if (fid === 8) {
      const yt = Math.min(fy1, fy2), yb = Math.max(fy1, fy2);
      const xr = Math.max(fx1 + 10.0, fx2);
      strokes.push({
        stype: 3, a1: findCornerA1(fx1, yt), a2: 5, kind: 'bend', label, rawIdx: i, raw: rec,
        pts: [[sx120(fx1), sy120(yt)], [sx120(fx1), sy120(yb)], [sx120(xr), sy120(yb)]],
      });
      i++; continue;
    }

    if (fid === 9) {
      if (fy2 < fy1) { [fx1, fy1, fx2, fy2] = [fx2, fy2, fx1, fy1]; }
      strokes.push({
        stype: 2, a1: 0, a2: 5, kind: 'curve', label, rawIdx: i, raw: rec,
        pts: [[sx120(fx1), sy120(fy1)], [sx120(fx1 * 0.72 + fx2 * 0.28), sy120(fy1 * 0.30 + fy2 * 0.70)], [sx120(fx2), sy120(fy2)]],
      });
      i++; continue;
    }

    if (fid === 10) {
      const dx = fx2 - fx1, dy = fy2 - fy1;
      if (Math.hypot(dx, dy) >= 2.0) {
        if (Math.abs(dy) <= Math.abs(dx) * 0.45) {
          if (fx1 > fx2) { [fx1, fy1, fx2, fy2] = [fx2, fy2, fx1, fy1]; }
          strokes.push({ stype: 1, a1: 0, a2: 0, kind: 'heng', label, rawIdx: i, raw: rec, pts: [[sx120(fx1), sy120(fy1)], [sx120(fx2), sy120(fy2)]] });
        } else {
          if (fy2 < fy1) { [fx1, fy1, fx2, fy2] = [fx2, fy2, fx1, fy1]; }
          const kind = Math.abs(fx2 - fx1) <= Math.abs(fy2 - fy1) * 0.35 ? 'shu' : (fx2 < fx1 ? 'pie' : 'na');
          strokes.push({ stype: 1, a1: findCornerA1(fx1, fy1), a2: kind === 'pie' ? 2 : 0, kind, label, rawIdx: i, raw: rec, pts: [[sx120(fx1), sy120(fy1)], [sx120(fx2), sy120(fy2)]] });
        }
      }
      i++; continue;
    }

    if (fid === 11) {
      if (fy2 < fy1) { [fx1, fy1, fx2, fy2] = [fx2, fy2, fx1, fy1]; }
      const xr = Math.min(119.0, Math.max(fx1, fx2) + 12.0);
      strokes.push({
        stype: 3, a1: 22, a2: 5, kind: 'bend', label, rawIdx: i, raw: rec,
        pts: [[sx120(fx1), sy120(fy1)], [sx120(fx2), sy120(fy2)], [sx120(xr), sy120(fy2)]],
      });
      i++; continue;
    }
    i++;
  }

  return refineCGBProportions(strokes);
}

function refineCGBProportions(strokes) {
  if (strokes.length < 6) return strokes;
  let leftV = -1, rightV = -1, topH = -1, botH = -1;
  strokes.forEach((s, idx) => {
    if (s.pts.length !== 2) return;
    const [[x0, y0], [x1, y1]] = s.pts;
    if (s.kind === 'shu' && Math.abs(y1 - y0) >= 145) {
      const xm = 0.5 * (x0 + x1);
      if (xm <= 42 && leftV < 0) leftV = idx;
      else if (xm >= 158 && rightV < 0) rightV = idx;
    } else if (s.kind === 'heng' && Math.abs(x1 - x0) >= 120) {
      const ym = 0.5 * (y0 + y1);
      if (ym <= 36 && topH < 0) topH = idx;
      else if (ym >= 164 && botH < 0) botH = idx;
    }
  });
  if (leftV >= 0 && rightV >= 0 && topH >= 0 && botH >= 0) {
    const outerSet = new Set([leftV, rightV, topH, botH]);
    const xl = strokes[leftV].pts[0][0], xr = strokes[rightV].pts[0][0];
    const yt = strokes[topH].pts[0][1], yb = strokes[botH].pts[0][1];
    const cx = 0.5 * (xl + xr), cy = 0.5 * (yt + yb);
    strokes.forEach((s, idx) => {
      if (outerSet.has(idx)) return;
      s.pts = s.pts.map(([x, y]) => [
        cx + (x - cx) * 0.88,
        cy + (y - cy) * 0.88,
      ]);
    });
  }
  return strokes;
}

// ---------------------------------------------------------------------------
// 3. Parametric Brush Geometry (2D Polygons in 0..200 Space)
// ---------------------------------------------------------------------------
function norm2(dx, dy) {
  const d = Math.hypot(dx, dy);
  return d < 1e-6 ? [1, 0] : [dx / d, dy / d];
}

function sampleLine(p0, p1, n) {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    pts.push([p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t]);
  }
  return pts;
}

function sampleQuad(p0, p1, p2, n) {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n, mt = 1 - t;
    pts.push([
      mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
      mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
    ]);
  }
  return pts;
}

function sampleBend(p0, p1, p2, radius) {
  const d1 = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
  const d2 = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]);
  const r = Math.min(radius, d1 * 0.45, d2 * 0.45);
  if (r < 1.5) return sampleLine(p0, p1, 6).slice(0, -1).concat(sampleLine(p1, p2, 6));
  const [t1x, t1y] = norm2(p0[0] - p1[0], p0[1] - p1[1]);
  const [t2x, t2y] = norm2(p2[0] - p1[0], p2[1] - p1[1]);
  const bIn = [p1[0] + t1x * r, p1[1] + t1y * r];
  const bOut = [p1[0] + t2x * r, p1[1] + t2y * r];
  return sampleLine(p0, bIn, 5).slice(0, -1)
    .concat(sampleQuad(bIn, p1, bOut, 10).slice(0, -1))
    .concat(sampleLine(bOut, p2, 5));
}

function sampleStrokeSpine(s, style) {
  const pts = s.pts;
  if (s.stype === 1) return sampleLine(pts[0], pts[1], 10);
  if (s.stype === 2 && pts.length >= 3) return sampleQuad(pts[0], pts[1], pts[2], 16);
  if (s.stype === 3 && pts.length >= 3) {
    const rad = style.key === 'yuan' ? 18 : style.key === 'li' ? 14 : 11;
    return sampleBend(pts[0], pts[1], pts[2], rad);
  }
  if (s.stype === 7 && pts.length >= 4) {
    return sampleLine(pts[0], pts[1], 5).slice(0, -1).concat(sampleQuad(pts[1], pts[2], pts[3], 14));
  }
  return sampleLine(pts[0], pts[pts.length - 1], 10);
}

function selectLiZheStroke(strokes) {
  for (const s of strokes) {
    if (s.kind === 'na') {
      const p0 = s.pts[0], pe = s.pts[s.pts.length - 1];
      if (Math.hypot(pe[0] - p0[0], pe[1] - p0[1]) >= 58) return -1;
    }
  }
  let bestIdx = -1, bestScore = -1;
  strokes.forEach((s, idx) => {
    if (s.kind !== 'heng' || !(s.a2 === 0 || s.a2 === 1 || s.a2 === 8)) return;
    const p0 = s.pts[0], pe = s.pts[s.pts.length - 1];
    const dx = pe[0] - p0[0], dy = Math.abs(pe[1] - p0[1]);
    if (dx < 58 || dy > dx * 0.22) return;
    const bonus = (s.a1 === 0 || s.a1 === 1) ? 24 : 0;
    const score = dx * 1.15 + 0.5 * (p0[1] + pe[1]) * 0.42 + bonus;
    if (score > bestScore) { bestScore = score; bestIdx = idx; }
  });
  return bestIdx;
}

function computeDensityScale(n) {
  if (n <= 8) return 1.0;
  if (n <= 14) return 1.0 - (n - 8) * 0.025;
  if (n <= 22) return 0.85 - (n - 14) * 0.022;
  return Math.max(0.58, 0.674 - (n - 22) * 0.012);
}

function buildRibbon(spine, wL, wR, roundStart, roundEnd) {
  const n = spine.length;
  if (n < 2) return [];
  const tans = [];
  for (let i = 0; i < n; i++) {
    let dx, dy;
    if (i === 0) { dx = spine[1][0] - spine[0][0]; dy = spine[1][1] - spine[0][1]; }
    else if (i === n - 1) { dx = spine[n - 1][0] - spine[n - 2][0]; dy = spine[n - 1][1] - spine[n - 2][1]; }
    else {
      const [d1x, d1y] = norm2(spine[i][0] - spine[i - 1][0], spine[i][1] - spine[i - 1][1]);
      const [d2x, d2y] = norm2(spine[i + 1][0] - spine[i][0], spine[i + 1][1] - spine[i][1]);
      dx = d1x + d2x; dy = d1y + d2y;
      if (Math.hypot(dx, dy) < 1e-4) { dx = d1x; dy = d1y; }
    }
    tans.push(norm2(dx, dy));
  }

  const left = [], right = [];
  for (let i = 0; i < n; i++) {
    const [tx, ty] = tans[i];
    const [px, py] = spine[i];
    left.push([px + ty * wL[i], py - tx * wL[i]]);
    right.push([px - ty * wR[i], py + tx * wR[i]]);
  }

  const out = [...left];
  if (roundEnd && (wL[n - 1] + wR[n - 1]) > 0.6) {
    const [tx, ty] = tans[n - 1];
    const [cx, cy] = spine[n - 1];
    const rAvg = 0.5 * (wL[n - 1] + wR[n - 1]);
    for (let k = 1; k < 6; k++) {
      const a = Math.PI * (k / 6);
      const c = Math.cos(a), s = Math.sin(a);
      const rn = c >= 0 ? wL[n - 1] : wR[n - 1];
      out.push([cx + ty * c * rn + tx * s * rAvg, cy - tx * c * rn + ty * s * rAvg]);
    }
  }
  for (let i = n - 1; i >= 0; i--) out.push(right[i]);
  if (roundStart && (wL[0] + wR[0]) > 0.6) {
    const [tx, ty] = tans[0];
    const [cx, cy] = spine[0];
    const rAvg = 0.5 * (wL[0] + wR[0]);
    for (let k = 1; k < 6; k++) {
      const a = Math.PI * (k / 6);
      const c = -Math.cos(a), s = Math.sin(a);
      const rn = c >= 0 ? wL[0] : wR[0];
      out.push([cx + ty * c * rn - tx * s * rAvg, cy - tx * c * rn - ty * s * rAvg]);
    }
  }
  return out;
}

function buildHookPolygon(endPt, kind, wBase, style) {
  const [ex, ey] = endPt;
  const hLen = wBase * (style.key === 'kai' ? 3.2 : 2.7);
  if (kind === 4) { // Left-upward hook (豎鉤)
    const tip = [ex - hLen * 1.05, ey - hLen * 0.45];
    const ctrl = [ex - hLen * 0.45, ey + wBase * 0.15];
    const spine = sampleQuad([ex, ey], ctrl, tip, 8);
    const wL = spine.map((_, i) => wBase * (0.85 * (1 - i / 8) + 0.12));
    const wR = spine.map((_, i) => wBase * (0.65 * (1 - i / 8) + 0.08));
    return buildRibbon(spine, wL, wR, true, false);
  }
  if (kind === 5) { // Upward hook (豎彎鉤 / 斜鉤)
    const tip = [ex + wBase * 0.35, ey - hLen * 1.15];
    const ctrl = [ex + wBase * 0.55, ey - hLen * 0.45];
    const spine = sampleQuad([ex, ey], ctrl, tip, 8);
    const wL = spine.map((_, i) => wBase * (0.85 * (1 - i / 8) + 0.10));
    const wR = spine.map((_, i) => wBase * (0.70 * (1 - i / 8) + 0.08));
    return buildRibbon(spine, wL, wR, true, false);
  }
  return null;
}

/**
 * Generate an array of polygon groups (one per stroke) in 0..200 space.
 */
export function buildGlyphPolygons(strokes, styleKey = 'ming', opts = {}) {
  const style = STYLES[styleKey] || STYLES.ming;
  const weightScale = opts.weightScale ?? 1.0;
  const italic = !!opts.italic;
  const dScale = computeDensityScale(strokes.length) * weightScale;
  const zheIdx = style.key === 'li' ? selectLiZheStroke(strokes) : -1;

  const transformPt = ([x, y]) => {
    // Style frame transform (Kai 0.98, Li 1.06x0.83)
    let tx = 100 + (x - 100) * style.xScale;
    let ty = 100 + (y - 100) * style.yScale;
    // BX=5 Italic shear: X' = X + (100 - Y) / 8 (classic CBF X+Y/8 upward slant)
    if (italic) {
      tx += (100 - ty) * 0.135;
    }
    return [tx, ty];
  };

  return strokes.map((s, idx) => {
    const rawSpine = sampleStrokeSpine(s, style);
    let spine = rawSpine.map(([x, y]) => [x, y]);

    // Kai horizontal upward tilt (抗肩)
    if (style.hTiltDeg && s.kind === 'heng' && spine.length >= 2) {
      const p0 = spine[0], pe = spine[spine.length - 1];
      const cx = 0.5 * (p0[0] + pe[0]), cy = 0.5 * (p0[1] + pe[1]);
      const rad = -style.hTiltDeg * Math.PI / 180;
      const cs = Math.cos(rad), sn = Math.sin(rad);
      spine = spine.map(([x, y]) => [cx + (x - cx) * cs - (y - cy) * sn, cy + (x - cx) * sn + (y - cy) * cs]);
    }

    // Apply style frame & italic transform
    spine = spine.map(transformPt);
    const n = spine.length;
    const isHeng = s.kind === 'heng' || s.kind === 'ti';
    const wBase = (isHeng ? style.wHoriz : style.wVert) * dScale;
    const isZhe = (idx === zheIdx);

    const wL = new Array(n);
    const wR = new Array(n);

    for (let i = 0; i < n; i++) {
      const t = i / (n - 1);
      let l = wBase, r = wBase;

      if (s.kind === 'pie') {
        // Sweeping taper
        const startF = style.key === 'li' ? 1.08 : style.key === 'kai' ? 1.15 : 1.05;
        const endF = style.key === 'li' ? 0.55 : style.key === 'yuan' ? 0.65 : 0.16;
        const f = startF * (1 - t * t) + endF * (t * t);
        l = wBase * f; r = wBase * f;
      } else if (s.kind === 'na') {
        // Press & flare at foot (捺腳)
        const f = t < 0.72
          ? (0.28 + 1.08 * (t / 0.72))
          : (1.36 * (1 - (t - 0.72) / 0.28) + 0.14);
        l = wBase * f * (style.key === 'li' ? 1.18 : 1.0);
        r = wBase * f * 0.88;
      } else if (s.kind === 'dian') {
        // Teardrop dot
        const f = 0.24 + Math.sin(Math.min(1, t * 1.15) * Math.PI * 0.68) * 1.02;
        l = wBase * f * 0.92;
        r = wBase * f * 1.08;
      } else if (s.kind === 'ti') {
        const f = 1.12 * (1 - t) + 0.16 * t;
        l = wBase * f; r = wBase * f;
      } else if (isZhe) {
        // Li Clerical 蠶頭雁尾 (silkworm head + goose tail wave!)
        const head = t < 0.14 ? 1.28 - t * 1.2 : 1.0;
        const wave = t > 0.72 ? (1.0 + Math.sin(((t - 0.72) / 0.28) * Math.PI) * 0.78) : 1.0;
        l = wBase * head * wave;
        r = wBase * (t > 0.78 ? (1.0 + (t - 0.78) * 1.4) : 0.95);
        if (t > 0.82) spine[i] = [spine[i][0], spine[i][1] - (t - 0.82) * 18];
      } else if (style.b6FourPhase) {
        // Kai / Li 4-phase waisting (起頓・承細・轉圓・合頓)
        const waist = 1.0 - 0.18 * Math.sin(t * Math.PI);
        const startBoost = (s.a1 === 0 && t < 0.18) ? (1.22 - t * 1.1) : 1.0;
        const endBoost = (s.a2 === 0 && t > 0.82) ? (1.0 + (t - 0.82) * 1.35) : 1.0;
        l = wBase * waist * startBoost * endBoost;
        r = wBase * waist * startBoost * endBoost;
      }
      wL[i] = Math.max(0.4, l);
      wR[i] = Math.max(0.4, r);
    }

    const roundStart = style.b4RoundBrush || style.key === 'kai' || s.kind === 'dian';
    const roundEnd = style.b4RoundBrush || style.key === 'kai' || s.kind === 'dian';
    const polys = [buildRibbon(spine, wL, wR, roundStart, roundEnd)];

    // Ming serifs (鱗角 uroko on open horizontal right end & vertical top knife cap)
    if (style.key === 'ming') {
      if (s.kind === 'heng' && s.a2 === 0 && spine.length >= 2) {
        const [ex, ey] = spine[n - 1];
        const uW = wBase * 2.55;
        const uH = wBase * 2.15;
        polys.push([
          [ex - uW * 1.05, ey - wBase * 0.7],
          [ex - uW * 0.15, ey - uH],
          [ex + wBase * 1.15, ey + wBase * 0.15],
          [ex - wBase * 0.2, ey + wBase * 0.95],
        ]);
      } else if (s.kind === 'shu' && (s.a1 === 0 || s.a1 === 12 || s.a1 === 22)) {
        const [sx, sy] = spine[0];
        polys.push([
          [sx - wBase * 1.25, sy - wBase * 0.55],
          [sx + wBase * 1.15, sy + wBase * 0.35],
          [sx + wBase * 0.95, sy + wBase * 1.15],
          [sx - wBase * 0.95, sy + wBase * 0.75],
        ]);
      }
    }

    // Hooks (a2 === 4 left-up, a2 === 5 upward)
    if (s.a2 === 4 || s.a2 === 5) {
      const hook = buildHookPolygon(spine[n - 1], s.a2, wBase, style);
      if (hook) polys.push(hook);
    }

    return { stroke: s, polys, spine };
  });
}

// ---------------------------------------------------------------------------
// 4. Canvas Rendering (Vector, Simulated Pixel Grid, Native DOS Bitmap, SVG)
// ---------------------------------------------------------------------------
function drawPoly(ctx, poly, scale, ox, oy) {
  if (!poly || poly.length < 3) return;
  ctx.beginPath();
  ctx.moveTo(ox + poly[0][0] * scale, oy + poly[0][1] * scale);
  for (let i = 1; i < poly.length; i++) {
    ctx.lineTo(ox + poly[i][0] * scale, oy + poly[i][1] * scale);
  }
  ctx.closePath();
}

export function drawGuideGrid(ctx, ox, oy, size, color = 'rgba(148,163,184,0.16)') {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.strokeRect(ox + 0.5, oy + 0.5, size - 1, size - 1);
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  ctx.moveTo(ox + size / 2, oy); ctx.lineTo(ox + size / 2, oy + size);
  ctx.moveTo(ox, oy + size / 2); ctx.lineTo(ox + size, oy + size / 2);
  ctx.moveTo(ox, oy); ctx.lineTo(ox + size, oy + size);
  ctx.moveTo(ox + size, oy); ctx.lineTo(ox, oy + size);
  ctx.stroke();
  ctx.restore();
}

/**
 * Render vector strokes onto canvas at (ox, oy, size).
 * Supports progressive animation (visibleStrokes, partialT), highlightIndex,
 * hollow (BX=4), italic (BX=5), and optional low-res retro pixelation (gridRes).
 */
export function renderStrokesToCanvas(ctx, strokes, opts = {}) {
  const {
    ox = 0, oy = 0, size = 320,
    styleKey = 'ming',
    weightScale = 1.0,
    hollow = false,
    italic = false,
    fgColor = '#f8fafc',
    highlightColor = '#38bdf8',
    dimColor = 'rgba(248,250,252,0.28)',
    highlightIndex = -1,
    visibleCount = strokes.length,
    partialT = 1.0,
    showNumbers = false,
    gridRes = 0, // 0 = crisp vector; >0 (e.g. 24, 48, 64) = pixel-quantized DOS preview
  } = opts;

  if (!strokes || !strokes.length) return;
  const groups = buildGlyphPolygons(strokes, styleKey, { weightScale, italic });

  // Optional pixel-quantized preview via offscreen canvas
  if (gridRes > 0) {
    const off = document.createElement('canvas');
    off.width = gridRes; off.height = gridRes;
    const octx = off.getContext('2d');
    renderStrokesToCanvas(octx, strokes, {
      ...opts, ox: 0, oy: 0, size: gridRes, gridRes: 0, showNumbers: false,
      fgColor: '#ffffff', highlightColor: '#38bdf8',
    });
    const img = octx.getImageData(0, 0, gridRes, gridRes);
    const cell = size / gridRes;
    ctx.save();
    for (let y = 0; y < gridRes; y++) {
      for (let x = 0; x < gridRes; x++) {
        const idx = (y * gridRes + x) * 4;
        const alpha = img.data[idx + 3];
        if (alpha > 96) {
          const isHl = img.data[idx] < 120 && img.data[idx + 2] > 200;
          ctx.fillStyle = isHl ? highlightColor : fgColor;
          const gap = cell >= 6 ? 0.6 : 0;
          ctx.fillRect(ox + x * cell, oy + y * cell, cell - gap, cell - gap);
        }
      }
    }
    ctx.restore();
    return;
  }

  const scale = size / 200;
  const count = Math.min(groups.length, Math.max(0, visibleCount));

  ctx.save();
  if (hollow) {
    // BX=4 空心字: draw outer strokes first, then punch inner white/bg core
    const lw = Math.max(1.6, size * 0.011);
    for (let i = 0; i < count; i++) {
      const g = groups[i];
      const isHl = i === highlightIndex;
      const strokeCol = highlightIndex >= 0 ? (isHl ? highlightColor : dimColor) : fgColor;
      ctx.strokeStyle = strokeCol;
      ctx.lineWidth = lw;
      ctx.lineJoin = 'round';
      for (const poly of g.polys) {
        drawPoly(ctx, poly, scale, ox, oy);
        ctx.stroke();
      }
    }
  } else {
    for (let i = 0; i < count; i++) {
      const g = groups[i];
      const isHl = i === highlightIndex;
      const isLastPartial = (i === count - 1 && partialT < 0.999);
      ctx.fillStyle = highlightIndex >= 0 ? (isHl ? highlightColor : dimColor) : fgColor;
      if (isLastPartial) {
        // Clip along stroke progress for smooth brush animation
        const sp = g.spine;
        const p0 = sp[0], pe = sp[sp.length - 1];
        const minX = Math.min(...g.polys.flat().map(p => p[0])) - 10;
        const maxX = Math.max(...g.polys.flat().map(p => p[0])) + 10;
        const minY = Math.min(...g.polys.flat().map(p => p[1])) - 10;
        const maxY = Math.max(...g.polys.flat().map(p => p[1])) + 10;
        ctx.save();
        ctx.beginPath();
        if (Math.abs(pe[0] - p0[0]) >= Math.abs(pe[1] - p0[1])) {
          const leftToRight = pe[0] >= p0[0];
          const span = maxX - minX;
          const xStart = leftToRight ? minX : maxX - span * partialT;
          ctx.rect(ox + xStart * scale, oy + minY * scale, span * partialT * scale, (maxY - minY) * scale);
        } else {
          const topToBot = pe[1] >= p0[1];
          const span = maxY - minY;
          const yStart = topToBot ? minY : maxY - span * partialT;
          ctx.rect(ox + minX * scale, oy + yStart * scale, (maxX - minX) * scale, span * partialT * scale);
        }
        ctx.clip();
        for (const poly of g.polys) { drawPoly(ctx, poly, scale, ox, oy); ctx.fill(); }
        ctx.restore();
      } else {
        for (const poly of g.polys) {
          drawPoly(ctx, poly, scale, ox, oy);
          ctx.fill();
        }
      }
    }
  }

  // Optional stroke order badges
  if (showNumbers && size >= 140) {
    ctx.font = `700 ${Math.max(9, Math.round(size * 0.036))}px ui-monospace, monospace`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (let i = 0; i < count; i++) {
      const [sx, sy] = groups[i].spine[0];
      const px = ox + sx * scale, py = oy + sy * scale;
      const r = Math.max(7, size * 0.028);
      ctx.fillStyle = i === highlightIndex ? '#f59e0b' : 'rgba(15,23,42,0.88)';
      ctx.beginPath(); ctx.arc(px, py, r, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = i === highlightIndex ? '#fde68a' : '#38bdf8';
      ctx.lineWidth = 1.2; ctx.stroke();
      ctx.fillStyle = '#f8fafc';
      ctx.fillText(String(i + 1), px, py + 0.5);
    }
  }
  ctx.restore();
}

/**
 * Render an authentic 1-bit DOS bitmap (SCG.EXE or CGB.EXE native raster output).
 * Supports pixel-grid gap, BX=4 hollow edge extraction, BX=5 italic shear, and diff highlight.
 */
export function renderBitmapToCanvas(ctx, bitmap, width, height, strideBytes, opts = {}) {
  if (!bitmap) return;
  const {
    ox = 0, oy = 0, size = 320,
    fgColor = '#f8fafc',
    newPixelColor = '#38bdf8',
    prevBitmap = null,
    hollow = false,
    italic = false,
    showPixelGrid = true,
  } = opts;

  const maxDim = Math.max(width, height);
  const cell = size / maxDim;
  const padX = (maxDim - width) * 0.5 * cell;
  const padY = (maxDim - height) * 0.5 * cell;

  const getBit = (buf, x, y) => {
    if (!buf || x < 0 || y < 0 || x >= width || y >= height) return 0;
    return (buf[y * strideBytes + (x >> 3)] >> (7 - (x & 7))) & 1;
  };

  ctx.save();
  const gap = (showPixelGrid && cell >= 5) ? 0.75 : 0;
  for (let y = 0; y < height; y++) {
    const shearX = italic ? ((height * 0.5 - y) * 0.135 * cell) : 0;
    for (let x = 0; x < width; x++) {
      if (!getBit(bitmap, x, y)) continue;
      if (hollow) {
        // BX=4 hollow: only draw pixels that touch at least one 0-neighbor
        if (getBit(bitmap, x - 1, y) && getBit(bitmap, x + 1, y) &&
            getBit(bitmap, x, y - 1) && getBit(bitmap, x, y + 1)) continue;
      }
      const isNew = prevBitmap ? !getBit(prevBitmap, x, y) : false;
      ctx.fillStyle = isNew ? newPixelColor : fgColor;
      ctx.fillRect(
        ox + padX + x * cell + shearX,
        oy + padY + y * cell,
        Math.max(1, cell - gap),
        Math.max(1, cell - gap)
      );
    }
  }
  ctx.restore();
}

export function hexToSCGBitmap24(hexStr) {
  if (!hexStr || hexStr.length < 144) return null;
  const out = new Uint8Array(96);
  for (let y = 0; y < 24; y++) {
    for (let b = 0; b < 3; b++) {
      const idx = (y * 3 + b) * 2;
      out[y * 4 + b] = parseInt(hexStr.slice(idx, idx + 2), 16) || 0;
    }
  }
  return out;
}

/**
 * Export crisp standalone SVG from vector strokes.
 */
export function exportStrokesToSVG(strokes, opts = {}) {
  const {
    styleKey = 'ming',
    weightScale = 1.0,
    hollow = false,
    italic = false,
    fgColor = '#0f172a',
    bgColor = 'transparent',
    size = 512,
  } = opts;
  const groups = buildGlyphPolygons(strokes, styleKey, { weightScale, italic });
  const paths = [];
  for (const g of groups) {
    for (const poly of g.polys) {
      if (poly.length < 3) continue;
      const d = poly.map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(2)},${y.toFixed(2)}`).join(' ') + ' Z';
      paths.push(d);
    }
  }
  const styleAttr = hollow
    ? `fill="none" stroke="${fgColor}" stroke-width="2.2" stroke-linejoin="round"`
    : `fill="${fgColor}"`;
  const bgRect = bgColor !== 'transparent' ? `<rect width="200" height="200" fill="${bgColor}"/>` : '';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="${size}" height="${size}">\n  ${bgRect}\n  <path ${styleAttr} d="${paths.join(' ')}"/>\n</svg>\n`;
}
