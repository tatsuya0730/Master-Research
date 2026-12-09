import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const base='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
const {FileBlob,PresentationFile}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const p=await PresentationFile.importPptx(await FileBlob.load(base+'/build/brier-summary/output/validated-latest.pptx'));
await fs.mkdir(base+'/build/brier-summary/final-render-latest',{recursive:true});
for(const [i,slide] of p.slides.items.entries()){
 await fs.writeFile(base+`/build/brier-summary/final-render-latest/slide-${String(i+1).padStart(2,'0')}.png`,new Uint8Array(await(await p.export({slide,format:'png',scale:1})).arrayBuffer()));
}
console.log('Rendered final',p.slides.items.length,'slides');


