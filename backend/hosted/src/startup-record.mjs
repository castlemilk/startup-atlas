import { EntryError, publicHttps, validDate } from '../../../scripts/catalogue-entries.mjs';

const text = maxLength => ({type:'string',minLength:1,maxLength});
const url = {type:'string',format:'uri',maxLength:2048};
const date = {type:'string',pattern:'^\\d{4}-\\d{2}-\\d{2}$'};
export const EVENT_DATE_PATTERN = '^\\d{4}(?:-\\d{2}(?:-\\d{2})?)?$';
const eventDate = {type:'string',pattern:EVENT_DATE_PATTERN};
const fields = properties => ({type:'object',additionalProperties:false,properties});
const social = {...fields({label:text(100),url,source:url,reviewed_at:date}),required:['label','url','source','reviewed_at']};
const socials = {type:'array',maxItems:30,items:social};
const blurb = {...fields({text:text(1000),sources:{type:'array',minItems:1,maxItems:10,items:url},verified_at:date}),required:['text','sources','verified_at']};
const founder = {...fields({name:text(200),source:url,profile_url:url,linkedin:url,photo_url:url,photo_source:url,socials,blurb}),required:['name','source']};
const funding = {...fields({id:{...text(100),pattern:'^[a-z0-9]+(?:-[a-z0-9]+)*$'},stage:text(100),stage_normalised:text(100),announced_on:date,event_on:eventDate,event_on_source:url,amount:{type:'integer',minimum:0},amount_text:text(200),currency:{type:'string',pattern:'^[A-Z]{3}$'},valuation:{type:'integer',minimum:0},valuation_currency:{type:'string',pattern:'^[A-Z]{3}$'},note:text(2000),source:url,lead_investor:text(200),lead_investors:{type:'array',maxItems:10,items:text(200)},participants:{type:'array',maxItems:30,items:text(200)}}),required:['id','stage','source']};
const article = {...fields({title:text(300),url,published_on:date,kind:text(100)}),required:['title','url']};
const profileFact = {...fields({key:{...text(100),pattern:'^[a-z0-9]+(?:-[a-z0-9]+)*$'},label:text(100),value:text(1000),source:url,reviewed_at:date}),required:['key','label','value','source','reviewed_at']};
const relationship = {...fields({target_id:{type:'string',pattern:'^(startup|partner|provider):[a-z0-9]+(?:-[a-z0-9]+)*$'},kind:{type:'string',pattern:'^[a-z][a-z0-9_]{0,49}$'},description:text(300),source:url,valid_from:date,valid_to:date,status:{type:'string',pattern:'^(current|historical|disputed|unknown)$'},superseded_by:text(300)}),required:['target_id','kind','description','source']};
export const startupRecordSchema = {...fields({
  name:text(200),description:text(2000),website:url,source:url,reviewed_at:date,
  founded_year:{type:'integer',minimum:1800,maximum:2100},hq_country:text(100),hq_city:text(200),logo:url,logo_source:url,socials,
  founders:{type:'array',maxItems:30,items:founder},funding_rounds:{type:'array',maxItems:100,items:funding},
  profile_facts:{type:'array',maxItems:100,items:profileFact},
  articles:{type:'array',maxItems:100,items:article},relationships:{type:'array',maxItems:100,items:relationship},
}),required:['name','source','reviewed_at']};

