import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const base='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides',build=base+'/build/brier-summary';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
process.env.RUNTIME_NODE_MODULES=runtime+'/node/node_modules';
const skill='C:/Users/tatsu/.codex/plugins/cache/openai-primary-runtime/presentations/26.1116.12020/skills/presentations';
const {PresentationFile,FileBlob}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const {finalizePresentation}=await import(pathToFileURL(skill+'/container_tools/artifact_tool_utils.mjs').href);
const p=await PresentationFile.importPptx(await FileBlob.load(build+'/candidate-reconciled.pptx'));
await fs.mkdir(build+'/output',{recursive:true});
const audit=JSON.parse(await fs.readFile(build+'/merge-audit.json','utf8'));
await fs.writeFile(build+'/inserted-slide-latest.png',new Uint8Array(await(await p.export({slide:p.slides.items[audit.new_slide_position-1],format:'png',scale:1})).arrayBuffer()));
const tables=p.slides.items.flatMap((s,i)=>s.tables.items.length?[i+1]:[]);
const charts=p.slides.items.flatMap((s,i)=>s.charts.items.length?[i+1]:[]);
const r=await finalizePresentation({workspaceDir:base,candidatePath:build+'/candidate-reconciled.pptx',finalPath:build+'/output/validated-latest.pptx',pythonExecutable:runtime+'/python/python.exe',integrityValidatorPath:skill+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:skill+'/container_tools/inspect_presentation_layout_geometry.py',layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit',...tables.flatMap(n=>['--require-native-table-slide',String(n)])],explicitTotalSlideCount:p.slides.items.length,requiredNativeTableOwnerSlides:tables,requiredNativeChartOwnerSlides:charts,verifyArtifactToolImport:true,receiptPath:build+'/validation-latest.json'});
console.log('Validated',r.finalPath);


