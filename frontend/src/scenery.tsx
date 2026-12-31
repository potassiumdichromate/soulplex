/** The ten date places, drawn behind (backdrop) and in front of (foreground) the two twins. */

const R = (n: number) => Array.from({ length: n }, (_, i) => i);

const Lamp = ({ x, y, c = "#ffdc9b" }: { x: number; y: number; c?: string }) => (
  <g>
    <path d={`M${x} 0 V${y}`} stroke="#5a3a4a" strokeWidth="1.6" />
    <circle cx={x} cy={y + 20} r="46" fill={c} opacity=".28" />
    <path d={`M${x - 20} ${y + 18} Q${x - 18} ${y} ${x} ${y} Q${x + 18} ${y} ${x + 20} ${y + 18}Z`} fill="#7c3f5f" />
    <ellipse cx={x} cy={y + 18} rx="20" ry="4.5" fill="#fff3cf" />
  </g>
);

const Plant = ({ x, y, s = 1, pot = "#e58f6d" }: { x: number; y: number; s?: number; pot?: string }) => (
  <g transform={`translate(${x} ${y}) scale(${s})`}>
    {[-52, -28, -6, 16, 38, 60].map((a, i) => <path key={a} d="M0 0 Q-9 -24 0 -50 Q9 -24 0 0Z" transform={`rotate(${a})`} fill={i % 2 ? "#4f9c78" : "#6cb88f"} />)}
    <path d="M-14 -2 H14 L10 24 H-10Z" fill={pot} /><path d="M-16 -4 H16 V3 H-16Z" fill="#fff" opacity=".25" />
  </g>
);

const Tree = ({ x, y, s = 1, c = "#f29dba" }: { x: number; y: number; s?: number; c?: string }) => (
  <g transform={`translate(${x} ${y}) scale(${s})`}>
    <path d="M-6 0 Q-2 -40 -5 -70 H6 Q3 -40 8 0Z" fill="#8c5a56" />
    <circle cx="-26" cy="-82" r="28" fill={c} /><circle cx="26" cy="-84" r="30" fill={c} /><circle cx="0" cy="-108" r="34" fill={c} />
    <circle cx="-10" cy="-116" r="17" fill="#fff" opacity=".22" /><circle cx="24" cy="-94" r="12" fill="#fff" opacity=".18" />
  </g>
);

const Lights = ({ y = 40, n = 9 }: { y?: number; n?: number }) => (
  <g>
    <path d={`M-10 ${y} Q100 ${y + 46} 200 ${y + 8} Q300 ${y - 26} 410 ${y + 26}`} fill="none" stroke="#6b4a63" strokeWidth="1.5" />
    {R(n).map((i) => {
      const t = i / (n - 1), x = t * 400, dy = t < 0.5 ? Math.sin(t * 2 * Math.PI) * 24 + t * 16 : Math.sin(t * 2 * Math.PI) * 14 + t * 20;
      return <g key={i}><circle cx={x} cy={y + dy + 7} r="11" fill="#ffe2a0" opacity=".34" /><circle cx={x} cy={y + dy + 7} r="4" fill="#fff2c6" /></g>;
    })}
  </g>
);

const Shelf = ({ x, y, w, seed = 3 }: { x: number; y: number; w: number; seed?: number }) => {
  const C = ["#c96f8f", "#7f6bb5", "#e2a35f", "#5f9c93", "#f0d9c2", "#8c4f6b", "#6f8fcf"];
  const out = [];
  for (let at = x + 4, i = seed; at < x + w - 12; i++) {
    const bw = 8 + ((i * 7) % 7), bh = 30 + ((i * 11) % 16);
    out.push(<rect key={at} x={at} y={y - bh} width={bw} height={bh} rx="1.5" fill={C[(i * 5) % 7]} />);
    at += bw + ((i * 3) % 9 === 0 ? 9 : 1.5);
  }
  return <g>{out}<rect x={x} y={y} width={w} height="6" fill="#8a5644" /></g>;
};

