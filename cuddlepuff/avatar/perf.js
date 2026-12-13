/* Cuddlepuff 表演层（我们自己的代码，不改 vendor 里的 Anime2.5DRig）。
 * 头/眼/嘴/眉：伪装成摄像头追踪数据，经 BroadcastChannel('anime25d-camera') 发给引擎；
 *   停发 1.2 秒后引擎自动回到它自己的待机（呼吸、眨眼）。
 * 跳、压扁拉伸：对画布 #cv 做 CSS transform。
 * 齿轮、星星、汗滴：叠在画面上的小图标。
 * 对外只有 window.cuddleSetState('idle'|'working'|'done'|'error')。 */
(function(){
  if(window.cuddleSetState)return;
  const ch=new BroadcastChannel('anime25d-camera');
  const cv=document.getElementById('cv');
  const fx=document.createElement('div');
  fx.style.cssText='position:fixed;inset:0;pointer-events:none;z-index:99;overflow:hidden';
  document.body.appendChild(fx);
  const css=document.createElement('style');
  css.textContent=`
  @keyframes cpSpin{to{transform:rotate(360deg)}}
  @keyframes cpStar{0%{opacity:0;transform:translate(0,0) scale(.3)}20%{opacity:1}100%{opacity:0;transform:translate(var(--dx),var(--dy)) scale(1)}}
  @keyframes cpDrop{0%{opacity:0;transform:translateY(-6px)}30%{opacity:1}100%{opacity:0;transform:translateY(14px)}}
  .cp-icon{position:absolute;font-size:28px;line-height:1;filter:drop-shadow(0 0 2px #fff)}`;
  document.head.appendChild(css);
  let state='idle',t0=0,timer=null,talkUntil=0;
  const N=(o)=>Object.assign({ax:0,ay:0,az:0,eL:1,eR:1,mo:0,ex:0,ey:0,br:0,mf:0},o);
  const blink=(t,period,off)=>{const p=((t+off)%period);return p<0.15?Math.max(0,Math.abs(p-0.075)/0.075):1;};
  function clearFx(){fx.innerHTML='';if(cv)cv.style.transform='';}
  function icon(ch_,x,y,extra){const d=document.createElement('div');d.className='cp-icon';d.textContent=ch_;d.style.left=x+'%';d.style.top=y+'%';if(extra)d.style.cssText+=extra;fx.appendChild(d);return d;}
  function frame(){
    const t=(performance.now()-t0)/1000;let cam=null;
    if(state==='working'){
      // 干活：头左右慢慢晃着想事情，隔一会儿抬头看一眼再低头；身体跟着轻轻摇、上下点
      const e=blink(t,3.2,1);
      const look=(t%6)>4.6;                       // 每 6 秒有 1.4 秒抬头“想”
      const sway=Math.sin(t*1.6);
      cam=N({az:0.35*sway,ax:0.45*Math.sin(t*0.8),ay:look?0.35:-0.25+0.08*Math.sin(t*3.2),
             ex:look?0.6*Math.sign(sway||1):0.25*sway,ey:look?0.7:-0.5,br:look?0.3:-0.5,mf:look?0.2:-0.1,
             mo:look?0.12:0,eL:0.85*e,eR:0.85*e});
      if(cv){cv.style.transformOrigin='50% 100%';
        cv.style.transform=`translateY(${-4*Math.abs(Math.sin(t*3.2))}px) rotate(${2.2*sway}deg)`;}
    }else if(state==='done'){
      // 0–0.25 蹲、0.25–0.6 跳起、0.6–0.8 落地压扁、0.8–1.0 回弹；表情一直笑
      const k=Math.min(t,1.6);let ty=0,sx=1,sy=1;
      if(k<0.25){sy=1-0.08*(k/0.25);sx=1+0.06*(k/0.25);}
      else if(k<0.6){const u=(k-0.25)/0.35;ty=-60*Math.sin(u*Math.PI/2);sy=1.06;sx=0.96;}
      else if(k<0.8){const u=(k-0.6)/0.2;ty=-60*(1-u);sy=1.06-0.16*u;sx=0.96+0.12*u;}
      else if(k<1.0){const u=(k-0.8)/0.2;sy=0.9+0.1*u;sx=1.08-0.08*u;}
      if(cv){cv.style.transformOrigin='50% 100%';cv.style.transform=`translateY(${ty}px) scale(${sx},${sy})`;}
      cam=N({mf:1,mo:0.55,eL:0.12,eR:0.12,br:0.4,ay:0.15});
      if(t>2.2){setState('idle');return;}
    }else if(state==='error'){
      const e=blink(t,4,0);
      cam=N({ay:-0.35,br:0.7,mf:-0.9,eL:0.6*e,eR:0.6*e,ey:-0.6});
    }
    const now=performance.now();
    if(now<talkUntil){            // 说话：嘴一张一合（叠在当前状态上）
      const m=0.15+0.45*Math.abs(Math.sin(now/1000*9))*(0.6+0.4*Math.sin(now/1000*2.3));
      if(!cam){const e=blink(now/1000,3.5,0);cam=N({eL:e,eR:e,mf:0.3});}
      cam.mo=Math.max(cam.mo,m);
    }else if(state==='idle'&&timer){clearInterval(timer);timer=null;}
    if(cam)ch.postMessage({type:'face',cam,at:Date.now()});
  }
  function setState(s){
    state=s;t0=performance.now();clearFx();
    if(timer){clearInterval(timer);timer=null;}
    if(s==='idle'){if(performance.now()<talkUntil)timer=setInterval(frame,40);return;}   // 停发，引擎 1.2 秒后自己回待机
    if(s==='working'){icon('⚙️',70,15,'animation:cpSpin 2.4s linear infinite');icon('⚙️',78,22,'font-size:18px;animation:cpSpin 1.6s linear infinite reverse');}
    if(s==='done'){for(let i=0;i<7;i++){const a=-Math.PI*(0.15+0.7*i/6);const d=icon('⭐',48,30,`animation:cpStar 1.4s ease-out ${i*0.05}s forwards;opacity:0`);d.style.setProperty('--dx',Math.cos(a)*130+'px');d.style.setProperty('--dy',Math.sin(a)*130+'px');}}
    if(s==='error'){icon('💧',62,14,'animation:cpDrop 1.6s ease-in infinite');}
    timer=setInterval(frame,40);frame();
  }
  window.cuddleSetState=setState;
  window.cuddleBusy=()=>state!=='idle'||performance.now()<talkUntil;   // 在干活 / 跑完 / 出错 / 说话：随机小动作让路
  // 头顶进度条：value 0–1；<0 表示不知道进度（来回走的条）；label 为空就收起
  const pb=document.createElement('div');
  pb.style.cssText='position:fixed;left:50%;top:6px;transform:translateX(-50%);width:66%;z-index:100;pointer-events:none;display:none;font:600 12px "Microsoft YaHei",sans-serif;color:#2b2222;text-align:center;-webkit-font-smoothing:antialiased';
  pb.innerHTML='<div class="cp-pl" style="display:inline-block;margin-bottom:4px;padding:2px 10px;border-radius:10px;background:#fffaf3;border:1.5px solid #4a3a3a"></div><div style="height:10px;border-radius:6px;background:#fffaf3;border:1.5px solid #4a3a3a;overflow:hidden"><div class="cp-pf" style="height:100%;width:0;background:linear-gradient(90deg,#ffb36b,#ff7a59);border-radius:6px;transition:width .6s"></div></div>';
  document.body.appendChild(pb);
  const pl=pb.querySelector('.cp-pl'),pf=pb.querySelector('.cp-pf');
  css.textContent+='@keyframes cpIndet{0%{margin-left:-35%}100%{margin-left:100%}}';
  window.cuddleProgress=function(v,label){
    if(!label){pb.style.display='none';if(state==='working')setState('idle');return;}
    pb.style.display='block';pl.textContent=label;
    if(v<0){pf.style.width='35%';pf.style.animation='cpIndet 1.4s linear infinite';}
    else{pf.style.animation='';pf.style.marginLeft='0';pf.style.width=Math.round(v*100)+'%';}
    if(state!=='working')setState('working');
  };
  window.cuddleSay=function(sec){talkUntil=performance.now()+sec*1000;if(!timer){timer=setInterval(frame,40);}};
})();

