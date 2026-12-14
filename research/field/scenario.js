// This is the scalar CPU implementation of W324 and W334 for offline use.
// Arguments are always in home orientation except the yards to the target.
function predict(state, weights) {
  const {lead:m, seconds:t, offense:s, down:r, distance:u, yard:y,
    homeTimeouts:h, awayTimeouts:a, power:w, venue:v} = state;
  if (![m,t,s,r,u,y,h,a,w,v].every(Number.isFinite) ||
      ![m,t,s,r,u,y,h,a,v].every(Number.isInteger) || Math.abs(s)!==1 ||
      t<1 || t>900 || r<1 || r>4 || u<1 || u>100 || y<1 || y>99 ||
      Math.min(h,a)<0 || Math.max(h,a)>3 || ![-1,0,1].includes(v)) {
    throw new Error('Invalid football state');
  }
  const A=Math.abs(m), sign=Math.sign(m), diff=h-a, D=Math.log1p(u)/2;
  const clock=t*(120/900), scale=Math.sqrt((clock+5)/30), z=m/2/scale;
  const late=Math.sqrt(180/(t+30)), short=Number(t<=120), T=(50-y)/30;
  const score=[Math.max(-6,Math.min(z,6)),Math.tanh(z),sign/scale,sign*(A===6),
    sign*(A===2),sign*(A===4),sign*(clock<=15)];
  const context=score.concat([w/16,w/16*scale,-s/scale,-s,-s*(A<=6),-s*(clock<=25)]);
  const original=context.concat([s*T,s*T*late,s*(y<=35),s*(y<=10),s*(r===1),s*(r===3),
    s*(r===4),s*D,s*D*(r>=3),s*T*(r===4),s*late*(r===4),
    sign*(A===3),sign*(A===7),sign*(A===8),sign*(A>8),sign*(A>3)*late,sign*(A>8)*late,
    s*(m*s>0)*short,s*(m*s>0)*short*(A<=8),s*(m*s<0)*short*(y<=35),s*short*(A<=3),
    diff/2,diff*short/2,diff*late*(A<=8)/2,v*t/900,w*t/7200]);
  const bands=[A===1||A===2,A===3,A>=4&&A<=6,A===7,A===8,A>8];
  const extra=[900,120,60,30].flatMap(q=>bands.map(b=>sign*b*(t<=q)));
  const field=[A===0,...bands].flatMap(b=>[1,short,T,short*T].map(f=>s*b*f));
  const flex=original.concat(extra,field,[s*D*short,s*short*(r>=3),s*short*(r>=3)*D,
    s*short*(r===4)*T,s*short*(A===0)*(y<=35),s*short*(r===4)*D]);
  const b=s===1?a:h, spare=40*Math.max(4-r-b,0)-t, use=s*short*(m*s>0);
  const cover=Number(spare>=0), soft=Math.tanh(spare/40);
  const budget=flex.concat([use*cover,use*soft,use*b/3,use*(r===1),use*(r===4),
    use*cover*(A<=8),use*soft*(A<=8),s*short*(m*s<=0)*b/3,s*short*(m*s<=0)*soft]);
  const inputs={score:score.concat(extra),context,original,flex,budget};
  return Object.fromEntries(Object.entries(inputs).map(([key,x])=>{
    const slopes=weights[key];
    if (x.length!==slopes.length) throw new Error('Invalid model dimensions');
    const q=x.reduce((total,n,i)=>total+n*slopes[i],0);
    return [key,1/(1+Math.exp(-Math.min(30,Math.max(-30,q))))];
  }));
}
