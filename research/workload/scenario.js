// Same scaling equations as ExposureBridge. Display inputs use units of 1e-10.
const clamp = (x, low, high) => Math.max(low,Math.min(high,x));
const mean = p => p.reduce((s,v,i)=>s+i*v,0);
const tail = (p,k) => p.slice(k).reduce((s,v)=>s+v,0);
const mix = (a,b,w) => a.map((v,i)=>v*(1-w)+w*b[i]);
function couple(work, mass, seen, unit){
  const implied = mean(work);
  const rest = mass.map((_,i)=>Math.max(i-seen,0));
  const center = rest.reduce((s,k,i)=>s+k*mass[i],0);
  const kernel = work.map((_,i)=>{
    const a=clamp(Math.log((i+.5)/(implied+.5)),-3,3);
    return rest.map(k=>Math.exp(a*clamp((k-center)/unit,-10,10)));
  });
  let scale = mass.slice();
  for(let step=0;step<1000;step++){
    const rows=kernel.map(row=>row.reduce((s,w,j)=>s+w*scale[j],0));
    const totals=mass.map((_,j)=>kernel.reduce((s,v,i)=>s+v[j]*work[i]/rows[i],0));
    if(mass.every((v,j)=>Math.abs(totals[j]*scale[j]-v)<1e-12)){
      return kernel.map((row,i)=>row.map((w,j)=>.98*w*scale[j]/rows[i]+.02*mass[j]));
    }
    scale=mass.map((v,j)=>v/totals[j]);
  }
  throw Error('Workload distribution did not converge');
}
function scenario(work,law,mode,minutes,out){
  const {seen,mass,conditional}=law;
  let p=mass;
  if(mode==='fixed')p=conditional[minutes];
  if(mode==='limit'){
    const sum=work.slice(0,minutes+1).reduce((a,b)=>a+b,0);
    p=mass.map((_,j)=>work.slice(0,minutes+1).reduce((s,v,i)=>s+v*conditional[i][j],0)/sum);
  }
  return mix(p,mass.map((_,k)=>Number(k===seen)),out);
}
