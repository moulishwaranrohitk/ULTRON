/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: { extend: {
    colors: { ink:'#050914', panel:'rgba(13,20,38,.72)', cyan2:'#22d3ee', violet2:'#8b5cf6' },
    fontFamily: { sans:['Inter','ui-sans-system','system-ui','Segoe UI','Roboto','sans-serif'], mono:['JetBrains Mono','ui-monospace','Consolas','monospace'] },
    boxShadow: { glow:'0 0 24px rgba(34,211,238,.18)', panel:'0 12px 40px rgba(0,0,0,.35)' }
  }},
  plugins: [],
}
