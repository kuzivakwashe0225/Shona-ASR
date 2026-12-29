import React, { useEffect, useRef } from "react";

export const Poinsettia = ({ className, style }) => (
  <svg className={"flower " + (className || "")} style={style} viewBox="-60 -60 120 120" aria-hidden="true">
    <g fill="#1d7a4a">{[20, 140, 260].map(a => <path key={a} transform={`rotate(${a})`} d="M0 0 C18 -20 22 -44 0 -58 C-22 -44 -18 -20 0 0Z" />)}</g>
    <g fill="#c4102f">{[0, 60, 120, 180, 240, 300].map(a => <path key={a} transform={`rotate(${a})`} d="M0 0 C17 -13 17 -36 0 -50 C-17 -36 -17 -13 0 0Z" />)}</g>
    <g fill="#e8314d">{[30, 90, 150, 210, 270, 330].map(a => <path key={a} transform={`rotate(${a})`} d="M0 0 C11 -9 11 -23 0 -32 C-11 -23 -11 -9 0 0Z" />)}</g>
    <g fill="#ffd34d">{[[0, 0], [7, 3], [-6, 5], [2, -7], [-5, -4]].map(([x, y], i) => <circle key={i} cx={x} cy={y} r="4" />)}</g>
  </svg>
);

export const Holly = ({ className }) => (
  <svg className={"holly " + (className || "")} viewBox="0 0 90 54" aria-hidden="true">
    <path d="M45 30 Q30 4 4 8 Q14 16 8 24 Q20 26 18 38 Q30 30 45 30Z" fill="#14794e" />
    <path d="M45 30 Q60 4 86 8 Q76 16 82 24 Q70 26 72 38 Q60 30 45 30Z" fill="#1d8f5c" />
    <circle cx="40" cy="31" r="7" fill="#d3132f" /><circle cx="51" cy="32" r="7" fill="#e8314d" /><circle cx="46" cy="42" r="7" fill="#b30f28" />
  </svg>
);

export const Garland = () => (
  <div className="garland" aria-hidden="true">
    {Array.from({ length: 16 }, (_, i) => (
      <span key={i} className="swag" style={{ "--d": `${(i % 5) * 0.3}s` }}>
        <i className="bulb" />{i % 4 === 1 && <Poinsettia className="on-swag" />}{i % 4 === 3 && <i className={"bauble b" + (i % 3)} />}
      </span>
    ))}
  </div>
);

export const Tree = () => (
  <svg className="tree" viewBox="0 0 160 220" aria-hidden="true">
    <rect x="68" y="186" width="24" height="28" rx="3" fill="#7a4a25" />
    <path d="M80 24 L124 84 H104 L138 134 H114 L150 190 H10 L46 134 H22 L56 84 H36Z" fill="#14794e" />
    <path d="M40 120 Q82 146 124 116 M28 166 Q84 196 138 160" stroke="#f2b82e" strokeWidth="4" fill="none" />
    {[[80, 62], [64, 98], [100, 104], [52, 146], [88, 150], [116, 168], [40, 176], [78, 118], [70, 178]].map(([x, y], i) =>
      <circle key={i} className="twinkle" style={{ animationDelay: `${i * .23}s` }} cx={x} cy={y} r="6" fill={["#ff4d5e", "#ffd34d", "#63b3ff"][i % 3]} />)}
    <path className="star" d="M80 2 L86 18 L103 18 L89 28 L95 44 L80 34 L65 44 L71 28 L57 18 L74 18Z" fill="#ffd34d" />
  </svg>
);