function Cafe({ night = false }: { night?: boolean }) {
  return (
    <g>
      <defs>
        <linearGradient id="cf-wall" x1="0" y1="0" x2="0" y2="1"><stop stopColor={night ? "#6a4068" : "#ffe6d3"} /><stop offset="1" stopColor={night ? "#a55c72" : "#f5bfa9"} /></linearGradient>
        <linearGradient id="cf-sky" x1="0" y1="0" x2="0" y2="1"><stop stopColor={night ? "#2c2558" : "#a9d4f5"} /><stop offset=".6" stopColor={night ? "#6d4a8c" : "#ffd9e4"} /><stop offset="1" stopColor={night ? "#d27a92" : "#ffe9c9"} /></linearGradient>
      </defs>
      <rect width="400" height="480" fill="url(#cf-wall)" />
      <rect x="0" y="330" width="400" height="150" fill={night ? "#5a3450" : "#c98573"} /><rect x="0" y="326" width="400" height="7" fill="#8a5148" />
      {R(9).map((i) => <path key={i} d={`M${i * 48 + 8} 333 V480`} stroke="#000" strokeOpacity=".08" strokeWidth="2" />)}
      {/* the window table */}
      <rect x="92" y="96" width="216" height="222" rx="108" fill="#8a5148" /><rect x="101" y="105" width="198" height="212" rx="99" fill="url(#cf-sky)" />
      <g>
        <circle cx="236" cy="170" r="21" fill={night ? "#fff3d6" : "#fff6dc"} opacity=".95" />
        <path d="M101 268 Q140 240 176 258 Q214 232 252 256 Q280 244 299 262 V317 H101Z" fill={night ? "#4c3a72" : "#b9a6dd"} opacity=".75" />
        <path d="M101 290 Q160 268 204 288 Q252 270 299 290 V317 H101Z" fill={night ? "#3a5a5c" : "#86c1a0"} />
        <g transform="translate(150 290)"><Tree x={0} y={0} s={0.42} /></g><g transform="translate(262 292)"><Tree x={0} y={0} s={0.34} c="#ffc0a4" /></g>
        <path d="M126 158 q10 -9 20 0 q10 -8 17 3 h-42 q0 -5 5 -3Z" fill="#fff" opacity=".7" />
      </g>
      <path d="M200 105 V317 M101 214 H299" stroke="#8a5148" strokeWidth="6" />
      <rect x="86" y="314" width="228" height="9" rx="3" fill="#9d6152" />
      {/* menu board, cups, plants */}
      <g transform="translate(16 128)"><rect width="62" height="88" rx="4" fill="#3b2c3f" stroke="#8a5148" strokeWidth="4" /><path d="M14 17 H48 M12 32 H38 M12 44 H44 M12 56 H34 M12 68 H42" stroke="#ffe9d0" strokeOpacity=".85" strokeWidth="2.6" strokeLinecap="round" /></g>
      <g transform="translate(322 150)">
        <rect y="34" width="66" height="6" fill="#8a5148" /><rect y="88" width="66" height="6" fill="#8a5148" />
        {[4, 25, 46].map((x, i) => <g key={x}><rect x={x} y="19" width="15" height="15" rx="3" fill={["#fff6ea", "#f3a6b8", "#fff6ea"][i]} /><path d={`M${x + 15} 23 q6 3 0 7`} fill="none" stroke="#fff6ea" strokeWidth="2" /></g>)}
        <rect x="6" y="64" width="13" height="24" rx="3" fill="#c97b5a" /><rect x="24" y="58" width="13" height="30" rx="3" fill="#7fb7a2" /><rect x="42" y="67" width="17" height="21" rx="3" fill="#e9c27d" />
      </g>
      <Plant x={30} y={302} s={1.05} /><Plant x={374} y={304} s={0.95} pot="#b77fb0" />
      <Lamp x={62} y={52} /><Lamp x={338} y={62} />
      {night && <Lights y={26} />}
    </g>
  );
}

const Sky = ({ id, stops }: { id: string; stops: [number, string][] }) => (
  <><defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1">{stops.map(([o, c]) => <stop key={o} offset={o} stopColor={c} />)}</linearGradient></defs><rect width="400" height="480" fill={`url(#${id})`} /></>
);

