import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const base='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides';
const build=base+'/build/v4';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
const skill='C:/Users/tatsu/.codex/plugins/cache/openai-primary-runtime/presentations/26.1116.12020/skills/presentations';
process.env.RUNTIME_NODE_MODULES=runtime+'/node/node_modules';
const {PresentationFile,FileBlob}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const {finalizePresentation}=await import(pathToFileURL(skill+'/container_tools/artifact_tool_utils.mjs').href);
const source=base+'/deliverables/進捗報告_1125_実験結果更新版_v3.pptx';
await fs.mkdir(build+'/render',{recursive:true});
const p=await PresentationFile.importPptx(await FileBlob.load(source));
const old=[...p.slides.items];
await fs.writeFile(build+'/before.webp',new Uint8Array(await(await p.export({format:'webp',montage:true,scale:.22})).arrayBuffer()));
const blue='#27669C',orange='#B85B20',green='#237655';
function txt(s,v,x,y,w,h,size=20,bold=false,color='#000000'){
 const t=s.shapes.add({geometry:'textbox',name:'v4-text',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 t.text=v;t.text.style={typeface:'Meiryo',fontSize:`${size}pt`,bold,color};return t;
}
function page(title,section='検証方法'){
 const s=p.slides.add({width:1280,height:720,background:{fill:'#FFFFFF'}});
 txt(s,section,35,22,1100,40,20);
 s.shapes.add({geometry:'line',position:{left:30,top:67,width:1220,height:0},line:{fill:'#606060',width:1}});
 txt(s,title,35,90,1210,65,30,true);return s;
}
function table(s,vals,y=185,h=330,widths=null,size=20){
 const t=s.tables.add({rows:vals.length,columns:vals[0].length,left:65,top:y,width:1150,height:h,values:vals,...(widths?{columnWidths:widths}:{})});
 t.borders.assign({fill:'#999999',width:.7,style:'solid'});
 for(let r=0;r<vals.length;r++)for(let c=0;c<vals[0].length;c++){
  const cell=t.getCell(r,c);cell.fill=r===0?'#E7E7E7':'#FFFFFF';cell.text.style={typeface:'Meiryo',fontSize:`${size}pt`,bold:r===0,color:'#000000'};
 }return t;
}
function note(s,t){s.speakerNotes.text=t+'\n出典：RPG_20261124.py、RPG_1013.py、out/RPG_20261124/results.json。実験設定・結果は変更していない。';}
// Terminology and typography across the existing slides.
const inspected=(await p.inspect({kind:'textbox,table',maxChars:1500000})).ndjson.trim().split('\n').map(JSON.parse);
const sizeById=new Map(inspected.filter(r=>r.kind==='textbox').map(r=>[p.resolve(r.id),r.style?.fontSize]));
for(const s of old){
 for(const sh of s.shapes.items){
  if(!sh.text)continue;
  const v=String(sh.text);if(v.includes('優勢度'))sh.text=v.replaceAll('優勢度','有利度');
  const size=sizeById.get(sh);
  const px=typeof size==='number'?size:parseFloat(size||'26.67');
  const pt=px*.75;
  const title=sh.position.top>=80&&sh.position.top<160&&sh.position.width>900;
  sh.text.style={fontSize:`${title?30:sh.position.top>=650?15:pt>=29?Math.round(pt/5)*5:pt<=16?15:20}pt`};
 }
 if(s.speakerNotes?.text)s.speakerNotes.text=String(s.speakerNotes.text).replaceAll('優勢度','有利度');
}
for(const r of inspected.filter(r=>r.kind==='table')){const t=p.resolve(r.id);for(let i=0;i<r.rows;i++)for(let j=0;j<r.cols;j++)t.getCell(i,j).text.style={fontSize:r.rows>=9||r.cols>=6?'15pt':'20pt'};}
for(const r of inspected.filter(r=>r.kind==='textbox')){
 const sh=p.resolve(r.id);
 if(r.text==='双方のHPが残り僅かな状態で勝利'){sh.text='双方のHPが少ない状態で勝利';sh.position={...sh.position,left:820,width:420};}
 if(r.text==='両陣営のHP・攻撃能力などに基づくターンごとの戦況計算')sh.text='両陣営のHP・攻撃能力などに基づく戦況計算';
 if(/^[A-Za-z]/.test(r.text||'')&&r.position.top>=140&&r.position.top<190&&r.position.width>900)sh.text.style={fontSize:'20pt'};
 if(r.text==='2.\n戦闘展開の「近さ」の定義'){sh.text='戦闘展開の「近さ」の定義';sh.text.style={fontSize:'15pt'};}
}
const setting=page('RPGの違いと実験手順','実験設定');
table(setting,[['環境','主な特徴'],['① シンプル','通常攻撃のみ'],['② MP・回復あり','MPを消費する攻撃魔法・回復'],['③ 素早さ・蘇生あり','素早さ順の行動、補助行動・蘇生']],175,230,[360,790]);
txt(setting,'24条件：3環境 × 味方3／4人 × 敵1／3体 × 2方策',75,435,1140,48);
txt(setting,'各400戦：変換式の学習280戦 ／ 評価120戦',75,495,1140,48,20,true,blue);
txt(setting,'決着前の全ターンを保存し、各場面から64回継続',75,555,1140,48,20,true,orange);
txt(setting,'本資料はルール・randomを掲載。能力値と詳細ルールはAppendix',75,640,1140,45,15);
note(setting,'元実験はgrieferを含む36条件。本資料はv3と同じく24条件を掲載。元戦闘単位で学習・評価を分離。');
const compare=page('同じ場面の勝ちやすさを2つの方法で求める');
txt(compare,'有利度からの予測勝率',70,190,550,50,25,true,blue);
txt(compare,'継続シミュレーションの推定勝率',655,190,565,50,25,true,orange);
txt(compare,'① 保存した場面の有利度を計算\n\n② 学習済みの変換式に入力\n\n③ その値に対応する勝率を予測',75,275,540,260);
txt(compare,'① 同じHP・MPなどの状態を再現\n\n② 乱数を変えて64回、決着まで継続\n\n③ 味方の勝利回数 ÷ 64',660,275,545,260);
txt(compare,'例：変換式による予測が70％',75,555,540,50,20,true,blue);
txt(compare,'例：64回中48勝なら75％',660,555,540,50,20,true,orange);
txt(compare,'少数の情報で表す有利度が、戦闘を繰り返して求めた勝ちやすさを捉えられるか',75,640,1140,50,20,true);
note(compare,'70%と48勝は説明用の例。予測値は各条件の学習側のみで標準化・ロジスティック回帰を推定し、未使用評価戦闘へ適用。継続推定値も64回による標本誤差を含み、真の勝率ではない。');
const fit=page('有利度を勝率へ変換する方法');
txt(fit,'有利度の数値だけでは「何％勝てるか」は分からない',75,185,1130,55,25,true);
txt(fit,'学習用280戦の各場面で、有利度と64回継続した勝敗の対応を集める',75,270,1130,75);
txt(fit,'ロジスティック回帰で、有利度と勝率を結ぶ変換式を学習',75,375,1130,55,20,true,blue);
txt(fit,'p̂ = 1 / {1 + exp[−(a + bz)]}',145,465,1050,65,30,true,blue);
txt(fit,'z：標準化した有利度　 a・b：学習データから求める係数',75,555,1130,50);
txt(fit,'残り120戦で評価。「HP差＋残量」は2入力の変換式を使用',75,640,1130,45,20,true);
note(fit,'各条件・入力候補ごとに式を学習。64回の勝率を目的変数とした二項ロジスティック尤度。HP差＋残量はa+b1*z1+b2*z2。学習側の平均・標準偏差のみで標準化し評価側を再調整しない。');
const continuation=page('同じ場面から64回、戦闘を継続する');
txt(continuation,'将来の乱数だけを変え、その条件のAI方策で決着まで実行',75,180,1140,65,25,true,orange);
table(continuation,[['方策・環境','継続中の味方の行動'],['ルール：①②','決められたルールで行動を選択'],['ルール：③','88％はルール、12％は合法行動からランダム選択'],['random：全環境','合法な「行動と対象の組」から一様に選択']],275,265,[340,810]);
txt(continuation,'敵の行動や命中判定などにも乱数があり、同じ場面でも結果が変わる',75,565,1140,60);
txt(continuation,'最善手を探す探索ではなく、固定した方策による反復シミュレーション',75,640,1140,45,20,true);
note(continuation,'③の12%はRPG_1013.pyのalternate_probability=0.12を継承。学習した行動価値の最大化ではないためε-greedyとは呼ばない。12%という値の選定根拠・最適性を示す記録は未確認。①②にはこの混合設定を適用しない。');
const brier=page('Brier誤差：予測勝率と各回の勝敗のずれ');
txt(brier,'予測勝率と、勝利1・非勝利0の二乗誤差を平均',75,185,1140,55,25,true);
txt(brier,'Brier = (1 / 64N) ∑ᵢ₌₁ᴺ ∑ₖ₌₁⁶⁴ (p̂ᵢ − yᵢₖ)²',90,290,1130,85,30,true,blue);
txt(brier,'N：評価する場面数　 p̂ᵢ：場面iの予測勝率\nyᵢₖ：場面iからのk回目の勝敗（勝利1・非勝利0）',75,410,1140,105);
txt(brier,'小さいほど、継続戦闘の勝敗に対する予測誤差が小さい',75,545,1140,55,20,true,green);
txt(brier,'散布図：64回の勝率と比較 ／ Brier誤差：64回それぞれの勝敗と比較',75,635,1140,55,20);
note(brier,'Brierは個別継続の二値結果から計算。散布図の勝率qとの二乗誤差とは異なり、場面ごとに(p-q)^2+q(1-q)となる。同じ評価状態集合内では追加項が共通なので指標の順位は一致する。95%区間は元戦闘単位1000回ブートストラップ、変換式固定。');
const eps=page('③のランダム行動率12％の扱い','Appendix');
txt(eps,'確認できた事実',75,185,1140,50,25,true,blue);
txt(eps,'既存実装の12％を継承し、今回の実験でも固定\n12％を選んだ理由や、その値が最適である根拠は未確認',75,255,1140,120);
txt(eps,'今後の設定案',75,415,1140,50,25,true,green);
txt(eps,'新たに実験する場合は、説明しやすい10％を基準にする\n変更後は別条件として再実験し、今回の結果と区別する',75,485,1140,120);
txt(eps,'今回の結果は12％の設定によるもの。表記だけを10％には変更しない',75,640,1140,45,20,true);
note(eps,'根拠：RPG_1013.py CONFIG alternate_probability。12%が標準的という主張は行わない。10%は今後の提案であり、一般的な最適値や今回の実験済み条件ではない。');
const raw=JSON.parse(await fs.readFile('C:/Users/tatsu/Master-Research/out/RPG_20261124/results.json','utf8'));
const tags=['simple_p3_e1_rule','intermediate_p3_e1_rule','complex_p4_e1_rule'];
const keys=['hp','ltd2','time','hp_joint','resource_time'];
const labels=['HP比率差','LTD2','撃破時間差','HP差＋残量','MP・回復込み'];
const colors=['#477BB5','#B0801F','#328866','#9A63B0','#CA6355'];
const scatters=[];
for(let e=0;e<3;e++){
 const tag=tags[e];const csv=(await fs.readFile(`C:/Users/tatsu/Master-Research/out/RPG_20261124/${tag}/heldout_predictions.csv`,'utf8')).trim().split(/\r?\n/);const heads=csv.shift().split(',');const rr=csv.map(line=>Object.fromEntries(line.split(',').map((v,i)=>[heads[i],v])));
 const s=page(['①シンプル','②MP・回復あり','③素早さ・蘇生あり'][e]+'：予測勝率と継続結果','結果');
 for(let k=0;k<5;k++){
  const x=58+k*242;txt(s,labels[k],x,192,238,45,20,true,colors[k]);
  s.charts.add('scatter',{position:{left:x,top:250,width:235,height:310},series:[{name:labels[k],xValues:rr.map(r=>Number((+r['predicted_win_'+keys[k]]).toFixed(10))),values:rr.map(r=>+r.win_rate),fill:colors[k],marker:{symbol:'circle',size:3,fill:colors[k]},line:{fill:'none',width:0}},{name:'予測と推定が一致',xValues:[0,1],values:[0,1],marker:{symbol:'none'},line:{fill:'#777777',width:1}}],hasLegend:false,scatterOptions:{style:'lineWithMarkers'},xAxis:{min:0,max:1.2,majorUnit:.5,numberFormatCode:'0%',textStyle:{typeface:'Meiryo',fontSize:'15pt'}},yAxis:{min:0,max:1.2,majorUnit:.5,numberFormatCode:'0%',textStyle:{typeface:'Meiryo',fontSize:'15pt'},majorGridlines:{fill:'#DDDDDD',width:.5}},chartFill:'#FFFFFF',plotAreaFill:'#FFFFFF'});
 }
 txt(s,'横軸：有利度からの予測勝率　　縦軸：64回継続による推定勝率',75,590,1140,50,20,true);
 txt(s,`1点＝評価用の1場面。対角線に近いほど一致。${e===2?'味方4人':'味方3人'}対敵1体・ルール方策`,75,650,1140,45,15);
 note(s,`${tag} heldout_predictions.csvの全${rr.length}状態を表示。初期・終端を除外。各チャートで同じ評価状態を使用。散布図の一致度とBrierの絶対値は異なる。`);scatters.push(s);
}
const improvement=page('追加情報によるBrier誤差の変化','結果');
table(improvement,[['追加情報','①シンプル','②MP・回復','③素早さ・蘇生'],['HP残量の追加','＋0.0035','−0.0003','＋0.0083'],['MP・回復の考慮','0.0000','＋0.0071','−0.0032']],195,220,[380,255,255,260]);
txt(improvement,'改善量＝追加前の誤差 − 追加後の誤差。正なら改善',75,450,1140,50,20,true);
txt(improvement,'HP残量：③で改善［95％区間 0.0050～0.0120］',75,525,1140,50,20,true,green);
txt(improvement,'MP・回復：②で改善［95％区間 0.0045～0.0103］',75,590,1140,50,20,true,green);
note(improvement,'①②のHP残量の改善区間は0を含む。③のMP・回復は悪化、改善量CI[-0.004654,-0.001540]。入力自由度と近似誤差に注意。');
const probes=page('同じHPでもMPによって勝ちやすさが変わる','補助実験');
table(probes,[['人工的に作った場面','②MP・回復','③素早さ・蘇生'],['双方HP100％・MP満タン','25.0％','76.6％'],['双方HP10％・MP満タン','98.4％','89.1％'],['双方HP10％・MPゼロ','1.6％','21.9％']],190,300,[630,260,260]);
txt(probes,'すべてHP比率差は0。低HPの2条件はHP残量水準も同じ',75,535,1140,60,20,true);
txt(probes,'各場面64回の継続による推定勝率。ルール方策、②3人・③4人対敵1体',75,615,1140,50,15);
txt(probes,'主評価と分離した人工状態。自然に到達できる状態とは限らない',75,665,1140,40,15);
note(probes,'diagnostic_probes.csv。各64回。表はv3の棒グラフと同じ値を小数第1位まで百分率表示。');
// Keep v3 evidence tables and background; move detailed RPG specifications into appendix.
const order=[...old.slice(0,9),setting,...old.slice(12,15),compare,fit,continuation,brier,...scatters,old[16],improvement,...old.slice(19,21),probes,...old.slice(22,31),old[9],old[10],old[11],eps,...old.slice(31)];
p.slides.keep(order.map(s=>s.id));p.slides.reorder(order.map(s=>s.id));
for(const [i,s]of p.slides.items.entries()){
 for(const sh of s.shapes.items){if(/スライド番号/.test(sh.name||'')||(/^\d+$/.test(String(sh.text||''))&&sh.position.left>1100&&sh.position.top<75))sh.text=String(i+1);}
 if(!old.includes(s))txt(s,String(i+1),1175,18,75,45,20);
}
await fs.writeFile(build+'/inspect.ndjson',(await p.inspect({kind:'slide,textbox,table,chart,notes',maxChars:1500000})).ndjson);
for(const [i,s]of p.slides.items.entries())await fs.writeFile(build+`/render/slide-${String(i+1).padStart(2,'0')}.png`,new Uint8Array(await(await p.export({slide:s,format:'png',scale:1})).arrayBuffer()));
await fs.writeFile(build+'/after.webp',new Uint8Array(await(await p.export({format:'webp',montage:true,scale:.22})).arrayBuffer()));
const candidate=build+'/candidate.pptx';await(await PresentationFile.exportPptx(p)).save(candidate);
console.log('CANDIDATE',p.slides.items.length);
const tables=p.slides.items.flatMap((s,i)=>s.tables.items.length?[i+1]:[]);
const charts=p.slides.items.flatMap((s,i)=>s.charts.items.length?[i+1]:[]);
console.log(await finalizePresentation({workspaceDir:base,candidatePath:candidate,finalPath:base+'/deliverables/進捗報告_1125_実験結果更新版_v4.pptx',pythonExecutable:runtime+'/python/python.exe',integrityValidatorPath:skill+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:skill+'/container_tools/inspect_presentation_layout_geometry.py',layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit',...tables.flatMap(n=>['--require-native-table-slide',String(n)])],explicitTotalSlideCount:p.slides.items.length,requiredNativeTableOwnerSlides:tables,requiredNativeChartOwnerSlides:charts,materializeLiteralChartWorkbooks:true,verifyArtifactToolImport:true,receiptPath:build+'/validation.json'}));




