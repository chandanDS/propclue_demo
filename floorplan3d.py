"""A walk-through 3D floor plan of one sample 2 BHK apartment, for concept demos.

Built with three.js in the browser: lit, shadowed rooms with real-time lighting, the kind
of look a Unity scene gives. One layout serves every project. The viewer says so, because
this is not any project's actual plan.

Three views: Dollhouse (orbit with the roof off), Plan (top-down with room names) and Walk
(first person: drag to look, click or tap the floor to walk there, or use WASD and the
arrow keys). Walls block walking.
"""
from __future__ import annotations

import streamlit as st

THREE_VERSION = "0.160.0"

_HTML = """
<section class="fp-shell">
  <div class="fp-canvas"></div>
  <div class="fp-badge"><b>3D floor plan</b><span>Sample 2 BHK · concept demo</span></div>
  <div class="fp-modes" role="tablist">
    <button data-mode="dollhouse" class="on">Dollhouse</button><button data-mode="plan">Plan</button><button data-mode="walk">Walk</button>
  </div>
  <button class="fp-full" type="button" aria-label="Full screen">⛶</button>
  <div class="fp-labels"></div>
  <div class="fp-room" hidden></div>
  <div class="fp-hint"></div>
  <div class="fp-rooms"></div>
  <div class="fp-loading">Loading 3D view…</div>
</section>
"""

_CSS = """
.fp-shell{position:relative;width:100%;height:480px;border-radius:16px;overflow:hidden;background:linear-gradient(#dfe9ef,#f4f1ec);font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#18232b;user-select:none;touch-action:none}
.fp-shell:fullscreen{height:100vh;border-radius:0}
.fp-canvas{position:absolute;inset:0}.fp-canvas canvas{display:block;width:100%!important;height:100%!important}
.fp-badge{position:absolute;top:12px;left:12px;background:rgba(255,255,255,.92);border:1px solid #e1e8ec;border-radius:12px;padding:.4rem .7rem;font-size:12px;line-height:1.3;box-shadow:0 4px 14px rgba(12,33,60,.1)}
.fp-badge b{display:block;font-size:13px}.fp-badge span{color:#5b6872}
.fp-modes{position:absolute;top:12px;left:50%;transform:translateX(-50%);display:flex;background:rgba(255,255,255,.94);border:1px solid #e1e8ec;border-radius:999px;padding:3px;box-shadow:0 4px 14px rgba(12,33,60,.1)}
.fp-modes button{font:inherit;font-size:12.5px;font-weight:700;border:0;background:none;color:#5b6872;padding:.35rem .8rem;border-radius:999px;cursor:pointer}
.fp-modes button.on{background:#1D9E75;color:#fff}
.fp-full{position:absolute;top:12px;right:12px;width:36px;height:36px;border-radius:10px;border:1px solid #e1e8ec;background:rgba(255,255,255,.94);font-size:17px;cursor:pointer}
.fp-labels{position:absolute;inset:0;pointer-events:none}
.fp-label{position:absolute;transform:translate(-50%,-50%);background:rgba(255,255,255,.9);border-radius:8px;padding:.15rem .45rem;font-size:11.5px;font-weight:700;white-space:nowrap;box-shadow:0 2px 8px rgba(12,33,60,.12)}
.fp-label small{display:block;font-weight:500;color:#5b6872;font-size:10px;text-align:center}
.fp-room{position:absolute;top:58px;left:50%;transform:translateX(-50%);background:rgba(12,33,60,.78);color:#fff;border-radius:999px;padding:.25rem .8rem;font-size:12.5px;font-weight:700}
.fp-hint{position:absolute;left:12px;bottom:58px;font-size:11.5px;color:#334155;background:rgba(255,255,255,.85);border-radius:8px;padding:.25rem .5rem;max-width:calc(100% - 24px)}
.fp-rooms{position:absolute;left:12px;right:12px;bottom:12px;display:flex;gap:.35rem;overflow-x:auto;scrollbar-width:none}
.fp-rooms button{flex:0 0 auto;font:inherit;font-size:12px;font-weight:600;border:1px solid #dce3e7;background:rgba(255,255,255,.95);color:#18232b;border-radius:999px;padding:.3rem .7rem;cursor:pointer}
.fp-rooms button:hover{border-color:#1D9E75;color:#0f7a5c}
.fp-loading{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:13px;color:#5b6872}
@media(max-width:640px){.fp-shell{height:420px}.fp-badge span{display:none}.fp-modes{top:56px}.fp-room{top:100px}}
"""

