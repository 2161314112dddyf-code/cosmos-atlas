/** Local sky ellipse on a north-up/east-left equatorial TAN projection. */
export interface AngularMeasurement {
  ra:number; dec:number; major_arcsec:number; ratio:number; pa:number; survey:string;
}
interface TangentPlane {ra:number; dec:number; cx:number; cy:number; scalePxPerRad:number}
const degree=Math.PI/180;

export const uncertainPA=(g:AngularMeasurement)=>g.survey==='2MASS' && g.pa===90 && g.ratio<1;

export function projectOutline(g:AngularMeasurement,frame:TangentPlane) {
  const lat=g.dec*degree, lat0=frame.dec*degree, dlon=(g.ra-frame.ra)*degree;
  const sl=Math.sin(lat),cl=Math.cos(lat),s0=Math.sin(lat0),c0=Math.cos(lat0);
  const sd=Math.sin(dlon),cd=Math.cos(dlon);
  const east=cl*sd, north=sl*c0-cl*s0*cd, depth=sl*s0+cl*c0*cd;
  const scale=frame.scalePxPerRad;
  const x=frame.cx-scale*east/depth, y=frame.cy-scale*north/depth;
  // Quotient rule gives the image-plane displacement of the two local sky axes.
  const derivative=(e:number,n:number,z:number)=>[
    -scale*(e*depth-east*z)/(depth*depth),-scale*(n*depth-north*z)/(depth*depth),
  ];
  const E=derivative(cd,s0*sd,-c0*sd);
  const N=derivative(-sl*sd,cl*c0+sl*s0*cd,cl*s0-sl*c0*cd);
  const angle=g.pa*degree, major=Math.tan(g.major_arcsec*degree/7200);
  const minor=uncertainPA(g)?major:major*g.ratio;
  const A=N.map((v,i)=>major*(v*Math.cos(angle)+E[i]*Math.sin(angle)));
  const B=E.map((v,i)=>minor*(v*Math.cos(angle)-N[i]*Math.sin(angle)));
  return {x,y,size:Math.hypot(...A),transform:'matrix('+[...A,...B,x,y].join(' ')+')'};
}
