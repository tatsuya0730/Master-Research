import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const root='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides/build';
const pkg='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
const {FileBlob,PresentationFile}=await import(pathToFileURL(pkg).href);
const p=await PresentationFile.importPptx(await FileBlob.load('C:/Users/tatsu/Downloads/進捗報告_1125.pptx'));
await fs.writeFile(root+'/source-inspect.ndjson',(await p.inspect({kind:'slide,textbox,shape,layout',maxChars:120000})).ndjson);
console.log('slides',p.slides.items.length,'size',p.slideSize);
console.log('collection methods',Object.getOwnPropertyNames(Object.getPrototypeOf(p.slides)));
for(let i=0;i<p.slides.items.length;i++){
 const slide=p.slides.items[i];
 await fs.writeFile(root+`/source-${String(i+1).padStart(2,'0')}.png`,new Uint8Array(await (await p.export({slide,format:'png',scale:0.8})).arrayBuffer()));
}
await fs.writeFile(root+'/source-montage.webp',new Uint8Array(await(await p.export({format:'webp',montage:true,scale:.25})).arrayBuffer()));
console.log('inspection complete');