/* ---- 手脚（提线木偶式）和随机小动作 —— 2026-12-11 ----
 * 引擎（vendor/Anime2.5DRig）整个包在一个函数里，外面碰不到它的变量，所以在 app.js 里加了两行“CUDDLEPUFF HOOK”（用户同意改，MIT 许可允许）：
 * 每层变形完调 window.cuddleLimbHook；这里把“手”（handwear 层）按身体中线分成左右两半，各绕自己的肩膀点转；
 * “脚”（footwear 层）左右两半各自抬一点、挪一点。没有关节，像提线木偶，萌就行（用户定）。
 * 发呆时每隔 25–60 秒随机来一个小动作；30 分钟没人理就打瞌睡（头上冒 Zzz），一碰就醒。
 * 对外：window.cuddleLimbs（手脚目标值）、window.cuddleWake()（有人理它了）、window.cuddleAct(名字)（直接做某个动作，试看用）。 */
(function(){
  if(window.cuddleAct)return;
  const ch=new BroadcastChannel('anime25d-camera');
  const tgt={hl:0,hr:0,fl:0,fr:0,hz:0,hy:0,bs:0,rk:0,jy:0,front:0,ha:0},cur={hl:0,hr:0,fl:0,fr:0,hz:0,hy:0,bs:0,rk:0,jy:0,front:0,ha:0};   // ha：手臂动作的力度（0 不动–1 到位）；hl/hr 是要举到的“抬起角”（0 垂下、π/2 平伸、π 举过头顶、负＝往里收）   // jy：整个人往上跳几像素；front：手画到头发前面（托腮）   // hy：头左右拧（-1–1）；bs：身子拉长（伸懒腰）；rk：整个人左右摇的角度（度）   // hz：整个头绕脖子转的角度（弧度）   // hl/hr：左/右手抬起角度（弧度，正＝往外上，负＝往里朝脸）；fl/fr：左/右脚抬起（0–1）
  window.cuddleLimbs=tgt;
  const sm=(v)=>{v=Math.max(0,Math.min(1,v));return v*v*(3-2*v);};
  function limbs(L,env){
    const NP=env.NP,A=env.A,CHEST=env.CHEST,BP=env.BP,f=env.FS||1;
    if(!NP||!L||!L.base)return;
    const b=L.base,o=L.cur,n=b.length;
    if(L.bn==='handwear'&&(cur.ha>1e-3||Math.abs(cur.hl)>1e-3||Math.abs(cur.hr)>1e-3)){
      // 肩膀点：优先用 display.json 里按手那层像素算好的（_tools/arm_pivots.py），没有就按胸宽估
      const fit=window.cuddleFitData||{},sw=CHEST?CHEST.rx*0.85:L.w*0.3,mx=fit.mid_x!=null?fit.mid_x:NP.cx;
      const pl=fit.arm_l||[NP.cx-sw,Math.max(A?A.neckBottom:L.y,L.y)],pr=fit.arm_r||[NP.cx+sw,Math.max(A?A.neckBottom:L.y,L.y)];
      const reach=Math.max(1,L.y+L.h-Math.min(pl[1],pr[1]));
      for(let k=0;k<n;k+=2){
        const left=b[k]<mx;
        // 有静止角就按“举到哪个方向”算（每个角色手原来怎么放都能举到同一个位置），没有就按“转多少”算
        const rest=left?fit.arm_l_rest:fit.arm_r_rest,el=left?cur.hl:cur.hr;
        const d=rest!=null?cur.ha*(el-rest):el,th=left?d:-d;
        if(Math.abs(th)<1e-4)continue;
        const px=left?pl[0]:pr[0],py=left?pl[1]:pr[1];
        const w=sm(Math.hypot(b[k]-px,b[k+1]-py)/(reach*0.15));   // 整条手臂绕肩膀硬转，只在肩膀附近很短一段过渡，上臂不会被拉成细丝
        const a=th*w,c=Math.cos(a),s=Math.sin(a),rx=o[k]-px,ry=o[k+1]-py;
        o[k]=px+rx*c-ry*s;o[k+1]=py+rx*s+ry*c;
      }
    }
    if(L.group==='head'&&Math.abs(cur.hy)>1e-3){       // 张望：头竖着往左/右拧——整个头横向压窄一点、往那边挪，靠前的层（脸、五官）挪得多，靠后的头发挪得少
      const px=NP.cx,d=Math.max(0,Math.min(1,L.depth==null?0.5:L.depth)),sq=1-0.2*Math.abs(cur.hy),dx=cur.hy*(25+45*d)*f;
      for(let k=0;k<n;k+=2)o[k]=px+(o[k]-px)*sq+dx;
    }
    if(L.group==='head'&&Math.abs(cur.hz)>1e-3){       // 歪头：整个头（脸、头发、五官）绕脖子那一点硬转，看得清楚
      const px=NP.cx,py=A?A.neckBottom:NP.cy,c=Math.cos(cur.hz),s=Math.sin(cur.hz);
      for(let k=0;k<n;k+=2){const rx=o[k]-px,ry=o[k+1]-py;o[k]=px+rx*c-ry*s;o[k+1]=py+rx*s+ry*c;}
    }
    if(L.bn==='footwear'&&(cur.fl>1e-3||cur.fr>1e-3)){
      const cx=BP?BP.cx:L.x+L.w/2;
      for(let k=0;k<n;k+=2){
        const lift=b[k]<cx?cur.fl:cur.fr;
        o[k+1]-=lift*16*f;o[k]+=(b[k]<cx?-1:1)*lift*3*f;
      }
    }
  }
  window.cuddleLimbHook=limbs;
  window.cuddleItemsHook=(items)=>{   // 托腮时把手那一层挪到最后画，就在头发前面了
    const h=items.filter(it=>it.L.bn==='handwear');if(!h.length)return;
    if(cur.front>=0.5){for(const it of h)items.splice(items.indexOf(it),1);items.push(...h);return;}
    if((window.cuddleFitData||{}).hands_over_body){                 // 手臂平时画在衣服前面（不挡头发）
      let last=-1;items.forEach((it,i)=>{if(['topwear','bottomwear'].includes(it.L.bn))last=i;});
      if(last<0)return;for(const it of h)items.splice(items.indexOf(it),1);
      last=-1;items.forEach((it,i)=>{if(['topwear','bottomwear'].includes(it.L.bn))last=i;});items.splice(last+1,0,...h);
    }
  };
  // 引擎每帧变形完每一层后会调它（vendor/Anime2.5DRig/lib/app.js 里标了 CUDDLEPUFF HOOK）
  // 手脚慢慢跟到目标（不跳）
  let last=performance.now();
  (function ease(now){
    const dt=Math.min(0.1,(now-last)/1000);last=now;
    for(const k in cur)cur[k]+=(tgt[k]-cur[k])*Math.min(1,dt*(k==='jy'?20:k==='front'?60:7));
    const cv=document.getElementById('cv');            // 伸懒腰：整个身子往上拉长一点（只在空闲时，别的状态自己管画布）
    if(cv&&!(window.cuddleBusy&&window.cuddleBusy())){
      if(cur.bs>1e-3||Math.abs(cur.rk)>0.05||cur.jy>0.3){cv.style.transformOrigin='50% 100%';   // 摇摆：整个人以脚底为轴左右摇；小跳：整个人往上
        cv.style.transform='translateY('+(-cur.jy)+'px) rotate('+cur.rk+'deg) scale('+(1-0.03*cur.bs)+','+(1+0.07*cur.bs)+')';cv._cuddleBs=1;}
      else if(cv._cuddleBs){cv.style.transform='';cv._cuddleBs=0;}
    }
    requestAnimationFrame(ease);
  })(last);
  // 鼠标移到桌宠身上：抬头看你（引擎自带的“跟着鼠标看”打开）
  if(window.cuddleAuto)window.cuddleAuto.mouse=true;

  // ---- 随机小动作 ----
  const N=(o)=>Object.assign({ax:0,ay:0,az:0,eL:1,eR:1,mo:0,ex:0,ey:0,br:0,mf:0},o);
  const face=(cam)=>ch.postMessage({type:'face',cam,at:Date.now()});
  const rest=()=>{for(const k in tgt)tgt[k]=0;};
  const ACTS={
    tilt:{s:2.6,f:(t)=>{const k=Math.sin(Math.min(1,t/0.4)*Math.PI/2)*(t>2.1?Math.max(0,(2.6-t)/0.5):1);
      tgt.hz=k*30*Math.PI/180;return N({ex:0.4*k,mf:0.5*k});}},                    // 歪头：整个头往一边歪 30 度
    look:{s:3.4,f:(t)=>{const x=t<1.3?-1:(t<2.6?1:Math.max(0,(3.4-t)/0.8));tgt.hy=x;tgt.rk=-4*x;   // 张望：头竖着先往左拧、再往右拧，身子跟着侧一点
      return N({ax:x,ex:x,ay:0.1});}},
    sway:{s:4.0,f:(t)=>{const k=Math.min(1,t/0.5)*(t>3.3?Math.max(0,(4.0-t)/0.7):1);tgt.rk=12*k*Math.sin(t*2.6);   // 轻轻摇：整个人以脚底为轴左右摇 12 度
      return N({az:0.6*Math.sin(t*2.6),mf:0.6,eL:0.6,eR:0.6});}},
    stretch:{s:3.4,f:(t)=>{const k=t<0.6?t/0.6:(t>2.8?Math.max(0,(3.4-t)/0.6):1);tgt.ha=k;tgt.hl=2.25;tgt.hr=2.25;tgt.bs=k;tgt.front=k>0.05?1:0;   // 两手往上斜举成 V 字   // 伸懒腰：两手举过头顶，身子拉长，眯眼张嘴
      return N({ay:0.5*k,eL:1-0.95*k,eR:1-0.95*k,mo:0.5*k,mf:0.4*k});}},
    yawn:{s:3.6,f:(t)=>{   // 打哈欠：两手托腮，嘴慢慢张大、停一下、再合上，眼睛眯起
      const hand=t<0.5?t/0.5:(t>3.0?Math.max(0,(3.6-t)/0.6):1),mo=t<0.5?0:(t<1.6?(t-0.5)/1.1:(t<2.4?1:Math.max(0,(3.0-t)/0.6)));
      tgt.ha=hand;tgt.hl=-2.4;tgt.hr=-2.4;tgt.front=hand>0.05?1:0;tgt.hz=0;   // 手往上收到脸边，画在头发前面
      return N({ay:0.35*mo,eL:1-0.95*mo,eR:1-0.95*mo,mo:mo,br:0.4*mo});}},
    wave:{s:2.8,f:(t)=>{const k=t<0.4?t/0.4:(t>2.4?Math.max(0,(2.8-t)/0.4):1);tgt.ha=k;tgt.hl=2.0+0.3*Math.sin(t*12);tgt.hr=(window.cuddleFitData||{}).arm_r_rest||0;tgt.front=k>0.05?1:0;   // 招手：一只手举到斜上方来回摆，另一只保持原样
      return N({az:-0.3*k,mf:0.9*k,mo:0.3*k,ex:-0.3*k});}},
    zombie:{s:3.6,f:(t)=>{   // 木乃伊招牌：两手平伸，直挺挺地一蹦一蹦（像僵尸跳）
      const k=t<0.4?t/0.4:(t>3.1?Math.max(0,(3.6-t)/0.5):1),u=(t-0.4)%0.55;
      tgt.ha=k;tgt.hl=Math.PI/2;tgt.hr=Math.PI/2;tgt.jy=t>0.4&&t<3.1&&u<0.25?26:0;tgt.rk=0;tgt.hz=0;
      return N({ay:0.1,eL:1,eR:1,mo:0.15*k});}},
    tap:{s:1.8,f:(t)=>{const u=t%0.6;tgt.jy=t<1.2&&u<0.3?22:0;return N({mf:0.8,mo:0.25});}},   // 小跳：整个人往上蹦两下
  };
  const POOL=['tilt','look','sway','stretch','yawn','wave','tap'];
  const SIGNATURE={g_mummy:'zombie'};   // 角色的招牌动作：空闲时一半机会做它
  let act=null,at=0,next=performance.now()+20000+Math.random()*20000,lastTouch=performance.now(),asleep=false,zzz=null;
  function busy(){return window.cuddleBusy?window.cuddleBusy():false;}   // 干活 / 跑完 / 出错 / 说话的表演优先
  function pick(){
    const h=new Date().getHours();
    if(h>=6&&h<10&&Math.random()<0.4)return 'stretch';                  // 早上：伸懒腰
    const sig=SIGNATURE[window.cuddleChar];if(sig&&Math.random()<0.5)return sig;
    if((h>=23||h<5)&&Math.random()<0.4)return 'yawn';                   // 深夜：打哈欠
    return POOL[Math.floor(Math.random()*POOL.length)];
  }
  window.cuddleAct=function(name){if(ACTS[name]){window.cuddleWake();act=name;at=performance.now();}};
  window.cuddleWake=function(){
    lastTouch=performance.now();
    if(asleep){asleep=false;if(zzz){zzz.remove();zzz=null;}rest();}
  };
  ['mousemove','mousedown'].forEach(ev=>document.addEventListener(ev,()=>window.cuddleWake(),{passive:true}));
  setInterval(()=>{
    const now=performance.now();
    if(busy()){if(act){act=null;rest();}return;}
    if(!asleep&&now-lastTouch>30*60*1000){asleep=true;act=null;rest();     // 30 分钟没人理：打瞌睡
      zzz=document.createElement('div');zzz.textContent='💤';
      zzz.style.cssText='position:fixed;left:64%;top:10%;font-size:30px;pointer-events:none;z-index:99;animation:cpDrop 2.4s ease-in-out infinite';
      document.body.appendChild(zzz);}
    if(asleep){const s=Math.sin(now/1000*1.2);face(N({ay:-0.45+0.05*s,az:0.25,eL:0,eR:0,mo:0.08+0.05*s}));return;}
    if(!act&&now>next){act=pick();at=now;}
    if(act){
      const a=ACTS[act],t=(now-at)/1000;
      if(t>a.s){act=null;rest();next=now+25000+Math.random()*35000;return;}
      face(a.f(t));
    }
  },40);
})();

// 显示大小：有的角色在 PSD 里画得小（如鲸鱼娘），按 characters/<角色>/display.json 把整个舞台放大，脚底对齐，不改 PSD。
// 放在 #stage 上而不是画布上，因为画布的 transform 被跳跃、说话等状态占用。
window.cuddleFit=function(f){
  window.cuddleFitData=f||{};
  const st=document.getElementById('stage');if(!st||!f)return;
  const s=+f.scale||1,feet=(f.feet_y==null?1:+f.feet_y),dy=+f.shift_y||0;
  st.style.transformOrigin='50% '+(feet*100)+'%';
  st.style.transform=(s===1&&!dy)?'':'translateY('+(dy*100)+'%) scale('+s+')';
};

