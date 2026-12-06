// Run the real browser geometry loader without a GPU, network or running game.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import * as THREE from '../node_modules/three/build/three.module.js';
globalThis.document={documentElement:{dataset:{}}};
const source=(await readFile(new URL('../slices.js',import.meta.url),'utf8'))
  .replace('"/three/three.module.js"',JSON.stringify(new URL('../node_modules/three/build/three.module.js',import.meta.url).href))
  .replace("'/selection.js'",JSON.stringify(new URL('../selection.js',import.meta.url).href));
const {pointSlices}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const data=new Float32Array([0,0,0,1,0,0,.5,1,0,0,1,0,1,0,0,0,0,1]);
const response=()=>({ok:true,arrayBuffer:async()=>data.slice().buffer});
globalThis.fetch=async()=>response();
const fragments=['a','b','old','new'].map(id=>({id,cloud:id}));
const piece=(fragment='a',crop=[0,1])=>({fragment,crop,center:[0,0,0],matrix:[1,0,0,0,1,0,0,0,1],
  position:[0,0,0],scale:1,point_count:3});
for(const count of [2,26,30,60,300]) {
  const slices=pointSlices(new THREE.Scene(),fragments);
  const cards=Object.fromEntries(Array.from({length:count},(_,i)=>[String(i),piece()]));
  const result=await slices.update({mode:'tag',performing:true,cards});
  assert(result.complete);assert.equal(result.loaded,count);assert.equal(result.points,count*3);
  assert.equal(slices.objects.size,count);
  const stopped=await slices.update({mode:'perform',performing:false,cards});
  assert.equal(stopped.loaded,count);
}
let failing=true;
globalThis.fetch=async id=>{
  if(id==='a'&&failing)return {ok:false};
  await new Promise(r=>setTimeout(r,10));return response();
};
const recovery=pointSlices(new THREE.Scene(),fragments);
const cards={first:piece('a'),second:piece('b')};
const failed=await recovery.update({mode:'tag',cards});
assert(!failed.complete);assert.equal(failed.loaded,1);assert(recovery.error.includes('a:'));
failing=false;
assert((await recovery.update({mode:'tag',cards})).complete);
assert.equal(recovery.error,'');
let release;
globalThis.fetch=id=>id==='old'?new Promise(r=>{release=()=>r(response());}):Promise.resolve(response());
const race=pointSlices(new THREE.Scene(),fragments);
const old=race.update({mode:'tag',cards:{old:piece('old')}});
const latest=await race.update({mode:'tag',cards:{new:piece('new',[.5,1])}});
release();assert((await old).cancelled);assert(latest.complete);
assert.deepEqual([...race.objects.keys()],['new']);
assert.equal(race.objects.get('new').userData.pointCount,2);
console.log('PASS: game/paused collage members, 2–300 tracks, independent crops, failure recovery and stale-load cancellation');
