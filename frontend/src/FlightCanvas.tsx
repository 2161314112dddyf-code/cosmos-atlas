import {useEffect, useRef} from 'react';
import {nearestInCloud} from './flightNeighbours';

type Vector = [number, number, number];
export type FlightPreset = 'survey' | 'orbit' | 'dive';
export type FlightTelemetry = {distance:number; yaw:number; pitch:number; renderer:'webgl'|'canvas2d'};
interface FlightProps {
  points: Float32Array;
  playing: boolean;
  resetKey: number;
  preset?: FlightPreset;
  distanceLimit?: number;
  onCamera?: (state: FlightTelemetry) => void;
  onPick?: (index: number) => void;
  selectedIndex?: number | null;
  focusIndex?: number | null;
}
type Camera = {target: Vector; yaw:number; pitch:number; radius:number; roll:number};
type Frame = {eye:Vector; right:Vector; up:Vector; forward:Vector; scale:number; near:number; far:number; offset:number; width:number; height:number; dpr:number};
type Cloud = {stars:Float32Array; mist:Float32Array; extent:number};
const TAU = Math.PI*2;
const DEG = 180/Math.PI;
const VOXEL = 35;
const clamp = (number:number, low:number, high:number) => Math.max(low,Math.min(high,number));
const dot = (a:Vector,b:Vector) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const copyCamera = (c:Camera):Camera => ({...c,target:[...c.target]});

function catalogCloud(points:Float32Array):Cloud {
  // Keep one core per catalogue object and a separate centroid for each occupied voxel.
  const voxels=new Map<string,{center:Vector; count:number}>();
  let extent=1;
  for(let i=0;i<points.length;i+=3){
    const x=points[i],y=points[i+1],z=points[i+2];
    extent=Math.max(extent,Math.hypot(x,y,z));
    const key=Math.floor(x/VOXEL)+','+Math.floor(y/VOXEL)+','+Math.floor(z/VOXEL);
    const v=voxels.get(key);
    if(v){v.count++;v.center[0]+=x;v.center[1]+=y;v.center[2]+=z;}
    else voxels.set(key,{center:[x,y,z],count:1});
  }
  const mist:number[]=[];
  for(const {center,count} of voxels.values()){
    if(count<3)continue;
    mist.push(center[0]/count,center[1]/count,center[2]/count,count);
  }
  return {stars:points,mist:new Float32Array(mist),extent};
}

function initialCamera(preset:FlightPreset,extent:number):Camera {
  if(preset==='dive')return {target:[-.52*extent,.08*extent,.14*extent],yaw:0.4,pitch:-.23,roll:-.19,radius:extent*.83};
  if(preset==='orbit')return {target:[0,0,0],yaw:2.0,pitch:.59,roll:-.32,radius:extent*1.48};
  return {target:[-.07*extent,0,.045*extent],yaw:1.42,pitch:.54,roll:-.38,radius:extent*1.28};
}

function viewFrame(camera:Camera,width:number,height:number,dpr:number,extent:number):Frame {
  const c=Math.cos(camera.pitch), s=Math.sin(camera.pitch), y=Math.cos(camera.yaw), t=Math.sin(camera.yaw);
  const back:Vector=[c*y,c*t,s], baseRight:Vector=[-t,y,0], baseUp:Vector=[-s*y,-s*t,c];
  const cr=Math.cos(camera.roll),sr=Math.sin(camera.roll);
  return {eye:back.map((v,k)=>camera.target[k]+v*camera.radius) as Vector,
    forward:back.map(v=>-v) as Vector, right:baseRight.map((v,k)=>v*cr+baseUp[k]*sr) as Vector,
    up:baseUp.map((v,k)=>v*cr-baseRight[k]*sr) as Vector,scale:height/(2*Math.tan(.49)),
    near:.15,far:extent*8+100,width,height,dpr,offset:width>height*1.45?.043:0};
}

