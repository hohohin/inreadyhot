import { BookOpen, Music2, Radio, Video } from "lucide-react";

// An instrument diagram of the four monitored sources. No live metrics are implied.
export function RadarScope() {
  return (
    <div
      className="radar-scope"
      role="img"
      aria-label="监测范围示意图，覆盖抖音、小红书、微信视频号及 TikTok"
    >
      <svg className="radar-grid" viewBox="0 0 400 400" aria-hidden="true">
        <defs>
          <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
            <path d="M24 0H0V24" fill="none" stroke="#a9d1b7" strokeOpacity=".11" />
          </pattern>
          <linearGradient id="beam" x1="0" x2="1" y1="0" y2=".65">
            <stop stopColor="#c3f18d" stopOpacity="0" />
            <stop offset="1" stopColor="#c3f18d" stopOpacity=".37" />
          </linearGradient>
        </defs>
        <rect width="400" height="400" fill="url(#grid)" />
        <g fill="none" stroke="#94b9a1" strokeOpacity=".44">
          {[38, 76, 114, 152].map((r) => (
            <circle key={r} cx="200" cy="200" r={r} />
          ))}
          <circle cx="200" cy="200" r="164" strokeDasharray="1 7" />
          <path d="M15 200h370M200 15v370" strokeDasharray="3 5" />
        </g>
        <path d="M200 200L200 48A152 152 0 0 1 333 126Z" fill="url(#beam)" />
        <path d="M200 200L333 126" stroke="#ccf896" strokeWidth="2" />
        <g fill="#c9f98c">
          {[
            [200, 200],
            [133, 122],
            [270, 160],
            [138, 266],
            [280, 254],
          ].map(([x, y]) => (
            <g key={x}>
              <circle cx={x} cy={y} r="11" opacity=".12" />
              <circle cx={x} cy={y} r="4" />
            </g>
          ))}
        </g>
        <g stroke="#aaceb5" strokeOpacity=".7" fill="none">
          <path d="M10 25v-15h15m350 0h15v15M10 375v15h15m350 0h15v-15" />
        </g>
      </svg>
      <span className="scope-label sl-d">
        <Music2 />
        抖音
      </span>
      <span className="scope-label sl-x">
        <BookOpen />
        小红书
      </span>
      <span className="scope-label sl-w">
        <Video />
        微信视频号
      </span>
      <span className="scope-label sl-t">
        <Radio />
        TikTok
      </span>
    </div>
  );
}
