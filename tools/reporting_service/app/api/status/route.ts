import {status,fail} from '../../../lib/service';
export async function GET(){try{return Response.json(await status(),{headers:{'Cache-Control':'no-store'}})}catch(e){return fail(e,401)}}
