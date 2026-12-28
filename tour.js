const steps = [...document.querySelectorAll('.paths a')]
const zoom = document.querySelector('#zoom')
const play = document.querySelector('#play')
const label = document.querySelector('#where')
const normal = play.textContent
let timer, current = -1
function show(i) {
  current = i
  for(const [j,link] of steps.entries()) link.setAttribute('aria-current',String(i===j))
  zoom.href = zoom.firstElementChild.src = steps[i].href
  label.textContent = (i+1)+' / '+steps.length+'  '+steps[i].textContent; zoom.firstElementChild.alt=steps[i].textContent
}
function stop(){
  clearInterval(timer)
  timer = null
  play.textContent = normal
}
steps.forEach((a,i)=>a.addEventListener('click',e=>{
  if(e.metaKey||e.ctrlKey||e.shiftKey) return
  e.preventDefault()
  stop()
  show(i)
}))
play.hidden = false
play.onclick=()=>{
  if(timer) return stop()
  const next=()=>show((current+1)%steps.length)
  next()
  timer=setInterval(next,4000)
  play.textContent=document.documentElement.lang==='en'?'Pause':'暂停'
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()})

document.querySelectorAll('[data-prefix]').forEach(b=>b.onclick=async()=>{
 const q=b.dataset.prefix+b.closest('article').querySelector('p').textContent
 const name=b.textContent
 try{await navigator.clipboard.writeText(q); b.textContent='✓';setTimeout(()=>b.textContent=name,1400)}
 catch{const box=document.createElement('textarea');box.readOnly=true;box.value=q;b.parentElement.after(box);box.select();box.onblur=()=>box.remove()}
})

for(const [key,dir] of [['prev',-1],['next',1]]){
 const btn=document.getElementById(key)
 btn.hidden=false
 btn.onclick=()=>{stop();show((Math.max(current,dir>0?-1:0)+dir+steps.length)%steps.length)}
}

document.querySelectorAll('.paths article').forEach(article=>{
 const button=document.createElement('button')
 button.className='segment'
 button.textContent=document.documentElement.lang==='en'?'▶ Play this chapter':'▶ 播放本段'
 button.onclick=()=>{
   stop()
   const frames=steps.map((link,i)=>article.contains(link)?i:-1).filter(i=>i>=0)
   let i=0
   show(frames[0])
   play.textContent=document.documentElement.lang==='en'?'Pause':'暂停'
   timer=setInterval(()=>{if(++i===frames.length)stop();else show(frames[i])},3500)
 }
 article.append(button)
})

if(document.body.dataset.package==='source'){
 document.querySelectorAll('a[href^="downloads/"]').forEach(a=>{
  a.href='../CONTRIBUTING.md'
  a.removeAttribute('download')
  a.textContent=document.documentElement.lang==='en'?'Build instructions':'源码构建指南'
 })
}
