// Drawing kit: sixteen jointed cut-out people, places, weather, fire. Everything is a pure function of time.
const W=1920,H=1080,cv=document.getElementById('c'),g=cv.getContext('2d');cv.width=W;cv.height=H;
const cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),e=(t,a,b)=>{const u=cl((t-a)/(b-a));return u*u*(3-2*u)},L=(a,b,u)=>a+(b-a)*u,S=Math.sin,PI=Math.PI;
const rnd=s=>{let a=s*7919+13;return()=>{a=(a*1103515245+12345)&0x7fffffff;return a/0x7fffffff}};
const hx=c=>[1,3,5].map(i=>parseInt(c.substr(i,2),16)),mixc=(a,b,u)=>{a=hx(a);b=hx(b);return '#'+a.map((v,i)=>Math.round(L(v,b[i],u)).toString(16).padStart(2,'0')).join('')};
let amb=[1,1,1],rim='rgba(255,230,180,.35)',rimd=[2,-2],T=0,CAP=null,HEAD={};
const C=c=>{const v=hx(c);return `rgb(${v.map((x,i)=>Math.min(255,x*amb[i])|0)})`};
const N={ // skin, hair, style, cloth, height, width
Hesh:['#b98a63','#f1ece0','bun','#cfc0a2',.9,.9],Kip:['#a86b43','#2b1a12','messy','#5c7486',1,.95],Tikka:['#8a5333','#1d120d','pony','#d9652f',.95,.88],Oma:['#c08a5c','#4a2c1a','bob','#c08b33',.93,1.12],
Dom:['#7b4a2e','#1a100c','short','#8c5a3c',1.07,1.38],Ila:['#9b623d','#2a1810','bun','#93321f',1.08,.95],Tor:['#a9714a','#3a2215','short','#5a4130',1.05,1.48],Hum:['#8f5a38','#3b2416','bob','#d9c08a',.98,.95],
Bea:['#c4946a','#5b3a20','curly','#c99f4e',.92,.84],Ha:['#b07a4e','#120b09','long','#b34a2a',.98,.93],Nose:['#955f3c','#23150e','short','#6d2f22',1.03,1.1],Pell:['#cda079','#8a6238','messy','#7c8a78',1.03,.86],
Nell:['#c99266','#8c4522','bob','#a4713c',.88,1.1],Sen:['#8d5b3b','#8d8880','long','#77685a',.97,.95],Aya:['#a87148','#2c1a11','long','#caa77d',.97,.8],Thorn:['#7a4d31','#1c110c','pony','#47594d',1.1,.92]};
const sit={hip:[0,13],l:-.02,h:.05,a:[[30,34],[36,30]],f:[[40,2],[48,2]]},stand={hip:[0,82],l:0,h:0,a:[[-10,60],[14,60]],f:[[-8,0],[8,0]]},kneel={hip:[0,40],l:.12,h:.15,a:[[26,46],[32,42]],f:[[-36,4],[-30,2]]},
slump={hip:[0,12],l:.32,h:.5,a:[[34,12],[40,10]],f:[[44,2],[52,2]]},lieP={hip:[0,82],l:0,h:0,a:[[10,72],[12,66]],f:[[-3,2],[4,2]]};
const walk=(t,k=1)=>{const p=t*6.2*k;return{hip:[0,80+Math.abs(S(p))*2.5],l:.05,h:0,a:[[-20*S(p)+3,58],[20*S(p)+3,58]],f:[[24*S(p),Math.max(0,Math.cos(p))*9],[-24*S(p),Math.max(0,-Math.cos(p))*9]]}};
const run=(t,k=1)=>{const p=t*12*k;return{hip:[0,78+Math.abs(S(p))*7],l:.28,h:-.15,a:[[-30*S(p)+14,76],[30*S(p)+14,76]],f:[[40*S(p),Math.max(0,Math.cos(p))*28],[-40*S(p),Math.max(0,-Math.cos(p))*28]]}};
const lp=(a,b,u)=>({hip:a.hip.map((v,i)=>L(v,b.hip[i],u)),l:L(a.l,b.l,u),h:L(a.h,b.h,u),a:a.a.map((q,j)=>q.map((v,i)=>L(v,b.a[j][i],u))),f:a.f.map((q,j)=>q.map((v,i)=>L(v,b.f[j][i],u)))});
const pose=(p,o)=>({...p,...o});
function ik(a,b,l1,l2,side){let dx=b[0]-a[0],dy=b[1]-a[1],d=Math.hypot(dx,dy)||1,m=l1+l2-.5;if(d>m){b=[a[0]+dx/d*m,a[1]+dy/d*m];dx=b[0]-a[0];dy=b[1]-a[1];d=m}const q=(l1*l1-l2*l2+d*d)/(2*d),h=Math.sqrt(Math.max(0,l1*l1-q*q))*side;return[[a[0]+dx/d*q-dy/d*h,a[1]+dy/d*q+dx/d*h],b]}
const seg=(p,w,c)=>{g.strokeStyle=c;g.lineWidth=w;g.lineCap=g.lineJoin='round';g.beginPath();p.forEach((q,i)=>i?g.lineTo(...q):g.moveTo(...q));g.stroke()};
const poly=(p,c)=>{g.fillStyle=c;g.beginPath();p.forEach((q,i)=>i?g.lineTo(...q):g.moveTo(...q));g.closePath();g.fill()};
const blob=(p,c)=>{g.fillStyle=c;g.beginPath();const n=p.length,m=(a,b)=>[(a[0]+b[0])/2,(a[1]+b[1])/2];g.moveTo(...m(p[n-1],p[0]));p.forEach((q,i)=>g.quadraticCurveTo(...q,...m(q,p[(i+1)%n])));g.fill()};
const el=(x,y,a,b,c,r=0)=>{g.fillStyle=c;g.beginPath();g.ellipse(x,y,a,b,r,0,7);g.fill()};
// fig(name, x, groundY, scale, pose, {d facing, rot, hw world hand targets, shut eyes, food in hand, hide, head turn, dead})
function fig(n,x,y,s,p,o={}){const[skin,hair,style,cloth,ht,w]=N[n],k=s*ht,d=o.d||1,rot=o.rot||0,talk=CAP&&CAP.who==n&&!CAP.th,br=o.dead?0:S(T*1.7+n.length*2+n.charCodeAt(0))*.6;
g.save();g.translate(x,y);g.rotate(rot);g.scale(d*k,-k);g.shadowColor=rim;g.shadowOffsetX=rimd[0]*s;g.shadowOffsetY=rimd[1]*s;
const inv=q=>{let X=q[0]-x,Y=q[1]-y,c=Math.cos(-rot),z=S(-rot);return[(X*c-Y*z)/(d*k),-(X*z+Y*c)/k]};
const sk=C(o.dead?mixc(skin,'#8d8a86',.45):skin),cc=C(cloth),cd=C(mixc(cloth,'#1c100c',.28)),hc=C(hair),old=n=='Hesh'?.16:0,l=p.l+old*(rot?0:1),hip=[p.hip[0],p.hip[1]+(p.hip[1]>60?0:0)],up=[S(l),Math.cos(l)],rt=[up[1],-up[0]],at=(a,b)=>[hip[0]+up[0]*a+rt[0]*b,hip[1]+up[1]*a+rt[1]*b+br*(a/50)];
const hands=[0,1].map(i=>o.hw&&o.hw[i]?inv(o.hw[i]):p.a[i]);
const arm=(i,c)=>{const sh=at(43,i?1:-1),[el_,h]=ik(sh,hands[i],31,31,o.eb&&o.eb[i]||-1);seg([sh,el_,h],8.2,c);el(h[0],h[1],5,5,c);if(o.food&&i==1)el(h[0]+3,h[1]+5,5.5,5,C('#d8502c'));if(o.burn||n=='Aya'&&i)el((el_[0]+h[0])/2,(el_[1]+h[1])/2,5,2.6,C('#7d2f22'),.4)};
const leg=(i,c,cl_)=>{const[kn,f]=ik(hip,p.f[i],41,42,1);seg([hip,kn,f],10.5,c);seg([f,[f[0]+(rot?3:9),f[1]+(rot?6:0)]],7.5,c);seg([hip,[L(hip[0],kn[0],.62),L(hip[1],kn[1],.62)]],19*Math.min(1.25,w),cl_)};
const dk=C(mixc(skin,'#1c100c',.22));if(o.back!==0)arm(0,dk);leg(0,dk,cd);leg(1,sk,cc);
blob([at(-6,-13*w),at(20,-13*w),at(47,-10*w),at(52,0),at(47,10*w),at(22,12*w),at(-6,14*w)],cc);seg([at(44,-7*w),at(50,0),at(43,8*w)],4,cd);
if(o.hide){blob([at(56,-10),at(40,-26),at(-4,-30),at(-10,-6),at(18,2),at(48,12)],C('#7a4a2a'));}
const ha=l*.45-(p.h+old*.5),hc0=at(52,2),hd=[hc0[0]+S(l*.6+p.h*.5)*18+2,hc0[1]+Math.cos(l*.6+p.h*.5)*18];seg([at(48,0),hd],8.5,dk);
g.save();g.translate(...hd);g.rotate(-(p.h+l*.5+old));const m=g.getTransform();HEAD[n]=[m.e,m.f,s*ht];
if(style=='long')blob([[4,17],[-14,16],[-20,0],[-19+S(T*1.3)*1.5,-34],[-9,-40],[-4,-14]],hc);if(style=='pony'){seg([[-10,10],[-22,6],[-26+S(T*(p.l>.2?12:1.6))*4,-10]],8,hc)}
el(0,0,14.5,16.5,sk);blob([[12,3],[19-(n=='Nose'?1:0),-3],[n=='Nose'?18:15,-6],[10,-7]],sk);
g.shadowColor='transparent';if(n=='Tor')blob([[13,-5],[15,-13],[6,-25],[-7,-20],[-9,-4],[0,-9]],hc);if(n=='Dom')blob([[12,-8],[8,-17],[-6,-15],[-8,-6],[2,-11]],C(mixc(skin,hair,.45)));
g.shadowColor='transparent';el(-3,-1,2.6,4,dk);const bl=(T*.9+n.charCodeAt(1)*.37)%3.7<.13;
if(o.shut||o.dead||bl)seg([[4.5,1.5],[7.5,.4],[10.5,1.6]],1.2,C('#2a1610'));else{el(7.8,2,3.3,2.5,C('#f7ead2'));el(8.8+(o.look||0),2+(o.lookY||0),1.75,2,C(n=='Pell'?'#6f93a0':'#24120c'))}
seg([[4,7+(o.sad?-1:0)],[11,7+(o.sad?2:.4)]],1.6,C(mixc(hair,'#2a1610',.4)));
if(talk||o.sing){const op=o.sing?2.6:1+Math.abs(S(T*13)+S(T*7.3))*1.4;el(9,-8.5,2.7,op,C('#4a1510'))}else seg([[6,-8.6-(o.sad?1:0)],[9,o.smile?-10:-8.8],[12,o.smile?-7.8:-8.6-(o.sad?1.2:0)]],1.3,C('#5c2318'));
if(n=='Ila')seg([[8.5,10],[6.5,4.5]],1,C('#e0b190'));if(n=='Nell')[[4,-3],[7,-4],[10,-3],[5.5,-5.5],[2,-4.5]].forEach(q=>el(q[0],q[1],.7,.7,C('#8a4a26')));if(n=='Hesh'){[[3,-3],[4,-5]].forEach(q=>seg([q,[q[0]+4,q[1]-1]],.6,dk));seg([[2,11],[10,11]],.6,dk)}
if(o.tear)el(8,-2-((T*7)%9),1.1,1.7,'rgba(220,235,245,.85)');
g.shadowColor=rim;const cap=[[12,9],[11,17],[0,21],[-13,17],[-17,3],[-13,-9],[-8,-6],[-6,6],[4,10]];
if(style=='curly'){[[9,13],[1,17],[-7,15],[-13,8],[-14,-1],[-10,-7]].forEach(q=>el(q[0],q[1],6.5,6.5,hc))}else{blob(cap,hc);if(style=='bun')el(-14,12,7,7,hc);if(style=='bob')blob([[-6,14],[-18,8],[-19,-12],[-9,-17],[-5,-4]],hc);if(style=='messy')poly([[12,9],[15,17],[8,16],[7,24],[0,18],[-5,25],[-8,17],[-16,19],[-14,11],[-20,8],[-13,2]],hc);if(n=='Sen')seg([[8,14],[-6,17],[-15,4]],2.2,C('#d9d4c8'))}
g.restore();if(o.arm!==0)arm(1,sk);g.restore()}
const lie=(n,x,y,s,o={})=>fig(n,x,y-13*s,s,o.p||lieP,{rot:-PI/2*(o.d||1),shut:1,...o});
// places
const sky=(a,b,c,h=H)=>{const q=g.createLinearGradient(0,0,0,h);q.addColorStop(0,a);q.addColorStop(.6,b);q.addColorStop(1,c);g.fillStyle=q;g.fillRect(-W,-H,W*3,H*3)};
const glow=(x,y,r,c,a=1)=>{const q=g.createRadialGradient(x,y,0,x,y,r);q.addColorStop(0,c);q.addColorStop(1,'rgba(0,0,0,0)');g.save();g.globalCompositeOperation='screen';g.globalAlpha=a;g.fillStyle=q;g.fillRect(x-r,y-r,2*r,2*r);g.restore()};
const STAR=(()=>{const r=rnd(5);return Array.from({length:900},()=>[r()*W*1.5-W*.25,r()*820-120,Math.pow(r(),4)*2.6+.7,r()*7])})();
const stars=(a,n=900)=>{for(let i=0;i<n;i++){const q=STAR[i];g.globalAlpha=a*(.55+.45*S(T*1.6+q[3]));el(q[0],q[1],q[2],q[2],i%7?'#fff3dc':'#ffc98a')}g.globalAlpha=1};
const ridge=(y,a,f,seed,c)=>{g.fillStyle=c;g.beginPath();g.moveTo(-600,H+600);for(let x=-600;x<=W+600;x+=24)g.lineTo(x,y+S(x*f+seed)*a+S(x*f*2.7+seed*3)*a*.4+S(x*f*7+seed)*a*.09);g.lineTo(W+600,H+600);g.fill()};
const grass=(y,h,c,seed,step=11)=>{const r=rnd(seed);g.strokeStyle=c;g.lineCap='round';g.lineWidth=3.2;g.beginPath();for(let x=-300;x<W+300;x+=step){const k=h*(.55+r()*.7),X=x+r()*step,Y=y+r()*16,b=S(T*1.3+X*.006)*k*.2+(r()-.5)*k*.25;g.moveTo(X,Y);g.quadraticCurveTo(X+b*.3,Y-k*.6,X+b,Y-k)}g.stroke()};
const tree=(x,y,h,c,lc,seed)=>{const r=rnd(seed),w=h*.055;blob([[x-w,y+8],[x-w*.6,y-h*.4],[x-w*.5,y-h*.8],[x+w*.5,y-h*.8],[x+w*.7,y-h*.4],[x+w*1.2,y+8]],c);for(let i=0;i<9;i++)el(x+(r()-.5)*h*.6+S(T*.7+i)*3,y-h*(.72+r()*.38),h*(.12+r()*.08),h*(.09+r()*.06),i%2?lc:mixc2(lc))};
const mixc2=c=>c[0]=='#'?mixc(c,'#000000',.14):c;
const rock=(x,y,w,h,c,seed)=>{const r=rnd(seed),p=[];for(let i=0;i<9;i++){const a=PI+i/8*PI;p.push([x+Math.cos(a)*w*(.85+r()*.25),y+S(a)*h*(.85+r()*.25)])}p.push([x+w,y+12],[x-w,y+12]);blob(p,c)};
const water=(y0,y1,a,b,hi)=>{const q=g.createLinearGradient(0,y0,0,y1);q.addColorStop(0,a);q.addColorStop(1,b);g.fillStyle=q;g.fillRect(-600,y0,W+1200,y1-y0);const r=rnd(9);g.strokeStyle=hi;for(let i=0;i<70;i++){const y=y0+6+Math.pow(r(),1.5)*(y1-y0-10),k=(y-y0)/(y1-y0),x=((r()*2600+T*(26+60*k))%2600)-340,l=30+90*k;g.lineWidth=1.5+k*3;g.globalAlpha=.25+.35*S(T+i)**2;g.beginPath();g.moveTo(x,y);g.quadraticCurveTo(x+l/2,y-3*k-2,x+l,y);g.stroke()}g.globalAlpha=1};
const fire=(x,y,s,k=1)=>{const f=1+.12*S(T*11)+.08*S(T*17.3);glow(x,y-30*s,430*s*f*k,'rgba(255,120,30,.55)',.8*k);for(let i=-2;i<=2;i++)seg([[x-34*s+i*4,y+i*2],[x+34*s-i*7,y-6*s+i*3]],9*s,'#2a1610');[['#c93a12',1],['#ef7a1c',.72],['#ffc64a',.42]].forEach(([c,q],j)=>{const h=(86+16*S(T*9+j*2)+9*S(T*14.7+j))*s*q*k,w=30*s*q*Math.sqrt(k),b=S(T*6+j)*8*s;blob([[x-w,y],[x-w*1.1,y-h*.4],[x+b-3,y-h*1.25],[x+w*1.1,y-h*.38],[x+w,y],[x,y+5]],c)});for(let i=0;i<14;i++){const u=(T*.45+i*.137)%1;g.globalAlpha=(1-u)*k;el(x+S(i*9+T*2)*32*s*(.4+u),y-60*s-u*260*s,2.6*s,2.6*s,'#ffb84a')}g.globalAlpha=1};
const rain=(a=.5)=>{const r=rnd(3);g.strokeStyle=`rgba(190,205,225,${a})`;g.lineWidth=2;g.beginPath();for(let i=0;i<260;i++){const x=r()*2300-100,y=((r()*1300+T*1900*(.8+r()*.4))%1300)-120;g.moveTo(x,y);g.lineTo(x-12,y+46)}g.stroke()};
const bird=(x,y,s,d=1,t=T,down=0)=>{g.save();g.translate(x,y);g.scale(d*s,s);const c=C('#fff6e6');blob([[-30,2],[-10,-13],[16,-9],[20,4],[0,14],[-22,11]],c);blob([[-26,0],[-46,-8],[-28,8]],c);g.strokeStyle=c;g.lineWidth=7;g.lineCap='round';g.beginPath();g.moveTo(12,-3);g.bezierCurveTo(30,-8,14,-30,26,-38+down);g.stroke();el(28,-40+down,6,5,c);poly([[33,-41+down],[43,-37+down],[32,-36+down]],C('#e08a2c'));el(29,-41+down,1.2,1.2,'#24120c');g.restore()};
const cam=(x,y,z)=>{g.translate(W/2,H/2-48);g.scale(z,z);g.translate(-x,-y)};
const cave=(inner,fl,outTop,outBot,mx=1500)=>{g.fillStyle=outTop;g.fillRect(-300,-300,W+600,H+600);g.save();g.beginPath();g.rect(mx-330,130,700,760);g.clip();sky(outTop,outTop,outBot,820);if(g.starry)stars(.8,900);g.restore();g.fillStyle=inner;g.beginPath();g.rect(-400,-400,W+800,H+800);g.moveTo(mx-250,850);g.bezierCurveTo(mx-300,560,mx-190,300,mx-20,265);g.bezierCurveTo(mx+170,240,mx+290,480,mx+262,850);g.closePath();g.fill('evenodd');const r=rnd(21);for(let i=0;i<26;i++){g.globalAlpha=.16;const X=r()*W,Y=r()*700;if(Math.abs(X-mx)>330)el(X,Y,60+r()*130,24+r()*50,i%2?'#000':fl,r()-.5)}g.globalAlpha=1;ridge(845,10,.006,2,fl)};
// paper grain, vignette
const GR=document.createElement('canvas');GR.width=W;GR.height=H;{const q=GR.getContext('2d'),r=rnd(77),im=q.createImageData(W,H);let a=1;for(let i=0;i<im.data.length;i+=4){a=(a*16807)%2147483647;const v=a%255;im.data[i]=im.data[i+1]=im.data[i+2]=v;im.data[i+3]=5}q.putImageData(im,0,0);for(let i=0;i<90;i++){q.fillStyle=`rgba(${i%2?'255,240,210':'20,8,4'},.012)`;q.beginPath();q.ellipse(r()*W,r()*H,60+r()*260,30+r()*120,r()*3,0,7);q.fill()}const v=q.createRadialGradient(W/2,H*.46,H*.5,W/2,H*.5,W*.64);v.addColorStop(0,'rgba(0,0,0,0)');v.addColorStop(1,'rgba(12,4,2,.42)');q.fillStyle=v;q.fillRect(0,0,W,H)}
function wrap(t,w){const o=[];let l='';for(const x of t.split(' ')){const q=l?l+' '+x:x;if(g.measureText(q).width>w&&l){o.push(l);l=x}else l=q}o.push(l);return o}
function wrapB(t,w){const n=wrap(t,w).length;let k=w;if(n>1)while(k>400&&wrap(t,k-20).length==n)k-=20;return wrap(t,k)}
