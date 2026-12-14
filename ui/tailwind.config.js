/** STOCKPICK Morning Tailwind 설정 — stockpick-rag('리서치 데스크')의 디자인 언어를 이어받는다(남색 터미널 · 금색 · 아이보리 지면 · 상승 빨강/하락 파랑).
 *  Streamlit 위에 얹으므로 preflight(전역 리셋)는 끄고, ui/*.py 의 클래스만 생성한다.
 *  빌드: npm run build:css  →  ui/tailwind.css (커밋 대상, Streamlit Cloud 에는 Node 가 필요 없다)
 *  important: "#root" — 유틸리티 앞에 #root 를 붙여 Streamlit 마크다운 기본 스타일(p·h4 여백 등)보다 우선하게 한다.
 *  주의: 클래스 이름은 파이썬 문자열에 '완전한 형태'로 써야 스캔된다(f"bg-{tone}" 금지 — sp_kit.TONE 같은 맵을 쓸 것).
 *        space-x/space-y/divide 유틸리티는 쓰지 않는다 — 결과 CSS 에 꺾쇠(>)가 생겨 st.html 이 style 을 지운다. */
module.exports = {
  content: ["./ui/**/*.py"],
  important: "#root",
  corePlugins: { preflight: false, container: false },
  theme: {
    extend: {
      colors: {
        navy: { DEFAULT: "#0b1730", 2: "#13244a", 3: "#1d3463", deep: "#070f22" },
        ink: { DEFAULT: "#121a2b", 2: "#334058" },
        sub: "#5b6782",
        muted: "#8d97ad",
        line: "#e3e7ef",
        paper: "#f5f6f9",
        ivory: { DEFAULT: "#fbf9f4", 2: "#f3eee3" },
        gold: { DEFAULT: "#e8a317", dark: "#a86f04", soft: "#fdf3dc", light: "#f2b33d" },
        dawn: { DEFAULT: "#ff7a45", soft: "#fff0e8", dark: "#c4501f" },
        up: { DEFAULT: "#e5384b", soft: "#fdeaec" },
        down: { DEFAULT: "#2f6fec", soft: "#e8effd" },
        ok: { DEFAULT: "#12a67a", soft: "#e2f6ef", dark: "#0b7656" },
        violet: { DEFAULT: "#7c4dcc", soft: "#f1ebfb" },
        warn: { DEFAULT: "#e08a00", soft: "#fff4dd" },
      },
      fontFamily: {
        sans: ['"Pretendard Variable"', "Pretendard", "-apple-system", "system-ui", '"Malgun Gothic"', "sans-serif"],
        serif: ['"Noto Serif KR"', '"Pretendard Variable"', "serif"],
        mast: ['"Playfair Display"', '"Noto Serif KR"', "serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "Consolas", "monospace"],
      },
      boxShadow: {
        soft: "0 2px 14px rgba(11,23,48,.06)",
        lift: "0 24px 54px -20px rgba(11,23,48,.42)",
        gold: "0 14px 32px -14px rgba(232,163,23,.75)",
      },
      maxWidth: { site: "1240px" },
    },
  },
};