_JS = r"""
export default async function(component){
  const {parentElement}=component;
  const shell=parentElement.querySelector('.fp-shell');
  if(!shell||shell.dataset.ready)return;
  shell.dataset.ready='1';
  const base='https://cdn.jsdelivr.net/npm/three@__V__';
  let THREE,OrbitControls,RoomEnvironment;
  try{
    THREE=await import(base+'/+esm');
    ({OrbitControls}=await import(base+'/examples/jsm/controls/OrbitControls.js/+esm'));
    ({RoomEnvironment}=await import(base+'/examples/jsm/environments/RoomEnvironment.js/+esm'));
  }catch(e){shell.querySelector('.fp-loading').textContent='The 3D view could not load. Check the network connection.';return;}
  shell.querySelector('.fp-loading').remove();
  const host=shell.querySelector('.fp-canvas');
  const W=()=>host.clientWidth||600, H=()=>host.clientHeight||480;

  // ---------- Renderer, scene, light ----------
  const renderer=new THREE.WebGLRenderer({antialias:true});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio,2));
  renderer.setSize(W(),H());
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
  renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.05;
  renderer.outputColorSpace=THREE.SRGBColorSpace;
  host.appendChild(renderer.domElement);
  const scene=new THREE.Scene();
  scene.background=new THREE.Color('#dfe9ef');
  scene.fog=new THREE.Fog('#dfe9ef',30,70);
  const pmrem=new THREE.PMREMGenerator(renderer);
  scene.environment=pmrem.fromScene(new RoomEnvironment(),0.04).texture;
  scene.add(new THREE.HemisphereLight('#ffffff','#b9c4b0',0.55));
  const sun=new THREE.DirectionalLight('#fff4e0',2.2);
  sun.position.set(-6,14,-8);sun.target.position.set(5.5,0,4.5);
  sun.castShadow=true;sun.shadow.mapSize.set(2048,2048);sun.shadow.bias=-0.0004;sun.shadow.normalBias=0.02;
  Object.assign(sun.shadow.camera,{left:-10,right:10,top:10,bottom:-10,near:1,far:40});
  scene.add(sun,sun.target);

  // ---------- Materials ----------
  const canvasTex=(draw,size=512)=>{const c=document.createElement('canvas');c.width=c.height=size;draw(c.getContext('2d'),size);
    const t=new THREE.CanvasTexture(c);t.wrapS=t.wrapT=THREE.RepeatWrapping;t.colorSpace=THREE.SRGBColorSpace;t.anisotropy=8;return t;};
  const woodTex=canvasTex((g,s)=>{const rows=8;for(let r=0;r<rows;r++){let x=-(r%2)*s/3;while(x<s){const w=s/2+((r*7+x)%5)*12;
      const tone=150+((r*31+Math.floor(x))%5)*9;g.fillStyle=`rgb(${tone+40},${tone},${tone-55})`;g.fillRect(x,r*s/rows,w,s/rows);
      g.strokeStyle='rgba(60,35,15,.35)';g.lineWidth=2;g.strokeRect(x,r*s/rows,w,s/rows);
      for(let k=0;k<6;k++){g.strokeStyle='rgba(90,55,25,.12)';g.beginPath();const y=r*s/rows+4+k*(s/rows-8)/6;g.moveTo(x,y);g.bezierCurveTo(x+w/3,y+3,x+w*2/3,y-3,x+w,y);g.stroke();}
      x+=w;}}});
  const tileTex=(col)=>canvasTex((g,s)=>{g.fillStyle=col;g.fillRect(0,0,s,s);g.strokeStyle='rgba(120,120,120,.35)';g.lineWidth=3;
      for(let i=0;i<=4;i++){g.beginPath();g.moveTo(i*s/4,0);g.lineTo(i*s/4,s);g.stroke();g.beginPath();g.moveTo(0,i*s/4);g.lineTo(s,i*s/4);g.stroke();}});
  const M=(color,o={})=>new THREE.MeshStandardMaterial({color,roughness:o.r??0.8,metalness:o.m??0,...(o.x||{})});
  const mats={
    wall:M('#f3f0ea',{r:.95}),accent:M('#cfe0dc',{r:.95}),wood:M('#8a5a3c',{r:.55}),darkwood:M('#5b3a26',{r:.5}),
    fabric:M('#5b6b73',{r:1}),cushion:M('#d9cdb8',{r:1}),linen:M('#f7f5f0',{r:.95}),blanket:M('#7aa59a',{r:1}),
    counter:M('#e9e4dc',{r:.3}),cabinet:M('#2f4b55',{r:.5}),steel:M('#c9ced2',{r:.25,m:.9}),black:M('#1f2328',{r:.4}),
    ceramic:M('#ffffff',{r:.15}),rug:M('#c9b79c',{r:1}),plant:M('#3f7d53',{r:.8}),pot:M('#b8674a',{r:.7}),
    glass:new THREE.MeshStandardMaterial({color:'#bfe3f0',roughness:.05,metalness:.1,transparent:true,opacity:.28,depthWrite:false}),
    frame:M('#e5e7e8',{r:.4,m:.3}),grass:M('#a7bf8f',{r:1}),ceiling:M('#ffffff',{r:1,x:{emissive:'#f4f2ee',emissiveIntensity:.75}}),
  };
  const floorMat=(tex,rx,rz)=>{const t=tex.clone();t.needsUpdate=true;t.repeat.set(rx,rz);return new THREE.MeshStandardMaterial({map:t,roughness:.6});};

  // ---------- Layout (metres). x to the right, z towards the back. ----------
  const ROOMS=[
    {id:'living',name:'Living and dining',x:[0,6],z:[0,5.5],floor:'wood',size:'6.0 × 5.5 m'},
    {id:'kitchen',name:'Kitchen',x:[6,9.5],z:[0,3.2],floor:'tile',size:'3.5 × 3.2 m'},
    {id:'bath2',name:'Bathroom 2',x:[9.5,11],z:[0,3.2],floor:'bath',size:'1.5 × 3.2 m'},
    {id:'passage',name:'Passage',x:[6,11],z:[3.2,4.4],floor:'wood',label:false},
    {id:'master',name:'Master bedroom',x:[6,11],z:[4.4,9],floor:'wood',size:'5.0 × 4.6 m'},
    {id:'lobby',name:'Lobby',x:[4,6],z:[5.5,6.8],floor:'wood',label:false},
    {id:'bath1',name:'Bathroom 1',x:[4,6],z:[6.8,9],floor:'bath',size:'2.0 × 2.2 m'},
    {id:'bed2',name:'Bedroom 2',x:[0,4],z:[5.5,9],floor:'wood',size:'4.0 × 3.5 m'},
    {id:'balcony',name:'Balcony',x:[0,6],z:[-1.6,0],floor:'deck',size:'6.0 × 1.6 m'},
  ];
  const HGT=2.8,T=0.14;
  // Each wall: axis, fixed coordinate, from, to, openings [from,to,kind]. kinds: door, window, glassdoor, open
  const WALLS=[
    ['z',0,0,11,[[1.3,4.7,'glassdoor'],[7,8.6,'window'],[10,10.7,'window']],'ext'],
    ['x',11,0,9,[[5.4,7.6,'window'],[1,2.4,'window']],'ext'],
    ['z',9,0,11,[[1,3,'window'],[7.5,9.6,'window'],[4.6,5.4,'window']],'ext'],
    ['x',0,0,9,[[1.4,3.8,'window'],[6.3,8,'window']],'ext'],
    ['x',6,0,3.2,[[0.5,2.7,'open']]],
    ['z',3.2,6,9.5,[]],['z',3.2,9.5,11,[[9.8,10.6,'door']]],['x',9.5,0,3.2,[]],
    ['x',6,3.2,5.5,[[3.2,4.4,'open']]],
    ['z',4.4,6,11,[[6.3,7.2,'door']]],
    ['x',6,5.5,9,[]],
    ['z',5.5,0,4,[]],
    ['x',4,5.5,9,[[5.7,6.6,'door']]],
    ['z',6.8,4,6,[[4.4,5.2,'door']]],
  ];
  const segs=[];             // solid wall pieces for walking collisions: [x1,z1,x2,z2]
  const tallWalls=[];        // meshes that shrink in Plan view
  const group=new THREE.Group();scene.add(group);
  const box=(w,h,d,mat,x,y,z,o={})=>{const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);m.position.set(x,y,z);
    m.castShadow=o.cast??true;m.receiveShadow=true;if(o.ry)m.rotation.y=o.ry;group.add(m);return m;};
  const cyl=(r1,r2,h,mat,x,y,z,seg=24)=>{const m=new THREE.Mesh(new THREE.CylinderGeometry(r1,r2,h,seg),mat);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;group.add(m);return m;};

  const wallPiece=(axis,c,a,b,y0,y1,mat,solid)=>{
    const len=b-a,h=y1-y0;if(len<=0.001||h<=0.001)return;
    const mid=(a+b)/2,m=axis==='z'?box(len,h,T,mat,mid,y0+h/2,c):box(T,h,len,mat,c,y0+h/2,mid);
    m.userData.wall={y0,y1};tallWalls.push(m);
    if(solid)segs.push(axis==='z'?[a,c,b,c]:[c,a,c,b]);
  };
  WALLS.forEach(([axis,c,a,b,ops,kind])=>{
    const mat=kind==='ext'?mats.wall:mats.wall;let cur=a;
    ops.slice().sort((p,q)=>p[0]-q[0]).forEach(([o0,o1,k])=>{
      wallPiece(axis,c,cur,o0,0,HGT,mat,true);
      if(k==='window'){wallPiece(axis,c,o0,o1,0,0.9,mat,true);wallPiece(axis,c,o0,o1,2.15,HGT,mat,false);
        const gm=axis==='z'?box(o1-o0,1.25,0.02,mats.glass,(o0+o1)/2,1.525,c,{cast:false}):box(0.02,1.25,o1-o0,mats.glass,c,1.525,(o0+o1)/2,{cast:false});gm.receiveShadow=false;}
      else if(k==='glassdoor'){wallPiece(axis,c,o0,o1,2.4,HGT,mat,false);
        const gm=box(o1-o0,2.4,0.02,mats.glass,(o0+o1)/2,1.2,c,{cast:false});gm.receiveShadow=false;
        box(0.05,2.4,0.06,mats.frame,(o0+o1)/2,1.2,c);}
      else if(k==='door'){wallPiece(axis,c,o0,o1,2.1,HGT,mat,false);}
      cur=o1;});
    wallPiece(axis,c,cur,b,0,HGT,mat,true);
  });
  // Accent wall behind the TV
  box(0.02,HGT-0.02,3.2,mats.accent,0.08,(HGT)/2,2.6,{cast:false});

  // Floors, ceilings and the ground outside
  const ground=new THREE.Mesh(new THREE.PlaneGeometry(80,80),mats.grass);ground.rotation.x=-Math.PI/2;ground.position.set(5.5,-0.06,4.5);ground.receiveShadow=true;scene.add(ground);
  const slab=new THREE.Mesh(new THREE.BoxGeometry(11.4,0.12,11),M('#d8d4cc'));slab.position.set(5.5,-0.06,3.7);slab.receiveShadow=true;scene.add(slab);
  const floors=[],ceilings=[];
  ROOMS.forEach(r=>{
    const w=r.x[1]-r.x[0],d=r.z[1]-r.z[0];
    const mat=r.floor==='wood'?floorMat(woodTex,w/2.2,d/2.2):r.floor==='tile'?floorMat(tileTex('#e9e6df'),w/1.2,d/1.2):r.floor==='bath'?floorMat(tileTex('#dfe8ea'),w/0.9,d/0.9):floorMat(tileTex('#c8b8a2'),w/1.5,d/1.5);
    const f=new THREE.Mesh(new THREE.PlaneGeometry(w,d),mat);f.rotation.x=-Math.PI/2;f.position.set(r.x[0]+w/2,0.001,r.z[0]+d/2);f.receiveShadow=true;f.userData.room=r;scene.add(f);floors.push(f);
    if(r.id!=='balcony'){const c=new THREE.Mesh(new THREE.PlaneGeometry(w,d),mats.ceiling);c.rotation.x=Math.PI/2;c.position.set(r.x[0]+w/2,HGT,r.z[0]+d/2);c.visible=false;scene.add(c);ceilings.push(c);}
  });
  // Balcony railing
  box(6,0.05,0.05,mats.steel,3,1.05,-1.6);box(0.05,1.05,1.6,mats.steel,0,0.52,-0.8);box(0.05,1.05,1.6,mats.steel,6,0.52,-0.8);
  const rail=box(6,0.9,0.02,mats.glass,3,0.55,-1.6,{cast:false});rail.receiveShadow=false;
  segs.push([0,-1.6,6,-1.6],[0,-1.6,0,0],[6,-1.6,6,0]);

  // ---------- Furniture ----------
  // Living: sofa, coffee table, TV unit, rug, plant
  box(2.8,0.42,0.95,mats.fabric,3,0.21,3.9);box(2.8,0.45,0.22,mats.fabric,3,0.6,4.32);box(0.22,0.25,0.95,mats.fabric,1.71,0.55,3.9);box(0.22,0.25,0.95,mats.fabric,4.29,0.55,3.9);
  [2.15,3,3.85].forEach(x=>box(0.75,0.12,0.7,mats.cushion,x,0.48,3.85));
  box(3.2,0.01,2.2,mats.rug,3,0.006,2.9,{cast:false});
  box(1.1,0.06,0.6,mats.wood,3,0.42,2.8);[[2.5,2.55],[3.5,2.55],[2.5,3.05],[3.5,3.05]].forEach(([x,z])=>box(0.05,0.4,0.05,mats.darkwood,x,0.2,z));
  box(0.45,0.5,2.2,mats.darkwood,0.35,0.25,2.6);box(0.06,0.75,1.35,mats.black,0.3,1.15,2.6);
  cyl(0.18,0.14,0.4,mats.pot,0.5,0.2,4.9);const leaf=new THREE.Mesh(new THREE.SphereGeometry(0.38,16,12),mats.plant);leaf.position.set(0.5,0.75,4.9);leaf.castShadow=true;group.add(leaf);
  // Dining
  box(1.6,0.05,0.9,mats.wood,4.6,0.76,1.2);[[3.9,0.85],[5.3,0.85],[3.9,1.55],[5.3,1.55]].forEach(([x,z])=>box(0.06,0.74,0.06,mats.darkwood,x,0.37,z));
  [[4.2,0.55],[5,0.55],[4.2,1.85],[5,1.85]].forEach(([x,z])=>{box(0.45,0.05,0.45,mats.cushion,x,0.46,z);box(0.45,0.5,0.05,mats.darkwood,x,0.72,z+(z<1.2?-0.2:0.2));});
  const lamp=new THREE.PointLight('#ffd9a8',3,6,2);lamp.position.set(4.6,2.2,1.2);scene.add(lamp);cyl(0.25,0.18,0.18,mats.black,4.6,2.35,1.2);
  // Kitchen: counters along the back and right walls, island, fridge, hob
  box(3.3,0.88,0.62,mats.cabinet,7.75,0.44,0.38);box(3.36,0.05,0.66,mats.counter,7.75,0.905,0.38);
  box(0.62,0.88,1.9,mats.cabinet,9.11,0.44,1.6);box(0.66,0.05,1.9,mats.counter,9.11,0.905,1.6);
  box(3.3,0.7,0.36,mats.cabinet,7.75,1.95,0.25);
  box(0.6,0.02,0.5,mats.black,7.2,0.94,0.38);[7.05,7.35].forEach(x=>cyl(0.08,0.08,0.01,mats.steel,x,0.955,0.38));
  box(0.5,0.02,0.4,mats.steel,8.6,0.94,0.38);
  box(0.75,1.9,0.7,mats.steel,6.45,0.95,2.75);
  // Bathroom 2
  box(0.5,0.15,0.4,mats.ceramic,10.25,0.85,0.25);box(0.06,0.6,0.02,mats.steel,10.25,1.5,0.08);
  cyl(0.2,0.18,0.4,mats.ceramic,10.6,0.2,2.6);box(0.38,0.4,0.18,mats.ceramic,10.6,0.5,2.85);
  box(0.02,2,1.1,mats.glass,9.9,1,1.7,{cast:false});
  // Master bedroom: bed, side tables, wardrobe, desk
  box(1.9,0.35,2.1,mats.darkwood,8.5,0.18,7.75);box(1.85,0.2,2,mats.linen,8.5,0.45,7.7);box(1.85,0.06,1.2,mats.blanket,8.5,0.58,7.3);
  box(1.9,0.9,0.1,mats.darkwood,8.5,0.6,8.85);[7.95,9.05].forEach(x=>box(0.6,0.14,0.38,mats.linen,x,0.62,8.55));
  [7.2,9.8].forEach(x=>{box(0.45,0.5,0.4,mats.wood,x,0.25,8.6);cyl(0.1,0.12,0.35,mats.cushion,x,0.68,8.6);});
  box(0.6,2.0,2.4,mats.cushion,10.65,1.0,5.8);box(1.2,0.04,0.6,mats.wood,6.75,0.75,5.1);box(0.45,0.45,0.45,mats.fabric,6.75,0.45,5.55);
  // Bedroom 2: bed, wardrobe, study
  box(1.5,0.3,2.0,mats.wood,1.3,0.15,7.9);box(1.45,0.2,1.9,mats.linen,1.3,0.4,7.85);box(1.45,0.06,1,mats.blanket,1.3,0.53,7.5);box(0.9,0.14,0.36,mats.linen,1.3,0.57,8.7);
  box(1.6,1.9,0.6,mats.cushion,2.9,0.95,5.85);box(1.1,0.04,0.55,mats.wood,3.4,0.75,8.55);box(0.42,0.42,0.42,mats.fabric,3.4,0.42,8.1);
  // Bathroom 1
  cyl(0.2,0.18,0.4,mats.ceramic,4.35,0.2,8.6);box(0.38,0.4,0.18,mats.ceramic,4.35,0.5,8.85);
  box(0.9,0.12,0.45,mats.ceramic,5.6,0.85,7.6);box(0.02,2,1,mats.glass,5.0,1,8.5,{cast:false});
  // Balcony: two chairs and a planter
  [[1.2,-0.8],[2.2,-0.8]].forEach(([x,z])=>{box(0.5,0.06,0.5,mats.wood,x,0.42,z);box(0.5,0.45,0.05,mats.wood,x,0.65,z-0.22);});
  box(1.8,0.4,0.35,mats.pot,4.6,0.2,-1.35);const hedge=box(1.7,0.3,0.3,mats.plant,4.6,0.55,-1.35);hedge.castShadow=true;

  // ---------- Camera, controls, views ----------
  const camera=new THREE.PerspectiveCamera(50,W()/H(),0.05,200);
  const orbit=new OrbitControls(camera,renderer.domElement);
  orbit.enableDamping=true;orbit.maxPolarAngle=Math.PI*0.47;orbit.minDistance=4;orbit.maxDistance=34;
  const center=new THREE.Vector3(5.5,0,3.7);
  let mode='dollhouse',walk={x:5.3,z:4.9,yaw:0.47,pitch:-0.08},tween=null;
  const labelsEl=shell.querySelector('.fp-labels'),roomEl=shell.querySelector('.fp-room'),hintEl=shell.querySelector('.fp-hint');
  const labelled=ROOMS.filter(r=>r.label!==false);
  labelsEl.innerHTML=labelled.map(r=>`<div class="fp-label" data-id="${r.id}">${r.name}<small>${r.size||''}</small></div>`).join('');
  const setWallHeight=(h)=>tallWalls.forEach(m=>{const {y0,y1}=m.userData.wall;const top=Math.min(y1,h);const vis=top>y0+0.001;m.visible=vis;if(vis){m.scale.y=(top-y0)/(y1-y0);m.position.y=y0+(top-y0)/2;}});
  const hints={dollhouse:'Drag to orbit. Scroll or pinch to zoom.',plan:'Top-down plan with room sizes. Drag to move around.',
    walk:('ontouchstart' in window)?'Drag to look around. Tap the floor to walk there.':'Drag to look. Click the floor to walk there, or use W A S D and the arrow keys.'};
  function setMode(next){
    mode=next;shell.querySelectorAll('.fp-modes button').forEach(b=>b.classList.toggle('on',b.dataset.mode===mode));
    hintEl.textContent=hints[mode];
    const walking=mode==='walk';orbit.enabled=!walking;ceilings.forEach(c=>c.visible=walking);
    labelsEl.style.display=walking?'none':'block';roomEl.hidden=!walking;
    setWallHeight(mode==='plan'?1.1:HGT);
    if(mode==='dollhouse'){camera.fov=45;const far=W()/H()<1?24:15.5;camera.position.set(center.x-far*0.28,far*0.72,center.z+far*0.72);orbit.target.copy(center);orbit.enableRotate=true;}
    if(mode==='plan'){camera.fov=40;camera.position.set(5.5,W()/H()<1?34:20,3.75);orbit.target.set(5.5,0,3.7);orbit.enableRotate=false;}
    if(walking){camera.fov=72;}
    camera.updateProjectionMatrix();orbit.update();
  }
  shell.querySelectorAll('.fp-modes button').forEach(b=>b.onclick=()=>setMode(b.dataset.mode));
  shell.querySelector('.fp-rooms').innerHTML=ROOMS.filter(r=>r.label!==false).map(r=>`<button data-id="${r.id}">${r.name}</button>`).join('');
  shell.querySelectorAll('.fp-rooms button').forEach(b=>b.onclick=()=>{
    const r=ROOMS.find(x=>x.id===b.dataset.id);const cx=(r.x[0]+r.x[1])/2,cz=(r.z[0]+r.z[1])/2;
    if(mode!=='walk')setMode('walk');
    // Stand near one end of the room and face along its longer side.
    const w=r.x[1]-r.x[0],d=r.z[1]-r.z[0];let tx=cx,tz=cz;
    if(w>=d){tx=r.x[0]+Math.min(0.9,w*0.22);walk.yaw=-Math.PI/2;}else{tz=r.z[0]+Math.min(0.9,d*0.22);walk.yaw=Math.PI;}
    if(r.id==='balcony'){tx=cx;tz=-0.5;walk.yaw=0;}
    walk.pitch=-0.08;tween={from:{x:walk.x,z:walk.z},to:{x:tx,z:tz},t:0};
  });
  shell.querySelector('.fp-full').onclick=()=>{document.fullscreenElement?document.exitFullscreen():shell.requestFullscreen?.();};

  // Walking: collisions against solid wall pieces and the outer edge
  const blocked=(x,z)=>{const rad=0.28;
    for(const [x1,z1,x2,z2] of segs){const dx=x2-x1,dz=z2-z1;const t=Math.max(0,Math.min(1,((x-x1)*dx+(z-z1)*dz)/(dx*dx+dz*dz||1)));
      const px=x1+t*dx,pz=z1+t*dz;if((x-px)**2+(z-pz)**2<rad*rad)return true;}
    return x<0.2||x>10.8||z<-1.4||z>8.8;};
  const roomAt=(x,z)=>ROOMS.find(r=>x>=r.x[0]&&x<=r.x[1]&&z>=r.z[0]&&z<=r.z[1]);
  const keys={};
  addEventListener('keydown',e=>{if(mode==='walk'&&['KeyW','KeyA','KeyS','KeyD','ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.code)){keys[e.code]=true;e.preventDefault();}});
  addEventListener('keyup',e=>{keys[e.code]=false;});
  let drag=null;
  const canvas=renderer.domElement;
  canvas.addEventListener('pointerdown',e=>{if(mode!=='walk')return;drag={x:e.clientX,y:e.clientY,moved:false};canvas.setPointerCapture(e.pointerId);});
  canvas.addEventListener('pointermove',e=>{if(mode!=='walk'||!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if(Math.abs(dx)+Math.abs(dy)>3)drag.moved=true;walk.yaw-=dx*0.005;walk.pitch=Math.max(-1.1,Math.min(0.9,walk.pitch-dy*0.004));drag.x=e.clientX;drag.y=e.clientY;});
  const ray=new THREE.Raycaster(),ndc=new THREE.Vector2();
  canvas.addEventListener('pointerup',e=>{if(mode!=='walk'||!drag)return;const moved=drag.moved;drag=null;if(moved)return;
    const rect=canvas.getBoundingClientRect();ndc.set(((e.clientX-rect.left)/rect.width)*2-1,-((e.clientY-rect.top)/rect.height)*2+1);
    ray.setFromCamera(ndc,camera);const hit=ray.intersectObjects(floors)[0];
    if(hit&&!blocked(hit.point.x,hit.point.z))tween={from:{x:walk.x,z:walk.z},to:{x:hit.point.x,z:hit.point.z},t:0};});

  const resize=()=>{renderer.setSize(W(),H());camera.aspect=W()/H();camera.updateProjectionMatrix();};
  new ResizeObserver(resize).observe(host);
  setMode('dollhouse');
  const tmp=new THREE.Vector3();let last=performance.now();
  (function loop(now){
    if(!shell.isConnected){renderer.dispose();return;}
    const dt=Math.min(0.05,(now-last)/1000);last=now;
    if(mode==='walk'){
      const speed=2.2*dt,fx=-Math.sin(walk.yaw),fz=-Math.cos(walk.yaw);let mx=0,mz=0;
      if(keys.KeyW||keys.ArrowUp){mx+=fx;mz+=fz;} if(keys.KeyS||keys.ArrowDown){mx-=fx;mz-=fz;}
      if(keys.KeyA){mx+=fz;mz-=fx;} if(keys.KeyD){mx-=fz;mz+=fx;}
      if(keys.ArrowLeft)walk.yaw+=1.8*dt; if(keys.ArrowRight)walk.yaw-=1.8*dt;
      if(mx||mz){tween=null;const nx=walk.x+mx*speed,nz=walk.z+mz*speed;if(!blocked(nx,walk.z))walk.x=nx;if(!blocked(walk.x,nz))walk.z=nz;}
      if(tween){tween.t=Math.min(1,tween.t+dt*1.4);const k=tween.t<.5?2*tween.t*tween.t:1-Math.pow(-2*tween.t+2,2)/2;
        walk.x=tween.from.x+(tween.to.x-tween.from.x)*k;walk.z=tween.from.z+(tween.to.z-tween.from.z)*k;if(tween.t>=1)tween=null;}
      camera.position.set(walk.x,1.6,walk.z);
      camera.rotation.set(0,0,0);camera.rotation.order='YXZ';camera.rotation.y=walk.yaw;camera.rotation.x=walk.pitch;
      const r=roomAt(walk.x,walk.z);roomEl.textContent=r?r.name:'';roomEl.hidden=!r;
    }else{
      orbit.update();
      labelled.forEach(r=>{const el=labelsEl.querySelector(`[data-id="${r.id}"]`);tmp.set((r.x[0]+r.x[1])/2,mode==='plan'?1.2:0.3,(r.z[0]+r.z[1])/2).project(camera);
        el.style.left=((tmp.x+1)/2*W())+'px';el.style.top=((1-tmp.y)/2*H())+'px';el.style.display=tmp.z<1?'block':'none';});
    }
    renderer.render(scene,camera);requestAnimationFrame(loop);
  })(performance.now());
}
""".replace("__V__", THREE_VERSION)

_COMPONENT = st.components.v2.component("propclue_floorplan_3d_v1", html=_HTML, css=_CSS, js=_JS)


def render_floorplan(key: str) -> None:
    _COMPONENT(key=key, data={}, width="stretch", height="content")
    st.caption("Concept demo: a sample 2 BHK layout used for every project. It isn't this project's actual floor plan.")