export const Gifts = () => (
  <svg className="gifts" viewBox="0 0 180 110" aria-hidden="true">
    {[[8, 46, 62, 56, "#c4102f", "#ffd34d"], [76, 24, 56, 78, "#14794e", "#fff"], [136, 62, 40, 40, "#2458b8", "#ff8fa0"]].map(([x, y, w, h, c, r], i) => (
      <g key={i} className="gift" style={{ animationDelay: `${i * .35}s` }}>
        <rect x={x} y={y} width={w} height={h} rx="5" fill={c} /><rect x={x + w / 2 - 5} y={y} width="10" height={h} fill={r} />
        <rect x={x - 3} y={y} width={w + 6} height="12" rx="3" fill={c} stroke={r} strokeWidth="2" />
        <path d={`M${x + w / 2} ${y} q-18 -20 -2 -18 q6 2 2 18 q18 -20 2 -18 q-6 2 -2 18`} fill={r} />
      </g>))}
  </svg>
);

export const Santa = () => (
  <svg className="santa" viewBox="0 0 220 260" role="img" aria-label="Father Christmas waving">
    <g className="all">
      <rect x="72" y="214" width="30" height="34" rx="9" fill="#2b2b33" /><rect x="114" y="214" width="30" height="34" rx="9" fill="#2b2b33" />
      <path d="M58 138 q50-30 100 0 l8 84 q-58 18-116 0 z" fill="#c8102e" /><rect x="99" y="128" width="18" height="96" fill="#fff" />
      <rect x="52" y="184" width="112" height="17" rx="5" fill="#2b2b33" /><rect x="96" y="181" width="24" height="23" rx="4" fill="none" stroke="#f2b82e" strokeWidth="5" />
      <path d="M66 142 q-30 26-28 58" stroke="#c8102e" strokeWidth="24" fill="none" strokeLinecap="round" /><circle cx="38" cy="204" r="13" fill="#14794e" />
      <g className="arm"><path d="M154 142 q34-6 36-48" stroke="#c8102e" strokeWidth="24" fill="none" strokeLinecap="round" /><circle cx="190" cy="86" r="14" fill="#14794e" /></g>
      <circle cx="108" cy="92" r="36" fill="#f4c7a1" /><path d="M70 94 q-6 66 38 66 t38-66 q-14 22-38 14 q-24 8-38-14z" fill="#fff" />
      <path d="M108 104 q-20-12-28 8 q16 8 28-3 q12 11 28 3 q-8-20-28-8z" fill="#f1f3f8" />
      <circle cx="94" cy="87" r="4" fill="#2b2b33" /><circle cx="122" cy="87" r="4" fill="#2b2b33" /><circle cx="108" cy="99" r="7" fill="#e88a7a" />
      <path d="M70 66 q16-58 72-40 q28 10 32 46 q-20-22-32-4 z" fill="#c8102e" /><rect x="66" y="60" width="86" height="16" rx="8" fill="#fff" /><circle cx="174" cy="74" r="11" fill="#fff" />
    </g>
  </svg>
);

export const Sleigh = () => (
  <svg className="sleigh" viewBox="0 0 220 70" aria-hidden="true">
    <path d="M70 34 L170 26" stroke="#f2b82e" strokeWidth="1.5" fill="none" />
    <path d="M12 30 q4 24 28 24 h34 q10 0 8-22 l-14 8 q-22 8-36-8 z" fill="#d3213f" /><path d="M10 60 h66 q12 0 12-10" stroke="#f2b82e" strokeWidth="4" fill="none" strokeLinecap="round" />
    <circle cx="46" cy="24" r="11" fill="#d3213f" /><circle cx="50" cy="13" r="7" fill="#f4c7a1" /><path d="M43 10 q8-14 18-3 z" fill="#d3213f" /><circle cx="62" cy="7" r="3" fill="#fff" /><path d="M44 16 q7 12 14 0 z" fill="#fff" />
    <circle cx="26" cy="28" r="12" fill="#14794e" />
    <g fill="#a8713f"><ellipse cx="132" cy="34" rx="17" ry="9" /><circle cx="150" cy="24" r="7" /><ellipse cx="182" cy="26" rx="17" ry="9" /><circle cx="200" cy="16" r="7" /></g>
    <path d="M122 40l-6 14M142 40l8 12M172 32l-6 14M192 32l8 12M150 18l-3-10M150 18l6-8M200 10l-3-9M200 10l6-7" stroke="#a8713f" strokeWidth="3" strokeLinecap="round" />
    <circle cx="207" cy="17" r="3" fill="#ff3b4e" />
  </svg>
);

