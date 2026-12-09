import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const base='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
const {PresentationFile,FileBlob}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const p=await PresentationFile.importPptx(await FileBlob.load(base+'/deliverables/進捗報告_1125_実験結果更新版_v4.pptx'));
const build=base+'/build/update-v3';await fs.mkdir(build,{recursive:true});
const removed=[];const ids=[];
for(const s of p.slides.items){const all=s.shapes.items.map(x=>String(x.text||'')).join('\n');if(all.includes('追加①：')||all.includes('追加②：'))removed.push(s.id);else ids.push(s.id);}
if(removed.length!==2)throw Error('Expected two additional-metric slides');
p.slides.keep(ids);
for(const[i,s]of p.slides.items.entries())for(const sh of s.shapes.items)if(/スライド番号/.test(sh.name||'')||(/^\d+$/.test(String(sh.text||''))&&sh.position.left>1100&&sh.position.top<75))sh.text=String(i+1);
await(await PresentationFile.exportPptx(p)).save(build+'/candidate.pptx');
console.log('Exported',p.slides.items.length);
