import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { Presentation, PresentationFile } from 'file:///C:/Users/tatsu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
const root='C:/Users/tatsu/Master-Research';
process.env.RUNTIME_NODE_MODULES='C:/Users/tatsu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
const work=path.join(root,'out/RPG_20261111');
const build=path.join(work,'powerpoint_build');
const skill='C:/Users/tatsu/.codex/plugins/cache/openai-primary-runtime/presentations/26.1030.10813/skills/presentations';
const {finalizePresentation,applyPresentationChartFont}=await import(pathToFileURL(path.join(skill,'container_tools/artifact_tool_utils.mjs')).href);
const p=Presentation.create({slideSize:{width:1280,height:720}});
const font='Yu Gothic';
function text(s,value,x,y,w,h,size=28,bold=false,color='#000000'){
  const o=s.shapes.add({geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
  o.text=value; o.text.style={typeface:font,fontSize:size,bold,color}; return o;
}
function slide(title,notes=''){
  const s=p.slides.add();s.background.fill='#ffffff';
  text(s,title,88,40,1120,90,48,true);
  s.speakerNotes.text=notes;return s;
}
function table(s,values,x,y,w,h,widths,size=27){
  const t=s.tables.add({rows:values.length,columns:values[0].length,left:x,top:y,width:w,height:h,values,columnWidths:widths});
  for(let r=0;r<values.length;r++)for(let c=0;c<values[0].length;c++){
    const a=t.getCell(r,c);a.fill=r===0?'#e7e7e7':'#ffffff';
    a.text.style={typeface:font,fontSize:size,color:'#000000',bold:r===0};
  }
  t.borders.assign({fill:'#ffffff',width:1,style:'solid'});return t;
}
const sourceNote='出典：RPG_20261111.py、out/RPG_20261111/manifest.json、results.json、audit.json、heldout_predictions.csv。2026-11-11実験。';
let s=slide('単純化したRPGの設計',sourceNote+'\nボスHPは別シードの予備対戦で600/700/800/900/1000を各1000回比較し、初期勝率50%に最も近い800を採用（44.7%）。指標の性能による選択ではない。');
text(s,'味方3人対ボス1体／通常攻撃のみ／全員が同時に攻撃',132,148,1050,44,28);
text(s,'命中率は全員90％。ボスは生存味方1人を等確率で攻撃',132,207,1050,44,28);
table(s,[['キャラクター','最大HP','攻撃ダメージ'],['守備型','300','20'],['攻撃型','140','70'],['均衡型','220','40'],['ボス','800','80']],136,280,1008,250,[420,260,328]);
text(s,'回復・蘇生・補助・MP・防御力・行動順を省略',136,566,1040,44,27);
text(s,'同時撃破は相打ち。最大100ターンで打ち切り',136,618,1040,42,25);
s=slide('実験方法と評価対象',sourceNote+'\n初期状態を除く非終端ターン境界から4状態を無作為抽出。元対戦シード20261111〜20261510。将来乱数は各反復で新規。相打ちは勝率評価では非勝利、図では全滅と分ける。学習側標準化＋1変数ロジスティック回帰で各指標を勝率へ変換。\nHP比率差=味方HP合計/660−ボスHP/800。LTD2=Σ味方√HP×D−√HPボス×Dボス。D=攻撃ダメージ×0.9、戦闘不能者は0。撃破時間差=(T全滅−T勝利)/(T全滅+T勝利)。T勝利=ボスHP/味方D合計、T全滅=味方HP/Dボス。');
text(s,'HP比率差・LTD2・撃破時間差を、同じ状態・同じ結果で比較',132,147,1080,42,27);
text(s,'400対戦 → 1,600状態 → 各64回継続（計102,400回）',132,211,1080,44,31,true);
text(s,'学習：280対戦・1,120状態／検証：120対戦・480状態',132,276,1080,44,28);
text(s,'同じ元対戦から得た状態は、学習側と検証側に分けない',132,337,1080,42,26);
table(s,[['評価対象','確かめたいこと'],['最終勝率','勝ちやすい順に並べられるか'],['次ターンのHP収支','直近の攻防を捉えられるか'],['3ターン以内の決着','近い勝利・全滅を捉えられるか']],136,411,1008,220,[330,678],26);
const content=(await fs.readFile(path.join(work,'heldout_predictions.csv'),'utf8')).replace(/^\uFEFF/,'').trim().split(/\r?\n/);
const header=content.shift().split(',');
const rows=content.map(line=>Object.fromEntries(line.split(',').map((v,i)=>[header[i],v])));
s=slide('勝ちやすさとの対応',sourceNote+'\n図は未使用480状態のみ。各点の実測勝率は64回反復。見やすさのため、検証状態を指標順位で8区間に分けた区間平均を結線。これは勝率変換の回帰線ではない。個別状態の点は元のPNGに掲載。順位相関は全480状態で計算。');
const keys=['hp','ltd2','time'],names=['HP比率差','LTD2','撃破時間差'],colors=['#3572b0','#b07812','#008878'];
const rho=['0.700','0.931','0.927'];
for(let k=0;k<3;k++){
  const sorted=rows.map(r=>({x:Number(r[keys[k]]),y:Number(r.win_rate)})).sort((a,b)=>a.x-b.x);
  const xs=[],ys=[];
  for(let b=0;b<8;b++){const chunk=sorted.slice(b*60,(b+1)*60);xs.push(chunk.reduce((a,r)=>a+r.x,0)/chunk.length);ys.push(chunk.reduce((a,r)=>a+r.y,0)/chunk.length);}
  for(let b=0;b<xs.length;b++){xs[b]=Number(xs[b].toPrecision(12));ys[b]=Number(ys[b].toPrecision(12));}
  const x=102+k*386;
  text(s,names[k],x,151,350,40,30,true);
  const chart=s.charts.add('scatter',{position:{left:x-12,top:207,width:365,height:313},series:[{name:'実測勝率の区間平均',xValues:xs,values:ys,line:{fill:colors[k],width:3},marker:{symbol:'circle',size:7,fill:colors[k]}}],scatterOptions:{style:'lineWithMarkers'},hasLegend:false,xAxis:{title:{text:names[k],textStyle:{fontSize:16}},textStyle:{fontSize:15},numberFormatCode:keys[k]==='ltd2'?'0':'0.0',majorGridlines:null},yAxis:{tickLabelPosition:"low",min:0,max:1,majorUnit:.25,numberFormatCode:'0%',textStyle:{fontSize:15},majorGridlines:{fill:'#dddddd',width:1}},chartFill:'#ffffff',plotAreaFill:'#ffffff'});
  applyPresentationChartFont(chart,{fontFamily:font});
  text(s,`勝率との順位相関：${rho[k]}`,x,548,360,44,25,true);
}
text(s,'高い値ほど勝率が高くなる傾向は、LTD2・撃破時間差で明瞭',136,615,1050,44,28,true);
s=slide('検証データでの比較結果',sourceNote+'\n順位相関はSpearman。Brierは個別反復の勝利/非勝利への平均二乗誤差で、実測勝率との差のMSEそのものではない。回帰による勝率変換後の誤差。HP収支は味方HP合計/660−ボスHP/800の1ターン変化。BrierのHPからの改善の95%区間：LTD2[0.0433,0.0636]、撃破時間差[0.0457,0.0643]。両者の差の区間は[-0.0035,0.0075]。元対戦単位500回ブートストラップ、学習済み変換固定。');
table(s,[['指標','勝率の順位相関 ↑','Brier誤差 ↓','HP収支の順位相関'],['HP比率差','0.700','0.1843','0.095'],['LTD2','0.931','0.1308','0.379'],['撃破時間差','0.927','0.1297','0.519']],115,165,1050,236,[255,280,230,285],24);
text(s,'LTD2・撃破時間差は、HPのみより勝率の予測誤差が小さい',136,437,1040,45,27,true);
text(s,'LTD2と撃破時間差の誤差の差は、今回は明確に判断できない',136,502,1040,45,26);
text(s,'順位相関：高いほど良い／Brier誤差：小さいほど良い',136,579,1040,40,24);
text(s,'相関0.931は「勝敗正解率93.1％」という意味ではない',136,629,1040,40,24);
s=slide('同じHPでも勝ちやすさは異なる',sourceNote+'\n検証状態ID369と498。異なる元対戦由来で合計味方HP280・ボスHP170が一致。HP完全一致ペアのうち実測勝率差が最大の事後選択例で、代表例・独立な確証とは扱わない。個別HP配分も違い、火力だけの因果効果ではない。LTD2は-392.927と83.197、時間差は0.1053と0.3874。');
table(s,[['状態','守備型HP','攻撃型HP','均衡型HP'],['A：攻撃型が戦闘不能','220','0','60'],['B：攻撃型が生存','0','60','220']],115,164,1050,180,[420,210,210,210],25);
text(s,'どちらも味方合計HP 280・ボスHP 170 → HP比率差は同じ',136,371,1040,44,27,true);
table(s,[['状態','味方期待ダメージ／ターン','64回の実測勝率'],['A','54','15.6％（10 / 64）'],['B','99','93.8％（60 / 64）']],136,433,1008,150,[260,410,338],26);
text(s,'LTD2・撃破時間差は、この2状態の勝ちやすさを区別できた',136,611,1040,42,26,true);
text(s,'※勝率差の大きい事後選択例。個別HP配分も異なる',136,660,1040,30,19);
s=slide('今回の判断と次の検証',sourceNote+'\n標準RPGと単純環境は人数、能力値、行動、命中、順序等が異なる。結果差を回復の有無など1要因に帰属できない。今回LTD2は有効だったが一般的優位性は未確認。0の意味も未校正。今後の段階的追加は提案であり未実験。');
text(s,'単純な戦闘では、HPに攻撃能力を加える価値を確認',132,158,1060,48,31,true);
text(s,'「LTD2は使えない」という一般化はできない',132,238,1060,44,29);
text(s,'指標の大小での比較と、「0＝互角」という解釈は分ける',132,310,1060,44,27);
text(s,'前回から複数ルールを変えたため、結果が変わった原因は未特定',132,382,1060,44,25);
text(s,'次：設定を固定し、行動順・MP・回復などを1要素ずつ追加',132,478,1060,48,28,true);
text(s,'別の能力値設定・対象選択でも、指標の性能が維持されるか確認',132,556,1060,44,26);
await fs.writeFile(path.join(build,'slides.json'),JSON.stringify(p.toProto()));
for(let i=0;i<p.slides.items.length;i++){
  const png=await p.export({slide:p.slides.items[i],format:'png',scale:1});
  await fs.writeFile(path.join(build,`slide-${i+1}.png`),new Uint8Array(await png.arrayBuffer()));
}
const candidate=path.join(build,'candidate.pptx');
await(await PresentationFile.exportPptx(p)).save(candidate);
const final=path.join(work,'powerpoint/RPG_20261111_追加スライド.pptx');
await finalizePresentation({workspaceDir:root,candidatePath:candidate,finalPath:final,pythonExecutable:'C:/Users/tatsu/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe',integrityValidatorPath:path.join(skill,'container_tools/inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(skill,'container_tools/inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit',...[1,2,4,5].flatMap(n=>['--require-native-table-slide',String(n)])],requiredNativeTableOwnerSlides:[1,2,4,5],requiredNativeChartOwnerSlides:[3],materializeLiteralChartWorkbooks:true,fontPolicy:{basis:'design',families:[font]},verifyArtifactToolImport:true,receiptPath:path.join(build,'validation.json')});
console.log(final);
