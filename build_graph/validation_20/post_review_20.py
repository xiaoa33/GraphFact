"""Post-retrieval audit. Gold-filtered diagnostics NEVER change blind retrieval scores."""
import datetime,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;RUNTIME=ROOT.parent/'neo4j_local';sys.path[:0]=[str(RUNTIME),str(RUNTIME/'_vendor')]
from neo4j import GraphDatabase
from setup_local_neo4j import config,credentials
report=json.loads((ROOT/'report.json').read_text(encoding='utf-8'))
def log(event,**fields):
    with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(json.dumps({'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'event':event,'phase':'post-retrieval qualitative review',**fields},ensure_ascii=False)+'\n')
log('STARTED',completed=0,total=20,percent=0,api_calls=0)
notes={
109:('CONSISTENT_WITH_SCOPE','cold→替代性巨噬细胞活化已返回（4319174/f2），原研究为小鼠；M2样表型与替代性活化的术语对应不等于任何细胞类型可无条件推广。'),
119:('EVIDENCE_LINK_GAP','14606752/f2及f7保留偏头痛发作/强度改善和对照信息；返回标准句6、8，未返回10。句10存在于全图，但原抽取未将其显式关联到Finding，这是证据链接覆盖不足，不是导入丢句。f7的INCREASE指达到至少50%改善的概率升高，不代表头痛加重，不能只看direction判真伪。'),
159:('EVIDENCE_LINK_GAP','BRCA1/2风险研究已返回，标准句16命中但直接说明type and location的17未命中；句17存在于全图，但原抽取未建立Finding证据关联。当前发现子集不足以完整回答位置依赖问题，不把缺失归为数据库导入错误。'),
164:('GOLD_EVIDENCE_MISMATCH','原始标签为SUPPORT，但指定证据5824985/句11写No association ... cancer；未直接支持结直肠癌风险升高。图谱f13正确保留NEGATED及无关联。保留原数据，标为疑似标签/证据不一致，不把检索命中当作语义支持。'),
224:('NO_GOLD_NOT_FALSE','无人工标准证据，但已返回CAF调节肿瘤微环境的相关发现10812605/f5。NOINFO在本报告仅代表无标准证据可评分，不能认定全图不存在相关证据。'),
286:('CONSISTENT_WITH_SCOPE','4709641/f5及句3返回，保留基因编辑ApoE4→ApoE3与人iPSC来源神经元；与tau/Aβ/神经元退变背景连接。'),
326:('NO_GOLD_NOT_FALSE','虽无标准证据，仍检索到ATR删除造成急性细胞丢失（40349336/f8）；ATM and Rad3-related对应ATR是必要术语核对，未自动更改NOINFO。'),
413:('CONDITIONAL_COMPARISON','6309659/句12返回，但比较的是APOE ε4携带者内生育期>39与<34年，不能仅凭INCREASE推为携带与不携带APOE4的主效应。'),
466:('EVIDENCE_SCOPE_GAP','22544171的HGPS异常剪接及纠正证据已返回，但标准句0、4、5讨论LMNA突变/成纤维细胞，不直接检验命题中的progerin-only等位基因和Lmna敲入模型。保留为证据范围不足，未判定数据标签一定错误。'),
547:('CONSISTENT_WITH_SCOPE','10648422中单核细胞PD-1/PD-L1、IL-10与CD4+T细胞功能抑制通路已返回，保留上游触发条件。'),
548:('RETRIEVAL_MISS','标准论文18199839未进入前10；原文使用IL6R/358Ala、coronary heart disease等表达，而命题为IL-6/atherosclerotic cardiovascular disease。词面与通路层次差异是候选原因，未通过金标准补召回或修改原分数。'),
563:('CONSISTENT_WITH_SCOPE','2867345/句7约50%更高的年龄校正冠心病风险与命题decreases方向相反；图谱保留haplogroup I、男性/英国队列与比较组。'),
992:('CONSISTENT_WITH_SCOPE','16472469/f11及句5返回，保留PDS/pyridostatin以及HR缺陷细胞条件；不能推广所有细胞。'),
1025:('NO_GOLD_NOT_FALSE','无标准证据，保留lipolysis、P38及脂肪组织的相关候选，不据词面相近判断因果方向，也不自动判假。'),
1042:('ASSOCIATION_INTERVENTION_GAP','17421851/句6、7返回的是IL-18与不稳定斑块的表达关联及作者推断，并非抑制IL-18的直接干预试验。不能从风险关联自动推出抑制效果。'),
1087:('CONSISTENT_WITH_SCOPE','39281140/f5及句7、9返回，sildenafil较placebo改善抗抑郁药相关性功能障碍，方向与worsens相反；适用对象和对照保留。'),
1212:('NO_GOLD_NOT_FALSE','无标准证据，相关单核细胞/感染候选只作为检索线索；未作自动真伪结论。'),
1220:('RETRIEVAL_MISS','标准论文13023410未进入前10；命题泛化为activated oncogenes及leukaemia，原文以BCR/ABL、Ph-positive leukemia及ROS→DNA损伤链为主。关联机制多跳和拼写差异是候选原因，保留未命中。'),
1347:('CONSISTENT_WITH_SCOPE','19005293/f2及句2返回：记忆CD4+T细胞增强肺内炎症因子/趋化因子产生，与命题greatly diminish相反，保留记忆/初始细胞区别。'),
1373:('CONSISTENT_WITH_SCOPE','21003930/f10、f18及句10–12、15返回，交通污染削弱步行获益，Hyde Park与Oxford Street对照保留。')}
with GraphDatabase.driver(config()['bolt_uri'],auth=('neo4j',credentials())) as d:
    with d.session(database='neo4j') as s:
        diagnostics=[]
        for c in report['cases']:
            status,note=notes[c['id']];missing=[]
            pairs={(e['doc_id'],e['sentence_id']) for f in c['retrieval']['findings'] for e in f['evidence']}
            for doc,es in c['gold_evidence'].items():
                for sid in sorted({sid for e in es for sid in e['sentences']}):
                    if (int(doc),sid) in pairs:continue
                    row=s.run('MATCH (s:Sentence {doc_id:$doc,sentence_id:$sid}) OPTIONAL MATCH (f:Finding)-[r:EVIDENCED_BY]->(s) RETURN properties(s) AS sentence,collect({id:f.local_finding_id,statement:f.statement,roles:r.roles_json}) AS findings',doc=int(doc),sid=sid).single()
                    linked=[f for f in row['findings'] if f['id']] if row else []
                    missing.append({'doc_id':int(doc),'sentence_id':sid,'sentence_exists_in_graph':row is not None,'text':row['sentence']['text'] if row else None,'linked_findings':linked,'diagnosis':'PAPER_NOT_RETRIEVED' if linked else 'NO_EXPLICIT_FINDING_EVIDENCE_LINK'})
            diagnostics.append({'claim_id':c['id'],'review_status':status,'review_note':note,'gold_filtered_diagnostics_only':True,'missing_gold_sentences':missing,'blind_retrieval_results_unchanged':True})
            log('PROGRESS',completed=len(diagnostics),total=20,percent=len(diagnostics)*5,claim_id=c['id'])
audit={'reviewer':'Codex assistant inspecting supplied texts and graph outputs; no additional LLM API request','created':datetime.datetime.now().astimezone().isoformat(),'api_calls':0,'scope':'20 cases, post-retrieval qualitative review and missing-evidence diagnosis; not an independent human annotation or truth benchmark','cases':diagnostics}
(ROOT/'post_review.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
lines=['# 20条检索后的文本核看','','此核看由当前助手阅读原始证据与图谱结果完成，零额外模型API；不是独立人工金标准。所有金标准定向查询只用于定位失败原因，不回填盲检结果，不重算14/16。','','需要关注：164疑似标签/证据不一致；413、466、1042存在条件/范围/关联与干预差异。检索召回不等于语义蕴含。','','8个未被返回发现覆盖的标准句均存在于全图：6句有Finding证据链接但对应论文未进入前10；2句（14606752/10、9394119/17）原标注没有显式Finding证据链接。这是召回与证据链接覆盖的两类问题，没有通过事后金标准补链修饰验证成绩。','']
for item in diagnostics:
    lines += [f"## {item['claim_id']} · {item['review_status']}",item['review_note'],'']
    for m in item['missing_gold_sentences']:
        lines += [f"未召回标准句：论文{m['doc_id']}句{m['sentence_id']}。全图存在：{m['sentence_exists_in_graph']}；已有发现关联：{', '.join(f['id'] for f in m['linked_findings']) or '无'}。",m['text'] or '原句节点缺失。','']
(ROOT/'核看与未命中分析.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps({'reviewed':len(diagnostics),'flags':{k:sum(c['review_status']==k for c in diagnostics) for k in sorted({c['review_status'] for c in diagnostics})},'missing_gold_sentences':sum(len(c['missing_gold_sentences']) for c in diagnostics),'missing_sentences_present_in_graph':sum(m['sentence_exists_in_graph'] for c in diagnostics for m in c['missing_gold_sentences'])}))
log('FINISHED',exit_code=0,completed=20,total=20,percent=100,api_calls=0)
