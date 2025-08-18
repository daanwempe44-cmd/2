function esc(s){return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
function el(id){ return document.getElementById(id); }
async function api(path, method='GET', body){ 
  const res = await fetch(path, {method, headers:{'Content-Type':'application/json'}, body: body?JSON.stringify(body):undefined});
  if(!res.ok) throw new Error(await res.text()); return res.json();
}
function addFeedbackUI(container, ctx){
  const div=document.createElement('div'); div.className='feedback';
  div.innerHTML=`<span>Feedback:</span><button>👍</button><button>👎</button><button>Comment</button>`;
  const [up,down,comment]=div.querySelectorAll('button');
  up.onclick=()=>api('/feedback','POST',{context:ctx,type:'thumbs',value:'up'}).catch(()=>{});
  down.onclick=()=>api('/feedback','POST',{context:ctx,type:'thumbs',value:'down'}).catch(()=>{});
  comment.onclick=()=>{const t=prompt('Your comment'); if(t){ api('/feedback','POST',{context:ctx,type:'comment',text:t}); }};
  container.appendChild(div);
}
async function runSim(){
  const type = document.getElementById('sim-type').value;
  const param = document.getElementById('sim-param').value;
  const data = await api('/simulate','POST',{type, param});
  document.getElementById('sim-out').textContent = JSON.stringify(data, null, 2);
}
async function loadProjects(){
  const d = await api('/projects'); const root = document.getElementById('proj-list'); if(!root) return;
  root.innerHTML=''; (d.items||[]).slice(-50).reverse().forEach(p=>{
    const div=document.createElement('div'); div.className='alert';
    div.innerHTML=`<strong>${esc(p.title||'Untitled')}</strong><div>${esc(p.desc||'')}</div><small>${esc(p.ts||'')}</small>`;
    root.appendChild(div);
  });
}
async function addProject(){
  const title = prompt('Project title'); if(!title) return;
  const desc = prompt('Note/description')||'';
  await api('/projects','POST',{title,desc}); loadProjects();
}
document.addEventListener('DOMContentLoaded', ()=>{
  document.getElementById('sim-run').addEventListener('click', runSim);
  document.getElementById('proj-add').addEventListener('click', addProject);
  loadProjects().catch(()=>{});
});