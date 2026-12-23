"""Zero-API regression: formal API against both frozen20-case batches."""
import datetime,hashlib,json,pathlib,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from retrieve_evidence import EvidenceRetriever,validate_answer
OUT=ROOT/'build_graph/retrieval';START=time.monotonic()
def log(event,done=0,total=40,**kw):
    with (OUT/'release_progress.log').open('a',encoding='utf-8') as f:f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+f' {event} [{"#"*int(24*done/total)}{"."*(24-int(24*done/total))}] {done}/{total} {done/total:.1%} '+json.dumps(kw,ensure_ascii=False)+'\n')
def main():
    log('STARTED',model_api_calls=0);batches=[]
    for rel in ['retrieval_v3','validation_new20_v3']:
        data=json.loads((ROOT/'build_graph'/rel/'blind_retrieval_20.json').read_text(encoding='utf-8'));batches.extend((rel,c) for c in data['queries'])
    records=[]
    with EvidenceRetriever() as reader:
        for i,(batch,old) in enumerate(batches,1):
            start=time.monotonic();new=reader.retrieve(old['claim']);previous=old['retrieval'];assert [p['doc_id'] for p in new['ranked_papers']]==[p['doc_id'] for p in previous['ranked_papers']]
            assert set(new['candidate_sentences'])==set(previous['candidate_sentences']);assert set(new['context']['sentences'])==set(previous['context']['sentences'])
            for key,s in new['context']['sentences'].items():assert s['text']==previous['context']['sentences'][key]['text']
            records.append({'batch':batch,'id':old['id'],'ranked_papers_equal':True,'candidate_sentence_keys_equal':True,'final_sentence_keys_equal':True,'final_characters':new['packing']['characters'],'seconds':round(time.monotonic()-start,3)})
            if old['id']==286:
                (OUT/'example_ApoE4.json').write_text(json.dumps(new,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                target=next(e for e in new['context']['entities'].values() if e['name']=='ApoE3');assert target
            log('PROGRESS',i,40,batch=batch,claim_id=old['id'])
    result={'status':'PASSED','cases':40,'model_api_calls':0,'backends_checked':['sqlite'],'rules_equivalent_to_frozen_v3':True,'candidate_and_final_sentence_sets_equal':True,'elapsed_seconds':round(time.monotonic()-START,2),'records':records}
    (OUT/'release_checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');log('FINISHED',40,40,exit_code=0);print(json.dumps({k:v for k,v in result.items() if k!='records'}))
if __name__=='__main__':
    try:main()
    except BaseException as e:log('FAILED',error=str(e),exit_code=1);raise