function screenPoint(f:Frame,x:number,y:number,z:number) {
  const dx=x-f.eye[0],dy=y-f.eye[1],dz=z-f.eye[2];
  const depth=dx*f.forward[0]+dy*f.forward[1]+dz*f.forward[2];
  if(depth<f.near||depth>f.far)return null;
  const scale=f.scale/depth;
  return {x:(.5+f.offset)*f.width+scale*(dx*f.right[0]+dy*f.right[1]+dz*f.right[2]),
    y:f.height/2-scale*(dx*f.up[0]+dy*f.up[1]+dz*f.up[2]),depth};
}

const vertexSource=`
precision highp float;
attribute vec3 aPosition;
attribute float aWeight;
uniform vec3 uEye,uRight,uUp,uForward;
uniform vec2 uViewport,uClip;
uniform float uScale,uOffset,uRatio,uLimit,uMaxSize;
uniform mediump float uMist;
varying mediump vec3 vColor;
varying mediump float vAlpha;
vec3 spectrum(float d){
  vec3 amber=vec3(1.,.77,.40),coral=vec3(1.,.39,.38),violet=vec3(.64,.36,1.),ice=vec3(.24,.59,1.);
  if(d<350.)return mix(amber,coral,smoothstep(0.,350.,d));
  if(d<610.)return mix(coral,violet,smoothstep(350.,610.,d));
  return mix(violet,ice,smoothstep(610.,900.,d));
}
void main(){
  vec3 d=aPosition-uEye;
  float z=dot(d,uForward);
  float radius=length(aPosition);
  if(z<=uClip.x || z>=uClip.y || radius>uLimit){
    gl_Position=vec4(3.,3.,3.,1.); gl_PointSize=1.; vAlpha=0.;vColor=vec3(0.);return;
  }
  float near=uClip.x,far=uClip.y;
  gl_Position=vec4(dot(d,uRight)*2.*uScale/uViewport.x+uOffset*2.*z,
                   dot(d,uUp)*2.*uScale/uViewport.y,
                   ((far+near)*z-2.*far*near)/(far-near),z);
  float size=clamp(1.+uScale*2.8/z,1.35,16.);
  float bright=clamp(1050./(z+400.),.34,1.45);
  vColor=spectrum(radius);
  if(uMist>.5){
    size=clamp(uScale*83./z,7.,125.);
    vAlpha=clamp(log2(1.+aWeight)*.006,.006,.10)*smoothstep(8.,100.,z);
  }else{
    vAlpha=bright*.84;
  }
  gl_PointSize=clamp(size*uRatio,1.,uMaxSize);
}`;
const fragmentSource=`
precision mediump float;
uniform mediump float uMist;
varying mediump vec3 vColor;
varying mediump float vAlpha;
void main(){
  vec2 xy=(gl_PointCoord-.5)*2.;
  float r=dot(xy,xy);if(r>1.)discard;
  if(uMist>.5){
    float fade=exp(-4.8*r)*(1.-r);
    gl_FragColor=vec4(vColor,fade*vAlpha);
  }else{
    float core=exp(-6.*r);
    float spark=exp(-23.*r);
    gl_FragColor=vec4(mix(vColor,vec3(1.,.97,.91),spark*.63),vAlpha*(.80*core+.20*exp(-2.2*r))*(1.-r));
  }
}`;

