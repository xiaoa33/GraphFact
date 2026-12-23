"""Zero-API post-run audit. Preserve raw answers and original scoring."""
import collections,datetime,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
from deepseek_graph_qa import packet,validate
source=ROOT.parent/'validation_20'/'report.json';original=json.loads(source.read_text(encoding='utf-8'));cases={c['id']:c for c in original['cases']};report=json.loads((ROOT/'report.json').read_text(encoding='utf-8'))
def write(path,x):path.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
started=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(started+' AUDIT_STARTED [....................] 0/20 0% phase=request isolation, references and accounting; api_calls=0\n')
audit=[];invalid_attempts=[]
for i,c in enumerate(report['cases']):
    request=json.loads((ROOT/'requests'/f"{c['id']}.json").read_text(encoding='utf-8'));ctx=json.loads(request['messages'][1]['content']);assert ctx==packet(cases[c['id']]);assert request['thinking']=={'type':'disabled'};assert 'tools' not in request;assert 'gold_label' not in ctx and 'gold_evidence' not in ctx;validate(c['answer'],ctx)
    digest=hashlib.sha256(json.dumps(request,ensure_ascii=False).encode()).hexdigest();assert digest==c['request_sha256'];reasoning_lengths=[]
    for p in sorted((ROOT/'responses').glob(f"{c['id']}_attempt*.json")):
        resp=json.loads(p.read_text(encoding='utf-8'))
        if 'choices' not in resp:continue
        msg=resp['choices'][0]['message'];reasoning_lengths.append(len(msg.get('reasoning_content') or ''))
        answer=json.loads(msg['content'])
        try:validate(answer,ctx)
        except AssertionError:
            problems=[];fs={f['finding_id']:f for f in ctx['findings']}
            for ref in answer.get('citations',[]):
                f=fs.get(ref['finding_id'])
                if f is None:problems.append('finding_id absent');continue
                if ref['doc_id']!=f['doc_id']:problems.append('citation finding/doc mismatch')
                allowed={ctx['sentences'][e['sentence_key']]['sentence_id'] for e in f['evidence']}
                if any(sid not in allowed for sid in ref['sentence_ids']):problems.append('cited sentence not linked to that Finding')
            invalid_attempts.append({'claim_id':c['id'],'response_file':p.name,'problems':problems})
    audit.append({'claim_id':c['id'],'request_matches_blind_context':True,'no_gold_fields':True,'no_web_tools':True,'nonthinking':True,'response_reasoning_content_lengths':reasoning_lengths,'final_citation_references_valid':True})
    with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+f' AUDIT_PROGRESS [{"#"*(i+1)}{"."*(19-i)}] {i+1}/20 {(i+1)*5}% phase=post-run audit\n')
assert hashlib.sha256(source.read_bytes()).hexdigest()==report['retrieval_sha256']
logs=(ROOT/'progress.log').read_text(encoding='utf-8-sig').splitlines();retries=[json.loads(line[line.index('{'):]) for line in logs if ' RETRY ' in line];network_retries=[r for r in retries if 'Remote end closed' in r.get('error','')]
responses=list((ROOT/'responses').glob('*_attempt*.json'));actual_attempts=20+len(retries)
report['summary'].update(api_calls=actual_attempts,api_request_attempts=actual_attempts,successful_http_responses=len(responses),network_failures_without_response=len(network_retries),invalid_reference_responses_retried=len(invalid_attempts),cost_note='Estimated from all received responses, including validation retries. One disconnected request returned no usage and may have unreported billing; account invoice is authoritative.')
review={
159:'语义引用不足：引用句16讨论NMD突变与风险差异，未直接证明突变位置的影响。模型把类型差异推进成位置差异；即使标签与原标签一致，也不能算证据充分。',
164:'模型拒绝从泛癌症无关联推出结直肠癌风险升高，与已发现的原标签/证据疑似错配对应。',
224:'原数据无标准证据，但模型从图谱找到952111/句0对CAF为肿瘤微环境组成部分的明确描述，不能仅因原标签NOINFO就算模型幻觉。',
286:'命中图谱4709641/f5与句3，判断支持并保留人iPSC神经元体外模型限制；“预防”与“挽救”措辞仍有区别。ApoE3转换状态在文本中，f5未单独引用ApoE3实体。',
326:'图谱存在ATR删除后组织细胞急性丢失的证据，模型判支持并限制成年小鼠。与源NOINFO不同，需独立核对，而非自动判错。',
413:'模型区分生育期在APOE4携带者内的比较与APOE4携带/非携带比较，保守给出信息不足。',
466:'原证据不直接覆盖progerin-only敲入等位基因模型，模型给出信息不足。',
548:'原论文未被盲检召回，模型未用常识补成支持，指出IL-18证据不可替代IL-6。',
1042:'模型指出表达关联不等于抑制干预作用，给出信息不足。',
1220:'原论文未被召回，模型没有把其他ROS研究强行拼成白血病癌基因机制，给出信息不足。'}
report['post_answer_review']={'reviewer':'current assistant, inspecting supplied context and outputs, zero extra API calls','note':'Qualitative spot review, not new gold labels; original scores and answers unchanged.','notes':{str(k):v for k,v in review.items()}}
write(ROOT/'report.json',report)
result={'status':'PASSED','requests_audited':20,'source_retrieval_hash_unchanged':True,'records':audit,'received_responses':len(responses),'api_request_attempts':actual_attempts,'invalid_reference_attempts':invalid_attempts,'network_failures_without_usage':len(network_retries),'additional_api_calls':0,'semantic_review':review}
write(ROOT/'run_audit.json',result)
readme=(ROOT/'README.md').read_text(encoding='utf-8');marker='## 请求隔离、重试与核看'
readme=readme.split('\n'+marker)[0]
readme+='\n'+marker+'\n\n20个请求上下文全部与原盲检结果一致，无金标准字段，无联网工具，原检索文件哈希未变。最终20份答案的引用编号均合法，但ID检查不能代替语义核看。\n\n共23次HTTP请求尝试，收到22份响应：2份因引用关联错误被拦截后重试；另1次断连无响应后重试。费用估算包含22份响应报告的用量，断连请求未返回用量，潜在费用以账户实扣为准。原始响应和被拦截结果全部保留。\n\n'
for k,v in review.items():readme+=f'- 命题{k}：{v}\n'
readme+='\n完整演示见 [命题286完整流程.md](命题286完整流程.md)。综合判断：DeepSeek Flash适合低成本原型试验，但有语义外推与引用错误，仍需确定性引用校验和证据充分性检查。本轮未增加纯文本检索对照，尚不能量化图结构本身的增益。\n'
(ROOT/'README.md').write_text(readme,encoding='utf-8')
manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*') if p.is_file() and p.suffix in ('.py','.json','.md') and p.name!='delivery_sha256.json'};write(ROOT/'delivery_sha256.json',manifest)
with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+' AUDIT_FINISHED [####################] 20/20 100% phase=COMPLETED exit_code=0; additional_api_calls=0\n')
print(json.dumps({'status':'PASSED','api_attempts':actual_attempts,'responses':len(responses),'invalid_reference_responses':invalid_attempts,'semantic_flag':159,'summary':report['summary']},ensure_ascii=False))
