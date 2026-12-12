// Isolated Fetch pilot. Production server.js is unchanged. No Sites identity
// header is trusted, no write tools are exposed, and default wiring is closed.
import { GitHubCatalogue } from '../hosted/src/github.mjs';
import { getCoverageKpis, coverageKpiSchema, coverageKpiDescription } from '../hosted/src/coverage-kpis.mjs';
import { REPOSITORY, ServiceError, readJson } from '../hosted/src/common.mjs';
import { atlasIndexBase, atlasIndexStatusDescription, getIndexPublication } from './index-publication.ts';
import { EntryError } from '../../scripts/catalogue-entries.mjs';

const graphUrl = 'https://castlemilk.github.io/startup-atlas/data/graph.json';
const mainUrl = 'https://api.github.com/repos/' + REPOSITORY + '/git/ref/heads/main';
const schema = (properties: Record<string, unknown>, required: string[] = []) =>
  ({type:'object', properties, required, additionalProperties:false});
const read = {readOnlyHint:true, destructiveHint:false, idempotentHint:true, openWorldHint:true};
const tools = [
  {name:'atlas_search_graph', description:'Search the published Atlas graph with revision-aware pagination.',
    inputSchema:schema({query:{type:'string',maxLength:200},limit:{type:'integer',minimum:1,maximum:100},cursor:{type:'string',maxLength:128}}),annotations:read},
  {name:'atlas_get_startup',description:'Read a startup and cited relationships from the published graph.',
    inputSchema:schema({id:{type:'string',pattern:'^startup:[a-z0-9]+(?:-[a-z0-9]+)*$',maxLength:200}},['id']),annotations:read},
  {name:'atlas_get_coverage_kpis',description:coverageKpiDescription,inputSchema:coverageKpiSchema,annotations:read},
  {name:'atlas_get_index_publication',description:atlasIndexStatusDescription,inputSchema:schema({}),annotations:read}
] as const;
type Options = {
  // Must be wired to the existing verified Google OAuth policy. Header-only
  // identity or a candidate-issued token is not an acceptable implementation.
  authenticate: (request: Request) => Promise<boolean>;
  fetcher: typeof fetch;
  githubReadToken?: string;
  origin: string;
};
function json(body: unknown, status = 200) {
  return Response.json(body,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
}
async function readBody(request: Request) {
  const reader=request.body?.getReader();
  if (!reader) throw new ServiceError('INVALID_REQUEST','Expected a request body.',400);
  const chunks: Uint8Array[]=[];
  let length=0, timer: ReturnType<typeof setTimeout> | undefined;
  const expiry=new Promise<never>((_,reject)=>{timer=setTimeout(()=>reject(new ServiceError('BODY_TIMEOUT','Request body timed out.',408)),5000);});
  try {
    while(true) {
      const {done,value}=await Promise.race([reader.read(),expiry]);
      if (done) break;
      length+=value.byteLength;
      if(length>16384) throw new ServiceError('BODY_TOO_LARGE','Request body exceeds the pilot limit.',413);
      chunks.push(value);
    }
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } finally { clearTimeout(timer); void reader.cancel().catch(()=>{}); }
}
export function createReadHandler({authenticate,fetcher,githubReadToken,origin}: Options) {
  if (typeof authenticate!=='function' || typeof fetcher!=='function' ||
      !origin.startsWith('https://') || new URL(origin).origin!==origin) throw new Error('Pilot auth, fetch, and HTTPS origin must be configured');
  // These are the only upstream calls shared methods can make through the
  // pilot. No arbitrary origin/method switch and no authorization to Pages.
  const restrictedFetch = async (url: string | URL | Request, init: RequestInit = {}) => {
    const allowedIndexRead = typeof url==='string' && url.startsWith(atlasIndexBase) &&
      /^(?:latest\.json|v1\/[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}\/manifest\.json)$/.test(url.slice(atlasIndexBase.length));
    if ((url!==mainUrl && url!==graphUrl && !allowedIndexRead) || (init.method ?? 'GET')!=='GET') throw new Error('Unapproved pilot upstream');
    const headers=new Headers(init.headers);
    headers.delete('Authorization');
    if (url===mainUrl && githubReadToken) headers.set('Authorization','Bearer '+githubReadToken);
    return fetcher(url,{...init,headers,method:'GET',redirect:'manual'});
  };
  const getMainRevision = async () => {
    const response = await restrictedFetch(mainUrl,{headers:{Accept:'application/json','Cache-Control':'no-cache'},signal:AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error('Repository revision unavailable');
    return (await readJson(response,16384))?.object?.sha;
  };
  class PublishedCatalogue extends GitHubCatalogue {
    async graphSnapshot() {
      const snapshot=await super.graphSnapshot();
      if (!/^[a-f0-9]{40}$/.test(snapshot.head ?? ''))
        throw new ServiceError('UPSTREAM_UNAVAILABLE','The repository revision could not be confirmed.',503);
      return snapshot;
    }
  }
  const catalogue=new PublishedCatalogue('',{fetcher:restrictedFetch});
  return async function fetch(request: Request) {
    const url=new URL(request.url);
    if(url.origin!==origin || (request.headers.has('Origin') && request.headers.get('Origin')!==origin))
      return json({error:'forbidden_origin'},403);
    if(url.pathname!=='/mcp' || url.search) return json({error:'not_found'},404);
    if(request.method!=='POST') return json({error:'method_not_allowed'},405);
    try {
      if(await authenticate(request)!==true) return json({error:'sign_in_required'},401);
    } catch { return json({error:'auth_unavailable'},503); }
    if(request.headers.get('Content-Type')?.split(';',1)[0]?.trim().toLowerCase()!=='application/json')
      return json({error:'unsupported_media_type'},415);
    let body;
    try {body=await readBody(request);}
    catch(error){return error instanceof ServiceError?json({error:error.code},error.status):json({jsonrpc:'2.0',id:null,error:{code:-32700,message:'Invalid JSON'}},400);}
    if(!body || Array.isArray(body) || body.jsonrpc!=='2.0' || typeof body.method!=='string' ||
        Object.hasOwn(body,'id') && !(body.id===null || typeof body.id==='string' || Number.isSafeInteger(body.id)))
      return json({jsonrpc:'2.0',id:null,error:{code:-32600,message:'Invalid request'}},400);
    if(!Object.hasOwn(body,'id')) return new Response(null,{status:202});
    const reply = (result: unknown) => json({jsonrpc:'2.0',id:body.id,result});
    if(body.method==='initialize') {
      const versions=['2026-07-28','2025-06-18','2025-03-26'];
      const protocolVersion=versions.includes(body.params?.protocolVersion)?body.params.protocolVersion:versions[0];
      return reply({protocolVersion,capabilities:{tools:{}},serverInfo:{name:'startup-atlas-deephost-pilot',version:'0.1.0'}});
    }
    if(body.method==='tools/list') return reply({tools});
    if(body.method==='ping') return reply({});
    if(body.method!=='tools/call') return json({jsonrpc:'2.0',id:body.id,error:{code:-32601,message:'Unknown method'}});
    const tool=tools.find(t=>t.name===body.params?.name);
    const errorReply=(code: string, message: string)=>reply({isError:true,content:[{type:'text',text:JSON.stringify({code,message})}]});
    if(!tool) return errorReply('UNAVAILABLE_TOOL','The pilot allows only its published-graph read tools.');
    const args=body.params?.arguments ?? {};
    if(!args || typeof args!=='object' || Array.isArray(args) || Object.keys(args).some(key=>!Object.hasOwn(tool.inputSchema.properties,key)))
      return errorReply('VALIDATION_ERROR','Unexpected tool arguments.');
    try {
      const result=tool.name==='atlas_search_graph'?await catalogue.searchGraph(args.query,args.limit,args.cursor):
        tool.name==='atlas_get_startup'?await catalogue.getStartup(args.id):
        tool.name==='atlas_get_index_publication'?await getIndexPublication(restrictedFetch,getMainRevision):
        await getCoverageKpis(await catalogue.graphSnapshot(),args);
      return reply({content:[{type:'text',text:JSON.stringify(result)}],
        ...(request.headers.get('MCP-Protocol-Version')==='2025-03-26'?{}:{structuredContent:result})});
    } catch(error) {
      if(error instanceof ServiceError || error instanceof EntryError) return errorReply(error.code,error.message);
      return errorReply('UPSTREAM_UNAVAILABLE','The published graph could not be confirmed.');
    }
  };
}

// Valid DeepHost TypeScript signature but never a live auth implementation.
export default async function unconfigured(_request: Request) {
  return json({error:'pilot_auth_not_configured'},503);
}
