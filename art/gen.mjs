// Gera os quadros da engrenagem com o Sculta.
// uso: node gen.mjs <edge.mjs> <sculta.wasm> <cog.sculta> <pasta-saída> [cor r,g,b] [prefixo] [tamanho]
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
const [lib, wasmPath, src, out, color = "", prefix = "cog", size = "128"] = process.argv.slice(2);
const { loadSculta } = await import(lib);
const engine = await loadSculta(readFileSync(wasmPath));
let code = readFileSync(src, "utf8");
if (color) code = code.replace(/color=\([^)]*\)/, `color=(${color})`);
mkdirSync(out, { recursive: true });
const FRAMES = 9; // 8 dentes = simetria de 45°, então 9 passos de 5° fecham o ciclo
for (let i = 0; i < FRAMES; i++) {
  const s = engine.createSession();
  const o = s.eval(code + `\ncog = cog | rot(0, 0, ${i * 5})\n`, { strict: true });
  if (!o.ok) { console.error(o.text); process.exit(1); }
  if (i === 0) console.log(o.text.split("\n")[1]);
  writeFileSync(`${out}/${prefix}-${i}.png`, s.exportViewPngBytes({ size: Number(size), view: "iso", transparent: true, labels: false }));
  s.free();
}
console.log(`ok: ${FRAMES} quadros em ${out}`);