function gpuRenderer(canvas:HTMLCanvasElement,cloud:Cloud){
  const gl=canvas.getContext('webgl',{alpha:true,antialias:false,depth:false,premultipliedAlpha:false,powerPreference:'high-performance'});
  if(!gl)return null;
  const program=gl.createProgram();if(!program)return null;
  const shaders:WebGLShader[]=[];
  const buffers:WebGLBuffer[]=[];
  function dispose(){for(const b of buffers)gl!.deleteBuffer(b);for(const s of shaders)gl!.deleteShader(s);gl!.deleteProgram(program);}
  try{
    for(const [kind,source] of [[gl.VERTEX_SHADER,vertexSource],[gl.FRAGMENT_SHADER,fragmentSource]] as const){
      const shader=gl.createShader(kind);if(!shader)throw Error('shader allocation');
      shaders.push(shader);gl.shaderSource(shader,source);gl.compileShader(shader);
      if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader)??'compile');
      gl.attachShader(program,shader);
    }
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program)??'shader link');
    gl.useProgram(program);
    const position=gl.getAttribLocation(program,'aPosition'),weight=gl.getAttribLocation(program,'aWeight');
    const uniform=(name:string)=>gl.getUniformLocation(program,name);
    const eye=uniform('uEye'),right=uniform('uRight'),up=uniform('uUp'),forward=uniform('uForward');
    const viewport=uniform('uViewport'),clip=uniform('uClip'),scale=uniform('uScale'),offset=uniform('uOffset'),ratio=uniform('uRatio'),mist=uniform('uMist'),limit=uniform('uLimit');
    gl.uniform1f(uniform('uMaxSize'),gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1]);
    for(const dataset of [cloud.stars,cloud.mist]){
      const buffer=gl.createBuffer();if(!buffer)throw Error('buffer allocation');
      buffers.push(buffer);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,dataset,gl.STATIC_DRAW);
    }
    gl.disable(gl.DEPTH_TEST);gl.enable(gl.BLEND);gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
    return {dispose,draw(f:Frame,distanceLimit:number){
      gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.012,.018,.046,1);gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform3fv(eye,f.eye);gl.uniform3fv(right,f.right);gl.uniform3fv(up,f.up);gl.uniform3fv(forward,f.forward);
      gl.uniform2f(viewport,f.width,f.height);gl.uniform2f(clip,f.near,f.far);gl.uniform1f(scale,f.scale);gl.uniform1f(offset,f.offset);
      gl.uniform1f(ratio,f.dpr);gl.uniform1f(limit,distanceLimit);
      gl.enableVertexAttribArray(position);
      gl.bindBuffer(gl.ARRAY_BUFFER,buffers[1]);gl.vertexAttribPointer(position,3,gl.FLOAT,false,16,0);
      gl.enableVertexAttribArray(weight);gl.vertexAttribPointer(weight,1,gl.FLOAT,false,16,12);gl.uniform1f(mist,1);
      gl.drawArrays(gl.POINTS,0,cloud.mist.length/4);
      gl.bindBuffer(gl.ARRAY_BUFFER,buffers[0]);gl.vertexAttribPointer(position,3,gl.FLOAT,false,12,0);
      gl.disableVertexAttribArray(weight);gl.vertexAttrib1f(weight,1);gl.uniform1f(mist,0);
      gl.drawArrays(gl.POINTS,0,cloud.stars.length/3);
    }};
  }catch (error) {console.warn('Flight point renderer unavailable',error);dispose();return null;}
}

