// Encode raw RGBA images to KTX2 (Basis Universal) with the ktx2-encoder WASM build, no native tools needed.
//
//   node ktx2.mjs jobs.json [worker] [workers]
//
// jobs.json is a list of {in, out, w, h, uastc, srgb, normal, quality, mips}; `in` is a headerless
// w*h*4 RGBA file (pack_model.py writes these). Run several processes with different `worker`
// numbers to use more cores: each encodes every workers-th job.
import { readFileSync, writeFileSync } from 'node:fs';
import { encodeToKTX2 } from 'ktx2-encoder';

const [jobsFile, worker = '0', workers = '1'] = process.argv.slice(2);
const jobs = JSON.parse(readFileSync(jobsFile, 'utf8'));
for (let i = Number(worker); i < jobs.length; i += Number(workers)) {
  const j = jobs[i];
  const t0 = Date.now();
  const raw = new Uint8Array(readFileSync(j.in));
  const srgb = j.srgb !== false && !j.normal;
  const out = await encodeToKTX2(raw, {
    imageDecoder: async () => ({ width: j.w, height: j.h, data: raw }),
    isUASTC: !!j.uastc,
    needSupercompression: !!j.uastc,        // zstd on UASTC; ETC1S is already supercompressed
    enableRDO: !!j.uastc,
    rdoQualityLevel: j.rdo ?? 1.0,
    uastcLDRQualityLevel: 2,
    qualityLevel: j.quality ?? 255,
    compressionLevel: 2,
    isNormalMap: !!j.normal,
    isPerceptual: srgb,
    isSetKTX2SRGBTransferFunc: srgb,
    generateMipmap: j.mips !== false,
    isKTX2File: true,
  });
  writeFileSync(j.out, out);
  console.log(`${j.out.split(/[\\/]/).pop()} ${j.w}x${j.h} ${j.uastc ? 'UASTC' : 'ETC1S'} ` +
              `${(out.length / 1024).toFixed(0)} KB ${((Date.now() - t0) / 1000).toFixed(1)} s`);
}