export function Snow({ on }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!on) return;
    const c = ref.current, x = c.getContext("2d");
    const flakes = Array.from({ length: 90 }, (_, i) => ({ x: Math.random(), y: Math.random(), r: 1.5 + Math.random() * 3, v: .0005 + Math.random() * .0012, star: i % 9 === 0 }));
    let id;
    const size = () => { c.width = innerWidth; c.height = innerHeight; };
    size(); addEventListener("resize", size);
    const draw = t => {
      x.clearRect(0, 0, c.width, c.height);
      flakes.forEach((f, k) => {
        f.y = (f.y + f.v) % 1;
        const px = f.x * c.width + Math.sin(t / 900 + k) * 12, py = f.y * c.height;
        if (f.star) {
          x.save(); x.translate(px, py); x.rotate(t / 1500 + k); x.strokeStyle = "rgba(140,180,240,.9)"; x.lineWidth = 1.2; x.beginPath();
          for (let a = 0; a < 3; a++) { x.rotate(Math.PI / 3); x.moveTo(-f.r * 2, 0); x.lineTo(f.r * 2, 0); }
          x.stroke(); x.restore();
        } else { x.fillStyle = "rgba(170,200,245,.75)"; x.beginPath(); x.arc(px, py, f.r, 0, 7); x.fill(); }
      });
      id = requestAnimationFrame(draw);
    };
    id = requestAnimationFrame(draw);
    return () => { cancelAnimationFrame(id); removeEventListener("resize", size); x.clearRect(0, 0, c.width, c.height); };
  }, [on]);
  return <canvas className="snowfield" ref={ref} aria-hidden="true" />;
}

// The guide: a woman in a festive dhuku, pointing at the Speak button.
export const Guide = () => (
  <svg className="guide-art" viewBox="0 0 220 240" role="img" aria-label="A guide pointing at the Speak button">
    <path d="M38 236 q4-92 70-92 t70 92z" fill="#14794e" />
    <path d="M70 160 l38 40 38-40" stroke="#f2b82e" strokeWidth="9" fill="none" />
    <g fill="#f2b82e">{[[66, 205], [92, 224], [126, 224], [152, 205]].map(([x, y], i) => <circle key={i} cx={x} cy={y} r="5" />)}</g>
    <rect x="96" y="124" width="24" height="26" rx="10" fill="#7b4a2e" />
    <circle cx="108" cy="92" r="42" fill="#8a5535" />
    <path d="M62 86 q-4-60 46-62 t48 62 q-22-28-48-24 q-28-2-46 24z" fill="#c4102f" />
    <path d="M78 36 q20-34 52-16 q22 14 4 24 q-24-18-56-8z" fill="#e8314d" />
    <path d="M70 56 q38-22 78 0" stroke="#ffd34d" strokeWidth="5" fill="none" />
    <ellipse cx="92" cy="92" rx="5" ry="6" fill="#1d120c" /><ellipse cx="124" cy="92" rx="5" ry="6" fill="#1d120c" />
    <path d="M84 80 q8-5 16 0 M116 80 q8-5 16 0" stroke="#1d120c" strokeWidth="2.5" fill="none" />
    <path d="M88 110 q20 22 40 0 q-20 6-40 0z" fill="#fff" stroke="#5c1a1a" strokeWidth="2.5" />
    <circle cx="64" cy="104" r="6" fill="#f2b82e" /><circle cx="152" cy="104" r="6" fill="#f2b82e" />
    <g className="point">
      <path d="M150 180 q28 4 46-18" stroke="#14794e" strokeWidth="24" fill="none" strokeLinecap="round" />
      <circle cx="194" cy="162" r="12" fill="#8a5535" /><path d="M196 162 l22-6" stroke="#8a5535" strokeWidth="8" strokeLinecap="round" />
    </g>
  </svg>
);