const toneStops=[[255,196,102],[255,99,97],[163,92,255],[61,150,255]];
function tone(radius:number){
  const segment=radius<350?0:radius<610?1:2;
  const from=[0,350,610][segment], to=[350,610,900][segment];
  let t=clamp((radius-from)/(to-from),0,1);t=t*t*(3-2*t);
  return toneStops[segment].map((v,k)=>Math.round(v*(1-t)+toneStops[segment+1][k]*t));
}
function sprite(r:number,c:number[],mist=false) {
  const el=document.createElement('canvas');el.width=el.height=r*2;
  const g=el.getContext('2d')!;
  const ramp=g.createRadialGradient(r,r,0,r,r,r);
  ramp.addColorStop(0,mist?'rgba('+c+',.18)':'rgba('+c.map(v=>Math.round(v*.5+127))+',1)');
  ramp.addColorStop(mist?.38:.28,'rgba('+c+','+(mist?.064:.72)+')');
  ramp.addColorStop(1,'rgba('+c+',0)');
  g.fillStyle=ramp;g.fillRect(0,0,r*2,r*2);return el;
}
function cpuRenderer(ctx:CanvasRenderingContext2D,cloud:Cloud){
  const stamps=Array.from({length:24},(_,i)=>sprite(8,tone(i*40)));
  const fog=Array.from({length:24},(_,i)=>sprite(12,tone(i*40),true));
  const indices=Uint8Array.from({length:cloud.stars.length/3},(_,i)=>Math.min(23,Math.floor(Math.hypot(cloud.stars[3*i],cloud.stars[3*i+1],cloud.stars[3*i+2])/40)));
  function paint(data:Float32Array,stride:number,f:Frame,distanceLimit:number){
    const haze=stride===4;
    for(let j=0;j<data.length;j+=stride){
      const x=data[j],y=data[j+1],z=data[j+2];
      if(distanceLimit<cloud.extent&&x*x+y*y+z*z>distanceLimit*distanceLimit)continue;
      const p=screenPoint(f,x,y,z);if(!p||p.x< -48||p.x>f.width+48||p.y< -48||p.y>f.height+48)continue;
      const size=haze?clamp(f.scale*83/p.depth,7,125):clamp(1+f.scale*2.8/p.depth,1.35,16);
      const index=haze?Math.min(23,Math.floor(Math.hypot(x,y,z)/40)):indices[j/3];
      ctx.globalAlpha=haze?clamp(Math.log2(1+data[j+3])*.049,.044,.36):clamp(1050/(p.depth+400),.34,1)*.84;
      ctx.drawImage((haze?fog:stamps)[index],p.x-size/2,p.y-size/2,size,size);
    }
  }
  return {draw(f:Frame,distanceLimit:number){
    ctx.globalCompositeOperation='source-over';ctx.globalAlpha=1;ctx.fillStyle='#03050c';ctx.fillRect(0,0,f.width,f.height);
    ctx.globalCompositeOperation='lighter';paint(cloud.mist,4,f,distanceLimit);paint(cloud.stars,3,f,distanceLimit);
    ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';
  }};
}

type Transition = {from:Camera;to:Camera;start:number;duration:number};
function blendCamera(from:Camera,to:Camera,t:number):Camera {
  const mix=(a:number,b:number)=>a+(b-a)*t;
  return {target:from.target.map((x,k)=>mix(x,to.target[k])) as Vector,
    radius:Math.exp(mix(Math.log(from.radius),Math.log(to.radius))),yaw:mix(from.yaw,to.yaw),
    pitch:mix(from.pitch,to.pitch),roll:mix(from.roll,to.roll)};
}