function Park() {
  return (
    <g>
      <Sky id="pk" stops={[[0, "#a8d6f7"], [0.55, "#ffe3ec"], [1, "#ffeccb"]]} />
      <path d="M0 268 Q90 226 190 256 Q300 222 400 262 V480 H0Z" fill="#b6d9b0" />
      <g className="sc-drift"><Tree x={46} y={306} s={1.15} /><Tree x={356} y={312} s={1.25} c="#ffb9a0" /><Tree x={200} y={272} s={0.62} c="#8fcda0" /><Tree x={128} y={278} s={0.5} c="#f7b6cc" /><Tree x={278} y={276} s={0.52} c="#a5d79f" /></g>
      <path d="M0 300 Q200 268 400 300 V480 H0Z" fill="#8fc790" /><path d="M176 480 Q182 330 200 284 Q226 330 250 480Z" fill="#f6dfc0" /><path d="M0 402 Q200 366 400 402 V480 H0Z" fill="#f3d9b8" />
      <g transform="translate(262 300)"><path d="M0 0 H62 M0 10 H62" stroke="#a5644f" strokeWidth="6" strokeLinecap="round" /><path d="M8 10 V28 M54 10 V28" stroke="#6b4048" strokeWidth="4" /></g>
    </g>
  );
}

function Bookshop() {
  return (
    <g>
      <rect width="400" height="480" fill="#6e4355" /><rect width="400" height="480" fill="#ffb37a" opacity=".14" />
      {R(6).map((r) => <g key={r}><Shelf x={-6} y={66 + r * 62} w={150} seed={r * 5 + 2} /><Shelf x={256} y={66 + r * 62} w={150} seed={r * 7 + 4} /></g>)}
      <rect x="144" y="0" width="7" height="420" fill="#8a5644" /><rect x="249" y="0" width="7" height="420" fill="#8a5644" />
      <rect x="156" y="98" width="88" height="250" rx="44" fill="#ffe2b8" /><rect x="163" y="106" width="74" height="236" rx="37" fill="#a9c9f0" /><path d="M163 250 Q200 226 237 248 V342 H163Z" fill="#8fc7a2" /><path d="M200 106 V342 M163 214 H237" stroke="#ffe2b8" strokeWidth="5" />
      <path d="M112 410 L146 60 M136 410 L170 60" stroke="#c98f63" strokeWidth="5" />{R(8).map((i) => <path key={i} d={`M${116 + i * 4} ${376 - i * 40} h24`} stroke="#c98f63" strokeWidth="4" />)}
      <Lamp x={70} y={36} /><Lamp x={330} y={36} /><rect y="400" width="400" height="80" fill="#4d2e3e" />
    </g>
  );
}

function Garden() {
  return (
    <g>
      <Sky id="gd" stops={[[0, "#bfe3f4"], [0.6, "#fde8dc"], [1, "#ffe7b8"]]} />
      <path d="M0 240 Q100 214 200 236 Q310 212 400 238 V480 H0Z" fill="#a9d3a6" />
      <Tree x={24} y={300} s={1.2} c="#8fcf9f" /><Tree x={378} y={300} s={1.2} c="#f4a9c0" />
      <path d="M96 300 V128 Q200 52 304 128 V300" fill="none" stroke="#fff8f0" strokeWidth="8" />
      {R(13).map((i) => { const a = Math.PI * (i / 12), x = 200 - Math.cos(a) * 104, y = 142 - Math.sin(a) * 50; return <g key={i}><circle cx={x} cy={y} r="13" fill="#6db489" /><circle cx={x + 3} cy={y - 2} r="5.5" fill={i % 2 ? "#ff8fb0" : "#ffd9a0"} /></g>; })}
      <path d="M0 282 Q200 258 400 282 V480 H0Z" fill="#7dbb83" />
      {R(26).map((i) => <circle key={i} cx={(i * 47) % 400} cy={292 + ((i * 29) % 56)} r={2.6 + (i % 3)} fill={["#fff", "#ff9fbd", "#ffe08a", "#c6a6f0"][i % 4]} />)}
      <Lights y={22} />
    </g>
  );
}

