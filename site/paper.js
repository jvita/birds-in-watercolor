// The paper's grain: a small random texture, drawn once, under the notebook page (style.css .sheet i) and the journal's calendar.
{
const g=document.createElement('canvas');g.width=g.height=256;const gx=g.getContext('2d'),id=gx.createImageData(256,256);
for(let i=0;i<id.data.length;i+=4){const v=200+Math.random()*55;id.data[i]=v;id.data[i+1]=v*.96;id.data[i+2]=v*.88;id.data[i+3]=Math.random()*26}
gx.putImageData(id,0,0);document.documentElement.style.setProperty('--grain',`url(${g.toDataURL()})`);
}
