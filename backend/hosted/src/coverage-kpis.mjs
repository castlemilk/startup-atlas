import {EntryError} from '../../../scripts/catalogue-entries.mjs';
import {digest} from './common.mjs';
import {startupSourceCoverage} from './coverage.mjs';

const startupFields=['profileSources','website','foundingYear','companyLogo','companyLinkedIn','founders','funding','fundingParticipants','news'];
const founderFields=['founderPhoto','founderLinkedIn'];
const gaps=['any','all',...startupFields,...founderFields];
export const coverageKpiSchema={type:'object',additionalProperties:false,properties:{
  gap:{type:'string',enum:gaps,description:'Field to investigate. any ranks incomplete companies; all includes complete records.'},
  query:{type:'string',maxLength:160,description:'Optional startup name, alias or canonical ID filter.'},
  limit:{type:'integer',minimum:1,maximum:50,default:12},
  cursor:{type:'string',maxLength:80,description:'Pass nextCursor with the same query and gap.'},
}};
export const coverageKpiDescription='Get field-level coverage counts and a ranked list of startup gaps. Filter by missing company logo, founder photo, LinkedIn, financing, participants, news or other fields. Missing means unrecorded, not absent in the real world; artwork coverage counts references, not browser loads. Read-only.';

const rows=v=>Array.isArray(v)?v:[];
const normal=v=>String(v??'').normalize('NFKC').trim().toLowerCase().replace(/\s+/g,' ');
const bad=message=>new EntryError('VALIDATION_ERROR',message);
const validGraph=graph=>graph&&['entities','edges','funding_rounds','articles'].every(key=>Array.isArray(graph[key]));
function https(value) {
  try {
    const url=new URL(value);
    return url.protocol==='https:'&&!url.username&&!url.password?url:null;
  } catch { return null; }
}
const image=v=>Boolean(https(v)||/^\.\/assets\/(?:logos|portraits)\/[a-z0-9-]+\.(?:png|svg|jpe?g|webp)$/i.test(v??''));
function linkedin(entity,type) {
  return rows(entity.socials).some(link=>{
    const url=https(link?.url);
    return url && /^(?:[a-z]{2}\.|www\.)?linkedin\.com$/.test(url.hostname)
      && new RegExp('^/'+type+'/[A-Za-z0-9-]+/?$').test(url.pathname) && https(link.source);
  });
}
const recordMetric=(unit,covered,total)=>({unit,covered,total,missing:total-covered,percent:total?Math.round(1000*covered/total)/10:null});
const display=(a,b)=>a.name.localeCompare(b.name,'en')||a.id.localeCompare(b.id,'en');
const entityLink=id=>'https://castlemilk.github.io/startup-atlas/entity.html?id='+encodeURIComponent(id);

