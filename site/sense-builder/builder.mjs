import {entry,cap,allocate,pack,rgbaTo565,scene} from './codec.mjs';
const $=id=>document.getElementById(id),start=$('start'),agree=$('agree'),state=$('state'),download=$('download'),progress=$('progress');
let busy=false,lastUrl='';
agree.onchange=()=>start.disabled=busy||!agree.checked;
const hex=a=>Array.from(new Uint8Array(a),b=>b.toString(16).padStart(2,'0')).join('');
const levels=[32,48,64,80,96,128,144,160,192,216,224];
async function get(url,limit){const r=await fetch(url,{credentials:'omit',referrerPolicy:'no-referrer'});if(!r.ok)throw Error('HTTP '+r.status+' '+url);const reader=r.body.getReader(),parts=[];let n=0;try{while(true){const {done,value}=await reader.read();if(done)break;n+=value.length;if(n>limit)throw Error('文件超限');parts.push(value);}}finally{await reader.cancel().catch(()=>{});}const a=new Uint8Array(n);let pos=0;for(const p of parts){a.set(p,pos);pos+=p.length;}return a;}
async function imageFor(data){const blob=new Blob([data],{type:'image/png'});if(typeof createImageBitmap==='function')return await createImageBitmap(blob);const url=URL.createObjectURL(blob);try{const image=new Image();image.src=url;await image.decode();return image;}finally{URL.revokeObjectURL(url);}}
async function group(lock,a,id,ctx){
 const url='https://raw.githubusercontent.com/'+lock.repository+'/'+lock.commit+'/'+(lock.source_root+'/'+a.path).split('/').map(encodeURIComponent).join('/');
 const data=await get(url,a.bytes);const prefix=new TextEncoder().encode('blob '+data.length+'\0'),input=new Uint8Array(prefix.length+data.length);input.set(prefix);input.set(data,prefix.length);
 if(data.length!==a.bytes||hex(await crypto.subtle.digest('SHA-1',input))!==a.git_blob)throw Error('原始素材校验失败：'+a.path);
 const im=await imageFor(data);try{if(!im.width||!im.height||im.width*im.height>16777216)throw Error('原图尺寸异常');
 const base=a.path.startsWith('Weather/weather_')?64:20,limit=cap(id,a.path),max=Math.max(im.width,im.height),sizes=[...new Set([Math.min(base,max),...levels.map(n=>Math.min(n,limit,max)).filter(n=>n>base)])].sort((a,b)=>a-b);
 const entries=[];for(const size of sizes){const scale=size/max,w=Math.max(1,Math.round(im.width*scale)),h=Math.max(1,Math.round(im.height*scale));ctx.canvas.width=w;ctx.canvas.height=h;ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality='high';ctx.drawImage(im,0,0,w,h);entries.push(entry(id,w,h,rgbaTo565(ctx.getImageData(0,0,w,h).data)));}return {id,entries};
 }finally{im.close?.();}
}
start.onclick=async()=>{if(busy||!agree.checked)return;busy=true;start.disabled=true;agree.disabled=true;download.hidden=true;progress.value=0;
 try{const lock=JSON.parse(new TextDecoder().decode(await get('./sense-assets.lock.json',65536)));if(lock.repository!=='artemshuba/htchome'||lock.commit!=='9f8c265cf2ee01626ab0a2139488a81b8052d26f'||lock.assets.length!==120)throw Error('资源锁定清单错误');const groups=[],canvas=document.createElement('canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true});if(!ctx||!crypto.subtle)throw Error('浏览器需要 HTTPS Canvas / Web Crypto');for(let i=0;i<120;i++){state.textContent='读取并转换 '+(i+1)+'/120：'+lock.assets[i].path;groups.push(await group(lock,lock.assets[i],i+1,ctx));progress.value=i+1;}const selected=allocate(groups),bytes=pack(selected),sha=hex(await crypto.subtle.digest('SHA-256',bytes));if(lastUrl)URL.revokeObjectURL(lastUrl);lastUrl=URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}));download.href=lastUrl;download.hidden=false;state.textContent='生成成功：'+bytes.length+' 字节，120 项资源\n场景缓存 '+scene(selected)+' 字节\nSHA256 '+sha;}catch(e){state.textContent='生成失败：'+e.message+'。没有更改 G3 设备。';}finally{busy=false;agree.disabled=false;start.disabled=!agree.checked;}};
