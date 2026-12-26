const repeat = (n: number, render: (i: number) => React.ReactNode) =>
  Array.from({ length: n }, (_, i) => <g key={i}>{render(i)}</g>);
export default function City() {
  return (
    <svg
      preserveAspectRatio="xMidYMax slice"
      className="city"
      viewBox="0 0 800 455"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="sun" x2="0" y2="1">
          <stop stopColor="#ffdc87" />
          <stop offset="1" stopColor="#f7ab54" />
        </linearGradient>
        <g id="tree">
          <path d="M0 0C-39 -5 -20 -89 0 -97C19 -91 34 -9 0 0" fill="#74b89a" />
          <path
            d="M0 22V-74M0 -25L-12 -41M0 -39L10 -56"
            fill="none"
            stroke="#084b43"
            strokeWidth="3"
          />
        </g>
        <g id="tower">
          <path d="M0 0V-115H53V0" fill="#70ad97" />
          <path d="M0 -115L23 -129H68L53 -115V0H68V-129" fill="#397e70" />
          {repeat(6, (i) => (
            <path
              d={"M7 " + (-102 + i * 17) + "h39"}
              stroke="#377868"
              strokeWidth="7"
            />
          ))}
        </g>
        <g id="arch">
          <path d="M0 0V-55Q17 -86 34 -55V0" fill="#0c5046" />
          <path d="M7 0V-50Q18 -72 29 -50V0" fill="#247463" />
        </g>
      </defs>
      <circle cx="534" cy="194" r="156" fill="url(#sun)" />
      <g
        stroke="#b5e5bf"
        fill="none"
        strokeWidth="2"
        opacity=".6"
        strokeLinecap="round"
      >
        <path d="M70 184h156m-124 -11h70m429 -66h103m-47 11h85M20 139h76m165 -61h46" />
      </g>
      <g stroke="#fff0bd" strokeWidth="3" fill="none">
        <path d="M213 115q12 -2 18 10q2 -14 17 -18m-61 43q8 -3 14 6q1 -10 11 -13m97 -46q11 0 15 8q2 -12 13 -13" />
      </g>
      <path d="M0 267 Q167 165 337 257T800 192V400H0" fill="#398273" />
      {repeat(10, (i) => (
        <use
          href="#tower"
          transform={
            "translate(" +
            i * 87 +
            " 342) scale(" +
            ((i % 3) * 0.32 + 0.58) +
            ")"
          }
        />
      ))}
      <path
        d="M0 294l90 -57 89 57v69H0M628 271l83 -46 93 46v91H628"
        fill="#aad2a2"
      />
      <path
        d="M0 292l90 -57 89 57M628 270l83 -48 93 48"
        fill="none"
        stroke="#084a40"
        strokeWidth="12"
      />
      <g transform="translate(406 356)">
        <path d="M-204 0V-98H204V0" fill="#ffdc91" />
        <path
          d="M-212 -99H212M-212 -113H212"
          stroke="#e58d4b"
          strokeWidth="10"
        />
        <path d="M-86 -114V-178H86V-114" fill="#fed988" />
        <path d="M0 -252V-303" stroke="#ffdb85" strokeWidth="4" />
        <path d="M2 -303l55 14 -55 13" fill="#ffac61" />
        <path d="M-89 -178Q-88 -232 0 -264Q85 -234 89 -178" fill="#76c49e" />
        <path
          d="M-38 -178Q-39 -222 0 -264Q-88 -232 -89 -178M42 -178Q39 -222 0 -264Q89 -230 89 -178"
          fill="#388973"
        />
        <path d="M-96 -178H96" stroke="#fda45d" strokeWidth="12" />
        {repeat(6, (i) => (
          <rect
            x={-75 + i * 27}
            y="-161"
            width="14"
            height="36"
            rx="7"
            fill="#236c59"
          />
        ))}
        {repeat(8, (i) => (
          <use href="#arch" x={-190 + i * 49} />
        ))}
        <path d="M-73 0V-112L0 -151L73 -112V0" fill="#f2a963" />
        <path
          d="M-84 -106L0 -154L84 -106"
          stroke="#ffe7a8"
          strokeWidth="12"
          fill="none"
        />
        <circle cy="-115" r="13" fill="#1d705c" />
        <use href="#arch" transform="scale(1.45) translate(-17 0)" />
        <path
          d="M-69 -4H69m-150 10H81m-172 10H91"
          stroke="#ffe2a4"
          strokeWidth="7"
        />
      </g>
      {repeat(7, (i) => (
        <use
          href="#tree"
          transform={
            "translate(" +
            [32, 97, 168, 224, 605, 700, 768][i] +
            " 343) scale(" +
            ((i % 3) * 0.3 + 0.78) +
            ")"
          }
        />
      ))}
      <path
        d="M0 326Q115 302 295 377L580 370Q709 288 800 323V455H0"
        fill="#08483f"
      />
      <path d="M0 399Q395 348 800 393V455H0" fill="#398978" />
      <path
        d="M208 422h146m85 -20h125m-230 38h97m-198 -36h43m243 22h102"
        stroke="#a7cf99"
        strokeWidth="4"
        strokeLinecap="round"
      />
      <path
        d="M0 300Q60 292 86 384Q162 345 180 401Q216 391 277 455H0M800 318Q726 292 711 389Q649 351 620 419Q570 403 553 455H800"
        fill="#053930"
      />
    </svg>
  );
}