export async function getCoverageKpis({graph,revision=null,head=null,snapshotType='published'}, args={}) {
  const {gap='any',query='',limit=12,cursor}=args;
  if (!gaps.includes(gap)||typeof query!=='string'||query.length>160||!Number.isInteger(limit)||limit<1||limit>50)
    throw bad('Use a documented gap, a query up to 160 characters and a limit from 1 to 50.');
  const cursorParts=typeof cursor==='string'&&cursor.length<=80?/^(0|[1-9][0-9]*)\.([A-Za-z0-9_-]{43})$/.exec(cursor):null;
  if (cursor!==undefined&&(!cursorParts||!Number.isSafeInteger(Number(cursorParts[1]))))throw bad('Invalid coverage cursor.');
  if (!validGraph(graph))throw new EntryError('INVALID_DATA','Coverage requires a valid Atlas graph snapshot.');
  const companyRows=new Map(graph.entities.filter(e=>e.kind==='startup').map(e=>[e.id,{entity:e,founders:new Set(),funding:false,fundingParticipants:false,news:false}]));
  const people=new Map(graph.entities.filter(e=>e.kind==='person').map(e=>[e.id,e]));
  const distinctFounders=new Map();
  const sources=startupSourceCoverage(graph);
  for(const edge of graph.edges) {
    const company=companyRows.get(edge.to), person=people.get(edge.from);
    if(edge.kind!=='founded'||!company||!person||!https(edge.source))continue;
    if(!distinctFounders.has(person.id)) {
      const missing=[];
      if(!image(person.logo))missing.push('founderPhoto');
      if(!linkedin(person,'in'))missing.push('founderLinkedIn');
      distinctFounders.set(person.id,{id:person.id,name:person.name,missing});
    }
    company.founders.add(person.id);
  }
  for(const round of graph.funding_rounds) {
    const company=companyRows.get(round.startup_id);
    if(!company||!https(round.source))continue;
    company.funding=true;
    if (rows(round.participants).some(v=>typeof v==='string'&&v.trim()))
      company.fundingParticipants=true;
  }
  for(const article of graph.articles) {
    const company=companyRows.get(article.startup_id);
    if(company&&https(article.url)) company.news=true;
  }
  const counts=Object.fromEntries(startupFields.map(key=>[key,0]));
  const q=normal(query);
  const targets=[];
  for(const {entity,founders,funding,fundingParticipants,news} of companyRows.values()) {
    const fields={profileSources:(sources.get(entity.id)?.profile??0)>0,website:Boolean(https(entity.website)),
      foundingYear:Number.isInteger(entity.founded_year)&&entity.founded_year>0,companyLogo:image(entity.logo),
      companyLinkedIn:linkedin(entity,'company'),founders:founders.size>0,funding,fundingParticipants,news};
    const missing=startupFields.filter(key=>!fields[key]);
    for(const key of startupFields)counts[key]+=Number(fields[key]);
    const founderGaps=[...founders].map(id=>distinctFounders.get(id)).filter(f=>f.missing.length).sort(display);
    for(const key of founderFields)if(founderGaps.some(f=>f.missing.includes(key)))missing.push(key);
    if(q&&![entity.id,entity.name,...rows(entity.aliases)].some(value=>normal(value).includes(q)))continue;
    if((gap==='any'&&!missing.length)||(!['all','any'].includes(gap)&&!missing.includes(gap)))continue;
    targets.push({id:entity.id,name:entity.name,profileUrl:entityLink(entity.id),website:https(entity.website)?.href??null,
      missing,founderGapCount:founderGaps.length,founderGaps:founderGaps.slice(0,8)});
  }
  targets.sort((a,b)=>b.missing.length-a.missing.length||display(a,b));
  const kpis=Object.fromEntries(startupFields.map(key=>[key,recordMetric('startup',counts[key],companyRows.size)]));
  for(const key of founderFields)kpis[key]=recordMetric('founder',[...distinctFounders.values()].filter(f=>!f.missing.includes(key)).length,distinctFounders.size);
  const offset=cursorParts?Number(cursorParts[1]):0,end=offset+limit;
  // Fingerprint the displayed results and denominators, without hashing unrelated graph records.
  const fingerprint=cursorParts||end<targets.length?await digest(JSON.stringify([snapshotType,revision,q,gap,kpis,targets])):null;
  if(cursorParts&&cursorParts[2]!==fingerprint)throw new EntryError('STALE_CURSOR','The coverage snapshot or filters changed. Restart without a cursor.');
  if(offset>targets.length)throw bad('Invalid coverage cursor.');
  return {snapshotType,revision,mainRevision:head,
    indexStatus:snapshotType==='checkout'?'local':!revision?'unknown':revision===head?'current':'pending_publication',
    population:{startups:companyRows.size,founders:distinctFounders.size},kpis,
    targetCount:targets.length,targets:targets.slice(offset,end),nextCursor:end<targets.length?`${end}.${fingerprint}`:null,
    note:'KPIs are for the whole snapshot; filters apply only to targets. Counts measure recorded fields, not completeness. Founder denominators use distinct people with sourced founder links; photos and logos are recorded references, not render checks. Funding participants are recorded on a sourced event’s participants list; lead-only records are not counted.'};
}
