  const groups = [[18,21],[22,25],[26,29],[30,32],[33,35],[36,38],...Array.from({length:14},(_,i)=>[39+i*4,42+i*4]),[95,100]];
export function bandFits(min:number,max:number,age:number){
  return groups.some(([lo,hi])=>min<=lo && age>=lo && age<=hi && hi<=max);
}
// Mirrors app.domain.AGE_BANDS. The server enforces this even for older clients.
export function ageHint(min:number,max:number) {
  const fits = groups.filter(([lo,hi])=>lo>=min && hi<=max);
  if (!fits.length) return "No full age band fits. Widen your limits to see mutual matches.";
  return "For privacy, we match only full age bands inside your limits. Your current match range is "+fits[0][0]+"–"+fits[fits.length-1][1]+".";
}