export function FlightCanvas(props:FlightProps) {
  const {points}=props;
  const view=useRef<HTMLCanvasElement>(null), surface=useRef<HTMLCanvasElement>(null);
  const controls=useRef(props);
  const wake=useRef<()=>void>(()=>{});
  useEffect(()=>{controls.current=props;wake.current();},[props]);

  useEffect(()=>{
    const canvas=view.current,overlay=surface.current;
    if(!canvas||!overlay||!points.length)return;
    const ink=overlay.getContext('2d');
    if(!ink)return;
    const cloud=catalogCloud(points);
    let gpu=gpuRenderer(canvas,cloud);
    let fallback=gpu?null:cpuRenderer(ink,cloud);
    canvas.style.visibility=gpu?'visible':'hidden';
    const reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
    let preset=controls.current.preset??'survey';
    let reset=controls.current.resetKey;
    let camera=initialCamera(preset,cloud.extent);
    let focus:number|null=null;
    let focusReturn:Camera|null=null,transition:Transition|null=null;
    let selected=-1;
    let neighbours:ReturnType<typeof nearestInCloud>=[];
    let width=1,height=1,dpr=1,frame=0,dirty=true,lastPaint=0,lastTelemetry=0,phase=0;
    let lastTelemetrySignature='',manualUntil=0,onScreen=true,gone=false;
    let lastControlSignature='';
    let press:{id:number;x:number;y:number;lastX:number;lastY:number;dragged:boolean}|null=null;
    const valid=(idx:number|null|undefined):idx is number=>idx!=null&&Number.isInteger(idx)&&idx>=0&&idx<points.length/3;
    const point=(idx:number):Vector=>[points[3*idx],points[3*idx+1],points[3*idx+2]];
    function schedule(){if(!gone&&!frame&&onScreen&&!document.hidden)frame=requestAnimationFrame(draw);}
    function refresh(){dirty=true;schedule();}
    function animateTo(to:Camera,now:number){transition={from:copyCamera(camera),to,start:now,duration:reduced.matches?0:1450};}
    function drawMarker(f:Frame,idx:number,limit:number){
      const xyz=point(idx);if(dot(xyz,xyz)>limit*limit)return;
      const pos=screenPoint(f,...xyz);if(!pos)return;
      ink!.save();ink!.strokeStyle='#ffdda09c';ink!.lineWidth=.9;ink!.setLineDash([4,6]);
      for(const n of neighbours){
        const neighbor=point(n.index);if(dot(neighbor,neighbor)>limit*limit)continue;
        const next=screenPoint(f,...neighbor);if(!next)continue;
        ink!.beginPath();ink!.moveTo(pos.x,pos.y);ink!.lineTo(next.x,next.y);ink!.stroke();
        ink!.fillStyle='#ffe4b5';ink!.fillRect(next.x-1.5,next.y-1.5,3,3);
      }
      ink!.setLineDash([]);ink!.strokeStyle='#fff0b6';ink!.shadowColor='#ffbd70';ink!.shadowBlur=6;
      for(let q=0;q<4;q++){
        ink!.beginPath();ink!.arc(pos.x,pos.y,11,q*Math.PI/2+.17,(q+1)*Math.PI/2-.17);ink!.stroke();
      }
      ink!.beginPath();ink!.arc(pos.x,pos.y,2.5,0,TAU);ink!.stroke();
      ink!.restore();
    }
    function draw(now:number){
      frame=0;
      if(gone||!onScreen||document.hidden)return;
      const c=controls.current;
      const active=c.playing&&!press&&now>manualUntil&&!valid(c.focusIndex);
      const changed=(c.preset??'survey')!==preset||c.resetKey!==reset;
      if(changed){
        preset=c.preset??'survey';reset=c.resetKey;
        animateTo(initialCamera(preset,cloud.extent),now);phase=0;
        focusReturn=null;focus=null;dirty=true;
      }
      if((c.focusIndex??null)!==focus){
        if(valid(c.focusIndex)){
          if(!valid(focus))focusReturn=copyCamera(camera);
          const target=point(c.focusIndex);
          const here=viewFrame(camera,width,height,dpr,cloud.extent).eye;
          const dx=here[0]-target[0],dy=here[1]-target[1],dz=here[2]-target[2];
          const straight=Math.atan2(dy,dx);
          const yaw=camera.yaw+Math.atan2(Math.sin(straight-camera.yaw),Math.cos(straight-camera.yaw));
          const to={target,radius:clamp(cloud.extent*.071,10,65),yaw,pitch:Math.atan2(dz,Math.hypot(dx,dy)),roll:camera.roll*.35};
          animateTo(to,now);focus=c.focusIndex;
        }else{
          if(focusReturn)animateTo(focusReturn,now);
          focus=null;focusReturn=null;
        }
      }
      const chosen=valid(c.selectedIndex)?c.selectedIndex:-1;
      if(chosen!==selected){selected=chosen;neighbours=chosen>=0?nearestInCloud(points,chosen,3):[];dirty=true;}
      const signature=[c.distanceLimit??'',c.playing,focus,reset,preset,width,height,dpr].join('/');
      dirty ||=signature!==lastControlSignature;
      if(!dirty&&!active&&!transition){
        if(c.playing&&!press&&now<manualUntil)schedule();
        return;
      }
      if(!dirty&&now-lastPaint<(gpu?32:65)){schedule();return;}
      lastControlSignature=signature;
      const dt=Math.min(.08,(now-lastPaint)/1000);lastPaint=now;
      dirty=false;
      if(transition){
        const t=transition.duration===0?1:Math.min(1,(now-transition.start)/transition.duration);
        camera=blendCamera(transition.from,transition.to,t*t*(3-2*t));
        if(t===1)transition=null;
      }else if(active){
        const previous=phase;phase+=dt;
        camera.yaw+=dt*(preset==='orbit'?.14:preset==='dive'?.057:.093);
        const amplitude=preset==='orbit'?.10:preset==='dive'?.54:.29;
        const travelled=Math.exp(amplitude*(Math.cos(phase*.18)-Math.cos(previous*.18)));
        camera.radius=clamp(camera.radius*travelled,4,cloud.extent*4);
        camera.pitch=clamp(camera.pitch+.21*(Math.sin(phase*.13)-Math.sin(previous*.13)),-1.47,1.47);
      }
      const f=viewFrame(camera,width,height,dpr,cloud.extent);
      const limit=c.distanceLimit??cloud.extent+1;
      ink!.setTransform(dpr,0,0,dpr,0,0);
      ink!.clearRect(0,0,width,height);
      if(gpu)gpu.draw(f,limit);else fallback?.draw(f,limit);
      if(selected>=0)drawMarker(f,selected,limit);
      const distance=Math.round(Math.hypot(...f.eye)),yaw=Math.round((camera.yaw*DEG%360+360)%360),pitch=Math.round(camera.pitch*DEG);
      const telemetry=distance+'/'+yaw+'/'+pitch+'/'+(gpu?'webgl':'canvas2d');
      if(telemetry!==lastTelemetrySignature&&(now-lastTelemetry>230||!active&&!transition)){
        lastTelemetry=now;lastTelemetrySignature=telemetry;
        c.onCamera?.({distance,yaw,pitch,renderer:gpu?'webgl':'canvas2d'});
      }
      if(active||transition||c.playing&&manualUntil>now)schedule();
    }
    function size(){
      const rect=overlay!.getBoundingClientRect();
      width=Math.max(1,rect.width);height=Math.max(1,rect.height);dpr=Math.min(window.devicePixelRatio||1,1.65);
      for(const el of [overlay!,canvas!]){
        el.width=Math.round(width*dpr);el.height=Math.round(height*dpr);
      }
      refresh();
    }
    function pick(x:number,y:number){
      const f=viewFrame(camera,width,height,dpr,cloud.extent);
      let best=12*12,nearest=-1;
      const limit=controls.current.distanceLimit??Infinity;
      for(let j=0;j<points.length;j+=3){
        const px=points[j],py=points[j+1],pz=points[j+2];
        if(limit<cloud.extent&&px*px+py*py+pz*pz>limit*limit)continue;
        const v=screenPoint(f,px,py,pz);if(!v)continue;
        const diff=(v.x-x)**2+(v.y-y)**2;
        if(diff<best){best=diff;nearest=j/3;}
      }
      if(nearest>=0)controls.current.onPick?.(nearest);
    }
    function down(e:PointerEvent){
      if(e.button!==0||press)return;
      press={id:e.pointerId,x:e.clientX,y:e.clientY,lastX:e.clientX,lastY:e.clientY,dragged:false};
      overlay!.setPointerCapture(e.pointerId);overlay!.style.cursor='grabbing';
    }
    function move(e:PointerEvent){
      if(!press||press.id!==e.pointerId)return;
      if(Math.hypot(e.clientX-press.x,e.clientY-press.y)>3)press.dragged=true;
      if(press.dragged){
        transition=null;
        camera.yaw-=(e.clientX-press.lastX)*.0055;
        camera.pitch=clamp(camera.pitch+(e.clientY-press.lastY)*.0055,-1.49,1.49);
        refresh();
      }
      press.lastX=e.clientX;press.lastY=e.clientY;
    }
    function release(e:PointerEvent){
      if(!press||press.id!==e.pointerId)return;
      const click=!press.dragged&&e.type==='pointerup';press=null;
      overlay!.style.cursor='grab';
      if(overlay!.hasPointerCapture(e.pointerId))overlay!.releasePointerCapture(e.pointerId);
      if(click){const rect=overlay!.getBoundingClientRect();pick(e.clientX-rect.left,e.clientY-rect.top);}
      manualUntil=performance.now()+420;refresh();
    }
    function zoom(factor:number){
      transition=null;camera.radius=clamp(camera.radius*factor,3,cloud.extent*4);
      manualUntil=performance.now()+360;refresh();
    }
    function wheel(e:WheelEvent){e.preventDefault();zoom(Math.exp(clamp(e.deltaY*(e.deltaMode===1?16:1)*.001,-.5,.5)));}
    function home(){phase=0;animateTo(initialCamera(preset,cloud.extent),performance.now());refresh();}
    function key(e:KeyboardEvent){
      if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','+','=','-','Home','Enter'].includes(e.key))return;
      e.preventDefault();transition=null;
      if(e.key==='Home')home();
      else if(e.key==='Enter')pick(width*(.5+(width>height*1.45?.043:0)),height/2);
      else if(e.key==='+'||e.key==='=')zoom(.82);
      else if(e.key==='-')zoom(1.22);
      else {if(e.key==='ArrowLeft')camera.yaw-=.09;if(e.key==='ArrowRight')camera.yaw+=.09;
        if(e.key==='ArrowUp')camera.pitch=clamp(camera.pitch+.08,-1.49,1.49);
        if(e.key==='ArrowDown')camera.pitch=clamp(camera.pitch-.08,-1.49,1.49);refresh();}
    }
    function lost(e:Event){
      e.preventDefault();gpu=null;fallback=cpuRenderer(ink!,cloud);canvas!.style.visibility='hidden';
      refresh();
    }
    function restored(){gpu=gpuRenderer(canvas!,cloud);if(gpu){fallback=null;canvas!.style.visibility='visible';}refresh();}
    const resize=new ResizeObserver(size);resize.observe(overlay);
    const visibility=new IntersectionObserver(entries=>{onScreen=entries[0].isIntersecting;if(onScreen)refresh();});
    visibility.observe(overlay);
    document.addEventListener('visibilitychange',refresh);
    overlay.addEventListener('pointerdown',down);overlay.addEventListener('pointermove',move);
    overlay.addEventListener('pointerup',release);overlay.addEventListener('pointercancel',release);
    overlay.addEventListener('wheel',wheel,{passive:false});overlay.addEventListener('dblclick',home);
    overlay.addEventListener('keydown',key);
    canvas.addEventListener('webglcontextlost',lost);canvas.addEventListener('webglcontextrestored',restored);
    wake.current=schedule;size();
    return ()=>{
      gone=true;wake.current=()=>{};cancelAnimationFrame(frame);resize.disconnect();visibility.disconnect();
      document.removeEventListener('visibilitychange',refresh);
      overlay.removeEventListener('pointerdown',down);overlay.removeEventListener('pointermove',move);
      overlay.removeEventListener('pointerup',release);overlay.removeEventListener('pointercancel',release);
      overlay.removeEventListener('wheel',wheel);overlay.removeEventListener('dblclick',home);overlay.removeEventListener('keydown',key);
      canvas.removeEventListener('webglcontextlost',lost);canvas.removeEventListener('webglcontextrestored',restored);gpu?.dispose();
    };
  },[points]);
  const style={position:'absolute' as const,inset:0,width:'100%',height:'100%',display:'block'};
  return <div style={{position:'relative',width:'100%',height:'100%',overflow:'hidden',background:'#03050c'}}>
    <canvas ref={view} aria-hidden="true" style={style}/>
    <canvas ref={surface} className="flight-interaction" role="group" tabIndex={0}
      aria-label="三维星系场，拖动或方向键旋转，滚轮或加减键缩放，点击星系锁定，Home 复位"
      style={{...style,cursor:'grab',touchAction:'none'}}/>
  </div>;
}