function Kitchen() {
  return (
    <g>
      <rect width="400" height="480" fill="#fbe9d8" />
      {R(9).map((r) => R(11).map((c) => <rect key={r + "-" + c} x={c * 38 - 8} y={96 + r * 26} width="35" height="23" rx="3" fill={(r * 3 + c) % 7 === 0 ? "#f5b9a7" : (r + c) % 5 === 0 ? "#bfe0d6" : "#fffaf4"} />))}
      <rect y="86" width="400" height="8" fill="#a5644f" />
      {[44, 92, 306, 352].map((x, i) => <g key={x}><path d={`M${x} 94 V${120 + (i % 2) * 12}`} stroke="#6b4048" strokeWidth="2.5" /><circle cx={x} cy={138 + (i % 2) * 12} r={17 + (i % 2) * 4} fill={["#c97b5a", "#5a5670", "#d79a62", "#5a5670"][i]} /><circle cx={x} cy={138 + (i % 2) * 12} r="11" fill="#fff" opacity=".14" /></g>)}
      <rect x="130" y="104" width="140" height="126" rx="8" fill="#a5644f" /><rect x="138" y="112" width="124" height="110" rx="4" fill="#ffd9b0" /><circle cx="224" cy="148" r="14" fill="#fff4d8" /><path d="M138 196 Q190 170 262 194 V222 H138Z" fill="#a9cfa8" /><path d="M200 112 V222" stroke="#a5644f" strokeWidth="5" />
      <rect y="306" width="400" height="174" fill="#d8967c" /><rect y="300" width="400" height="9" fill="#a5644f" /><Plant x={24} y={278} s={0.8} /><Plant x={378} y={278} s={0.8} pot="#7fb7a2" /><Lamp x={200} y={34} />
    </g>
  );
}

function Market() {
  return (
    <g>
      <Sky id="mk" stops={[[0, "#2a2154"], [0.55, "#7b4687"], [1, "#e58a7f"]]} />
      {R(24).map((i) => <circle key={i} cx={(i * 71) % 400} cy={(i * 37) % 130} r={i % 5 ? 1 : 1.8} fill="#fff" opacity=".8" />)}
      <g className="sc-drift">
        {[[-24, "#e66b7f"], [118, "#f0a85c"], [260, "#7f6bc0"], [398, "#5fae9f"]].map(([x, c]) => (
          <g key={x} transform={`translate(${x} 168)`}>
            <rect x="8" y="34" width="116" height="150" fill="#4b2c4d" /><rect x="16" y="42" width="100" height="66" fill="#ffcf87" opacity=".9" />
            {R(4).map((i) => <circle key={i} cx={30 + i * 24} cy="96" r="9" fill={["#e2725b", "#7fb069", "#f2c14e", "#c97b9a"][i]} />)}
            <path d="M0 34 L12 0 H120 L132 34Z" fill={c as string} />{R(3).map((i) => <path key={i} d={`M${22 + i * 44} 34 L${28 + i * 36} 0 h18 L${44 + i * 44} 34Z`} fill="#fff" opacity=".5" />)}
          </g>
        ))}
      </g>
      <rect y="344" width="400" height="136" fill="#553252" /><Lights y={92} n={11} /><Lights y={34} n={8} />
    </g>
  );
}

function Gallery() {
  return (
    <g>
      <rect width="400" height="480" fill="#f6eef3" /><rect y="348" width="400" height="132" fill="#d9c3cf" /><rect y="342" width="400" height="7" fill="#fff" />
      {[70, 200, 330].map((x) => <path key={x} d={`M${x} 34 L${x - 62} 250 H${x + 62}Z`} fill="#fff6d8" opacity=".6" />)}
      <rect y="24" width="400" height="6" fill="#8c7a90" />{[70, 200, 330].map((x) => <rect key={x} x={x - 7} y="24" width="14" height="18" rx="4" fill="#5e4c66" />)}
      <g><rect x="18" y="96" width="104" height="142" fill="#3b2c3f" /><rect x="24" y="102" width="92" height="130" fill="#ffd1b0" /><circle cx="62" cy="152" r="30" fill="#e66b7f" /><path d="M24 232 L78 150 L116 232Z" fill="#6f5bb0" opacity=".85" /></g>
      <g><rect x="142" y="76" width="116" height="116" fill="#c99a56" /><rect x="149" y="83" width="102" height="102" fill="#30345f" /><path d="M149 150 Q178 110 206 146 T251 134 V185 H149Z" fill="#5fae9f" /><circle cx="224" cy="106" r="11" fill="#ffe6a6" /></g>
      <g><rect x="278" y="96" width="104" height="142" fill="#3b2c3f" /><rect x="284" y="102" width="92" height="130" fill="#e9e2ff" />{R(5).map((i) => <rect key={i} x={292 + i * 16} y={120 + ((i * 23) % 50)} width="12" height={96 - ((i * 23) % 50)} fill={["#f2a65a", "#c93d83", "#5b8fd6", "#7fb069", "#6f5bb0"][i]} />)}</g>
    </g>
  );
}