const fail = message => {throw new EntryError('VALIDATION_ERROR',message);};
function checkObject(value, spec, label) {
  if(!value || typeof value!=='object' || Array.isArray(value))fail(`${label} must be an object.`);
  for(const key of Object.keys(value)){
    if(!Object.hasOwn(spec.properties,key))fail(`${label}.${key} is not supported.`);
    if(value[key]===undefined)fail(`${label}.${key} must not be undefined.`);
  }
  for(const key of spec.required||[])if(!Object.hasOwn(value,key))fail(`${label}.${key} is required.`);
}
function checkText(value,label,max){
  if(typeof value!=='string'||!value.trim()||value!==value.trim()||value.length>max||/[\u0000-\u001f\u007f]/.test(value))fail(`${label} must be trimmed text of at most ${max} characters.`);
}
const normalize = value => value.normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim();
export const startupSlug = value => value.normalize('NFKD').replace(/[^\x00-\x7f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
function checkDate(value,label) {validDate(value,label);if(value>new Date().toISOString().slice(0,10))fail(`${label} cannot be in the future.`);}
export function checkEventDate(value,label) {
  if(typeof value!=='string'||!new RegExp(EVENT_DATE_PATTERN).test(value)||value.startsWith('0000'))fail(`${label} must be YYYY, YYYY-MM or YYYY-MM-DD.`);
  // Validate the earliest possible day, without storing or exposing it.
  // The current year/month is not future evidence merely because it isn't over.
  checkDate(value + (value.length===4?'-01-01':value.length===7?'-01':''),label);
}
function checkPair(value, left, right, label) {if(Object.hasOwn(value,left)!==Object.hasOwn(value,right))fail(`${label} requires ${left} and ${right} together.`);}
function checkRecords(value,key,max,spec,validate){
  if(!Array.isArray(value)||value.length>max)fail(`${key} must be an array with at most ${max} items.`);
  const seen=new Set();for(const item of value){checkObject(item,spec,key);validate(item);const id=key==='founders'?normalize(item.name):key==='funding_rounds'?item.id:key==='articles'?item.url:key==='profile_facts'?item.key:[item.kind,item.target_id,item.source].join('|');if(seen.has(id))fail(`${key} contains duplicates.`);seen.add(id);}
}
function checkSocials(value,label){
  if(!Array.isArray(value)||value.length>30)fail(`${label} must be an array with at most 30 items.`);
  const seen=new Set();
  for(const [index,item] of value.entries()){
    const path=`${label}[${index}]`;
    checkObject(item,social,path);checkText(item.label,`${path}.label`,100);
    publicHttps(item.url,`${path}.url`);publicHttps(item.source,`${path}.source`);checkDate(item.reviewed_at,`${path}.reviewed_at`);
    if(seen.has(item.url))fail(`${label} contains duplicate URLs.`);
    seen.add(item.url);
  }
}
export function validateStartupRecord(record){
  checkObject(record,startupRecordSchema,'record');
  checkText(record.name,'record.name',200);
  if(!startupSlug(record.name)||startupSlug(record.name).length>192)fail('record.name needs a stable ASCII identifier of at most 192 characters.');
  publicHttps(record.source,'record.source');checkDate(record.reviewed_at,'record.reviewed_at');
  if(record.description!==undefined)checkText(record.description,'record.description',2000);
  for(const key of ['website','logo','logo_source'])if(record[key]!==undefined)publicHttps(record[key],`record.${key}`);
  checkPair(record,'logo','logo_source','Logo');
  if(record.founded_year!==undefined&&(!Number.isInteger(record.founded_year)||record.founded_year<1800||record.founded_year>new Date().getUTCFullYear()))fail('record.founded_year must be a plausible non-future year.');
  if(record.socials!==undefined)checkSocials(record.socials,'record.socials');
  if(record.founders!==undefined)checkRecords(record.founders,'founders',30,founder,item=>{
    checkText(item.name,'founder.name',200);publicHttps(item.source,'founder.source');
    for(const key of ['profile_url','linkedin','photo_url','photo_source'])if(item[key]!==undefined)publicHttps(item[key],`founder.${key}`);
    checkPair(item,'photo_url','photo_source','Founder photo');
    if(item.socials!==undefined)checkSocials(item.socials,'founder.socials');
    if(item.blurb!==undefined){
      checkObject(item.blurb,blurb,'founder.blurb');
      checkText(item.blurb.text,'founder.blurb.text',1000);
      if(!Array.isArray(item.blurb.sources)||item.blurb.sources.length<1||item.blurb.sources.length>10)fail('founder.blurb.sources must be an array of 1 to 10 URLs.');
      for(const source of item.blurb.sources)publicHttps(source,'founder.blurb.sources');
      checkDate(item.blurb.verified_at,'founder.blurb.verified_at');
    }
  });
  if(record.funding_rounds!==undefined)checkRecords(record.funding_rounds,'funding_rounds',100,funding,item=>{
    checkText(item.id,'funding.id',100);if(!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(item.id))fail('funding.id must be a slug.');
    checkText(item.stage,'funding.stage',100);publicHttps(item.source,'funding.source');
    if(item.announced_on!==undefined)checkDate(item.announced_on,'funding.announced_on');
    checkPair(item,'event_on','event_on_source','Funding event date');
    if(item.event_on!==undefined){
      checkEventDate(item.event_on,'funding.event_on');publicHttps(item.event_on_source,'funding.event_on_source');
    }
    if(item.note!==undefined)checkText(item.note,'funding.note',2000);
    if(item.amount_text!==undefined)checkText(item.amount_text,'funding.amount_text',200);
    if(item.lead_investor!==undefined)checkText(item.lead_investor,'funding.lead_investor',200);
    if(item.lead_investors!==undefined){
      if(!Array.isArray(item.lead_investors)||item.lead_investors.length>10)fail('funding.lead_investors must be an array with at most 10 items.');
      for(const lead of item.lead_investors)checkText(lead,'funding.lead_investors',200);
    }
    if(item.participants!==undefined){
      if(!Array.isArray(item.participants)||item.participants.length>30)fail('funding.participants must be an array with at most 30 items.');
      for(const participant of item.participants)checkText(participant,'funding.participants',200);
    }
    for(const key of ['amount','valuation'])if(item[key]!==undefined&&(!Number.isSafeInteger(item[key])||item[key]<0))fail(`funding.${key} must be a non-negative safe integer.`);
    for(const key of ['currency','valuation_currency'])if(item[key]!==undefined&&!/^[A-Z]{3}$/.test(item[key]))fail(`funding.${key} must be an uppercase ISO currency code.`);
    checkPair(item,'amount','currency','Funding');checkPair(item,'valuation','valuation_currency','Valuation');
  });
  if(record.articles!==undefined)checkRecords(record.articles,'articles',100,article,item=>{
    checkText(item.title,'article.title',300);publicHttps(item.url,'article.url');
    if(item.kind!==undefined)checkText(item.kind,'article.kind',100);
    if(item.published_on!==undefined)checkDate(item.published_on,'article.published_on');
  });
  if(record.profile_facts!==undefined)checkRecords(record.profile_facts,'profile_facts',100,profileFact,item=>{
    checkText(item.key,'fact.key',100);if(!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(item.key))fail('fact.key must be a slug.');
    checkText(item.label,'fact.label',100);checkText(item.value,'fact.value',1000);publicHttps(item.source,'fact.source');checkDate(item.reviewed_at,'fact.reviewed_at');
  });
  if(record.relationships!==undefined)checkRecords(record.relationships,'relationships',100,relationship,item=>{
    if(typeof item.target_id!=='string'||! /^(startup|partner|provider):[a-z0-9]+(?:-[a-z0-9]+)*$/.test(item.target_id))fail('relationship.target_id must be a graph identifier.');
    if(typeof item.kind!=='string'||! /^[a-z][a-z0-9_]{0,49}$/.test(item.kind))fail('relationship.kind must be a simple relation identifier.');
    checkText(item.description,'relationship.description',300);publicHttps(item.source,'relationship.source');
    // Validity declarations (#71) mirror the graph builder's rules:
    // parseable bounds, valid_to not before valid_from, a known status
    // and a non-empty supersession note.
    for(const bound of ['valid_from','valid_to'])if(item[bound]!==undefined)validDate(item[bound],`relationship.${bound}`);
    if(item.valid_from!==undefined&&item.valid_to!==undefined&&item.valid_to<item.valid_from)fail('relationship.valid_to must not precede valid_from.');
    if(item.status!==undefined&&!['current','historical','disputed','unknown'].includes(item.status))fail('relationship.status must be a known validity status.');
    if(item.superseded_by!==undefined)checkText(item.superseded_by,'relationship.superseded_by',300);
  });
  return record;
}

export function mergeStartup(previous, incoming){
  const result={...previous,...incoming};
  for(const [field,key] of [['founders',x=>normalize(x.name)],['funding_rounds',x=>x.id],['articles',x=>x.url],['profile_facts',x=>x.key],['relationships',x=>[x.kind,x.target_id,x.source].join('|')],['socials',x=>x.url]]){
    if(incoming[field]===undefined)continue;
    const merged=new Map((previous[field]||[]).map(item=>[key(item),item]));
    for(const item of incoming[field]){
      const existing=merged.get(key(item))||{}, next={...existing,...item};
      // Founder social collections are independently keyed; a partial founder
      // update must not replace or erase its previously reviewed social links.
      if(field==='founders'&&item.socials!==undefined)next.socials=mergeStartup({socials:existing.socials||[]},{socials:item.socials}).socials;
      merged.set(key(item),next);
    }
    result[field]=[...merged.values()];
  }
  return result;
}
