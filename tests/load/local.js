import http from 'k6/http'
import {check} from 'k6'
export const options={scenarios:{batch:{executor:'per-vu-iterations',vus:Number(__ENV.USERS||10),iterations:2}},thresholds:{checks:['rate==1']}}
export default function(){
 const write=__ENV.MODE==='write'||(__ENV.MODE!=='read'&&__ITER===0)
 const headers={Authorization:'Bearer '+__ENV.TOKEN,'Content-Type':'application/json','Idempotency-Key':'load-'+__ENV.RUN+'-'+__VU+'-'+__ITER}
 const base='http://127.0.0.1:18112/api/v1/grievances'
 const res=write?http.post(base,JSON.stringify({text:"Synthetic road damage by market"}),{headers}):http.get(base+'/me',{headers})
 check(res,{'expected status':r=>r.status===(write?201:200)})
}