function Pier({ night = false }: { night?: boolean }) {
  return (
    <g>
      {night ? <Sky id="pr" stops={[[0, "#0f1238"], [0.55, "#30306e"], [1, "#6a5497"]]} /> : <Sky id="pr" stops={[[0, "#7d6fc4"], [0.32, "#f08fa6"], [0.62, "#ffc98d"], [1, "#ffdda6"]]} />}
      {night ? (
        <>
          {R(70).map((i) => <circle key={i} className={i % 6 ? undefined : "sc-star"} cx={(i * 83 + 13) % 400} cy={(i * 47 + 9) % 262} r={i % 7 === 0 ? 2.2 : 1.1} fill="#fff" opacity={0.5 + (i % 5) / 10} />)}
          <path d="M116 84 L150 106 L182 92 L214 122 L262 112" fill="none" stroke="#fff" strokeOpacity=".45" strokeWidth="1.2" />{[[116, 84], [150, 106], [182, 92], [214, 122], [262, 112]].map(([x, y]) => <circle key={x} cx={x} cy={y} r="3.2" fill="#fff6d0" />)}
          <circle cx="330" cy="74" r="26" fill="#fff4d2" /><circle cx="341" cy="67" r="23" fill="#23245a" />
        </>
      ) : (
        <><circle cx="200" cy="252" r="86" fill="#fff0c0" opacity=".34" /><circle cx="200" cy="252" r="54" fill="#fff3c9" />{[[48, 96, 1], [300, 70, 1.2], [230, 140, 0.7]].map(([x, y, s]) => <path key={x} d="M0 0 q14 -15 30 0 q16 -12 28 5 h-66 q0 -7 8 -5Z" transform={`translate(${x} ${y}) scale(${s})`} fill="#fff" opacity=".5" />)}</>
      )}
      <rect y="272" width="400" height="208" fill={night ? "#1d2354" : "#c9788f"} />
      {R(16).map((i) => <path key={i} className="sc-wave" d={`M${200 - 12 - ((i * 31) % 80)} ${282 + i * 9} h${24 + ((i * 53) % 120)}`} stroke={night ? "#8f96dc" : "#ffe3ad"} strokeOpacity=".55" strokeWidth="2.4" strokeLinecap="round" />)}
      {[18, 382].map((x) => <g key={x}><path d={`M${x} 480 V188`} stroke="#4b2c4d" strokeWidth="7" /><circle cx={x} cy="176" r="30" fill="#ffd98f" opacity=".3" /><rect x={x - 9} y="162" width="18" height="26" rx="5" fill="#ffe9b0" stroke="#4b2c4d" strokeWidth="3" /></g>)}
    </g>
  );
}

const Cup = ({ x, y, c }: { x: number; y: number; c: string }) => (
  <g transform={`translate(${x} ${y})`}>
    <ellipse cx="0" cy="17" rx="23" ry="5.5" fill="#fff" /><ellipse cx="0" cy="16" rx="15" ry="3" fill="#000" opacity=".08" />
    <path d="M-15 -7 H15 Q15 16 0 16 Q-15 16 -15 -7Z" fill={c} /><path d="M15 -3 q11 1 7 9 q-3 5 -10 3" fill="none" stroke={c} strokeWidth="4" />
    <ellipse cx="0" cy="-7" rx="15" ry="4.4" fill="#fff" /><ellipse cx="0" cy="-6.6" rx="12.4" ry="3.2" fill="#8d5a3f" /><path d="M-4 -7 q4 -3 4 0 q0 -3 4 0 q0 2.4 -4 3.4 q-4 -1 -4 -3.4Z" fill="#f7dfc4" />
    {[-5, 4].map((d, i) => <path key={d} className={"sc-steam d" + i} d={`M${d} -14 q-6 -9 0 -17 q6 -8 0 -17`} fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" />)}
  </g>
);

const Table = ({ top = "#c9805f", edge = "#8f4f3f", cloth }: { top?: string; edge?: string; cloth?: boolean }) => (
  <g><path d="M0 252 Q200 222 400 252 V326 H0Z" fill={top} /><path d="M0 252 Q200 222 400 252" fill="none" stroke="#fff" strokeOpacity=".4" strokeWidth="3" /><path d="M0 314 Q200 306 400 314 V326 H0Z" fill={edge} />
    {cloth && R(11).map((i) => <path key={i} d={`M${i * 40 - 14} 314 L${60 + i * 28} 236`} stroke="#fff" strokeOpacity=".45" strokeWidth="9" />)}</g>
);

/** `over`: what stands on the table, in front of their hands. */
export function foreground(type: string, over = false) {
  switch (type) {
    case "cafe":
      return over ? <><Cup x={152} y={258} c="#f3a6b8" /><Cup x={248} y={258} c="#8f7fd0" /><g transform="translate(200 268)"><path d="M-9 -16 H9 L7 10 H-7Z" fill="#bfe0ee" opacity=".9" /><path d="M0 -14 Q-3 -34 -10 -44 M0 -14 Q3 -36 9 -48 M0 -14 V-40" stroke="#4f9c78" strokeWidth="2.6" fill="none" /><circle cx="-11" cy="-47" r="7.5" fill="#ff8fb0" /><circle cx="10" cy="-51" r="8" fill="#ffd27a" /><circle cx="0" cy="-43" r="6.5" fill="#fff" /></g></> : <Table />;
    case "games":
      return over ? <><g><path d="M146 278 L160 246 H240 L254 278Z" fill="#fff3df" stroke="#6b4048" strokeWidth="3" />{R(4).map((r) => R(8).map((c) => (r + c) % 2 ? <path key={r + "." + c} d={`M${150 + c * 12.6 + (3 - r) * 0 + r * 0} ${250 + r * 7} h11 v6.4 h-11Z`} fill="#7f4a5e" /> : null))}{[[172, 254, "#c93d83"], [196, 262, "#3b2c3f"], [224, 256, "#c93d83"], [212, 270, "#3b2c3f"]].map(([x, y, c]) => <g key={x}><path d={`M${Number(x) - 6} ${y} h12 l-3 -14 h-6Z`} fill={c as string} /><circle cx={x} cy={Number(y) - 17} r="5" fill={c as string} /></g>)}</g></> : <Table top="#a5644f" edge="#6b3b3b" />;
    case "bookshop":
      return over ? <g transform="translate(200 262)"><rect x="-34" y="4" width="68" height="13" rx="2" fill="#7f6bb5" /><rect x="-29" y="-9" width="58" height="13" rx="2" fill="#e2a35f" /><path d="M-34 -12 Q-16 -22 0 -11 Q16 -22 34 -12 V-16 Q16 -28 0 -17 Q-16 -28 -34 -16Z" fill="#fffaf0" stroke="#c9a98f" /></g> : <Table top="#8a5644" edge="#5c3532" />;
    case "garden":
      return over ? <g transform="translate(200 258)"><path d="M-30 -6 H30 L24 24 H-24Z" fill="#c98f55" />{[-18, -6, 6, 18].map((x) => <path key={x} d={`M${x} -6 V24`} stroke="#8f5f35" strokeWidth="2" />)}<path d="M-25 -6 Q0 -46 25 -6" fill="none" stroke="#a9713f" strokeWidth="5" /><circle cx="-12" cy="-10" r="8" fill="#e2586a" /><circle cx="4" cy="-12" r="9" fill="#f2a65a" /><circle cx="17" cy="-9" r="7" fill="#8fbf6a" /></g> : <Table top="#f08fa6" edge="#c9607c" cloth />;
    case "cooking":
      return <g><rect y="236" width="400" height="90" fill="#fff6ec" /><rect y="236" width="400" height="7" fill="#fff" /><rect y="306" width="400" height="20" fill="#d8a58c" />
        <g transform="translate(200 246)"><path d="M-44 -10 H44 Q40 30 0 30 Q-40 30 -44 -10Z" fill="#7fb7a2" /><ellipse cx="0" cy="-10" rx="44" ry="9" fill="#5a9c86" /><path d="M-30 -12 q8 -14 16 -2 q8 -14 16 0 q8 -13 16 0 q8 -12 12 3Z" fill="#ffe3a3" />{[-6, 8].map((d, i) => <path key={d} className={"sc-steam d" + i} d={`M${d} -22 q-7 -10 0 -20 q7 -9 0 -18`} fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" />)}</g>
        <g transform="translate(66 262)"><rect x="-44" y="-4" width="88" height="14" rx="4" fill="#c98f55" /><circle cx="-20" cy="-11" r="10" fill="#e2586a" /><circle cx="0" cy="-10" r="9" fill="#e2586a" /><path d="M16 -6 l18 -6" stroke="#6cb88f" strokeWidth="8" strokeLinecap="round" /></g>
        <g transform="translate(336 254)"><rect x="-12" y="-28" width="16" height="38" rx="4" fill="#d9b94a" opacity=".9" /><rect x="-8" y="-36" width="8" height="9" fill="#6b4048" /><rect x="12" y="-10" width="16" height="20" rx="3" fill="#fff" stroke="#d8a58c" /></g></g>;
    case "streetfood":
      return <g><rect y="242" width="400" height="84" fill="#7c3f5f" /><rect y="236" width="400" height="9" rx="2" fill="#f0a85c" />{R(9).map((i) => <path key={i} d={`M${i * 48 - 10} 245 h24 v14 q-12 10 -24 0Z`} fill={i % 2 ? "#ffe6c4" : "#e66b7f"} />)}
        {[142, 200, 258].map((x, i) => <g key={x} transform={`translate(${x} 232)`}><ellipse cx="0" cy="5" rx="25" ry="6" fill="#fff6ea" /><path d="M-18 4 Q0 -24 18 4Z" fill={["#f2c14e", "#e9a15a", "#f2c14e"][i]} /><circle cx="-7" cy="-5" r="3.4" fill="#e2586a" /><circle cx="2" cy="-9" r="3.4" fill="#7fb069" /><circle cx="9" cy="-3" r="3.2" fill="#fff" /></g>)}</g>;
    case "gallery":
      return <g><path d="M34 244 Q134 288 200 248 Q266 288 366 244" fill="none" stroke="#c93d83" strokeWidth="8" />{[34, 200, 366].map((x) => <g key={x}><rect x={x - 5} y="240" width="10" height="86" fill="#d9ac5f" /><circle cx={x} cy="236" r="9" fill="#edc67c" /></g>)}</g>;
    case "sunset":
    case "stars":
      return <g><rect y="232" width="400" height="13" rx="3" fill="#8a5148" /><rect y="232" width="400" height="4" fill="#fff" opacity=".22" />{R(11).map((i) => <rect key={i} x={i * 40 - 5} y="245" width="10" height="80" fill="#6e3f45" />)}<rect y="306" width="400" height="20" fill="#8a5148" />
        {type === "stars" && <g transform="translate(200 236)"><path d="M-3 0 L-24 88 M3 0 L24 88" stroke="#d9ac5f" strokeWidth="5" /><rect x="-34" y="-16" width="66" height="18" rx="8" transform="rotate(-24)" fill="#edc67c" stroke="#a9793a" strokeWidth="2" /></g>}</g>;
    default: // the park: they walk behind the flowers
      return <g><rect y="286" width="400" height="40" fill="#5fa873" />{R(15).map((i) => <circle key={i} cx={i * 29 - 4} cy={278 + ((i * 7) % 12)} r="25" fill={i % 2 ? "#5fa873" : "#6fb981"} />)}{R(22).map((i) => <circle key={i} cx={(i * 43) % 400} cy={262 + ((i * 17) % 34)} r={3.6 + (i % 3)} fill={["#fff", "#ff8fb0", "#ffd27a", "#c6a6f0"][i % 4]} />)}</g>;
  }
}

export function backdrop(type: string) {
  switch (type) {
    case "walk": return <Park />;
    case "bookshop": return <Bookshop />;
    case "garden": return <Garden />;
    case "cooking": return <Kitchen />;
    case "streetfood": return <Market />;
    case "gallery": return <Gallery />;
    case "sunset": return <Pier />;
    case "stars": return <Pier night />;
    case "games": return <Cafe night />;
    default: return <Cafe />;
  }
}
